"""Shared CLI plumbing for the provider/model/API-key front door and the
agent-loop flags.

This module owns the common argparse block plus key-resolution and error
handling once, so a CLI (and the citadel node's agent adapter) adds its own
backend flags around these helpers instead of re-declaring the shared ones.

Kept deliberately small -- it is the single-provider shape used by the desktop
agent CLI and the citadel run adapter."""
from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

from . import config as config_mod
from .providers import VisionProvider, make_provider

DEFAULT_MODEL = "claude-sonnet-5"


class _RemovedFlag(argparse.Action):
    """A flag that no longer exists. Using it is an error that says why, rather
    than being silently ignored (a script relying on it must not quietly get
    different behaviour)."""

    def __init__(self, option_strings, dest, why: str = "", **kwargs):
        self.why = why
        kwargs.setdefault("help", argparse.SUPPRESS)
        super().__init__(option_strings, dest, nargs=0, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        parser.error(f"{option_string} was removed: {self.why}")


def add_provider_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--model",
        default=None,
        help=f"vision model to use (default: {DEFAULT_MODEL}); the prefix picks the provider "
        "(claude-* -> Anthropic, gpt-*/o-series -> OpenAI), or use a provider/model ref like openai/gpt-5.5",
    )
    parser.add_argument(
        "--provider",
        choices=["anthropic", "openai", "openrouter"],
        default=None,
        help="force the provider instead of inferring it from the model id "
        "(openrouter uses https://openrouter.ai/api/v1 with sk-or- keys)",
    )
    parser.add_argument("--api-key", default=None, help="API key for the chosen provider (overrides env/config)")
    parser.add_argument("--config", default=None, help="path to a config file to read the API key/model from")
    parser.add_argument(
        "--init-config",
        action="store_true",
        help="write a template config file you can fill in with your API key, then exit",
    )
    parser.add_argument(
        "--proxy",
        default=None,
        metavar="URL",
        help="route all model API calls through this proxy (HTTP or SOCKS5). "
        "For TOR: socks5://127.0.0.1:9050 (or 9150 for Tor Browser). "
        "Requires `pip install httpx[socks]` for SOCKS support.",
    )


def add_loop_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help="max frames/actions before stopping (default 50; 100000 in --watch mode)",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="monitor mode: keep watching the screen and only act when the situation in the task occurs",
    )
    parser.add_argument(
        "--watch-interval",
        type=float,
        default=2.0,
        help="minimum seconds between frames in --watch mode (default 2.0)",
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="execute actions without a y/N confirmation each step (only on a machine/device you fully control)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="ask the model for actions and log them, but never touch the machine/device",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="allow navigation (click/scroll/move) but block mutating actions "
        "(type, keys, drag, open, save/delete/close) — safe for CAD viewing and measuring",
    )
    parser.add_argument(
        "--allow-risky",
        action=_RemovedFlag,
        default=argparse.SUPPRESS,
        why="high-risk actions (open, run_elevated, save/delete/close keys, Ctrl/Cmd+Enter) "
        "always ask for confirmation, in every mode",
    )
    parser.add_argument(
        "--allow-elevated-command",
        action="append",
        default=[],
        metavar="COMMAND",
        help="permit the `run_elevated` action to run this EXACT command as SYSTEM (Windows; the "
        "agent must already be running as Administrator). Repeatable; this allowlist is the only "
        "thing the model can escalate -- with none given, elevation is off. Point only at machines "
        "you own or are the authorized administrator of. It acquires SYSTEM from an admin token; it "
        "does not bypass UAC.",
    )
    parser.add_argument("--log-file", default=None, help="also append the run log to this file")
    parser.add_argument(
        "--max-image-edge",
        type=int,
        default=None,
        help="longest edge (px) of the screenshot sent to the model; lower = faster/cheaper, higher = more detail",
    )
    parser.add_argument(
        "--grid",
        action="store_true",
        help="overlay a labeled coordinate grid on the screenshot to help the model aim",
    )
    parser.add_argument(
        "--action-pause",
        type=float,
        default=None,
        help="seconds to wait after each action before the next screenshot, so the UI can react "
        "(default 0.06; lower is faster but risks acting on a stale frame; 0 disables)",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="tighter capture/pause (1024px long-edge, 40ms action pause, 30ms cursor move). "
        "CAD drawings that need more pixels should omit this and pass --max-image-edge 1920",
    )
    parser.add_argument(
        "--confirm-each",
        action="store_true",
        help="with --gui, pop Yes/No before every action instead of running after the plan",
    )
    parser.add_argument(
        "--model-briefing",
        action="store_true",
        help="with --gui, ask the model to write a plan from a screenshot before acting "
        "(an extra vision round-trip; off by default)",
    )
    parser.add_argument(
        "--stall-limit",
        type=int,
        default=None,
        help="stop if the model repeats the same action against an unchanged screen this many times "
        "in a row -- the action isn't landing (default 4; 0 disables)",
    )
    parser.add_argument(
        "--plan",
        action="store_true",
        help="decompose the task into sub-tasks up front and work one at a time, carrying progress "
        "forward; a stuck sub-task is skipped after --subtask-step-limit steps instead of spinning",
    )
    parser.add_argument(
        "--subtask-step-limit",
        type=int,
        default=None,
        help="with --plan, skip a sub-task that runs this many steps without finishing (default 15; 0 disables)",
    )
    parser.add_argument(
        "--trace",
        default=None,
        metavar="PATH",
        help="write a tamper-evident hash-chained audit trace (frame hash + decision + result per step) "
        "to this JSONL file; verify later with `python -m secdogie_agent.trace <path>`",
    )
    parser.add_argument(
        "--memory",
        default=None,
        metavar="PATH",
        help="give the agent persistent cross-run memory in this SQLite file: it saves durable facts "
        "with a `remember` action and they're recalled into its prompt on later runs "
        "(plaintext on disk -- never have it store secrets)",
    )


def _no_console() -> bool:
    try:
        return not (sys.stdout is not None and sys.stdout.isatty())
    except Exception:
        return True


def handle_init_config(args: argparse.Namespace, prog: str) -> int:
    from . import dialog

    try:
        path = config_mod.write_template(Path(args.config) if args.config else None)
    except FileExistsError as e:
        print(f"error: {e}", file=sys.stderr)
        if _no_console():
            dialog.notify("secdogie-agent", f"{e}", error=True)
        return 1
    print(f"wrote config template to {path}")
    print(f'edit it and set your provider\'s API key, then run: {prog} "your task"')
    if _no_console():
        dialog.notify(
            "secdogie-agent — set your API key",
            f"Created a config file at:\n\n{path}\n\n"
            "Open it, paste your Anthropic API key after ANTHROPIC_API_KEY=, "
            "save, then open secdogie-agent again.",
        )
    return 0


def _can_notify_dialog(prog: str) -> bool:
    """Only show a blocking Tk dialog for interactive GUI launchers on the main
    thread -- never inside a headless resident daemon (``secdogie-citadel``) or
    a background worker thread where a modal box would hang the daemon."""
    return (
        _no_console()
        and prog != "secdogie-citadel"
        and threading.current_thread() is threading.main_thread()
    )


def resolve_provider(args: argparse.Namespace, prog: str) -> VisionProvider | None:
    from . import dialog

    resolved = config_mod.resolve(
        cli_api_key=args.api_key,
        cli_model=args.model,
        config_path=args.config,
        cli_provider=args.provider,
    )
    if not resolved.api_key:
        msg = (
            f"No API key found for the {resolved.provider} provider. Provide one via "
            f"--api-key, the {resolved.env_var} environment variable, or Set up / edit API key."
        )
        print(f"error: {msg}", file=sys.stderr)
        if _can_notify_dialog(prog):
            dialog.notify("secdogie-agent — missing API key", msg, error=True)
        return None
    proxy = getattr(args, "proxy", None)
    try:
        return make_provider(
            resolved.provider, resolved.model, resolved.api_key, proxy=proxy
        )
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        if _can_notify_dialog(prog):
            from . import dialog
            dialog.notify("secdogie-agent — cannot start model", str(e), error=True)
        return None


def loop_config_kwargs(args: argparse.Namespace, *, task: str, backend=None) -> dict:
    max_steps = args.max_steps if args.max_steps is not None else (100000 if args.watch else 50)
    kwargs: dict = dict(
        task=task,
        max_steps=max_steps,
        auto=args.auto,
        dry_run=args.dry_run,
        read_only=bool(getattr(args, "read_only", False)),
        log_path=args.log_file,
        grid=args.grid,
        watch=args.watch,
        watch_interval=args.watch_interval,
    )
    if backend is not None:
        kwargs["backend"] = backend
    if args.max_image_edge is not None:
        kwargs["max_image_edge"] = args.max_image_edge
    if args.action_pause is not None:
        kwargs["action_pause"] = args.action_pause
    if args.stall_limit is not None:
        kwargs["stall_limit"] = args.stall_limit
    if getattr(args, "confirm_each", False):
        kwargs["confirm_each"] = True
    if getattr(args, "model_briefing", False):
        kwargs["model_briefing"] = True
    if getattr(args, "fast", False):
        if args.max_image_edge is None:
            kwargs["max_image_edge"] = 1024
        if args.action_pause is None:
            kwargs["action_pause"] = 0.04
        kwargs["move_duration"] = 0.03
        kwargs["settle"] = 0.01
    if getattr(args, "plan", False):
        kwargs["plan"] = True
    if getattr(args, "subtask_step_limit", None) is not None:
        kwargs["subtask_step_limit"] = args.subtask_step_limit
    if getattr(args, "trace", None) is not None:
        kwargs["trace_path"] = args.trace
    if getattr(args, "memory", None) is not None:
        kwargs["memory_path"] = args.memory
    elevated = getattr(args, "allow_elevated_command", None)
    if elevated:
        kwargs["elevated_allowlist"] = tuple(elevated)
    return kwargs
