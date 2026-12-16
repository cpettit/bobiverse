#!/usr/bin/env python3
"""
harness.py — let the Bobnet guards run under other coding agents.

The guard scripts (busters, prime_directive, data_zones, egress, …) were
written against Claude Code's hook JSON. Codex CLI, GitHub Copilot CLI and
Gemini CLI all have hooks too, close to Claude's but not the same. Rather than
teach every guard three dialects, gate.py calls this module at both ends:

    events = normalize(raw_event_dict, harness)   # in: theirs -> Claude's shape
    text   = emit_pre(decision, reason, harness)  # out: Claude's verdict -> theirs

The guards themselves never change. Each harness below was checked against
the real CLI with a scripted model (see docs/harnesses.md for versions).

  claude   Unchanged pass-through.
  codex    Same events and payload as Claude. Shell is "Bash". File edits come
           as tool "apply_patch" with the patch text in tool_input.command, so
           one patch is split into one Write/Edit event per file. Codex does
           NOT support permissionDecision "ask": the hook errors and the tool
           runs. So an "ask" is turned into a deny that tells the agent to get
           the human's yes first.
  copilot  PascalCase events give Claude's tool names, but Copilot's own
           argument names (path, file_text, old_str, new_str, agent_type).
           Claude's hookSpecificOutput is honoured, "ask" included; with
           nobody to ask (-p, autopilot, cloud agent) Copilot turns it into
           a deny itself.
  gemini   Its own event names (BeforeTool, AfterTool, AfterAgent, …) and
           tool names (run_shell_command, write_file, replace, …). Output is
           {"decision": "deny"|"ask", "reason": …}; hookSpecificOutput is
           ignored for decisions, so it has to be translated.
  kiro     Claude's event names and payload layout, Kiro's own tool names
           (execute_bash / execute_pwsh on Windows, fs_write, str_replace,
           read_file, grep_search, subagent_<agent>, mcp_<server>_<tool>) and
           camelCase arguments (path, text, oldStr, newStr). Claude's
           hookSpecificOutput is honoured, "ask" included (Kiro prompts).
           PostCompact stands in for Claude's SessionStart(compact). Checked
           against Kiro CLI 3.11's hook runner.

Set BOBIVERSE_ASK=deny to turn every "ask" into a deny on any harness (handy
for unattended runs: Gemini waits forever on an ask when nobody is there).
"""

from __future__ import annotations

import json
import os
import re

HARNESSES = ("claude", "codex", "copilot", "gemini", "kiro")

ASK_AS_DENY_PREFIX = (
    "BOBIVERSE NEEDS A HUMAN YES. This would have asked the user, but this "
    "agent can't show an approval prompt from a hook. Stop and ask the user "
    "in plain words. Only if they say yes: they run it themselves, or "
    "disarm the guard for a short window. Reason:\n"
)

# ---------------------------------------------------------------- events

GEMINI_EVENTS = {
    "BeforeTool": "PreToolUse",
    "AfterTool": "PostToolUse",
    "BeforeAgent": "UserPromptSubmit",
    "AfterAgent": "Stop",
    "PreCompress": "PreCompact",
    # SessionStart, SessionEnd, Notification keep their names
}

COPILOT_EVENTS = {  # camelCase native names, in case a user wires those
    "preToolUse": "PreToolUse",
    "postToolUse": "PostToolUse",
    "sessionStart": "SessionStart",
    "userPromptSubmitted": "UserPromptSubmit",
    "agentStop": "Stop",
    "subagentStop": "SubagentStop",
    "notification": "Notification",
}

GEMINI_TOOLS = {
    "run_shell_command": "Bash",
    "write_file": "Write",
    "replace": "Edit",
    "read_file": "Read",
    "read_many_files": "Read",
    "list_directory": "Glob",
    "glob": "Glob",
    "grep_search": "Grep",
    "search_file_content": "Grep",
    "web_fetch": "WebFetch",
    "google_web_search": "WebSearch",
    "invoke_agent": "Agent",
}

COPILOT_TOOLS = {  # lowercase native names, in case they arrive unmapped
    "bash": "Bash",
    "view": "Read",
    "create": "Write",
    "edit": "Edit",
    "str_replace_editor": "Edit",
    "grep": "Grep",
    "rg": "Grep",
    "glob": "Glob",
    "web_fetch": "WebFetch",
    "web_search": "WebSearch",
    "task": "Agent",
}

KIRO_TOOLS = {  # Kiro CLI 3.x / IDE 1.x tool ids and their aliases
    "execute_bash": "Bash",
    "execute_pwsh": "Bash",
    "execute_cmd": "Bash",
    "run_command": "Bash",
    "shell": "Bash",
    "fs_write": "Write",
    "write": "Write",
    "fs_append": "Edit",
    "str_replace": "Edit",
    "edit_code": "Edit",
    "delete_file": "Edit",
    "read_file": "Read",
    "read_files": "Read",
    "read": "Read",
    "fs_read": "Read",
    "read_code": "Read",
    "code": "Read",
    "list_directory": "Glob",
    "file_search": "Glob",
    "glob": "Glob",
    "grep_search": "Grep",
    "grep": "Grep",
    "web_fetch": "WebFetch",
    "web_search": "WebSearch",
    "remote_web_search": "WebSearch",
    "invoke_sub_agent": "Agent",
    "delegate": "Agent",
}

URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")


def _rename(d: dict, mapping: dict) -> dict:
    out = dict(d)
    for src, dst in mapping.items():
        if src in out and dst not in out:
            out[dst] = out[src]
    return out


def parse_apply_patch(text: str) -> list[dict]:
    """Codex patch -> [{"op": add|update|delete, "path", "new_path", "added", "removed"}]."""
    files, cur = [], None
    for line in (text or "").splitlines():
        m = re.match(r"\*\*\* (Add|Update|Delete) File: (.+)$", line)
        if m:
            cur = {
                "op": m.group(1).lower(),
                "path": m.group(2).strip(),
                "new_path": "",
                "added": [],
                "removed": [],
            }
            files.append(cur)
            continue
        if cur is None:
            continue
        m = re.match(r"\*\*\* Move to: (.+)$", line)
        if m:
            cur["new_path"] = m.group(1).strip()
        elif line.startswith("***") or line.startswith("@@"):
            continue
        elif line.startswith("+"):
            cur["added"].append(line[1:])
        elif line.startswith("-"):
            cur["removed"].append(line[1:])
    return files


def _patch_events(raw: dict, patch: str) -> list[dict]:
    events = []
    for f in parse_apply_patch(patch):
        added, removed = "\n".join(f["added"]), "\n".join(f["removed"])
        targets = [f["path"]] + ([f["new_path"]] if f["new_path"] else [])
        for path in targets:
            if f["op"] == "add":
                tool, ti = "Write", {"file_path": path, "content": added}
            else:
                tool = "Edit"
                ti = {"file_path": path, "old_string": removed, "new_string": added}
                if f["op"] == "delete":
                    ti["delete"] = True
            events.append({**raw, "tool_name": tool, "tool_input": ti})
    return events


def _mcp_single_underscore(tool: str) -> str:
    """mcp_<server>_<tool> (Gemini, Kiro) -> mcp__<server>__<tool>. Server
    names with "_" split early; data_zones only needs the mcp__ prefix."""
    _, server, rest = (tool.split("_", 2) + ["", ""])[:3]
    return f"mcp__{server}__{rest}"


def _kiro(ev: dict, tool: str, ti: dict) -> list[dict]:
    name = ev.get("hook_event_name", "")
    if name == "PostCompact":  # Kiro's after-compaction event
        ev["hook_event_name"], ev["source"] = "SessionStart", "compact"
    if tool.startswith("subagent_"):
        ti = {**ti, "subagent_type": tool[len("subagent_"):]}
        tool = "Agent"
    elif tool.startswith("mcp_") and not tool.startswith("mcp__"):
        tool = _mcp_single_underscore(tool)
    else:
        native = tool
        tool = KIRO_TOOLS.get(tool, tool)
        ti = _rename(
            ti,
            {
                "path": "file_path",
                "filePath": "file_path",
                "text": "content",
                "oldStr": "old_string",
                "newStr": "new_string",
                "query": "pattern",
                "includePattern": "glob",
                "agentName": "subagent_type",
                "agent_name": "subagent_type",
                "agent": "subagent_type",
                "name": "subagent_type",
            },
        )
        if native == "fs_append":  # appended text is new content
            ti.setdefault("old_string", "")
            ti.setdefault("new_string", ti.get("content", ""))
        if native == "delete_file":
            ti["delete"] = True
        if native == "read_files":
            paths = ti.get("paths") or ti.get("files") or []
            paths = [p.get("path") if isinstance(p, dict) else p for p in paths]
            paths = [p for p in paths if isinstance(p, str) and p]
            if paths:
                ev["tool_name"] = tool
                return [{**ev, "tool_input": {**ti, "file_path": p}} for p in paths]
    ev["tool_name"], ev["tool_input"] = tool, ti
    return [ev]


def normalize(raw: dict, harness: str) -> list[dict]:
    """Return one or more Claude-shaped events for one incoming event.

    Usually one. A Codex patch touching three files becomes three events; a
    Gemini web_fetch naming two URLs becomes two. The guards run on each and
    the strictest verdict wins.
    """
    if not isinstance(raw, dict):
        return [{}]
    harness = (harness or "claude").lower()
    if harness == "claude":
        return [raw]

    ev = dict(raw)
    ti = ev.get("tool_input")
    if not isinstance(ti, dict):
        ti = ev.get("input") if isinstance(ev.get("input"), dict) else {}
    tool = str(ev.get("tool_name") or ev.get("toolName") or ev.get("tool") or "")
    name = str(ev.get("hook_event_name") or ev.get("hookEventName") or "")

    if harness == "codex":
        if tool == "apply_patch":
            evs = _patch_events(ev, str(ti.get("command") or ti.get("input") or ""))
            return evs or [ev]
        # Codex reports MCP tools as mcp__server__tool already; nothing to do.
        return [ev]

    if harness == "copilot":
        ev["hook_event_name"] = COPILOT_EVENTS.get(name, name)
        tool = COPILOT_TOOLS.get(tool, tool)
        ti = _rename(
            ti,
            {
                "path": "file_path",
                "file_text": "content",
                "old_str": "old_string",
                "new_str": "new_string",
                "agent_type": "subagent_type",
            },
        )
        if "toolArgs" in ev and not ti:  # native camelCase payload
            try:
                ti = (
                    json.loads(ev["toolArgs"])
                    if isinstance(ev["toolArgs"], str)
                    else ev["toolArgs"]
                )
            except Exception:
                ti = {}
        ev["tool_name"], ev["tool_input"] = tool, ti
        return [ev]

    if harness == "gemini":
        ev["hook_event_name"] = GEMINI_EVENTS.get(name, name)
        if ev["hook_event_name"] == "Stop":
            ev.setdefault("stop_hook_active", bool(ev.get("stop_hook_active")))
        if "tool_response" not in ev and "tool_result" in ev:
            ev["tool_response"] = ev["tool_result"]
        if tool.startswith("mcp_") and not tool.startswith("mcp__"):
            tool = _mcp_single_underscore(tool)  # Gemini: mcp_<server>_<tool>
        else:
            tool = GEMINI_TOOLS.get(tool, tool)
        ti = _rename(ti, {"dir_path": "path", "agent_name": "subagent_type"})
        ev["tool_name"], ev["tool_input"] = tool, ti

        if tool == "WebFetch":
            urls = URL_RE.findall(str(ti.get("prompt", "")))
            if urls:
                return [
                    {**ev, "tool_input": {**ti, "url": u}} for u in dict.fromkeys(urls)
                ]
        if tool == "Read" and isinstance(ti.get("include"), list):
            paths = [p for p in ti["include"] if isinstance(p, str)]
            if paths:
                return [{**ev, "tool_input": {**ti, "file_path": p}} for p in paths]
        if tool == "Grep" and ti.get("include_pattern") and not ti.get("glob"):
            ev["tool_input"] = {**ti, "glob": ti["include_pattern"]}
        return [ev]

    if harness == "kiro":
        return _kiro(ev, tool, ti)

    return [ev]


def detect(raw: dict, environ=None) -> str:
    """Guess the harness when gate.py wasn't told (--harness auto, the default).

    This is what lets the unmodified Claude Code plugin be loaded straight
    into Copilot CLI (`copilot --plugin-dir`) or Codex and still get correct
    verdicts. Signals, strongest first:
      Gemini   its own event names (BeforeTool, AfterTool, AfterAgent, …)
      Copilot  COPILOT_HOOK_DEPTH, which Copilot sets only for hook processes
      Kiro     KIRO_SESSION_ID, which Kiro sets for hook processes
      Codex    a "turn_id" in the payload, or the apply_patch tool
    CLAUDECODE is deliberately not used: it leaks into every child process.
    """
    environ = os.environ if environ is None else environ
    raw = raw if isinstance(raw, dict) else {}
    name = str(raw.get("hook_event_name") or "")
    if name in GEMINI_EVENTS or environ.get("GEMINI_CLI") == "1":
        return "gemini"
    if environ.get("COPILOT_HOOK_DEPTH") or name in COPILOT_EVENTS:
        return "copilot"
    if environ.get("KIRO_SESSION_ID") or str(raw.get("tool_name") or "") in (
        "execute_pwsh", "fs_write", "str_replace", "grep_search", "invoke_sub_agent"
    ):
        return "kiro"
    if "turn_id" in raw or raw.get("tool_name") == "apply_patch":
        return "codex"
    return "claude"


# ---------------------------------------------------------------- output


def ask_policy(harness: str) -> str:
    """What an "ask" becomes on this harness: "ask" or "deny"."""
    forced = os.environ.get("BOBIVERSE_ASK", "").strip().lower()
    if forced in ("ask", "deny"):
        return "deny" if harness == "codex" else forced  # Codex can never ask
    return "deny" if harness == "codex" else "ask"


def emit_pre(decision: str, reason: str, harness: str) -> str:
    """PreToolUse verdict in the harness's own format. "" means allow."""
    if decision not in ("ask", "deny"):
        return ""
    harness = (harness or "claude").lower()
    if decision == "ask" and harness != "claude" and ask_policy(harness) == "deny":
        decision, reason = "deny", ASK_AS_DENY_PREFIX + reason

    if harness == "gemini":
        return json.dumps({"decision": decision, "reason": reason})

    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }
    if harness == "copilot":  # Copilot's documented form, alongside Claude's
        out["permissionDecision"] = decision
        out["permissionDecisionReason"] = reason
    return json.dumps(out)


def emit_context(text: str, event: str, harness: str) -> str:
    """SessionStart / UserPromptSubmit context. Claude takes plain stdout."""
    if not text:
        return ""
    if (harness or "claude") in ("claude", "kiro"):  # Kiro adds exit-0 stdout as context
        return text
    out = {
        "hookSpecificOutput": {
            "hookEventName": event or "SessionStart",
            "additionalContext": text,
        }
    }
    if harness == "copilot":
        out["additionalContext"] = text
    return json.dumps(out)


def emit_decision_json(stdout: str, harness: str) -> str:
    """A script printed a JSON decision (e.g. Stop's {"decision": "block"}).
    Claude, Codex and Copilot read it as is. Gemini's AfterAgent treats
    "block"/"deny" the same way, so it passes through too."""
    return stdout
