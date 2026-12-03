#!/usr/bin/env python3
"""
build.py — generate the Codex, Copilot and Gemini ports from the Claude Code plugin.

    python3 ports/build.py           # regenerate ports/codex, ports/copilot, ports/gemini
    python3 ports/build.py --check   # CI: fail if the checked-in ports are stale

plugins/bobiverse is the single source of truth. Everything under
ports/<agent>/ is generated: edit the Claude plugin, then rerun this.

What each port gets:
  guards  hooks/scripts (copied unchanged) + hooks/hooks.json wired to that
          agent's events, calling gate.py --harness <agent>
  skills  every command in commands/*.md as skills/<name>/SKILL.md
  crew    the agents in each agent's own format (Codex: TOML to copy into
          ~/.codex/agents; Copilot: .agent.md; Gemini: subagent .md)
  extra   Gemini also gets each command as a /slash command (commands/*.toml)
"""

from __future__ import annotations

import argparse
import filecmp
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "plugins" / "bobiverse"
OUT = ROOT / "ports"
PORTS = ("codex", "copilot", "gemini")

SKIP_SCRIPTS = {"selftest.py", "harness_selftest.py"}

PRE_BASH = "busters prime_directive suddar phi_guard data_zones egress preflight_seal"
PRE_WRITE = "suddar prime_directive phi_guard data_zones"
POST = "bobnet_mark autofactory audit"

# Claude tool name -> each agent's names, for agent `tools:` lists.
COPILOT_TOOL = {
    "Bash": "execute",
    "Read": "read",
    "Edit": "edit",
    "Write": "edit",
    "Glob": "search",
    "Grep": "search",
    "WebSearch": "web",
    "WebFetch": "web",
    "Agent": "agent",
    "Task": "agent",
}
GEMINI_TOOL = {
    "Bash": ["run_shell_command"],
    "Read": ["read_file", "read_many_files"],
    "Edit": ["replace"],
    "Write": ["write_file"],
    "Glob": ["glob", "list_directory"],
    "Grep": ["grep_search"],
    "WebSearch": ["google_web_search"],
    "WebFetch": ["web_fetch"],
}


# ---------------------------------------------------------------- parsing


def split_frontmatter(text: str) -> tuple[dict, str]:
    """Tiny YAML-subset reader: `key: value` lines, quoted or not. Enough for
    this repo's frontmatter and keeps the build free of dependencies."""
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).splitlines():
        k, sep, v = line.partition(":")
        if not sep or line.startswith(" "):
            continue
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1].replace('\\"', '"')
        fm[k.strip()] = v
    return fm, m.group(2)


def yaml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # a JSON string is valid YAML


def toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # basic TOML strings share JSON escapes


def toml_multiline(s: str) -> str:
    s = s.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    return '"""\n' + s.rstrip() + '\n"""'


def tools_of(fm: dict) -> list[str]:
    return [t.strip() for t in fm.get("tools", "").split(",") if t.strip()]


def plugin_version() -> str:
    return json.loads((SRC / ".claude-plugin" / "plugin.json").read_text())["version"]


# ---------------------------------------------------------------- skills

AGENT_CMD = {"codex": "codex exec", "copilot": "copilot -p", "gemini": "gemini -p"}
SUBAGENTS = {
    "codex": "Codex's subagents (spawn an agent with that role if the Bobiverse crew is installed in ~/.codex/agents)",
    "copilot": "a Copilot custom agent of that name (the task tool lists them as bobiverse:<name>)",
    "gemini": "the Gemini subagent of that name",
}


def port_body(body: str, agent: str, args_token: str) -> str:
    """Rewrite the Claude-specific bits of a command body for another agent."""
    b = body.replace("$ARGUMENTS", args_token)
    root = (
        "the plugin root (two folders above this SKILL.md)"
        if agent != "gemini"
        else "the extension root"
    )
    b = re.sub(r'"?\$\{CLAUDE_PLUGIN_ROOT\}"?', "<plugin root>", b)
    if "<plugin root>" in b:
        b += f"\n\n`<plugin root>` above is {root}. Resolve it to an absolute path before running anything.\n"
    b = re.sub(
        r"claude -p ['\"]/([a-z-]+)['\"]",
        lambda m: f'{AGENT_CMD[agent]} "use the {m.group(1)} skill"',
        b,
    )
    b = b.replace("Claude Code", "the coding agent").replace("Claude's", "the agent's")
    return b


def preamble(agent: str) -> str:
    return (
        "> Ported from the Bobiverse plugin for Claude Code. Where this says to spawn a Bob "
        f"(`milo`, `riker`, …), use {SUBAGENTS[agent]}. If that Bob isn't available, do that part "
        "yourself in that Bob's role: their brief is in `agents/` in this plugin. The Bobnet guards "
        "(Busters, the Prime Directive, SUDDAR, PHI guard, data zones, egress) run as hooks either way.\n\n"
    )


def write_skills(dst: Path, agent: str):
    for cmd in sorted((SRC / "commands").glob("*.md")):
        fm, body = split_frontmatter(cmd.read_text())
        name = cmd.stem
        hint = fm.get("argument-hint", "")
        args = "the request the user gave with this skill" + (
            f" (expected: `{hint}`)" if hint else ""
        )
        text = (
            "---\n"
            f"name: {name}\n"
            f"description: {yaml_str(fm.get('description', name))}\n"
            "---\n\n" + preamble(agent) + port_body(body, agent, args).lstrip()
        )
        p = dst / "skills" / name / "SKILL.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def write_gemini_commands(dst: Path):
    for cmd in sorted((SRC / "commands").glob("*.md")):
        fm, body = split_frontmatter(cmd.read_text())
        prompt = preamble("gemini") + port_body(body, "gemini", "{{args}}").lstrip()
        (dst / "commands").mkdir(parents=True, exist_ok=True)
        (dst / "commands" / f"{cmd.stem}.toml").write_text(
            f"description = {toml_str(fm.get('description', cmd.stem))}\n"
            f"prompt = {toml_multiline(prompt)}\n"
        )


# ---------------------------------------------------------------- crew


def agents():
    for f in sorted((SRC / "agents").glob("*.md")):
        fm, body = split_frontmatter(f.read_text())
        yield f.stem, fm, body.strip()


def read_only_note(fm: dict) -> str:
    t = set(tools_of(fm))
    if t and not t & {"Edit", "Write", "MultiEdit", "NotebookEdit"}:
        return (
            "\n\nYou are read-only in this role: don't create, edit or delete files, and don't "
            "run commands that change state. Report; let another Bob make changes."
        )
    return ""


def write_crew(dst: Path, agent: str):
    for name, fm, body in agents():
        desc = fm.get("description", name)
        note = read_only_note(fm)
        if agent == "codex":
            p = dst / "agents" / f"{name}.toml"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                f"name = {toml_str(name)}\n"
                f"description = {toml_str(desc)}\n"
                f"developer_instructions = {toml_multiline(body + note)}\n"
            )
        elif agent == "copilot":
            tools = sorted({COPILOT_TOOL[t] for t in tools_of(fm) if t in COPILOT_TOOL})
            lines = ["---", f"name: {name}", f"description: {yaml_str(desc)}"]
            if tools:
                lines.append("tools: [" + ", ".join(yaml_str(t) for t in tools) + "]")
            p = dst / "agents" / f"{name}.agent.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("\n".join(lines + ["---", "", body + note, ""]))
        elif agent == "gemini":
            tools = [g for t in tools_of(fm) for g in GEMINI_TOOL.get(t, [])]
            lines = [
                "---",
                f"name: {name}",
                f"description: {yaml_str(desc)}",
                "kind: local",
            ]
            if tools:
                lines.append("tools:")
                lines += [f"  - {t}" for t in dict.fromkeys(tools)]
            p = dst / "agents" / f"{name}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("\n".join(lines + ["---", "", body + note, ""]))


# ---------------------------------------------------------------- hooks


def claude_style(entries: dict, cmd_prefix: str, timeout_unit: int = 1) -> dict:
    """{event: [(matcher|None, "mode scripts", timeout_s)]} -> Claude-format hooks."""
    out = {}
    for event, rows in entries.items():
        out[event] = []
        for matcher, args, timeout in rows:
            row = {
                "hooks": [
                    {
                        "type": "command",
                        "command": f"{cmd_prefix} {args}",
                        "timeout": timeout * timeout_unit,
                    }
                ]
            }
            if matcher is not None:
                row = {"matcher": matcher, **row}
            out[event].append(row)
    return {"hooks": out}


def hooks_for(agent: str) -> dict:
    if agent == "codex":
        prefix = 'python3 "${PLUGIN_ROOT:-$CLAUDE_PLUGIN_ROOT}/hooks/scripts/gate.py" --harness codex'
        return claude_style(
            {
                "SessionStart": [
                    ("startup|resume", "run jeeves", 30),
                    ("compact", "run mission:restore", 30),
                ],
                "UserPromptSubmit": [(None, "run mission:save", 30)],
                # Codex's "Edit|Write" matcher also catches apply_patch (checked against 0.173).
                "PreToolUse": [
                    ("Bash", f"pre {PRE_BASH}", 120),
                    ("Edit|Write", f"pre {PRE_WRITE}", 30),
                    ("mcp__.*", "pre data_zones", 30),
                ],
                "PostToolUse": [(".*", f"post {POST}", 150)],
                "SubagentStop": [(None, "run drift", 30)],
                "Stop": [(None, "run bobnet_log", 45)],
            },
            prefix,
        )
    if agent == "copilot":
        prefix = (
            'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/gate.py" --harness copilot'
        )
        # PascalCase events: Copilot sends Claude tool names and honours Claude matchers.
        return claude_style(
            {
                "SessionStart": [("startup|resume", "run jeeves", 30)],
                "UserPromptSubmit": [(None, "run mission:save", 30)],
                "PreToolUse": [
                    ("Bash", f"pre {PRE_BASH}", 120),
                    ("Write|Edit", f"pre {PRE_WRITE}", 30),
                    ("Read|Grep|Glob", "pre data_zones", 30),
                    ("mcp__.*", "pre data_zones", 30),
                    ("WebFetch|WebSearch", "pre egress", 30),
                    ("Agent|Task", "pre oracle_gate", 30),
                ],
                "PostToolUse": [(".*", f"post {POST}", 150)],
                "SubagentStop": [(None, "run drift", 30)],
                "Stop": [(None, "run bobnet_log", 45)],
                "Notification": [(None, "run scut:notification", 30)],
            },
            prefix,
        )
    if agent == "gemini":
        prefix = 'python3 "${extensionPath}/hooks/scripts/gate.py" --harness gemini'
        return claude_style(
            {
                "SessionStart": [("startup|resume", "run jeeves", 30)],
                "BeforeAgent": [(None, "run mission:save", 30)],
                "BeforeTool": [
                    ("run_shell_command", f"pre {PRE_BASH}", 120),
                    ("write_file|replace", f"pre {PRE_WRITE}", 30),
                    (
                        "read_file|read_many_files|glob|grep_search|search_file_content|list_directory",
                        "pre data_zones",
                        30,
                    ),
                    ("mcp_.*", "pre data_zones", 30),
                    ("web_fetch|google_web_search", "pre egress", 30),
                    ("invoke_agent", "pre oracle_gate", 30),
                ],
                "AfterTool": [(".*", f"post {POST}", 150)],
                "AfterAgent": [(None, "run bobnet_log", 45)],
                "Notification": [(None, "run scut:notification", 30)],
            },
            prefix,
            timeout_unit=1000,
        )  # Gemini timeouts are milliseconds
    raise ValueError(agent)


# ---------------------------------------------------------------- manifests

DESC = (
    "The Bobiverse guards (Busters, the Prime Directive, SUDDAR, PHI guard, data zones, "
    "egress, preflight seal, audit chain) plus the Bob crew's skills, ported from the "
    "Claude Code plugin."
)


def manifests(dst: Path, agent: str):
    v = plugin_version()
    author = {"name": "Chloe Pettit"}
    if agent == "codex":
        (dst / ".codex-plugin").mkdir(parents=True, exist_ok=True)
        (dst / ".codex-plugin" / "plugin.json").write_text(
            json.dumps(
                {
                    "name": "bobiverse",
                    "version": v,
                    "description": DESC,
                    "author": author,
                    "keywords": [
                        "bobiverse",
                        "guardrails",
                        "security",
                        "hooks",
                        "skills",
                    ],
                    "skills": "./skills/",
                },
                indent=2,
            )
            + "\n"
        )
    elif agent == "copilot":
        (dst / "plugin.json").write_text(
            json.dumps(
                {
                    "name": "bobiverse",
                    "version": v,
                    "description": DESC,
                    "author": author,
                    "keywords": [
                        "bobiverse",
                        "guardrails",
                        "security",
                        "hooks",
                        "agents",
                    ],
                    "agents": "agents/",
                    "skills": "skills/",
                    "hooks": "hooks/hooks.json",
                },
                indent=2,
            )
            + "\n"
        )
    elif agent == "gemini":
        (dst / "gemini-extension.json").write_text(
            json.dumps(
                {
                    "name": "bobiverse",
                    "version": v,
                    "description": DESC,
                },
                indent=2,
            )
            + "\n"
        )


def readme(dst: Path, agent: str):
    src = OUT / "templates" / f"{agent}.md"
    if src.exists():
        shutil.copy2(src, dst / "README.md")


# ---------------------------------------------------------------- build


def build_one(dst: Path, agent: str):
    scripts = dst / "hooks" / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    for f in sorted((SRC / "hooks" / "scripts").glob("*.py")):
        if f.name not in SKIP_SCRIPTS:
            shutil.copy2(f, scripts / f.name)
    (dst / "hooks" / "hooks.json").write_text(
        json.dumps(hooks_for(agent), indent=2) + "\n"
    )
    write_skills(dst, agent)
    write_crew(dst, agent)
    if agent == "gemini":
        write_gemini_commands(dst)
    manifests(dst, agent)
    readme(dst, agent)


def build(into: Path):
    for agent in PORTS:
        d = into / agent
        if d.exists():
            shutil.rmtree(d)
        build_one(d, agent)


def same_tree(a: Path, b: Path) -> list[str]:
    diffs = []
    files_a = {
        p.relative_to(a)
        for p in a.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    files_b = {
        p.relative_to(b)
        for p in b.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    for rel in sorted(files_a ^ files_b):
        diffs.append(f"only in one tree: {rel}")
    for rel in sorted(files_a & files_b):
        if not filecmp.cmp(a / rel, b / rel, shallow=False):
            diffs.append(f"differs: {rel}")
    return diffs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if ports/ is stale")
    a = ap.parse_args()
    if a.check:
        with tempfile.TemporaryDirectory() as tmp:
            build(Path(tmp))
            diffs = []
            for agent in PORTS:
                diffs += [
                    f"{agent}: {d}" for d in same_tree(Path(tmp) / agent, OUT / agent)
                ]
        if diffs:
            print(
                "ports/ is stale — run python3 ports/build.py\n  "
                + "\n  ".join(diffs[:40])
            )
            sys.exit(1)
        print("ports up to date")
        return
    build(OUT)
    print("built " + ", ".join(f"ports/{p}" for p in PORTS))


if __name__ == "__main__":
    main()
