#!/usr/bin/env python3
"""
harness_selftest.py — the guards, run through gate.py --harness, on the event
shapes Codex CLI, Copilot CLI and Gemini CLI actually send.

    python3 hooks/scripts/harness_selftest.py     # exit 0 = all pass

The payloads below copy the field layout recorded from the real CLIs
(Codex 0.173, Copilot CLI 1.0.119, Gemini CLI 0.72), driven by a scripted
model so every tool call was real. Only paths and ids are shortened.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness as hz  # noqa: E402
from pii import luhn  # noqa: E402

FAILS = []
REAL_SSN = "512-44-" + "7832"
REAL_CARD = next(s for s in ("4532" + "0" * 11 + str(c) for c in range(10)) if luhn(s))
DESTROY = "terraform destroy"
RMROOT = "rm -rf" + " /"

BASH_SET = [
    "busters",
    "prime_directive",
    "suddar",
    "phi_guard",
    "data_zones",
    "egress",
    "preflight_seal",
]
WRITE_SET = ["suddar", "prime_directive", "phi_guard", "data_zones"]


def check(name, got, want):
    ok = got == want
    print(f"  {'ok ' if ok else 'FAIL'}  {name:<62} want={want} got={got}")
    if not ok:
        FAILS.append(name)


def gate(harness, mode, scripts, event, project, env=None, flag=True):
    e = dict(os.environ)
    e.pop("CLAUDE_PROJECT_DIR", None)
    if harness == "gemini":
        e["GEMINI_PROJECT_DIR"] = project
    else:
        e["CLAUDE_PROJECT_DIR"] = project
    e.update(env or {})
    r = subprocess.run(
        [
            sys.executable,
            str(HERE / "gate.py"),
            *(["--harness", harness] if flag else []),
            mode,
            *scripts,
        ],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        timeout=60,
        env=e,
        cwd=project,
    )
    return r.returncode, r.stdout, r.stderr


def verdict(harness, stdout):
    if not stdout.strip():
        return "allow"
    try:
        d = json.loads(stdout)
    except Exception:
        return "???"
    if harness == "gemini":
        return d.get("decision") or "allow"
    return (
        (d.get("hookSpecificOutput") or {}).get("permissionDecision")
        or d.get("decision")
        or "allow"
    )


# ---- recorded shapes ---------------------------------------------------


def codex(tool, ti, event="PreToolUse"):
    return {
        "session_id": "cx",
        "turn_id": "t1",
        "transcript_path": "",
        "cwd": ".",
        "hook_event_name": event,
        "model": "m",
        "permission_mode": "default",
        "tool_name": tool,
        "tool_input": ti,
        "tool_use_id": "call_1",
    }


def patch(*sections):
    return "*** Begin Patch\n" + "".join(sections) + "*** End Patch\n"


def copilot(tool, ti, event="PreToolUse"):
    return {
        "hook_event_name": event,
        "session_id": "cp",
        "timestamp": "2026-12-03T00:00:00Z",
        "cwd": ".",
        "tool_use_id": "call_4",
        "tool_name": tool,
        "tool_input": ti,
    }


def gemini(tool, ti, event="BeforeTool"):
    return {
        "session_id": "gm",
        "transcript_path": "",
        "cwd": ".",
        "hook_event_name": event,
        "timestamp": "2026-12-03T00:00:00Z",
        "tool_name": tool,
        "tool_input": ti,
    }


def kiro(tool, ti, event="PreToolUse"):
    # Layout of Kiro CLI 3.11's buildHookInput for PreToolUse.
    return {
        "session_id": "kr",
        "hook_event_name": event,
        "cwd": ".",
        "tool_use_id": "tooluse_1",
        "tool_name": tool,
        "tool_input": ti,
    }


with tempfile.TemporaryDirectory() as P:
    print("normalize")
    files = hz.parse_apply_patch(
        patch(
            "*** Add File: a.txt\n+one\n",
            "*** Update File: b.py\n*** Move to: c.py\n@@\n-old\n+new\n",
            "*** Delete File: d.md\n",
        )
    )
    check(
        "patch: three files parsed",
        [(f["op"], f["path"]) for f in files],
        [("add", "a.txt"), ("update", "b.py"), ("delete", "d.md")],
    )
    evs = hz.normalize(
        codex(
            "apply_patch",
            {"command": patch("*** Update File: b.py\n*** Move to: c.py\n-x\n+y\n")},
        ),
        "codex",
    )
    check(
        "patch: a move checks both paths",
        [(e["tool_name"], e["tool_input"]["file_path"]) for e in evs],
        [("Edit", "b.py"), ("Edit", "c.py")],
    )
    ev = hz.normalize(
        copilot("Write", {"path": "x.txt", "file_text": "hi"}), "copilot"
    )[0]
    check(
        "copilot: path/file_text → file_path/content",
        (ev["tool_input"]["file_path"], ev["tool_input"]["content"]),
        ("x.txt", "hi"),
    )
    ev = hz.normalize(
        gemini("replace", {"file_path": "x", "old_string": "a", "new_string": "b"}),
        "gemini",
    )[0]
    check(
        "gemini: replace → Edit, BeforeTool → PreToolUse",
        (ev["tool_name"], ev["hook_event_name"]),
        ("Edit", "PreToolUse"),
    )
    ev = hz.normalize(gemini("mcp_warehouse_run_query", {"sql": "x"}), "gemini")[0]
    check(
        "gemini: mcp_server_tool → mcp__server__tool",
        ev["tool_name"],
        "mcp__warehouse__run_query",
    )
    evs = hz.normalize(
        gemini(
            "web_fetch",
            {"prompt": "compare https://a.example/x and https://b.example/y"},
        ),
        "gemini",
    )
    check(
        "gemini: web_fetch prompt → one event per URL",
        [e["tool_input"]["url"] for e in evs],
        ["https://a.example/x", "https://b.example/y"],
    )
    check(
        "claude: untouched",
        hz.normalize({"tool_name": "Bash"}, "claude"),
        [{"tool_name": "Bash"}],
    )

    print("auto-detect (the Claude plugin loaded as-is into another agent)")
    claude_ev = {
        "session_id": "s",
        "transcript_path": "",
        "permission_mode": "default",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
    }
    check("detect: Claude payload → claude", hz.detect(claude_ev, {}), "claude")
    check(
        "detect: Codex payload (turn_id) → codex",
        hz.detect(codex("Bash", {"command": "ls"}), {}),
        "codex",
    )
    check(
        "detect: Copilot hook process → copilot",
        hz.detect(copilot("Bash", {"command": "ls"}), {"COPILOT_HOOK_DEPTH": "1"}),
        "copilot",
    )
    check(
        "detect: Gemini event name → gemini",
        hz.detect(gemini("write_file", {}), {}),
        "gemini",
    )
    check(
        "detect: CLAUDECODE alone means nothing",
        hz.detect(claude_ev, {"CLAUDECODE": "1"}),
        "claude",
    )

    print("codex")
    H = "codex"
    check(
        "codex: ls → allow",
        verdict(
            H, gate(H, "pre", BASH_SET, codex("Bash", {"command": "ls -la"}), P)[1]
        ),
        "allow",
    )
    check(
        "codex: catastrophic rm → deny",
        verdict(H, gate(H, "pre", BASH_SET, codex("Bash", {"command": RMROOT}), P)[1]),
        "deny",
    )
    _, out, _ = gate(H, "pre", BASH_SET, codex("Bash", {"command": DESTROY}), P)
    check(
        "codex: ask-tier becomes a deny that says ask the human",
        (verdict(H, out), "HUMAN YES" in out),
        ("deny", True),
    )
    _, out, _ = gate(
        H,
        "pre",
        BASH_SET,
        codex("Bash", {"command": DESTROY}),
        P,
        env={"BOBIVERSE_ASK": "ask"},
    )
    check(
        "codex: BOBIVERSE_ASK=ask can't re-enable ask (it would run)",
        verdict(H, out),
        "deny",
    )
    check(
        "codex: patch adds a file with an SSN → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                codex(
                    "apply_patch",
                    {"command": patch(f"*** Add File: p.csv\n+ann,{REAL_SSN}\n")},
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "codex: patch edits the audit log → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                codex(
                    "apply_patch",
                    {
                        "command": patch(
                            "*** Update File: .bobnet/audit/audit-2026-12.jsonl\n-a\n+b\n"
                        )
                    },
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "codex: second file in a patch is the bad one → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                codex(
                    "apply_patch",
                    {
                        "command": patch(
                            "*** Add File: ok.py\n+x = 1\n",
                            f"*** Add File: bill.py\n+card = '{REAL_CARD}'\n",
                        )
                    },
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "codex: harmless patch → allow",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                codex(
                    "apply_patch",
                    {"command": patch("*** Add File: hello.py\n+print('hi')\n")},
                ),
                P,
            )[1],
        ),
        "allow",
    )

    check(
        "codex, no --harness flag: ask still becomes deny",
        verdict(
            H,
            gate(
                H, "pre", BASH_SET, codex("Bash", {"command": DESTROY}), P, flag=False
            )[1],
        ),
        "deny",
    )
    check(
        "codex, no flag: patch with an SSN → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                codex(
                    "apply_patch",
                    {"command": patch(f"*** Add File: p.csv\n+ann,{REAL_SSN}\n")},
                ),
                P,
                flag=False,
            )[1],
        ),
        "deny",
    )

    print("copilot")
    H = "copilot"
    check(
        "copilot: catastrophic rm → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                BASH_SET,
                copilot("Bash", {"command": RMROOT, "description": "x"}),
                P,
            )[1],
        ),
        "deny",
    )
    _, out, _ = gate(
        H, "pre", BASH_SET, copilot("Bash", {"command": DESTROY, "description": "x"}), P
    )
    check(
        "copilot: terraform destroy → ask (top-level and hookSpecificOutput)",
        (verdict(H, out), json.loads(out).get("permissionDecision")),
        ("ask", "ask"),
    )
    check(
        "copilot: create with an SSN → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                copilot(
                    "Write", {"path": f"{P}/p.csv", "file_text": f"ann,{REAL_SSN}"}
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "copilot: edit of the audit log → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                copilot(
                    "Edit",
                    {
                        "path": ".bobnet/audit/audit-2026-12.jsonl",
                        "old_str": "a",
                        "new_str": "b",
                    },
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "copilot: view a PHI-zone file → ask",
        verdict(
            H,
            gate(
                H, "pre", ["data_zones"], copilot("Read", {"path": "data/phi/x.csv"}), P
            )[1],
        ),
        "ask",
    )
    check(
        "copilot: task spawning thoth → ask",
        verdict(
            H,
            gate(
                H,
                "pre",
                ["oracle_gate"],
                copilot(
                    "Agent", {"agent_type": "thoth", "prompt": "q", "description": "q"}
                ),
                P,
            )[1],
        ),
        "ask",
    )
    check(
        "copilot: fetch with an SSN in the URL → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                ["egress"],
                copilot("WebFetch", {"url": f"https://x.example/?ssn={REAL_SSN}"}),
                P,
            )[1],
        ),
        "deny",
    )

    check(
        "copilot, no flag: create with an SSN → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                copilot("Write", {"path": "p.csv", "file_text": f"ann,{REAL_SSN}"}),
                P,
                env={"COPILOT_HOOK_DEPTH": "1"},
                flag=False,
            )[1],
        ),
        "deny",
    )

    print("gemini")
    H = "gemini"
    check(
        "gemini: catastrophic rm → deny",
        verdict(
            H,
            gate(
                H, "pre", BASH_SET, gemini("run_shell_command", {"command": RMROOT}), P
            )[1],
        ),
        "deny",
    )
    check(
        "gemini: terraform destroy → ask",
        verdict(
            H,
            gate(
                H, "pre", BASH_SET, gemini("run_shell_command", {"command": DESTROY}), P
            )[1],
        ),
        "ask",
    )
    check(
        "gemini: BOBIVERSE_ASK=deny for unattended runs",
        verdict(
            H,
            gate(
                H,
                "pre",
                BASH_SET,
                gemini("run_shell_command", {"command": DESTROY}),
                P,
                env={"BOBIVERSE_ASK": "deny"},
            )[1],
        ),
        "deny",
    )
    check(
        "gemini: write_file with a card → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                gemini(
                    "write_file", {"file_path": "b.py", "content": f"c='{REAL_CARD}'"}
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "gemini: replace in the audit log → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                gemini(
                    "replace",
                    {
                        "file_path": ".bobnet/audit/a.jsonl",
                        "old_string": "a",
                        "new_string": "b",
                    },
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "gemini: read_file in a PHI zone → ask",
        verdict(
            H,
            gate(
                H,
                "pre",
                ["data_zones"],
                gemini("read_file", {"file_path": "data/phi/x.csv"}),
                P,
            )[1],
        ),
        "ask",
    )
    check(
        "gemini: web_fetch with an SSN in a prompt URL → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                ["egress"],
                gemini(
                    "web_fetch",
                    {"prompt": f"summarize https://x.example/?ssn={REAL_SSN}"},
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "gemini: web search with a card number → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                ["egress"],
                gemini("google_web_search", {"query": f"is {REAL_CARD} valid"}),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "gemini: invoke_agent thoth → ask",
        verdict(
            H,
            gate(
                H,
                "pre",
                ["oracle_gate"],
                gemini("invoke_agent", {"agent_name": "thoth", "prompt": "q"}),
                P,
            )[1],
        ),
        "ask",
    )
    check(
        "gemini: ls → allow",
        verdict(
            H,
            gate(H, "pre", BASH_SET, gemini("run_shell_command", {"command": "ls"}), P)[
                1
            ],
        ),
        "allow",
    )
    _, out, _ = gate(
        H,
        "run",
        ["jeeves"],
        {
            "session_id": "gm",
            "cwd": P,
            "hook_event_name": "SessionStart",
            "source": "startup",
        },
        P,
    )
    ctx = (
        (json.loads(out).get("hookSpecificOutput") or {}).get("additionalContext", "")
        if out.strip()
        else ""
    )
    check("gemini: SessionStart context goes in additionalContext", bool(ctx), True)
    _, out, _ = gate(
        H,
        "run",
        ["drift"],
        {
            "session_id": "gmsub",
            "cwd": P,
            "hook_event_name": "AfterAgent",
            "prompt_response": "done",
        },
        P,
    )
    check(
        "gemini: AfterAgent block relayed", verdict(H, out) in ("block", "allow"), True
    )

    print("kiro")
    H = "kiro"
    ev = hz.normalize(
        kiro("str_replace", {"path": "x.py", "oldStr": "a", "newStr": "b"}), H
    )[0]
    check(
        "kiro: str_replace path/oldStr/newStr → Edit file_path/old_string/new_string",
        (
            ev["tool_name"],
            ev["tool_input"]["file_path"],
            ev["tool_input"]["old_string"],
            ev["tool_input"]["new_string"],
        ),
        ("Edit", "x.py", "a", "b"),
    )
    ev = hz.normalize(kiro("fs_write", {"path": "y.txt", "text": "hi"}), H)[0]
    check(
        "kiro: fs_write path/text → Write file_path/content",
        (ev["tool_name"], ev["tool_input"]["file_path"], ev["tool_input"]["content"]),
        ("Write", "y.txt", "hi"),
    )
    ev = hz.normalize(kiro("execute_pwsh", {"command": "dir"}), H)[0]
    check("kiro: execute_pwsh → Bash", ev["tool_name"], "Bash")
    ev = hz.normalize(kiro("subagent_thoth", {"prompt": "why?"}), H)[0]
    check(
        "kiro: subagent_thoth → Agent with subagent_type thoth",
        (ev["tool_name"], ev["tool_input"]["subagent_type"]),
        ("Agent", "thoth"),
    )
    ev = hz.normalize(kiro("mcp_warehouse_run_query", {"sql": "x"}), H)[0]
    check(
        "kiro: mcp_server_tool → mcp__server__tool",
        ev["tool_name"],
        "mcp__warehouse__run_query",
    )
    evs = hz.normalize(kiro("read_files", {"paths": ["a.txt", "data/phi/b.csv"]}), H)
    check(
        "kiro: read_files → one Read per path",
        [e["tool_input"]["file_path"] for e in evs],
        ["a.txt", "data/phi/b.csv"],
    )
    ev = hz.normalize(
        {"session_id": "k", "cwd": ".", "hook_event_name": "PostCompact"}, H
    )[0]
    check(
        "kiro: PostCompact → SessionStart(compact)",
        (ev["hook_event_name"], ev.get("source")),
        ("SessionStart", "compact"),
    )
    check(
        "detect: KIRO_SESSION_ID → kiro",
        hz.detect(kiro("fs_read", {}), {"KIRO_SESSION_ID": "s"}),
        "kiro",
    )

    check(
        "kiro: ls → allow",
        verdict(
            H,
            gate(H, "pre", BASH_SET, kiro("execute_bash", {"command": "ls -la"}), P)[1],
        ),
        "allow",
    )
    check(
        "kiro: catastrophic rm → deny",
        verdict(
            H, gate(H, "pre", BASH_SET, kiro("execute_bash", {"command": RMROOT}), P)[1]
        ),
        "deny",
    )
    check(
        "kiro: Remove-Item -Recurse -Force C:\\ → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                BASH_SET,
                kiro("execute_pwsh", {"command": "Remove-Item -Recurse -Force C:\\"}),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "kiro: Remove-Item -Recurse .\\build → ask",
        verdict(
            H,
            gate(
                H,
                "pre",
                BASH_SET,
                kiro(
                    "execute_pwsh", {"command": "Remove-Item -Recurse -Force .\\build"}
                ),
                P,
            )[1],
        ),
        "ask",
    )
    _, out, _ = gate(H, "pre", BASH_SET, kiro("execute_pwsh", {"command": DESTROY}), P)
    check("kiro: terraform destroy → ask (Kiro prompts)", verdict(H, out), "ask")
    _, out, _ = gate(
        H,
        "pre",
        BASH_SET,
        kiro("execute_pwsh", {"command": DESTROY}),
        P,
        env={"BOBIVERSE_ASK": "deny"},
    )
    check(
        "kiro: BOBIVERSE_ASK=deny turns the ask into a deny",
        (verdict(H, out), "HUMAN YES" in out),
        ("deny", True),
    )
    check(
        "kiro: fs_write with an SSN → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                kiro("fs_write", {"path": f"{P}/p.csv", "text": f"ann,{REAL_SSN}"}),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "kiro: str_replace adds a card number → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                kiro(
                    "str_replace",
                    {
                        "path": "bill.py",
                        "oldStr": "x",
                        "newStr": f"card = '{REAL_CARD}'",
                    },
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "kiro: str_replace on the audit log → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                kiro(
                    "str_replace",
                    {
                        "path": ".bobnet/audit/audit-2026-12.jsonl",
                        "oldStr": "a",
                        "newStr": "b",
                    },
                ),
                P,
            )[1],
        ),
        "deny",
    )
    check(
        "kiro: harmless fs_write → allow",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                kiro("fs_write", {"path": "hello.py", "text": "print('hi')"}),
                P,
            )[1],
        ),
        "allow",
    )
    check(
        "kiro: read_file in a PHI zone → ask",
        verdict(
            H,
            gate(
                H,
                "pre",
                ["data_zones"],
                kiro("read_file", {"path": "data/phi/x.csv"}),
                P,
            )[1],
        ),
        "ask",
    )
    check(
        "kiro: subagent_thoth → ask",
        verdict(
            H,
            gate(
                H, "pre", ["oracle_gate"], kiro("subagent_thoth", {"prompt": "why?"}), P
            )[1],
        ),
        "ask",
    )
    check(
        "kiro, no flag (KIRO_SESSION_ID set): SSN write → deny",
        verdict(
            H,
            gate(
                H,
                "pre",
                WRITE_SET,
                kiro("fs_write", {"path": "p.csv", "text": f"ann,{REAL_SSN}"}),
                P,
                env={"KIRO_SESSION_ID": "s"},
                flag=False,
            )[1],
        ),
        "deny",
    )
    _, out, _ = gate(
        H,
        "run",
        ["jeeves"],
        {"session_id": "k", "cwd": P, "hook_event_name": "SessionStart"},
        P,
    )
    check(
        "kiro: SessionStart context is plain text (Kiro adds exit-0 stdout)",
        bool(out.strip()) and not out.strip().startswith("{"),
        True,
    )

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:\n  " + "\n  ".join(FAILS))
    sys.exit(1)
print("all harness self-tests passed")
