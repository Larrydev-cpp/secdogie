"""`secdogie-citadel` -- inspect and drive a Citadel journal.

  verify <journal.db>                 re-derive every chain + signature
  goals  <journal.db>                 print the projected goal tree (ready / order)
  log    <journal.db>                 print events in total order
  add-goal <db> <id> --identity KEY   append a goal (title/deps)
  run <db> --identity KEY [--issuers ALLOWLIST]
                                      run ready goals under the supervised agent loop
                                      (high-risk steps prompt on the terminal; with
                                      --issuers, every action is checked against the
                                      node's signed capability grants)
  add-grant <db> <grant.json> --identity KEY
                                      carry a signed capability grant in the journal
  scopes <db> --identity KEY --issuers ALLOWLIST
                                      print the scopes this node currently holds

verify/goals/log are read-only; add-goal/run need this node's signing key.

Zero trust: every command needs --authorized ALLOWLIST (whose events the
journal accepts), and ``run`` refuses every mutating action unless --issuers
names who may grant this node capabilities. --insecure-dev lifts both, loudly,
for a throwaway local test -- it is never implied.
"""
from __future__ import annotations

import argparse
import logging
import sys

from .goals import build_goal_tree
from .journal import Journal

_REFRESH_INTERVAL = 5.0  # seconds between re-reads of the revocation store


class _Refused(Exception):
    """A command that would have run without saying whom it trusts."""


def _policy(args, path):
    """An allowlist file loaded revocation-aware when --masters is given."""
    if not path:
        return None
    from secdogie_identity import load_trust_policy

    return load_trust_policy(path, masters_path=getattr(args, "masters", None),
                             revocations_path=getattr(args, "revocations", None))


def _journal_trust(args):
    """--authorized, or ALLOW_ANY under an explicit --insecure-dev; else refuse."""
    path = getattr(args, "authorized", None)
    if path:
        return _policy(args, path)
    if getattr(args, "insecure_dev", False):
        from secdogie_identity import ALLOW_ANY

        print("WARNING: --insecure-dev: this journal accepts events from any signer", file=sys.stderr)
        return ALLOW_ANY
    raise _Refused("the journal needs --authorized ALLOWLIST (whose events to accept), "
                   "or --insecure-dev for a throwaway local test")


def _open_writable(args) -> Journal:
    from secdogie_identity import Identity

    identity = Identity.load(args.identity)
    return Journal(args.db, identity=identity, allowlist=_journal_trust(args))


def _self_policy(args):
    """A policy for checking this node's OWN DID: revocation depends only on the
    records, not on any allowlist, so it needs just --masters (+ --revocations)."""
    if not getattr(args, "masters", None):
        return None
    from secdogie_identity import (
        Allowlist,
        MasterSet,
        RevocationStore,
        TrustPolicy,
        start_refresher,
    )

    store = RevocationStore(args.revocations) if args.revocations else None
    policy = TrustPolicy(Allowlist(), masters=MasterSet.load(args.masters), store=store)
    if store is not None:
        start_refresher(policy, interval=_REFRESH_INTERVAL)
    return policy


def _add_goal(args) -> int:
    from .supervisor import Supervisor

    sup = Supervisor(_open_writable(args), run_task=lambda *a, **k: (0, ""))
    sup.add_goal(args.id, title=args.title or args.id, deps=args.dep or [])
    print(f"added goal {args.id}")
    return 0


def _run(args) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    from secdogie_identity import Identity, halt_on_self_revocation

    from .supervisor import Supervisor, agent_run_task, terminal_confirm

    # A node whose own DID the masters have revoked does no more work: it does
    # not start, and a revocation that arrives mid-run halts the supervisor.
    self_policy = _self_policy(args)
    node_did = Identity.load(args.identity).did
    if self_policy is not None and self_policy.is_revoked(node_did):
        print(f"this node's DID {node_did} is revoked; not running")
        return 0

    issuers = _policy(args, args.issuers)
    unrestricted = issuers is None and args.insecure_dev
    sup = Supervisor(
        _open_writable(args), run_task=agent_run_task,
        max_attempts=args.max_attempts, confirm_handler=terminal_confirm,
        issuers=issuers, unrestricted=unrestricted,
    )
    if self_policy is not None:
        self_policy.on_change(lambda newly: halt_on_self_revocation(
            newly, node_did, [lambda: sup.halt("this node's DID was revoked")]))
    if unrestricted:
        print("WARNING: --insecure-dev without --issuers: NO capability check -- the agent may take any "
              "action (high-risk steps still ask on this terminal)", file=sys.stderr)
    elif issuers is None:
        print("no --issuers: nobody can grant this node a capability -- every mutating action will be refused")
    else:
        scopes = sorted(sup.node_scopes())
        print("capability enforcement on: " + (", ".join(scopes) if scopes
              else "(no scopes granted -- every mutating action will be refused)"))
    requeued = sup.recover()
    if requeued:
        print(f"resumed {len(requeued)} interrupted goal(s): {', '.join(requeued)}")
    results = sup.run_ready(max_goals=args.max_goals)
    for gid, code, summary in results:
        print(f"{gid}: exit {code} -- {summary}")
    if sup.halted:
        print("stopped: this node's DID was revoked")
        return 0
    return 1 if any(code not in (0,) for _g, code, _s in results) else 0


def _verify(args) -> int:
    ok, reason = Journal(args.db, allowlist=_journal_trust(args)).verify()
    print("ok" if ok else f"BROKEN: {reason}")
    return 0 if ok else 1


def _goals(args) -> int:
    tree = build_goal_tree(Journal(args.db, allowlist=_journal_trust(args)).events())
    if tree.has_cycle():
        print("goal graph has a cycle")
        return 1
    ready = set(tree.ready())
    for gid in tree.topo_order():
        node = tree.nodes[gid]
        mark = "*" if gid in ready else " "
        print(f"{mark} [{node.status:<7}] {gid}  {node.title}")
    return 0


def _log(args) -> int:
    for e in Journal(args.db, allowlist=_journal_trust(args)).events():
        print(f"{e['lamport']:>5} {e['author'][:16]}#{e['seq']:<4} {e['kind']}: {e['body']}")
    return 0


def _add_grant(args) -> int:
    import json as _json

    from .supervisor import Supervisor

    with open(args.grant, encoding="utf-8") as f:
        grant = _json.load(f)
    sup = Supervisor(_open_writable(args), run_task=lambda *a, **k: (0, ""),
                     issuers=_policy(args, args.issuers))
    if args.issuers:
        from secdogie_identity.capability import verify_capability
        node_did = getattr(sup.journal, "identity", None)
        subject = node_did.did if node_did is not None else None
        res = verify_capability(grant, issuers=sup.issuers, subject=subject)
        if not res.ok:
            print(f"refusing to add grant: {res.reason}")
            return 1
    ev = sup.add_grant(grant)
    print(f"added grant {grant.get('capability_id', '?')} ({ev['kind']})")
    return 0


def _scopes(args) -> int:
    from .supervisor import Supervisor

    sup = Supervisor(_open_writable(args), run_task=lambda *a, **k: (0, ""),
                     issuers=_policy(args, args.issuers))
    scopes = sorted(sup.node_scopes())
    if scopes:
        for sc in scopes:
            print(sc)
    else:
        print("(no valid grants -- every mutating action will be refused)")
    return 0


def _ingest(args) -> int:
    import json as _json

    from .cortex.ingest_pipeline import (
        ingest_private,
        ingest_textbook,
        ingest_trace_git,
        ingest_verifiable,
    )

    track = str(args.track).strip().lower()
    ident = args.identity if getattr(args, "identity", None) else None

    if track == "verifiable":
        if not args.input:
            print("error: --input is required for --track verifiable", file=sys.stderr)
            return 2
        manifest = ingest_verifiable(
            args.input,
            args.out,
            difficulty_mix=args.difficulty_mix,
            identity_or_seed=ident,
        )
    elif track == "trace":
        if not args.repo:
            print("error: --repo is required for --track trace", file=sys.stderr)
            return 2
        if not args.from_git_fixes:
            print("error: --from-git-fixes is required for --track trace", file=sys.stderr)
            return 2
        test_cmd = args.test_cmd.split() if getattr(args, "test_cmd", None) else None
        manifest = ingest_trace_git(
            args.repo,
            args.out,
            from_git_fixes=True,
            test_cmd=test_cmd,
            identity_or_seed=ident,
        )
    elif track == "textbook":
        if not args.input:
            print("error: --input is required for --track textbook", file=sys.stderr)
            return 2
        manifest = ingest_textbook(
            args.input,
            args.out,
            dedup=bool(args.dedup),
            drop_truncated=bool(args.drop_truncated),
            basis_path=args.basis,
        )
    elif track == "private":
        if not args.input:
            print("error: --input is required for --track private", file=sys.stderr)
            return 2
        if not args.taint_local_private:
            print("error: --taint-local-private is mandatory for --track private (Red Line R5)", file=sys.stderr)
            return 2
        manifest = ingest_private(
            args.input,
            args.out,
            taint_local_private=True,
            identity_or_seed=ident,
            basis_path=args.basis,
        )
    else:
        print(f"error: unknown track {track!r}", file=sys.stderr)
        return 2

    print(_json.dumps(manifest.to_dict(), sort_keys=True, ensure_ascii=False))
    return 0


def _audit(args) -> int:
    import json as _json

    from .cortex.ingest_pipeline import audit_shard

    expect_priv: bool | None = None
    if getattr(args, "expect_private", False):
        expect_priv = True
    elif getattr(args, "expect_public", False):
        expect_priv = False

    report = audit_shard(
        args.shard,
        anchor_slab_path=args.anchors,
        basis_path=args.basis,
        expect_private_taint=expect_priv,
        min_snr=float(args.min_snr),
    )
    print(_json.dumps(report.to_dict(), sort_keys=True, ensure_ascii=False))
    return 0 if report.passed else 1


def _consolidate(args) -> int:
    import json as _json
    from pathlib import Path as _Path

    from .cortex.sleep import run_synthetic_sleep_cycle

    shard_paths: list[_Path] = []
    for raw_p in args.shards or []:
        p = _Path(raw_p)
        if p.is_dir():
            shard_paths.extend(sorted(p.glob("*.sdmem")))
        elif p.is_file():
            shard_paths.append(p)

    cortex = None
    if args.run_exam:
        from .cortex import Cortex

        cortex = Cortex.load(_Path(__file__).resolve().parent / "cortex" / "born")

    def _sim_mutate() -> None:
        if args.simulate_regression and shard_paths:
            shard_paths[0].write_bytes(shard_paths[0].read_bytes() + b"\x00REGRESS")

    exam_eval = None
    if args.simulate_regression:
        def _sim_exam(phase: str) -> tuple[int, int]:
            return (0, 0) if phase == "baseline" else (1, 1)

        exam_eval = _sim_exam

    report = run_synthetic_sleep_cycle(
        generation=int(args.generation),
        shard_paths=shard_paths,
        apply_shard_update=_sim_mutate if args.simulate_regression else None,
        cortex=cortex,
        exam_evaluator=exam_eval,
        run_real_exam=bool(args.run_exam and not args.simulate_regression),
    )
    out_json = _json.dumps(report.to_dict(), sort_keys=True, ensure_ascii=False)
    if args.out:
        out_p = _Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(out_json + "\n", encoding="utf-8")
    print(out_json)
    return 0 if report.adopted else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="secdogie", description="SecDogie Headless CLI: Citadel journal & 4-track ingestion.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("verify", _verify), ("goals", _goals), ("log", _log)):
        s = sub.add_parser(name)
        s.add_argument("db", help="path to the journal SQLite file")
        s.add_argument("--authorized", default=None, metavar="ALLOWLIST", help="authors whose events count")
        s.add_argument("--insecure-dev", action="store_true", help="accept any signer (throwaway local test)")
        s.set_defaults(fn=fn)

    ag = sub.add_parser("add-goal", help="append a goal to the journal")
    ag.add_argument("db")
    ag.add_argument("id")
    ag.add_argument("--identity", required=True, metavar="KEYFILE", help="this node's DID signing key")
    ag.add_argument("--authorized", default=None, metavar="ALLOWLIST")
    ag.add_argument("--title", default="")
    ag.add_argument("--dep", action="append", default=[], help="a dependency goal id (repeatable)")
    ag.set_defaults(fn=_add_goal)

    rn = sub.add_parser("run", help="run ready goals under the supervised agent loop")
    rn.add_argument("db")
    rn.add_argument("--identity", required=True, metavar="KEYFILE", help="this node's DID signing key")
    rn.add_argument("--authorized", default=None, metavar="ALLOWLIST")
    rn.add_argument("--issuers", default=None, metavar="ALLOWLIST",
                    help="trusted issuer DIDs; enables capability enforcement (fail-closed)")
    rn.add_argument("--max-goals", type=int, default=1000)
    rn.add_argument("--max-attempts", type=int, default=1)
    rn.set_defaults(fn=_run)

    grn = sub.add_parser("add-grant", help="carry a signed capability grant in the journal")
    grn.add_argument("db")
    grn.add_argument("grant", help="path to the signed grant JSON")
    grn.add_argument("--identity", required=True, metavar="KEYFILE", help="this node's DID signing key")
    grn.add_argument("--authorized", default=None, metavar="ALLOWLIST")
    grn.add_argument("--issuers", default=None, metavar="ALLOWLIST",
                     help="if given, verify the grant is for this node from a trusted issuer before writing")
    grn.set_defaults(fn=_add_grant)

    sc = sub.add_parser("scopes", help="print the capability scopes this node currently holds")
    sc.add_argument("db")
    sc.add_argument("--identity", required=True, metavar="KEYFILE", help="this node's DID signing key")
    sc.add_argument("--authorized", default=None, metavar="ALLOWLIST")
    sc.add_argument("--issuers", required=True, metavar="ALLOWLIST", help="trusted issuer DIDs")
    sc.set_defaults(fn=_scopes)

    for parser in (ag, rn, grn, sc):
        parser.add_argument("--masters", default=None, metavar="FILE",
                            help="master set file; enables revocation for --authorized / --issuers "
                                 "(and, for run, stops this node if its own DID is revoked)")
        parser.add_argument("--revocations", default=None, metavar="FILE",
                            help="revocation store, re-read every few seconds (requires --masters)")
        parser.add_argument("--insecure-dev", action="store_true",
                            help="INSECURE, throwaway local tests only: accept any signer without "
                                 "--authorized; with run and no --issuers, turn the capability check off")

    ing = sub.add_parser("ingest", help="run 4-track deterministic data ingestion pipeline")
    ing.add_argument("--track", required=True, choices=("verifiable", "trace", "textbook", "private"))
    ing.add_argument("--input", default=None, help="input JSONL file or corpus directory")
    ing.add_argument("--out", required=True, help="output directory for shard/traces and manifest")
    ing.add_argument("--difficulty-mix", default="30:40:30", help="easy:med:hard mix for verifiable track")
    ing.add_argument("--repo", default=None, help="local Git repository path for trace track")
    ing.add_argument("--from-git-fixes", action="store_true", help="mine failing->passing bug-fix commits")
    ing.add_argument("--test-cmd", default=None, help="optional space-separated verifier command for trace track")
    ing.add_argument("--dedup", action="store_true", help="enable content-hash deduplication (textbook)")
    ing.add_argument("--drop-truncated", action="store_true", help="drop truncated/incomplete records (textbook)")
    ing.add_argument("--taint-local-private", action="store_true", help="mandatory local private taint bit (private)")
    ing.add_argument("--identity", default=None, help="persistent node Identity keyfile for HKDF attestations")
    ing.add_argument("--basis", default=None, help="optional path to frozen canonical_basis_16k.bin")
    ing.set_defaults(fn=_ingest)

    aud = sub.add_parser("audit", help="audit an SDMEM001 shard for SNR, dedup, taint, and 30B anchor CRC-16")
    aud.add_argument("--shard", required=True, help="path to SDMEM001 .sdmem shard")
    aud.add_argument("--anchors", default=None, help="optional path to 30-byte HippocampalAnchor slab")
    aud.add_argument("--basis", default=None, help="optional path to frozen canonical_basis_16k.bin")
    aud.add_argument("--expect-private", action="store_true", help="require all records to have taint_local_private=1")
    aud.add_argument("--expect-public", action="store_true", help="require zero private-tainted records")
    aud.add_argument("--min-snr", type=float, default=0.5, help="minimum average 16K cosine SNR threshold")
    aud.set_defaults(fn=_audit)

    con = sub.add_parser("consolidate", help="run synthetic sleep consolidation with exam safety lock & atomic rollback")
    con.add_argument("--shards", action="append", default=[], help="SDMEM001 shard path or directory (repeatable)")
    con.add_argument("--generation", type=int, default=1, help="cortex generation (1=zero-degradation, 2+=strict zero)")
    con.add_argument("--run-exam", action="store_true", help="evaluate real exam.py (265 static + dynamic adversarial)")
    con.add_argument("--simulate-regression", action="store_true", help="simulate regression to verify atomic rollback")
    con.add_argument("--out", default=None, help="optional JSON report output path")
    con.set_defaults(fn=_consolidate)

    args = p.parse_args(argv)
    if getattr(args, "revocations", None) and not getattr(args, "masters", None):
        print("error: --revocations needs --masters (revocations are verified against the masters)",
              file=sys.stderr)
        return 2
    try:
        return args.fn(args)
    except _Refused as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
