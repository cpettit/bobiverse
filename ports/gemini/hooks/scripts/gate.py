#!/usr/bin/env python3
"""
gate.py — run several Bobnet hook scripts in ONE Python process.

Every hook used to be its own `python3 script.py` process. On Linux that's
~50 ms each; on Windows an interpreter cold start plus antivirus scanning can
take seconds, and a single Bash call fired six of them. This runs them all
in-process instead:

    python3 gate.py pre  busters prime_directive suddar phi_guard data_zones egress
    python3 gate.py post bobnet_mark autofactory audit
    python3 gate.py run  mission:save          # any event; script:arg passes argv
    python3 gate.py --harness codex pre busters …   # Codex/Copilot/Gemini event

--harness (claude, codex, copilot, gemini, auto; default auto) translates the
incoming event into Claude Code's shape before the scripts see it, and the
verdict back into that agent's format. "auto" works it out from the event,
so the Claude plugin loaded as-is into another agent still gets it right.
See harness.py.

The hook scripts themselves are unchanged and still run standalone (the
self-tests call them directly). Each is executed with runpy against the same
event JSON; its stdout, stderr and exit code are captured.

  pre   PreToolUse. Most restrictive decision wins: deny > ask > allow.
        Stops at the first deny. Reasons from scripts at the winning level are
        joined. A script that crashes is skipped (fails open, as before).
  post  PostToolUse. Every script runs. Any exit 2 → exit 2 with the
        combined stderr (Autofactory's feedback to Claude).
  run   Anything else (UserPromptSubmit, SessionStart, Stop, …). Every script
        runs; the first one that prints a JSON decision or exits 2 wins;
        plain stdout (context) is concatenated.
"""
from __future__ import annotations


import contextlib
import io
import json
import os
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from bobnet import read_stdin_text, utf8_stdio  # noqa: E402
import harness as hz  # noqa: E402

RANK = {"allow": 0, "ask": 1, "deny": 2}


def run_one(spec: str, raw: str):
    """Execute one hook script in-process. Returns (exit_code, stdout, stderr)."""
    name, _, arg = spec.partition(":")
    path = HERE / f"{name}.py"
    out, err = io.StringIO(), io.StringIO()
    old_argv, old_stdin = sys.argv, sys.stdin
    sys.argv = [str(path)] + ([arg] if arg else [])
    sys.stdin = io.StringIO(raw)
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            runpy.run_path(str(path), run_name="__main__")
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except Exception as e:  # a broken hook is skipped, never blocks
        code = 1
        err.write(f"{name}: {type(e).__name__}: {e}\n")
    finally:
        sys.argv, sys.stdin = old_argv, old_stdin
    return code, out.getvalue(), err.getvalue()


def decision_of(stdout: str):
    try:
        d = json.loads(stdout)
    except Exception:
        return None, ""
    h = d.get("hookSpecificOutput") or {}
    return h.get("permissionDecision"), h.get("permissionDecisionReason", "")


def split_harness(argv):
    """Pull `--harness X` (or `--harness=X`) out of argv, wherever it is."""
    harness, rest, i = "auto", [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--harness" and i + 1 < len(argv):
            harness, i = argv[i + 1].lower(), i + 2
            continue
        if a.startswith("--harness="):
            harness = a.split("=", 1)[1].lower()
        else:
            rest.append(a)
        i += 1
    return (harness if harness in hz.HARNESSES else "auto"), rest


def project_dir_env():
    """The guards read CLAUDE_PROJECT_DIR; give them the other agents' version."""
    if not os.environ.get("CLAUDE_PROJECT_DIR"):
        for k in ("GEMINI_PROJECT_DIR", "COPILOT_PROJECT_DIR"):
            if os.environ.get(k):
                os.environ["CLAUDE_PROJECT_DIR"] = os.environ[k]
                break


def main():
    harness, args = split_harness(sys.argv[1:])
    if len(args) < 2:
        sys.exit(0)
    mode, scripts = args[0], args[1:]
    utf8_stdio()
    raw = read_stdin_text()
    if harness == "auto":
        try:
            harness = hz.detect(json.loads(raw) if raw.strip() else {})
        except Exception:
            harness = "claude"
    if harness != "claude":
        project_dir_env()
        try:
            incoming = json.loads(raw) if raw.strip() else {}
        except Exception:
            incoming = {}
        events = [json.dumps(e) for e in hz.normalize(incoming, harness)] or [raw]
        event_name = (hz.normalize(incoming, harness) or [{}])[0].get("hook_event_name", "")
    else:
        events, event_name = [raw], ""
    raw = events[0]

    if mode == "pre":
        best, reasons = "allow", []
        for one in events:
            for s in scripts:
                code, out, _ = run_one(s, one)
                if code != 0:
                    continue  # crashed or errored: fail open, as standalone hooks do
                d, why = decision_of(out)
                if d not in RANK:
                    continue
                if RANK[d] > RANK[best]:
                    best, reasons = d, [why]
                elif RANK[d] == RANK[best] and d != "allow" and why not in reasons:
                    reasons.append(why)
                if best == "deny":
                    break
            if best == "deny":
                break
        if best != "allow":
            print(hz.emit_pre(best, "\n\n".join(r for r in reasons if r), harness))
        sys.exit(0)

    if mode == "post":
        feedback = []
        for one in events:
            for s in scripts:
                code, _, err = run_one(s, one)
                if code == 2 and err.strip() and err.strip() not in feedback:
                    feedback.append(err.strip())
        if feedback:
            sys.stderr.write("\n\n".join(feedback) + "\n")
            sys.exit(2)
        sys.exit(0)

    # run: generic events
    context = []
    for s in scripts:
        code, out, err = run_one(s, raw)
        if code == 2:
            sys.stderr.write(err)
            sys.exit(2)
        stripped = out.strip()
        if stripped.startswith("{"):
            # a JSON decision (e.g. Stop's block) — first one wins
            print(hz.emit_decision_json(stripped, harness))
            sys.exit(0)
        if stripped:
            context.append(stripped)
    if context:
        print(hz.emit_context("\n\n".join(context), event_name, harness))
    sys.exit(0)


if __name__ == "__main__":
    main()
