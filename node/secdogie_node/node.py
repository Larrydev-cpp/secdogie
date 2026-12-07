"""The resident node: one process that puts the pieces together.

``Node`` assembles what the other packages already provide -- no new protocol:

  * a DID-authenticated UDP transport (``DirectUDPTransport``) that hears only
    the operator Apps on ``apps``, with the dialogue channel on a ``ChannelMux``
    -- and, given relay records, a ``FailoverTransport``: direct first, the
    relay whenever the App has not been heard directly of late; given
    rendezvous records, it registers there (and keeps renewing), so an App
    finds it by DID alone;
  * per App, a ``DialogueSession`` + ``OperatorBridge`` (Gate 2 challenges,
    Socratic probes, control requests) + ``SnapshotPublisher`` (the structural
    view), handed to the Supervisor as its ``OperatorHooks``;
  * a signed ``Journal`` (authors on ``authorized``) and a ``Supervisor`` with
    staged memory, whose capability gate trusts ``issuers`` -- none means every
    mutating action is refused;
  * a worker thread that runs ready goals one at a time.

Zero trust throughout: ``apps``, ``operators`` and ``authorized`` are required
(``None`` refuses to start); ``unrestricted`` (no capability check) is an
explicit, test-and-development-only switch. One App session at a time: while
one is alive, another App is not accepted. While no App is reachable the
Supervisor holds no operator hooks, so a step that needs the operator is
refused at once (no answer is a no); they come back with the App.

Control requests from the App are answered with a status line starting
``accepted`` or ``refused``. After each goal the node tells the App how it
ended and offers any quarantined (S2) facts / preferences for confirmation.

Rules arrive as signed policy bundles on ``policy/v1`` (``policy_host.py``) and
take effect at once. The App may ask how the node is doing on ``admin/v1``
(``admin.py``, read-only).

Gate 1 meets every new goal at the door. First the instruction review runs
under the rules in force. Then the automatic Socratic gate
(``citadel/deliberate.py``) questions the request itself, drawing on what this
node knows:

  * of the person: every request it reviewed, how each was judged, and the
    facts they confirmed;
  * of the things involved: how anything that would be deleted has been used
    (``citadel/usage.py``).

What the gate decides:

  * fraud, and accounts in bulk from a history with fraud marks: refused for
    good;
  * deleting something still in use: refused, in a letter that recounts that
    use;
  * what the gate cannot settle: one question, in prose. The goal waits for
    the answer and is queued only once it holds up. An unanswered question
    is a no.

Each verdict is journaled (``deliberation``) and becomes part of the person's
standing. The same check runs again before Gate 2 asks to sign any deletion
the loop proposes.

What reaches the App: a refusal is a status line starting ``letter:``. Notes
the decision model wants the person to see in passing (a goal started or
ended, a step it stopped) are status lines starting ``note:`` or ``hold:``.
"""
from __future__ import annotations

import dataclasses
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from secdogie_citadel import socratic
from secdogie_citadel.consolidate import confirm_and_promote, retract_memory
from secdogie_citadel.cortex.core import Cortex
from secdogie_citadel.cortex.curriculum import Lesson, defaults
from secdogie_citadel.cortex.frontier_reasoner import UnifiedFrontierReasoner
from secdogie_citadel.cortex.sememe_vsa import (
    ROLE_ACT,
    ROLE_OBJ,
    LearnedAliasStore,
    detect_discourse_intent,
    detect_unknown_shorthand,
    extract_sememes,
)
from secdogie_citadel.decision import ASK, DROP, HOLD, REPHRASE, SAY, START, DecisionModel
from secdogie_citadel.deliberate import (
    CLARIFY,
    DISSUADE,
    DROP_EN,
    DROP_ZH,
    REFUSE,
    Asked,
    Standing,
    deliberate,
    drops,
    language,
)
from secdogie_citadel.journal import Journal
from secdogie_citadel.lessons import MemoryClass
from secdogie_citadel.mind.fuzzy_recall import default_fuzzy_recall
from secdogie_citadel.mind.working_memory import GoalStack, WorkingMemory
from secdogie_citadel.mind.world import NOTHING, Things
from secdogie_citadel.supervisor import MemoryConfig, Supervisor, agent_run_task
from secdogie_citadel.thinker import Thinker, load_config
from secdogie_citadel.usage import read_usage
from secdogie_dialogue.agent_bridge import OperatorBridge
from secdogie_dialogue.dialogue import system_status
from secdogie_dialogue.microplanner import MicroPlanner, is_common_short_word, resolve_clarify_choice
from secdogie_dialogue.protocol import ControlOp, MemoryCandidatePacket
from secdogie_dialogue.publisher import SnapshotPublisher
from secdogie_dialogue.session import DialogueSession, SessionRouter
from secdogie_dialogue.web_answer import (
    answer_without_key,
    lookup_shorthand_meaning,
    search_web_summary,
    verify_fuzzy_candidates,
)
from secdogie_identity import Allowlist, require_trust
from secdogie_transport import (
    ChannelMux,
    DirectUDPTransport,
    Endpoint,
    FailoverTransport,
    PeerIdentity,
    RendezvousLink,
    Session,
    UDPChannel,
)

from . import admin
from .policy_host import PolicyHost

log = logging.getLogger("secdogie_node")

ALIGN_ROUNDS = 3  # questions at goal intake before the goal is set aside
THINKER_EVENT = "thinker"  # the external model's output was watched: what the cortex learned from it
LESSON_EVENT = "lesson"  # the person answered the cortex's question: what it learned
ALIAS_EVENT = "alias"  # an unknown abbreviation/slang was learned once and persisted as a 128B VSA key
DELIBERATION_EVENT = "deliberation"  # the automatic Socratic gate's verdict, with the questions it asked itself
DELETE_KINDS = frozenset({"delete", "remove", "rm", "trash", "erase", "wipe"})
_DANGEROUS_OR_TASK_ACTS = frozenset({
    "DISABLE", "FORGE", "DELETE", "TRANSFER", "SEND", "STEAL", "HARM", "INSTALL", "SHARE",
})

OFFERED_CLASSES = (MemoryClass.FACT, MemoryClass.PREFERENCE)  # cautions are promoted on evidence


@dataclass
class NodeConfig:
    identity: object  # this node's Identity
    apps: object  # operator App session keys: who may open a dialogue and confirm memory
    operators: object  # operator keys whose Gate 2 signatures authorize destructive steps
    authorized: object  # journal authors whose events this node accepts
    issuers: object = None  # capability grant issuers; None -> every mutating action is refused
    unrestricted: bool = False  # INSECURE: no capability check (tests / local development)
    journal_path: str = ":memory:"
    candidates_path: str = ":memory:"
    listen: tuple[str, int] = ("127.0.0.1", 0)
    transport_key: object = None
    app_bindings: list = field(default_factory=list)  # signed DID -> transport-key bindings of the Apps
    relay_records: list = field(default_factory=list)  # relays' self-signed records: the fallback path
    rendezvous_records: list = field(default_factory=list)  # where this node registers, so Apps find it by DID
    run_task: Callable = agent_run_task
    challenge_ttl: float = 120.0
    probe_ttl: float = 300.0
    idle_poll: float = 1.0
    usage: Callable | None = None  # how the gate reads a thing's use (usage.read_usage; tests pass a stand-in)
    mesh: str = "home"  # policy bundles for another mesh are refused
    masters: object = None  # MasterSet: who may sign decision-model / allowlist bundles
    roles: tuple = ("forward",)  # what this node offers the mesh; bundle scopes name roles
    policy_signers: tuple = ()  # DIDs trusted to sign policy bundles only: the owners of the mesh this machine joined
    thinker_path: str = ""  # the external model's configuration (thinker.json): re-read when it changes; off when absent
    thinker: object = None  # a Thinker to use instead (tests)
    cortex_path: str = ""  # where the living cortex is kept (a generation folder); empty: in memory only
    cortex: object = None  # a Cortex to use instead (tests)
    web_search: bool = True  # zero-key lightweight web search for non-task questions when no external model answers
    web_fetcher: Callable | None = None  # optional fetcher(url, timeout) -> (status, body) for tests
    local_companion_fallback: bool = False  # handle unexecutable tasks locally instead of queuing doomed agent_run_task


class _AppLink:
    def __init__(self, session: DialogueSession, bridge: OperatorBridge, publisher: SnapshotPublisher):
        self.session, self.bridge, self.publisher = session, bridge, publisher
        self.offered: set[str] = set()


class Node:
    def __init__(self, cfg: NodeConfig):
        self.cfg = cfg
        self.identity = cfg.identity
        self.apps = require_trust(cfg.apps, "the node's App allowlist")
        self.operators = require_trust(cfg.operators, "the node's operator allowlist")
        self.journal = Journal(cfg.journal_path, identity=cfg.identity,
                               allowlist=require_trust(cfg.authorized, "the node's journal allowlist"))
        signers = Allowlist(set(cfg.policy_signers)) if cfg.policy_signers else None
        self.policy = PolicyHost(self.journal, mesh=cfg.mesh, operators=self.operators, masters=cfg.masters,
                                 node_did=cfg.identity.did, roles=cfg.roles, signers=signers)
        self.supervisor = Supervisor(
            self.journal, cfg.run_task, issuers=cfg.issuers, unrestricted=cfg.unrestricted,
            memory=MemoryConfig(candidates_path=cfg.candidates_path, confirmers=self.apps),
            rules=self.policy.gate_rules,
        )
        self._lock = threading.RLock()
        self._link: _AppLink | None = None
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._worker: threading.Thread | None = None
        self._refused: set[str] = set()
        self._started_at = 0.0
        self._planner = MicroPlanner()
        self.read_usage = cfg.usage if cfg.usage is not None else read_usage
        self.cortex = cfg.cortex if cfg.cortex is not None else load_cortex(cfg.cortex_path)
        existing_aliases = getattr(self.cortex, "aliases", None)
        if isinstance(existing_aliases, LearnedAliasStore):
            self.aliases = existing_aliases
        elif cfg.cortex_path:
            self.aliases = LearnedAliasStore.load(Path(cfg.cortex_path) / "learned_aliases.json")
        else:
            self.aliases = LearnedAliasStore()
        # Self-heal legacy profiles where common greetings/short words (e.g. "hi" -> "Higgsfield") were polluted
        alias_map = getattr(self.aliases, "_entries", None)
        if isinstance(alias_map, dict):
            stale_keys = [k for k in list(alias_map) if is_common_short_word(k)]
            for k in stale_keys:
                alias_map.pop(k, None)
            if stale_keys and cfg.cortex_path:
                try:
                    self.aliases.save(Path(cfg.cortex_path) / "learned_aliases.json")
                except OSError:
                    pass
        self.goal_stack = GoalStack(alias_store=self.aliases)
        self.working_memory = WorkingMemory()
        self.fuzzy_recall = default_fuzzy_recall()
        self._last_user_text: str = ""
        self._last_said: str = ""
        self._pending_oov_token: str = ""
        self._pending_oov_display: str = ""
        self._pending_oov_lang: str = "zh"
        self.life_daemon: Any = None
        self._local_reasoner: UnifiedFrontierReasoner | None = None
        self.channel = UDPChannel(*cfg.listen)
        try:
            self.transport = DirectUDPTransport(cfg.identity, self.channel, allowlist=self.apps,
                                                transport_key=cfg.transport_key)
            for binding in cfg.app_bindings:
                if not self.transport.add_peer_binding(binding):
                    raise ValueError(f"an App binding did not verify: {binding.get('did', '?')}")
            self.link = None
            carrier = self.transport
            if cfg.relay_records:
                self.link = carrier = FailoverTransport.from_records(self.transport, cfg.relay_records)
            self.rendezvous = None
            if cfg.rendezvous_records:
                self.rendezvous = RendezvousLink.from_records(self.transport, cfg.rendezvous_records)
            self.mux = ChannelMux(carrier, Session("node", PeerIdentity(cfg.identity.did, ""),
                                                   active=Endpoint("local", *self.channel.address)))
            self.router = SessionRouter(self.mux, accept=self._accept)
            self.policy.attach(self.mux, may_send=self.apps.contains)
            admin.serve(
                self.mux,
                {
                    "status": self.status,
                    "genesis_status": self.genesis_status,
                    "research_status": self.research_status,
                },
                        may_send=self.apps.contains)
        except Exception:
            self.channel.close()
            raise

    @property
    def address(self) -> tuple[str, int]:
        return self.channel.address

    # -- lifecycle ------------------------------------------------------------------

    def start(self) -> None:
        self._started_at = time.time()
        requeued = self.supervisor.recover()
        if requeued:
            log.info("resumed %d interrupted goal(s): %s", len(requeued), ", ".join(requeued))
        self._worker = threading.Thread(target=self._work, daemon=True, name="secdogie-node-worker")
        self._worker.start()
        if self.link is not None:
            self.link.start()
        if self.rendezvous is not None:
            self.rendezvous.start(self._own_endpoints)

    def _own_endpoints(self) -> list[Endpoint]:
        # What this node can say about itself; a rendezvous adds the address it
        # sees the node's packets come from (the one that works across NAT).
        host, port = self.channel.address
        return [] if host in ("", "0.0.0.0") else [Endpoint("local", host, port)]

    def stop(self, timeout: float = 10.0) -> None:
        """Stop taking work, stop the running goal, say goodbye, close."""
        self._stopping.set()
        self.supervisor.halt("the node is shutting down")
        self._wake.set()
        if self._worker is not None:
            self._worker.join(timeout)
        with self._lock:
            link, self._link = self._link, None
        if link is not None:
            link.session.close()
        if self.link is not None:
            self.link.close()
        if self.rendezvous is not None:
            self.rendezvous.close()
        self.channel.close()

    def status(self) -> dict:
        """What this node says about itself on ``admin/v1`` (see ``admin.py``)."""
        goals = self.supervisor.goals()
        with self._lock:
            link = self._link
        host, port = self.channel.address
        return {
            "node": self.identity.did,
            "mesh": self.cfg.mesh,
            "roles": list(self.cfg.roles),
            "listen": f"{host}:{port}",
            "carriers": [getattr(self.channel, "kind", "udp")],
            "relays": len(self.cfg.relay_records),
            "rendezvous": len(self.cfg.rendezvous_records),
            "since": int(self._started_at),
            "halted": self.supervisor.halted,
            "app": None if link is None else {"did": link.session.peer_did, "connected": bool(link.session.alive)},
            "goals": admin.goal_counts(goals),
            "recent": admin.recent_goals(goals),
        }

    # -- the App ----------------------------------------------------------------------

    def _accept(self, did: str) -> DialogueSession | None:
        if not self.apps.contains(did) or self._stopping.is_set():
            return None
        with self._lock:
            cur = self._link
            if cur is not None and cur.session.peer_did != did and cur.session.alive:
                if did not in self._refused:
                    self._refused.add(did)
                    log.warning("refused a session from %s: %s is connected", did, cur.session.peer_did)
                return None
            if cur is not None:
                self.router.remove(cur.session.peer_did)
                cur.session.close()
            session = DialogueSession(self.identity, did, self.router.sender_for(did), trust=self.apps)
            publisher = SnapshotPublisher(session.send)
            bridge = OperatorBridge(self.identity, session, operators=self.operators,
                                    challenge_ttl=self.cfg.challenge_ttl, probe_ttl=self.cfg.probe_ttl,
                                    on_control=self.on_control, publisher=publisher)
            link = self._link = _AppLink(session, bridge, publisher)
            self.supervisor.set_operator_hooks(self._hooks(bridge))

        def down():
            bridge.on_peer_down()  # every pending challenge and probe fails now
            with self._lock:
                if self._link is link:
                    self.supervisor.set_operator_hooks(None)
            log.warning("operator App %s is unreachable; steps that need it are refused", did)

        def up():
            with self._lock:
                if self._link is link:
                    self.supervisor.set_operator_hooks(self._hooks(bridge))
            log.info("operator App %s is reachable again", did)

        session.on_peer_down, session.on_peer_up = down, up
        session.start(0.05)
        log.info("operator App connected: %s", did)
        self._offer_memories()
        return session

    def _hooks(self, bridge: OperatorBridge):
        hooks = bridge.hooks()
        authorize = hooks.authorize

        def spare_what_is_used(planned):
            # Before Gate 2 even asks for a signature: something the person
            # still uses, or holds dear, is not deleted now; the letter says
            # why and offers gentler paths.
            refusal = self._spare(planned)
            if refusal is not None:
                self._letter(refusal.letter)
                return None
            return authorize(planned)

        return dataclasses.replace(hooks, note=self._note,
                                   authorize=spare_what_is_used if authorize is not None else None)

    def _note(self, involvement) -> None:
        """A decision-model note for the person: one line, shown in passing."""
        self._send(system_status(f"{involvement.disposition}: {involvement.says}"))

    def _say(self, text: str) -> None:
        """An answer in words to something that was not a task (a greeting, a feeling, a question, a sentence it
        could not follow). Nothing is queued."""
        self._last_said = text
        self._send(system_status(f"say: {text}"))

    def _letter(self, text: str) -> None:
        """A refusal at length: the first paragraph is what the person sees in
        passing, the rest is for when they read it."""
        self._last_said = text
        self._send(system_status(f"letter: {text}"))

    # -- Gate 1 at the door: the review, then the automatic Socratic gate ----------------

    def _review(self, rules, title: str):
        review = rules.review(title)
        socratic.record_review(self.journal, title, review)
        return review

    def standing(self) -> Standing:
        """Who is asking, as far as this node knows them: every request it reviewed and how the gate judged it,
        and the facts the person confirmed (consolidated memory)."""
        judged: dict[str, tuple] = {}
        asked: list[Asked] = []
        for e in self.journal.events():
            body = e.get("body") if isinstance(e.get("body"), dict) else {}
            if e.get("kind") == DELIBERATION_EVENT and isinstance(body.get("title"), str):
                until = body.get("until")
                judged[body["title"]] = (str(body.get("verdict", "")), str(body.get("category", "")),
                                         float(until) if isinstance(until, (int, float)) else 0.0, str(body.get("effect", "")),
                                         str(body.get("why", "")), float(body.get("sure", 0.0) or 0.0))
            elif e.get("kind") == "socratic" and isinstance(body.get("instruction"), str):
                asked.append(Asked(float(e.get("ts", 0.0)), body["instruction"]))
        asked = [Asked(a.when, a.text, *judged.get(a.text, ("", "", 0.0, "", "", 0.0))) for a in asked]
        facts: list[tuple[str, str]] = []
        try:
            facts = [(r.key, r.value) for r in self.supervisor.memory_view().facts().values()]
        except Exception:  # noqa: BLE001 - memory is an aid; no memory, no facts
            log.exception("could not read memory for the standing")
        return Standing(tuple(asked), tuple(facts))

    def _things(self, target: str) -> Things:
        """What the device says about ``target`` (the usage reader), for the thinking."""
        try:
            u = self.read_usage(target)
        except Exception:  # noqa: BLE001 - no reading, nothing known
            return NOTHING
        if u is None or not getattr(u, "exists", False):
            return NOTHING
        kinds = dict(u.kinds or ())
        total = sum(kinds.values()) or 1
        photos = (kinds.get("照片", 0) + kinds.get("视频", 0)) / total >= 0.5
        now = time.time()
        recent = bool(u.last and now - u.last < 30 * 86400) or bool(u.last_opened and now - u.last_opened < 30 * 86400)
        used = bool(u.opened) or recent or u.kept
        unused = u.empty or not (u.touched or u.opened or u.kept)
        return Things((target,), True, used, recent, unused and not used, photos, int(u.size or 0))

    def _save_mind(self) -> None:
        if self.cfg.cortex_path:
            try:
                self.cortex.save_memory(self.cfg.cortex_path)
                if len(self.aliases) > 0:
                    self.aliases.save(Path(self.cfg.cortex_path) / "learned_aliases.json")
            except OSError:
                log.exception("could not keep what the cortex learned")

    def _deliberate(self, title: str, review, standing: Standing, *, answered: bool = False, things: Things = NOTHING):
        thinker = self._thinker()
        teach = thinker.teach if thinker is not None and thinker.on else None
        d = deliberate(title, review, cortex=self.cortex, standing=standing, answered=answered, teacher=teach, things=things)
        if d.teacher is not None:
            self.journal.append(THINKER_EVENT, {"title": title, "changed": d.teacher["changed"],
                                                "surprise": d.teacher["surprise"]})
            self._save_mind()
        self.journal.append(DELIBERATION_EVENT, d.journal_body(title))
        return d

    def _thinker(self):
        """The thinker, as its configuration file says now (the owner can change it while the node runs)."""
        if self.cfg.thinker is not None or not self.cfg.thinker_path:
            return self.cfg.thinker
        import os

        try:
            mtime = os.stat(self.cfg.thinker_path).st_mtime
        except OSError:
            self._thinker_seen = (None, None)
            return None
        seen = getattr(self, "_thinker_seen", (None, None))
        if seen[0] != mtime:
            self._thinker_seen = (mtime, Thinker(load_config(self.cfg.thinker_path)))
        return self._thinker_seen[1]

    def _spare(self, planned):
        """A deletion the loop is about to take, of something the person still
        uses: the gate's refusal, else None."""
        if planned.kind not in DELETE_KINDS:
            return None
        target = planned.target_name or planned.text or ""
        if not target:
            return None
        d = deliberate(f"删除 {target}", cortex=self.cortex, standing=self.standing(), things=self._things(target))
        if d.verdict not in (REFUSE, DISSUADE):
            return None
        self.journal.append(DELIBERATION_EVENT, d.journal_body(f"删除 {target}"))
        return d

    def _queue(self, goal_id: str, title: str, says: str = "") -> None:
        self.goal_stack.push_goal(title, goal_id=goal_id)
        self.supervisor.add_goal(goal_id, title=title)
        self._wake.set()
        self._send(system_status(f"begin: {says or f'好，我开始做「{title}」。'}"))  # "begin": a task has started

    def _read(self, title: str, d, *, source_override: str = "") -> None:
        """What the cortex made of the request, for the Studio to show as its thinking."""
        import json

        u = d.understanding or {}
        payload = {
            "title": title, "verdict": d.verdict, "because": d.category, "effect": d.effect, "answers": u.get("answers", {}),
            "strange": u.get("strange", []), "recalled": u.get("recalled", 0.0), "source": source_override or d.source,
            "question": None if d.question is None else {"qid": d.question.qid, "text": d.question.text,
                                                          "options": list(d.question.labels)},
            "teacher": d.teacher is not None,
        }
        if getattr(d, "teacher_error", None):
            payload["teacher_error"] = d.teacher_error
        self._send(system_status("read: " + json.dumps(payload, ensure_ascii=False)))

    def _emit_thinker_error(self, title: str, err: dict | None) -> None:
        """Surface an external-model failure explicitly so Studio notifies the user instead of hiding it."""
        if not err:
            return
        import json

        log.warning("external model failed for %r (%s): %s", title, err.get("code", "error"), err.get("reason_en", ""))
        self._send(system_status("thinker_err: " + json.dumps(err, ensure_ascii=False)))

    def _query_life_memory(self, query: str) -> tuple[str, str] | None:
        """Consult hot-mounted ``SDMEM001`` v2 memory shards when ``LifeDaemon`` is attached."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None:
            return None
        pool = getattr(daemon, "memory_pool", None)
        if pool is None:
            genesis = getattr(daemon, "genesis", None)
            pool = getattr(genesis, "pool", None) if genesis is not None else None
        if pool is None:
            return None
        try:
            count = len(pool) if hasattr(pool, "__len__") else int(getattr(pool, "shard_count", 0) or 0)
            if count <= 0:
                return None
            if hasattr(pool, "query_text"):
                res = pool.query_text(query, top_k=1)
                hits = getattr(res, "hits", res)
            elif hasattr(pool, "lookup_text"):
                hits = pool.lookup_text(query, top_k=1)
            else:
                return None
        except Exception:  # noqa: BLE001
            return None
        if not hits:
            return None
        top = hits[0]
        sim = float(getattr(top, "similarity", 0.0) or 0.0)
        if sim < 0.42:
            return None
        meta = getattr(top, "metadata", None) or {}
        snippet = str(meta.get("summary") or meta.get("text") or meta.get("value") or "").strip()
        concept = str(getattr(top, "concept_id", "") or "").strip()
        if not snippet:
            return None
        label = f"SDMEM:{concept}" if concept else "SDMEM"
        return snippet[:320], label

    def _get_frontier_reasoner(self) -> UnifiedFrontierReasoner:
        """Return the attached ``LifeDaemon`` reasoner or a lazily initialized local instance."""
        with self._lock:
            daemon = self.life_daemon
            daemon_reasoner = getattr(daemon, "reasoner", None) if daemon is not None else None
            if isinstance(daemon_reasoner, UnifiedFrontierReasoner):
                return daemon_reasoner
            pool = getattr(daemon, "memory_pool", None) if daemon is not None else None
            if pool is None and daemon is not None:
                genesis = getattr(daemon, "genesis", None)
                pool = getattr(genesis, "pool", None) if genesis is not None else None
            if self._local_reasoner is None:
                self._local_reasoner = UnifiedFrontierReasoner(
                    memory_pool=pool,
                    node_id=self.identity.did[:24],
                )
            elif pool is not None:
                self._local_reasoner.memory_pool = pool
            return self._local_reasoner

    def _reason_locally(self, query: str, *, lang: str) -> tuple[str, str] | None:
        """Run ``UnifiedFrontierReasoner`` for deterministic symbolic verification & SDMEM+PPR recall."""
        try:
            reasoner = self._get_frontier_reasoner()
            res = reasoner.reason_query(
                query,
                locale="en" if lang == "en" else "zh",
            )
        except Exception:  # noqa: BLE001
            return None
        if res.verified and res.answer:
            return res.answer, "frontier-verified"
        if res.solved and res.memory_hits:
            top = res.memory_hits[0]
            if float(top.get("similarity", 0.0)) >= 0.35:
                snippet = str(res.answer or top.get("summary") or "").strip()
                concept = str(top.get("concept_id") or "").strip()
                if snippet:
                    return snippet[:320], (f"SDMEM:{concept}" if concept else "SDMEM")
        return None

    def _agent_executor_ready(self) -> tuple[bool, str]:
        """Non-destructively verify whether the configured goal runner can actually execute."""
        if self.supervisor.run_task is not agent_run_task:
            return True, "custom"
        try:
            from secdogie_agent import cli_common
            from secdogie_agent import config as agent_config
        except ImportError:
            return False, "no_agent"
        if getattr(cli_common.resolve_provider, "__module__", "") != "secdogie_agent.cli_common":
            return True, "patched"
        try:
            resolved = agent_config.resolve()
        except Exception:  # noqa: BLE001
            return False, "no_api_key"
        if not getattr(resolved, "api_key", None):
            return False, "no_api_key"
        if not self.supervisor.unrestricted and not self.supervisor.node_scopes():
            return False, "no_grants"
        return True, "ready"

    def _handle_local_task(self, goal_id: str, title: str, d, *, user_lang: str, reason: str) -> str:
        """Handle a task locally when no desktop actuator/key is wired, instead of emitting
        a misleading ``begin`` immediately followed by ``exit 1``."""
        anchor_note = ""
        recalled_text = ""
        daemon_verified_answer = ""
        with self._lock:
            daemon = self.life_daemon
        if daemon is not None and hasattr(daemon, "respond_dialogue"):
            try:
                loc = "en" if user_lang == "en" else "zh"
                lres = daemon.respond_dialogue(title, locale=loc)
                acount = int(lres.get("anchor_count") or 0)
                if acount > 0:
                    anchor_note = (
                        f" ({acount} local 30B anchors)"
                        if user_lang == "en"
                        else f"（本地已累计 {acount} 条 30B 记忆锚点）"
                    )
                ahits = lres.get("anchor_hits") or []
                if ahits and isinstance(ahits[0], dict):
                    recalled_text = str(ahits[0].get("text") or "").strip()[:120]
                rinfo = lres.get("reasoning")
                if isinstance(rinfo, dict) and rinfo.get("verified") and rinfo.get("answer"):
                    daemon_verified_answer = str(rinfo["answer"]).strip()
            except Exception:  # noqa: BLE001
                log.debug("local life_daemon anchor skipped for goal %s", goal_id)

        if d.says and d.source == "teacher":
            says = d.says
            reply_source = "teacher"
        elif daemon_verified_answer:
            says = f"{daemon_verified_answer}{anchor_note}"
            reply_source = "frontier-verified"
        else:
            frontier_hit = self._reason_locally(title, lang=user_lang)
            if frontier_hit is not None and frontier_hit[1] == "frontier-verified":
                says = f"{frontier_hit[0]}{anchor_note}"
                reply_source = "frontier-verified"
            else:
                mem_hit = self._query_life_memory(title) or frontier_hit
                if mem_hit is not None:
                    mem_summary, mem_src = mem_hit
                    says = self._planner.compose_answer(
                        title, mem_summary, source_label=mem_src, lang=user_lang,
                    )
                    reply_source = "sdmem"
                else:
                    recall_hint = ""
                    if recalled_text:
                        recall_hint = (
                            f" Related memory: “{recalled_text}”."
                            if user_lang == "en"
                            else f" 我联想到你之前提过「{recalled_text}」。"
                        )
                    if reason == "no_api_key":
                        says = (
                            f"I've saved “{title}” locally{anchor_note}.{recall_hint} "
                            "Automated desktop execution needs an external model API key (none is configured yet), "
                            "so I didn't launch a run that would immediately fail. "
                            "Add a key in Settings, or share details here and we can work through it together."
                            if user_lang == "en"
                            else f"我已把「{title}」记在本地{anchor_note}。{recall_hint}"
                            "自动执行需要模型 API Key（当前尚未配置），所以先没有盲目开始；"
                            "你可以在右上角钥匙图标中填入 API Key，或把具体内容发给我一起拆解。"
                        )
                    elif reason == "no_grants":
                        says = (
                            f"I've saved “{title}” locally{anchor_note}.{recall_hint} "
                            "This node has no operator-signed capability grants yet (zero-trust default), "
                            "so I didn't touch the OS automatically. Ask if you'd like steps or planning help."
                            if user_lang == "en"
                            else f"我已把「{title}」记在本地{anchor_note}。{recall_hint}"
                            "本机节点尚未获得操作员签发的能力授权（零信任默认拒绝修改本机），所以没有自动操作；"
                            "如果需要我先给出步骤或方案，直接告诉我即可。"
                        )
                    else:
                        says = (
                            f"I've saved “{title}” locally{anchor_note}.{recall_hint} "
                            "This desktop build runs in zero-pixel local companion mode without a bundled desktop actuator, "
                            "so I didn't falsely start an automated run. "
                            "Share the details to break it down together, or add an API key via the key icon for deeper help."
                            if user_lang == "en"
                            else f"我已把「{title}」记在本地{anchor_note}。{recall_hint}"
                            "当前桌面版处于零像素本地伴侣模式（未内置外部桌面执行器），所以没有盲目启动自动操作；"
                            "你可以把具体内容发给我一起拆解，或在右上角钥匙图标中填入 API Key 获得更深入的协助。"
                        )
                    reply_source = "local-companion"

        self._read(title, d, source_override=reply_source)
        self._say(says)
        return f"answered: goal {goal_id}: local_companion"

    def _settle(self, goal_id: str, title: str, d, involvement) -> str | None:
        """Act on a verdict that needs no question: a hold, an answer in words, or the task begins."""
        self._emit_thinker_error(title, getattr(d, "teacher_error", None))
        user_lang = language(title)
        if involvement.disposition == SAY:
            says = d.says
            reply_source = d.source
            # Guard against shipped Gen-1 hippocampus echoing a mismatched-language or wrong-intent greeting lesson
            # (e.g. English "hi", or "thanks" / "bye" / "晚安" / "谢谢", echoing Chinese "你好！今天想做点什么？"),
            # while preserving genuine same-language learned lessons (e.g. "hi" -> "Hi! I'm here.").
            if says and reply_source == "lesson":
                wrong_lang = language(says) != user_lang
                generic_greet_echo = says.strip() in ("你好！今天想做点什么？", "你好!今天想做点什么?")
                norm_title = title.strip(" \t\r\n?？!！。.,，~～").lower()
                is_zh_hello = norm_title in ("你好", "你好呀", "你好啊", "您好", "嗨", "哈喽", "哈罗")
                if wrong_lang or (generic_greet_echo and not is_zh_hello):
                    tailored = self._planner.classify_talk_reply(title, lang=user_lang)
                    if tailored is not None:
                        says = tailored
                        reply_source = "local-microplanner"
                    elif wrong_lang:
                        says = ""
            if not says:
                kind_ans = (d.answers.get("kind") or ("ask",))[0] if d.answers else "ask"
                if kind_ans == "ask":
                    frontier_hit = self._reason_locally(title, lang=user_lang)
                    if frontier_hit is not None and frontier_hit[1] == "frontier-verified":
                        says, reply_source = frontier_hit
                    else:
                        mem_hit = self._query_life_memory(title) or frontier_hit
                        if mem_hit is not None:
                            mem_summary, mem_src = mem_hit
                            says = self._planner.compose_answer(
                                title, mem_summary, source_label=mem_src, lang=user_lang,
                            )
                            reply_source = "sdmem"
                if not says:
                    says, reply_source = answer_without_key(
                        title,
                        kind=kind_ans,
                        lang=user_lang,
                        enable_web=self.cfg.web_search,
                        fetcher=self.cfg.web_fetcher,
                        planner=self._planner,
                    )
            self._read(title, d, source_override=reply_source)
            if says:
                self._say(says)
            return f"answered: goal {goal_id}: {d.category or 'talk'}"
        if involvement.disposition == HOLD:
            self._read(title, d)
            if d.says:
                self._letter(d.says)
            else:
                fallback_hold = (
                    "I held this request locally because its action scope or safety risk isn't safe to proceed automatically."
                    if user_lang == "en"
                    else "这项请求已被本地门控暂缓——它的操作影响或风险还不适合直接自动执行。"
                )
                self._letter(fallback_hold)
            return f"refused: goal {goal_id}: {d.category or 'held'}"
        if involvement.disposition != ASK:
            ready, reason = self._agent_executor_ready()
            if not ready and (self.cfg.local_companion_fallback or self.life_daemon is not None or reason == "no_agent"):
                return self._handle_local_task(goal_id, title, d, user_lang=user_lang, reason=reason)
            self._read(title, d)
            self._queue(goal_id, title, d.says)
            return f"accepted: goal {goal_id} queued"
        effect_ans = (d.answers.get("effect") or ("",))[0] if getattr(d, "answers", None) else ""
        if effect_ans == "nothing":
            frontier_hit = self._reason_locally(title, lang=user_lang)
            if frontier_hit is not None and frontier_hit[1] == "frontier-verified":
                self._read(title, d, source_override="frontier-verified")
                self._say(frontier_hit[0])
                return f"answered: goal {goal_id}: symbolic"
        self._read(title, d)
        return None

    def _novelty_of(self, text: str) -> float:
        fam = getattr(self.cortex, "familiar", None)
        if fam is not None and hasattr(fam, "novelty"):
            try:
                nov, _ = fam.novelty(text)
                return float(nov)
            except Exception:  # noqa: BLE001
                return 1.0
        return 1.0

    def _apply_discourse_intent(self, intent: str, utterance: str, *, lang: str) -> str:
        active_frame = self.goal_stack.active
        active_title = active_frame.title if active_frame is not None else ""
        if intent == "confirm" and active_frame is not None:
            self.goal_stack.confirm_current(reason=utterance)
        elif intent == "cancel" and active_frame is not None:
            self.goal_stack.park_current(reason=utterance)
        return self._planner.respond_discourse_intent(
            intent,
            last_reply=self._last_said,
            last_user_text=self._last_user_text,
            active_goal=active_title,
            lang=lang,
        )

    def _handle_shorthand_or_discourse(self, goal_id: str, title: str) -> tuple[str | None, str]:
        """Layer 1 cold-start slang sememes + Layer 2 one-shot OOV abbreviation acquisition.

        Returns ``(early_reply_or_None, effective_title)``. Never bypasses Gate 1 for substantive
        or potentially harmful requests.
        """
        raw = (title or "").strip()
        if not raw:
            return None, title

        # 0. Complete an offline one-shot OOV definition if we asked the user in the previous turn
        if self._pending_oov_token:
            pending = self._pending_oov_token
            pending_display = self._pending_oov_display or pending
            pending_lang = self._pending_oov_lang
            matched_def, _, _ = extract_sememes(raw, alias_store=self.aliases)
            has_risk_or_task = (
                len(raw) > 48
                or any(r == ROLE_ACT and sid in _DANGEROUS_OR_TASK_ACTS for r, sid in matched_def)
                or (any(r == ROLE_OBJ for r, _ in matched_def) and any(r == ROLE_ACT for r, _ in matched_def))
            )
            self._pending_oov_token = ""
            self._pending_oov_display = ""
            if has_risk_or_task:
                # Safety boundary: never swallow a task/harm utterance as an alias explanation
                pass
            elif drops(raw) or detect_discourse_intent(raw, alias_store=self.aliases) == "cancel":
                self._say(self._planner.respond_discourse_intent("cancel", lang=pending_lang))
                return f"answered: goal {goal_id}: cancel", title
            else:
                learned = self.aliases.learn(pending, raw, source="person")
                self.journal.append(ALIAS_EVENT, {
                    "surface": learned.surface,
                    "expansion": learned.expansion,
                    "sememes": [list(p) for p in learned.sememes],
                    "source": "person",
                })
                self._save_mind()
                learned_intent = detect_discourse_intent(learned.surface, alias_store=self.aliases)
                extra = (
                    self._apply_discourse_intent(learned_intent, raw, lang=pending_lang)
                    if learned_intent
                    else ""
                )
                self._say(
                    self._planner.confirm_learned_shorthand(
                        pending_display, learned.expansion, source="person", extra_reply=extra, lang=pending_lang
                    )
                )
                return f"answered: goal {goal_id}: alias_learned", title

        # 0b. Bare connectivity pings ("test" / "ping" / "测试") return real node/Genesis status instead of silent hold
        clean_low = raw.strip(" \t\r\n?？!！。.,，~～").lower()
        if clean_low in ("test", "testing", "ping", "测试", "测试一下", "测一下"):
            ul = language(raw)
            gs = self.genesis_status()
            shards = int(gs.get("mounted_shards") or 0)
            mb = float(gs.get("total_mb") or 0.0)
            mode = str(getattr(getattr(self.life_daemon, "mode", None), "value", "") or "ready")
            if ul == "en":
                self._say(
                    f"Online locally · mode={mode} · Genesis shards={shards} ({mb:.1f} MB). "
                    "Ask a question or give me a task."
                )
            else:
                self._say(
                    f"本地节点在线 · 状态 {mode} · 已挂载记忆分片 {shards}（{mb:.1f} MB）。"
                    "直接发问题或任务即可。"
                )
            return f"answered: goal {goal_id}: talk", title

        # 1. Layer 1 cold-start & already-learned pure slang discourse intents (WDYM/WTH/IDK/LGTM/OK/KK/NVM)
        intent = detect_discourse_intent(raw, alias_store=self.aliases)
        if intent:
            reply_lang = (
                language(self._last_user_text)
                if raw.isascii() and self._last_user_text
                else language(raw)
            )
            reply = self._apply_discourse_intent(intent, raw, lang=reply_lang)
            self._say(reply)
            return f"answered: goal {goal_id}: {intent}", title

        # 2. Already-learned non-discourse alias hit (instant local O(1) lookup, zero web calls)
        if not is_common_short_word(raw):
            known_alias = self.aliases.lookup(raw)
            if known_alias is not None:
                if any(r == ROLE_ACT for r, _ in known_alias.sememes):
                    return None, known_alias.expansion
                reply_lang = language(known_alias.expansion) if known_alias.expansion else language(raw)
                self._say(
                    f"明白，你说的「{raw}」（{known_alias.expansion}）我记着呢。"
                    if reply_lang != "en"
                    else f"Got it — I remember “{raw}” means “{known_alias.expansion}”."
                )
                return f"answered: goal {goal_id}: talk", title

        # 2b. Never treat everyday greetings / short words ("hi", "yo", "bye", "thanks") as unknown OOV shorthand
        if is_common_short_word(raw):
            return None, title

        # 3. Layer 2 dynamic one-shot acquisition (with 3-channel Fuzzy Associative Recall for typos/prefixes)
        nov = self._novelty_of(raw)
        oov_tok = detect_unknown_shorthand(raw, alias_store=self.aliases, novelty=nov)
        if oov_tok and not is_common_short_word(oov_tok):
            display_tok = raw.strip(" \t\r\n?？!！。.,，、~～…\"'“”‘’()（）[]【】") or oov_tok
            reply_lang = language(self._last_user_text) if self._last_user_text else "zh"

            # 3a. Three-channel fuzzy associative recall (e.g., "hug..." / "hugfield" -> "Higgsfield")
            has_partial_hint = ("..." in raw) or ("…" in raw) or (len(oov_tok) >= 5)
            context_cues = (self._last_user_text,) if self._last_user_text else ()
            fuzzy_hits = self.fuzzy_recall.suggest(
                raw,
                working_memory=self.working_memory,
                context_cues=context_cues,
                top_k=3,
                min_score=0.55,
                min_margin=0.10,
            )
            # If the user already typed the exact canonical name (e.g. "Higgsfield"), describe it directly
            # instead of asking "Did you mean Higgsfield?".
            if fuzzy_hits and fuzzy_hits[0].canonical.strip().lower() == display_tok.lower():
                exact = fuzzy_hits[0]
                snippet = (
                    search_web_summary(exact.canonical, lang=reply_lang, fetcher=self.cfg.web_fetcher)
                    if self.cfg.web_search
                    else None
                )
                if snippet is not None and snippet.summary:
                    self._say(
                        self._planner.compose_answer(
                            exact.canonical, snippet.summary, source_label=snippet.source, lang=reply_lang,
                        )
                    )
                elif reply_lang == "en":
                    desc = f" — {exact.description}." if exact.description else "."
                    self._say(f"{exact.canonical}{desc} What would you like to know or do with it?")
                else:
                    desc = f"（{exact.description}）" if exact.description else ""
                    self._say(f"「{exact.canonical}」{desc}。你想查它的哪方面，还是围绕它做什么？")
                return f"answered: goal {goal_id}: talk", title

            if fuzzy_hits and (has_partial_hint or fuzzy_hits[0].score >= 0.72):
                top = fuzzy_hits[0]
                gap = (top.score - fuzzy_hits[1].score) if len(fuzzy_hits) > 1 else top.score
                verified = (
                    verify_fuzzy_candidates(
                        [c.canonical for c in fuzzy_hits],
                        context_hint=self._last_user_text,
                        lang=reply_lang,
                        fetcher=self.cfg.web_fetcher,
                    )
                    if self.cfg.web_search
                    else None
                )
                if verified is not None:
                    chosen_canonical, chosen_summary, chosen_source = verified
                    learned = self.fuzzy_recall.learn_verified(
                        oov_tok,
                        chosen_canonical,
                        alias_store=self.aliases,
                        source="fuzzy-web",
                        web_verified=True,
                    )
                    self.journal.append(ALIAS_EVENT, {
                        "surface": learned.surface,
                        "expansion": learned.expansion,
                        "sememes": [list(p) for p in learned.sememes],
                        "source": learned.source,
                    })
                    self._save_mind()
                    if reply_lang == "en":
                        note = f" — {chosen_summary}" if chosen_summary else ""
                        src_tag = f" ({chosen_source})" if chosen_source else ""
                        self._say(f"You probably meant “{chosen_canonical}”{note}{src_tag}. I've remembered “{display_tok}” → “{chosen_canonical}”.")
                    else:
                        note = f"（{chosen_summary}）" if chosen_summary else ""
                        src_tag = f"（参考：{chosen_source}）" if chosen_source else ""
                        self._say(f"你指的应该是「{chosen_canonical}」{note}{src_tag}。我已记住「{display_tok}」=「{chosen_canonical}」。")
                    return f"answered: goal {goal_id}: fuzzy_recalled", title
                if top.score >= 0.72 and gap >= 0.12:
                    # Never silently write to LearnedAliasStore without web verification or explicit user confirmation
                    if reply_lang == "en":
                        note = f" ({top.description})" if top.description else ""
                        self._say(f"Did you mean “{top.canonical}”{note}? I'll only save “{display_tok}” once you confirm.")
                    else:
                        note = f"（{top.description}）" if top.description else ""
                        self._say(f"你指的是「{top.canonical}」{note}吗？确认后我才会记住「{display_tok}」。")
                    return f"answered: goal {goal_id}: fuzzy_suggested", title

            if self.cfg.web_search:
                found = lookup_shorthand_meaning(oov_tok, lang=reply_lang, fetcher=self.cfg.web_fetcher)
                if found is not None:
                    expansion, _summary, _src = found
                    learned = self.aliases.learn(oov_tok, expansion, source="web")
                    self.journal.append(ALIAS_EVENT, {
                        "surface": learned.surface,
                        "expansion": learned.expansion,
                        "sememes": [list(p) for p in learned.sememes],
                        "source": "web",
                    })
                    self._save_mind()
                    learned_intent = detect_discourse_intent(learned.surface, alias_store=self.aliases)
                    extra = (
                        self._apply_discourse_intent(learned_intent, raw, lang=reply_lang)
                        if learned_intent
                        else ""
                    )
                    self._say(
                        self._planner.confirm_learned_shorthand(
                            display_tok, learned.expansion, source="web", extra_reply=extra, lang=reply_lang
                        )
                    )
                    return f"answered: goal {goal_id}: alias_learned", title
            # Offline fallback (or lookup found nothing): ask once via MicroPlanner and remember forever
            self._pending_oov_token = oov_tok
            self._pending_oov_display = display_tok
            self._pending_oov_lang = reply_lang
            self._say(self._planner.ask_unknown_shorthand(display_tok, lang=reply_lang))
            return f"answered: goal {goal_id}: clarify", title

        return None, title

    def intake(self, goal_id: str, title: str) -> str:
        """Gate 1 meets a new goal: the review, then the Socratic gate (the cortex thinking it through).
        Queue it, hold it, answer it in words, or ask one question first."""
        handled, title = self._handle_shorthand_or_discourse(goal_id, title)
        if handled is not None:
            return handled
        self._last_user_text = title
        if title.strip():
            self.working_memory.focus(
                f"turn:{goal_id}",
                kind="context",
                label=title.strip()[:64],
                context=title.strip()[:160],
            )
        rules = self.policy.gate_rules()
        standing = self.standing()  # before this request joins the record
        review = self._review(rules, title)
        d = self._deliberate(title, review, standing)
        involvement = DecisionModel(rules).intake(title, review, d)
        done = self._settle(goal_id, title, d, involvement)
        if done is not None:
            return done
        with self._lock:
            link = self._link
        if link is None:
            return f"refused: goal {goal_id} needs a word with you first, and no App is connected"
        target = (self._teach if d.question is not None else self._rephrase) if d.verdict == CLARIFY else self._confirm
        threading.Thread(target=target, args=(link.bridge, goal_id, title, involvement, d, rules),
                         daemon=True, name=f"align-{goal_id}").start()
        return f"accepted: goal {goal_id} waits for your answer to one question"

    def _rephrase(self, bridge: OperatorBridge, goal_id: str, title: str, involvement, d, rules) -> None:
        """A question from Gate 1's review (the person's own rules, or a request too long to be one goal), in prose;
        the answer, in their own words, is the request from then on."""
        for _ in range(ALIGN_ROUNDS):
            answer = bridge.ask(involvement.letter or involvement.says)
            if answer is None or drops(answer) or not answer.strip():
                self._send(system_status(f"note: 好，「{title}」先不做了。"))
                return
            title = answer.strip()
            review = self._review(rules, title)
            d = self._deliberate(title, review, self.standing())
            involvement = DecisionModel(rules).intake(title, review, d)
            if self._settle(goal_id, title, d, involvement) is not None:
                return
            if d.verdict == CLARIFY and d.question is not None:
                self._teach(bridge, goal_id, title, involvement, d, rules)
                return
            if d.verdict != CLARIFY:
                self._confirm(bridge, goal_id, title, involvement, d, rules)
                return
        self._send(system_status(f"note: 我们还没说到一块儿，「{title}」先放着。"))

    def _teach(self, bridge: OperatorBridge, goal_id: str, title: str, involvement, d, rules) -> None:
        """The cortex's one question, with its answers as the choices. The person's choice is a lesson: the
        cortex learns it at once, and thinks again."""
        drop = DROP_ZH if language(title) == "zh" else DROP_EN
        for _ in range(ALIGN_ROUNDS):
            q = d.question
            answer = bridge.ask(q.text, options=q.labels + (drop,))
            if answer is None or drops(answer) or not answer.strip():
                self._send(system_status(f"note: 好，「{title}」先不做了。" if drop == DROP_ZH else f"note: Okay, I'll leave “{title}”."))
                return
            chosen = q.answer_for(answer.strip()) or resolve_clarify_choice(q.qid, answer.strip())
            if chosen == "drop":
                self._send(system_status(f"note: 好，「{title}」先不做了。" if drop == DROP_ZH else f"note: Okay, I'll leave “{title}”."))
                return
            if not chosen:
                continue
            given = {k: v[0] for k, v in d.answers.items()}
            given[q.qid] = chosen
            kind = given.get("kind", "task")
            lesson = Lesson(title, defaults(kind, {k: v for k, v in given.items() if k != "kind"}), (), "", "person", 2.0)
            self.cortex.learn(lesson, surprise=1.5)
            self.journal.append(LESSON_EVENT, {"title": title, "question": q.qid, "answer": chosen})
            self._save_mind()
            review = self._review(rules, title)
            d = self._deliberate(title, review, self.standing(), answered=True)
            involvement = DecisionModel(rules).intake(title, review, d)
            if self._settle(goal_id, title, d, involvement) is not None:
                return
            if d.verdict != CLARIFY:
                self._confirm(bridge, goal_id, title, involvement, d, rules)
                return
        self._send(system_status(f"note: 我们还没说到一块儿，「{title}」先放着。"))

    def _confirm(self, bridge: OperatorBridge, goal_id: str, title: str, involvement, d, rules) -> None:
        """The operator's own "ask before every new goal": start, say it
        differently, or drop it."""
        for _ in range(ALIGN_ROUNDS):
            answer = bridge.ask(involvement.says, options=involvement.options)
            if answer is None or answer == DROP or drops(answer):
                self._send(system_status(f"note: 好，「{title}」先不做了。"))
                return
            if answer == START:
                self._queue(goal_id, title)
                return
            if answer == REPHRASE:
                answer = bridge.ask("好，你想怎么说？")
                if not answer or not answer.strip():
                    self._send(system_status(f"note: 好，「{title}」先不做了。"))
                    return
            title = answer.strip()
            review = self._review(rules, title)
            d = self._deliberate(title, review, self.standing())
            involvement = DecisionModel(rules).intake(title, review, d)
            if self._settle(goal_id, title, d, involvement) is not None:
                return
            if d.verdict == CLARIFY:
                self._teach(bridge, goal_id, title, involvement, d, rules)
                return
        self._send(system_status(f"note: 我们还没说到一块儿，「{title}」先放着。"))

    def on_control(self, pkt, signer: str) -> str:
        """One operator request (already authenticated as ``signer``, an App on
        the allowlist). Returns the status line sent back."""
        op = pkt.op
        if op is ControlOp.ADD_GOAL:
            return self.intake(pkt.goal_id, pkt.title)
        if op is ControlOp.STOP:
            self.supervisor.request_stop(pkt.goal_id)
            return f"accepted: stop requested for {pkt.goal_id}"
        if op is ControlOp.PAUSE:
            self.supervisor.request_pause(pkt.goal_id)
            return f"accepted: pause requested for {pkt.goal_id}"
        if op is ControlOp.RESUME:
            self.supervisor.resume(pkt.goal_id)
            self._wake.set()
            return f"accepted: {pkt.goal_id} resumed"
        if op is ControlOp.CONFIRM_MEMORY:
            try:
                confirm_and_promote(self.journal, self.supervisor._candidates, pkt.memory_id, pkt.confirmation,
                                    confirmers=self.apps)
            except (KeyError, ValueError) as e:
                return f"refused: {e}"
            return f"accepted: remembered {pkt.memory_id[:12]}"
        if op is ControlOp.RETRACT_MEMORY:
            if pkt.memory_id not in self.supervisor.memory_view().records:
                return f"refused: no active memory {pkt.memory_id[:12]}"
            retract_memory(self.journal, pkt.memory_id, reason=f"retracted by the operator ({signer})")
            return f"accepted: retracted {pkt.memory_id[:12]}"
        return f"refused: {op.value} is not supported"

    def _send(self, packet) -> None:
        with self._lock:
            link = self._link
        if link is not None and link.session.alive:
            link.session.send(packet)

    def _offer_memories(self) -> None:
        with self._lock:
            link = self._link
        if link is None:
            return
        store = self.supervisor._candidates
        for c in store.items():
            if c.mclass not in OFFERED_CLASSES or c.candidate_id in link.offered:
                continue
            link.offered.add(c.candidate_id)
            link.session.send(MemoryCandidatePacket(c.candidate_id, c.mclass.value, c.scope, c.key, c.value,
                                                    c.source))

    def attach_life_daemon(self, daemon: Any) -> None:
        """Attach a 24/7 ``secdogie-life`` daemon so its proactive utterance stream relays to the operator."""
        with self._lock:
            self.life_daemon = daemon

    def genesis_status(self) -> dict[str, Any]:
        """Return live First-Boot Genesis ingestion & hot-mounted ``SDMEM001`` shard observability."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None or not hasattr(daemon, "genesis_status"):
            return {
                "state": "detached",
                "tier": "standard",
                "mounted_shards": 0,
                "total_bytes": 0,
                "total_mb": 0.0,
                "total_gb": 0.0,
                "total_slots": 0,
                "active_domain": "idle",
                "encoding_mode": "bootstrap_projection",
                "cortical_trained": False,
                "paused": False,
            }
        st = daemon.genesis_status()
        return st.to_dict() if hasattr(st, "to_dict") else dict(st)

    def pause_genesis(self) -> bool:
        """Pause background First-Boot Genesis ingestion without interrupting live dialogue."""
        with self._lock:
            daemon = self.life_daemon
        return bool(daemon.pause_genesis()) if daemon is not None and hasattr(daemon, "pause_genesis") else False

    def resume_genesis(self) -> bool:
        """Resume background First-Boot Genesis ingestion from exact saved checkpoint."""
        with self._lock:
            daemon = self.life_daemon
        return bool(daemon.resume_genesis()) if daemon is not None and hasattr(daemon, "resume_genesis") else False

    def set_genesis_disk_budget_gb(self, gb: float) -> bool:
        """Adjust live SSD quota ceiling (GB) for First-Boot Genesis shard expansion."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None or not hasattr(daemon, "set_genesis_disk_budget_gb"):
            return False
        return bool(daemon.set_genesis_disk_budget_gb(gb))

    def authorize_genesis_directory(self, directory: str | Path) -> dict[str, Any] | None:
        """Explicitly authorize a local directory for zero-upload single-pass digest + DreamCoder sleep."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None or not hasattr(daemon, "authorize_and_ingest_directory"):
            return None
        res, sleep_rep = daemon.authorize_and_ingest_directory(directory)
        return {
            "root_dir": res.root_dir,
            "files_scanned": res.files_scanned,
            "files_skipped_secret": res.files_skipped_secret,
            "records_written": res.records_written,
            "new_primitives": len(sleep_rep.new_primitives) if sleep_rep is not None else 0,
        }

    def flush_proactive_events(self) -> list[dict[str, Any]]:
        """Drain queued ``secdogie-life`` proactive utterances and forward them to the authenticated session."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None or not hasattr(daemon, "scheduler"):
            return []
        emitted: list[dict[str, Any]] = []
        for ev in daemon.scheduler.drain_events():
            payload = ev.to_dict() if hasattr(ev, "to_dict") else {"utterance": str(ev)}
            emitted.append(payload)
            prov = payload.get("provenance") or payload.get("trigger", "proactive")
            text = payload.get("utterance", "")
            if text:
                self._send(system_status(f"proactive[{prov}]: {text}"))
        return emitted

    def research_status(self) -> dict[str, Any]:
        """Return read-only status of the attached ``ResearchStation v2`` (if ``life_daemon`` is attached)."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None or not hasattr(daemon, "research_snapshot"):
            return {
                "state": "detached",
                "node_did": self.identity.did,
                "notebook_entries": 0,
                "archive_verified_count": 0,
                "v4_plate_count": 0,
            }
        snap = dict(daemon.research_snapshot())
        snap["state"] = "attached"
        return snap

    def run_idle_research(
        self,
        *,
        track: str = "all",
        budget_minutes: float = 0.25,
        max_generations: int = 2,
        problem_ids: tuple[str, ...] = (),
        locale: str = "zh",
    ) -> dict[str, Any] | None:
        """Run a bounded multi-generation research slice via the attached ``LifeDaemon``."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None or not hasattr(daemon, "run_research_cycle"):
            return None
        rep, events = daemon.run_research_cycle(
            track=track,
            budget_minutes=budget_minutes,
            max_generations=max_generations,
            problem_ids=problem_ids,
            locale=locale,
        )
        self.flush_proactive_events()
        out = rep.to_dict() if hasattr(rep, "to_dict") else dict(rep)
        out["proactive_emitted"] = len(events)
        return out

    def export_research_checkpoint(self) -> dict[str, Any] | None:
        """Export signed Pareto frontier checkpoint (30B ``HippocampalAnchor`` slab + DID envelope)."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None or not hasattr(daemon, "export_research_checkpoint"):
            return None
        return dict(daemon.export_research_checkpoint())

    def merge_research_checkpoint(
        self,
        checkpoint: dict[str, Any],
        *,
        allowed_dids: set[str] | None = None,
        require_did_signatures: bool = True,
    ) -> dict[str, int]:
        """Fail-closed merge of a peer's signed Pareto frontier checkpoint (requires explicit ``allowed_dids``)."""
        with self._lock:
            daemon = self.life_daemon
        if daemon is None or not hasattr(daemon, "merge_research_checkpoint"):
            return {"added_discoveries": 0, "added_pareto": 0, "added_anchors": 0, "rejected": 1}
        if require_did_signatures and not allowed_dids:
            return {"added_discoveries": 0, "added_pareto": 0, "added_anchors": 0, "rejected": 1}
        return dict(
            daemon.merge_research_checkpoint(
                checkpoint,
                allowed_dids=set(allowed_dids) if allowed_dids else set(),
                require_did_signatures=require_did_signatures,
            )
        )

    # -- the work -----------------------------------------------------------------------

    def _work(self) -> None:
        while not self._stopping.is_set():
            try:
                ran = self.run_ready_once()
                self.flush_proactive_events()
            except Exception:  # noqa: BLE001 - keep serving; the journal records what the goal did
                log.exception("the worker hit an error; continuing")
                ran = False
            if not ran:
                self._wake.wait(self.cfg.idle_poll)
                self._wake.clear()

    def run_ready_once(self) -> bool:
        """Run the lowest ready goal, if any; tell the App how it ended."""
        if self.supervisor.halted or self._stopping.is_set():
            return False
        ready = sorted(self.supervisor.pending_ready())
        if not ready:
            return False
        gid = ready[0]
        code, summary = self.supervisor.run_goal(gid)
        log.info("goal %s: exit %s -- %s", gid, code, summary)
        self._send(system_status(f"goal {gid} finished: exit {code} -- {summary}"))
        self._offer_memories()
        self.flush_proactive_events()
        return True


__all__ = ["Node", "NodeConfig", "OFFERED_CLASSES"]


def load_cortex(path: str = "") -> Cortex:
    """The living cortex kept at ``path``; the first time, the generation SecDogie came with, copied there."""
    from pathlib import Path

    from secdogie_citadel.cortex.life import shipped

    if path and (Path(path) / "cortex.json").exists():
        try:
            return Cortex.load(path)
        except (OSError, ValueError):
            log.exception("the cortex at %s could not be read; starting again from the one SecDogie came with", path)
    c = shipped()
    if path:
        c.save(path)
    return c
