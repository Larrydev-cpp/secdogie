"""``secdogie-node``: run the resident node, or look at its journal.

    secdogie-node run --identity node.key --apps apps.allow --operators operators.allow \\
        --authorized nodes.allow --issuers issuers.allow --journal node.db \\
        [--candidates memory.db] [--listen 0.0.0.0:7950] \\
        [--masters masters.conf [--revocations revocations.jsonl]] \\
        [--transport-key node.tkey --app-binding app.binding.json ...] \\
        [--relay-record relay.json ...] [--rendezvous-record rendezvous.json ...] \\
        [--exit-on-stdin-eof]

    secdogie-node status --journal node.db --authorized nodes.allow

``run`` is a foreground process the owner starts and stops: it prints one JSON
line when it is ready (its DID and address), logs to stderr, and exits 0 on
SIGTERM / SIGINT. Nothing installs itself or keeps running in the background.
With ``--exit-on-stdin-eof`` it also stops when its standard input closes: a
parent that owns the node (the Studio window) holds that pipe, so the node
stops with the parent however the parent ends, on every OS.

Zero trust: ``--apps`` (the operator Apps' session keys), ``--operators``
(the keys whose Gate 2 signatures authorize destructive steps) and
``--authorized`` (journal authors) are required. Without ``--issuers`` nobody
can grant this node a capability, so every mutating action is refused; only
``--insecure-dev`` turns the capability check off, with a warning. High-risk
steps always go to the operator, whatever the flags.
"""
from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
from pathlib import Path

from secdogie_identity import (
    Allowlist,
    Identity,
    MasterSet,
    RevocationStore,
    TrustPolicy,
    halt_on_self_revocation,
    load_trust_policy,
    start_refresher,
)

log = logging.getLogger("secdogie_node")


def _hostport(value: str) -> tuple[str, int]:
    host, sep, port = value.rpartition(":")
    if not sep or not port.isdigit() or not 0 <= int(port) <= 65535:
        raise argparse.ArgumentTypeError(f"expected HOST:PORT, got {value!r}")
    return host or "0.0.0.0", int(port)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="secdogie-node", description="The resident secdogie node.")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the node in the foreground")
    r.add_argument("--identity", required=True, metavar="KEYFILE", help="this node's DID signing key")
    r.add_argument("--apps", required=True, metavar="ALLOWLIST", help="operator App session keys (dialogue)")
    r.add_argument("--operators", required=True, metavar="ALLOWLIST", help="Gate 2 operator keys")
    r.add_argument("--authorized", required=True, metavar="ALLOWLIST", help="journal authors (this node included)")
    r.add_argument("--issuers", metavar="ALLOWLIST", help="capability issuers; without: every mutating action refused")
    r.add_argument("--journal", required=True, metavar="FILE", help="the node's journal (SQLite)")
    r.add_argument("--candidates", default=None, metavar="FILE", help="S2 memory quarantine (default: next to the journal)")
    r.add_argument("--listen", type=_hostport, default=("0.0.0.0", 7950), metavar="HOST:PORT")
    r.add_argument("--masters", metavar="FILE", help="master set: enables revocation of every allowlist above")
    r.add_argument("--revocations", metavar="FILE", help="revocation store, re-read every few seconds (needs --masters)")
    r.add_argument("--transport-key", metavar="FILE", help="this node's X25519 transport key (encrypts frames)")
    r.add_argument("--app-binding", action="append", default=[], metavar="FILE",
                   help="an App's signed DID -> transport-key binding (repeatable; needs --transport-key)")
    r.add_argument("--relay-record", action="append", default=[], metavar="FILE",
                   help="a relay's self-signed record, as secdogie-relay prints it (repeatable): "
                        "the fallback path when the App cannot be reached directly")
    r.add_argument("--rendezvous-record", action="append", default=[], metavar="FILE",
                   help="a rendezvous' self-signed record, as secdogie-relay --rendezvous prints it "
                        "(repeatable): this node registers there, so an App can find it by DID")
    r.add_argument("--mesh", default="home", metavar="NAME",
                   help="the mesh this node belongs to: policy bundles for another mesh are refused (default: home)")
    r.add_argument("--role", action="append", default=[], metavar="ROLE",
                   help="a role this node offers (repeatable; default: forward): bundle scopes can name roles")
    r.add_argument("--policy-signer", action="append", default=[], metavar="DID",
                   help="a DID trusted to sign policy bundles only (repeatable): the owner of the mesh this machine "
                        "joined, so rules signed on another of your devices take effect here; never Gate 2")
    r.add_argument("--thinker", default="", metavar="FILE",
                   help="the external model's configuration (the owner's own AI model, whose output the cortex learns "
                        "from): re-read when it changes; without it, or without a key in it, the cortex decides alone")
    r.add_argument("--cortex", default="", metavar="DIR",
                   help="where the living cortex is kept (its synapses, what it learned, its generations); the first "
                        "time, the generation SecDogie came with is copied there")
    r.add_argument("--life-dir", default="", metavar="DIR",
                   help="optional 24/7 secdogie-life state directory (attaches LifeDaemon when installed)")
    r.add_argument("--genesis", choices=("off", "auto", "standard", "frontier-full"), default="off",
                   help="optional First-Boot single-pass SDMEM001 Genesis tier (default: off)")
    r.add_argument("--disk-budget-gb", type=float, default=None,
                   help="optional SSD disk quota ceiling in GB for Genesis shards")
    r.add_argument("--research", action="store_true",
                   help="enable bounded idle multi-generation ResearchStation v2 cycles (requires --life-dir)")
    r.add_argument("--research-track", choices=("crypto", "combinatorics", "code_opt", "all"), default="all",
                   help="ResearchStation v2 track filter (default: all)")
    r.add_argument("--research-budget-minutes", type=float, default=1.0,
                   help="ResearchStation v2 total idle time budget in minutes (default: 1.0)")
    r.add_argument("--research-role", choices=("solo", "proposer", "falsifier", "verifier"), default="solo",
                   help="ResearchStation v2 role in multi-node mesh specialization (default: solo)")
    r.add_argument("--exit-on-stdin-eof", action="store_true",
                   help="stop when standard input closes: for a parent process that owns this node "
                        "(the Studio window), so the node never outlives it")
    r.add_argument("--insecure-dev", action="store_true",
                   help="INSECURE, throwaway local tests only: without --issuers, turn the capability check off")
    r.set_defaults(fn=_run)

    s = sub.add_parser("status", help="print the goals and memory recorded in a node's journal")
    s.add_argument("--journal", required=True, metavar="FILE")
    s.add_argument("--authorized", required=True, metavar="ALLOWLIST")
    s.set_defaults(fn=_status)
    return p


def _watch_stdin(stop: threading.Event) -> None:
    """Set ``stop`` once standard input reaches end of file: the owning parent
    closed it, or exited and the OS closed it."""
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        log.warning("--exit-on-stdin-eof: no standard input to watch; stop with SIGTERM instead")
        return
    try:
        while stream.read1(4096):
            pass
    except (OSError, ValueError):
        pass
    log.info("standard input closed: stopping")
    stop.set()


def _trust(args, path):
    return load_trust_policy(path, masters_path=args.masters, revocations_path=args.revocations)


def _run(args, parser) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    if args.revocations and not args.masters:
        parser.error("--revocations needs --masters")
    if args.app_binding and not args.transport_key:
        parser.error("--app-binding needs --transport-key (bindings are for encrypted frames)")
    try:
        identity = Identity.load(args.identity)
        apps, operators, authorized = (_trust(args, f) for f in (args.apps, args.operators, args.authorized))
        issuers = _trust(args, args.issuers) if args.issuers else None
        tkey = None
        if args.transport_key:
            from secdogie_transport import load_transport_key

            tkey = load_transport_key(args.transport_key)
        bindings = [json.loads(Path(b).read_text(encoding="utf-8")) for b in args.app_binding]
        relays = [json.loads(Path(r).read_text(encoding="utf-8")) for r in args.relay_record]
        rendezvous = [json.loads(Path(r).read_text(encoding="utf-8")) for r in args.rendezvous_record]
    except (OSError, ValueError) as e:
        parser.error(str(e))

    masters = MasterSet.load(args.masters) if args.masters else None
    self_policy = None
    if args.masters:
        store = RevocationStore(args.revocations) if args.revocations else None
        self_policy = TrustPolicy(Allowlist(), masters=MasterSet.load(args.masters), store=store)
        if self_policy.is_revoked(identity.did):
            log.warning("this node's DID %s is revoked; not starting", identity.did)
            return 0

    unrestricted = issuers is None and args.insecure_dev
    if unrestricted:
        log.warning("--insecure-dev without --issuers: NO capability check -- the agent may take any action "
                    "(high-risk steps still go to the operator)")
    elif issuers is None:
        log.warning("no --issuers: nobody can grant this node a capability -- every mutating action is refused")

    from .node import Node, NodeConfig

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if args.exit_on_stdin_eof:
        threading.Thread(target=_watch_stdin, args=(stop,), daemon=True, name="stdin-eof").start()
    candidates = args.candidates or (args.journal + ".memory" if args.journal != ":memory:" else ":memory:")
    try:
        node = Node(NodeConfig(identity=identity, apps=apps, operators=operators, authorized=authorized,
                               issuers=issuers, unrestricted=unrestricted, journal_path=args.journal,
                               candidates_path=candidates, listen=args.listen, transport_key=tkey,
                               app_bindings=bindings, relay_records=relays,
                               rendezvous_records=rendezvous, mesh=args.mesh, masters=masters,
                               roles=tuple(args.role) or ("forward",), thinker_path=args.thinker,
                               cortex_path=args.cortex,
                               policy_signers=tuple(args.policy_signer),
                               local_companion_fallback=bool(args.life_dir)))
    except (OSError, ValueError) as e:
        parser.error(str(e))
    if self_policy is not None:
        self_policy.on_change(lambda newly: halt_on_self_revocation(newly, identity.did, [stop.set]))
        if args.revocations:
            start_refresher(self_policy)
    for policy in (apps, operators, authorized, issuers):
        if policy is not None and args.revocations:
            start_refresher(policy)
    node.start()
    life_daemon = _maybe_start_life_daemon(
        node,
        life_dir=args.life_dir,
        genesis=args.genesis,
        disk_budget_gb=args.disk_budget_gb,
        node_did=identity.did,
        research=bool(args.research),
        research_track=args.research_track,
        research_budget_minutes=float(args.research_budget_minutes),
        research_role=args.research_role,
    )
    host, port = node.address
    sys.stdout.write(json.dumps({"event": "ready", "did": identity.did, "listen": f"{host}:{port}"}) + "\n")
    sys.stdout.flush()
    last_life_tick = 0.0
    try:
        import time as _time

        while not stop.wait(0.5):
            if life_daemon is not None:
                now_t = _time.monotonic()
                if now_t - last_life_tick >= 12.0:
                    last_life_tick = now_t
                    try:
                        life_daemon.tick()
                        node.flush_proactive_events()
                    except Exception as exc:  # noqa: BLE001
                        log.debug("life tick skipped: %s", exc)
    finally:
        if life_daemon is not None:
            try:
                life_daemon.close()
            except Exception as exc:  # noqa: BLE001
                log.debug("life close warning: %s", exc)
        node.stop()
    log.info("stopped")
    return 0


def _resolve_born_file(filename: str) -> Path | None:
    """Locate a bundled ``born/<filename>`` asset in PyInstaller frozen builds or the source tree."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "born" / filename)
    exe_dir = Path(sys.executable).resolve().parent
    candidates.append(exe_dir / "born" / filename)
    candidates.append(Path.cwd() / "born" / filename)
    here = Path(__file__).resolve()
    for parent in here.parents[:4]:
        candidates.append(parent / "born" / filename)
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _maybe_start_life_daemon(
    node,
    *,
    life_dir: str,
    genesis: str,
    disk_budget_gb: float | None,
    node_did: str,
    research: bool = False,
    research_track: str = "all",
    research_budget_minutes: float = 1.0,
    research_role: str = "solo",
):
    """Best-effort attach a non-blocking ``secdogie-life`` ``LifeDaemon`` when installed."""
    if not life_dir:
        return None
    try:
        import shutil

        from secdogie_life.daemon import LifeConfig, LifeDaemon
        from secdogie_life.genesis_bootstrap import GenesisBootstrapConfig
    except ImportError:
        log.debug("secdogie_life not installed; skipping LifeDaemon attachment")
        return None

    state_root = Path(life_dir)
    shards_dir = state_root / "shards"
    try:
        shards_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("cannot create life state dir %s: %s", state_root, exc)
        return None

    basis_src = _resolve_born_file("canonical_basis_16k.bin")
    manifest_src = _resolve_born_file("weight_manifest.json")
    manifest_dst = shards_dir / "weight_manifest.json"
    if manifest_src is not None and not manifest_dst.exists():
        try:
            shutil.copy2(manifest_src, manifest_dst)
        except OSError:
            pass

    gcfg = None
    auto_genesis = False
    if basis_src is not None:
        tier_name = "standard" if genesis in ("off", "auto") else genesis
        gcfg = GenesisBootstrapConfig(
            node_id=f"node-{node_did[-8:]}" if len(node_did) >= 8 else "node-local",
            tier=tier_name,
            basis_path=basis_src,
            manifest_path=manifest_dst if manifest_dst.exists() else (manifest_src or manifest_dst),
            shards_dir=shards_dir,
            checkpoint_path=shards_dir / "genesis_checkpoint.json",
            disk_budget_gb=disk_budget_gb,
        )
        auto_genesis = genesis != "off"

    try:
        import os as _os

        enable_local_api = _os.environ.get("SECDOGIE_NO_LOCAL_API", "").strip().lower() not in ("1", "true", "yes")
        daemon = LifeDaemon(
            LifeConfig(
                node_id=f"node-{node_did[-8:]}" if len(node_did) >= 8 else "node-local",
                state_dir=state_root,
                auto_genesis=auto_genesis,
                genesis_config=gcfg,
                enable_local_api=enable_local_api,
                local_api_strict_port=False,
                enable_research_station=research,
                research_track=research_track,
                research_budget_minutes=max(0.01, float(research_budget_minutes)),
                research_role=research_role,
            )
        )
        node.attach_life_daemon(daemon)
        daemon.tick()
        log.info(
            "LifeDaemon attached (state=%s, genesis=%s, basis=%s, local_api=%s)",
            state_root,
            genesis,
            bool(basis_src),
            daemon.local_api_url or "off",
        )
        return daemon
    except Exception as exc:  # noqa: BLE001
        log.warning("LifeDaemon init failed (continuing without it): %s", exc)
        return None


def _status(args, parser) -> int:
    from secdogie_citadel.consolidate import build_memory
    from secdogie_citadel.goals import build_goal_tree
    from secdogie_citadel.journal import Journal

    try:
        journal = Journal(args.journal, allowlist=Allowlist.load(args.authorized))
    except (OSError, ValueError) as e:
        parser.error(str(e))
    events = journal.events()
    tree = build_goal_tree(events)
    for gid in tree.topo_order():
        n = tree.nodes[gid]
        print(f"[{n.status:<9}] {gid}  {n.title}")
    view = build_memory(events, trust=journal.allowlist)
    print(f"memory: {len(view.records)} active record(s)")
    return 0


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.fn(args, parser)


if __name__ == "__main__":
    sys.exit(main())
