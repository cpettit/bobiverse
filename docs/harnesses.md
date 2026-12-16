# Bobiverse on other coding agents

The Claude Code plugin in `plugins/bobiverse` is the source. `ports/build.py` generates four ports from it:

| Target | Folder | Tested with | Guards | Workflows | Crew |
|---|---|---|---|---|---|
| OpenAI Codex CLI | `ports/codex` | Codex CLI 0.173 | yes, asks become denies | 16 skills | 22 agents, copied to `~/.codex/agents` by hand |
| GitHub Copilot CLI | `ports/copilot` | Copilot CLI 1.0.119 | yes, asks become denies when unattended | 16 skills | 22 agents |
| Gemini CLI | `ports/gemini` | Gemini CLI 0.72 | yes, set `BOBIVERSE_ASK=deny` when unattended | 16 skills and slash commands | 22 subagents |
| Kiro (CLI, and IDE per workspace) | `ports/kiro` | Kiro CLI 3.11 hook runner | yes, asks really ask; set `BOBIVERSE_ASK=deny` when unattended | 16 skills and slash commands | 22 custom agents, installed by `install.py` |

Each folder has a README with install steps, something to try, and what's different from Claude Code.

## How it works

The guards aren't rewritten per agent. Every hook goes through `hooks/scripts/gate.py`, which now takes `--harness claude|codex|copilot|gemini|kiro|auto`. `hooks/scripts/harness.py`:

1. **Normalizes the event** into the shape Claude Code sends: event names (Gemini's `BeforeTool` becomes `PreToolUse`), tool names (`run_shell_command` and Kiro's `execute_pwsh` become `Bash`, `write_file` becomes `Write`) and arguments (Copilot's `path`/`old_str` and Kiro's `path`/`oldStr` become `file_path`/`old_string`). A Codex `apply_patch` is split into one Write or Edit per file, so a patch touching five files is checked five times.
2. **Runs the unchanged guard scripts** on each normalized event, strictest verdict wins.
3. **Translates the verdict back** into what that agent reads: `hookSpecificOutput` for Codex, Copilot and Kiro, `{"decision","reason"}` for Gemini.

Asks are the main difference. Codex hooks can't ask, and an ask from a hook lets the tool run, so the adapter sends a deny that says a human yes is needed. Copilot turns an ask into a deny when nobody is there. Gemini waits on an ask forever with no terminal, so `BOBIVERSE_ASK=deny` turns asks into denies for unattended runs. Kiro shows a real prompt for an ask.

Kiro was not driven end to end with a scripted model like the others. Its port was built from Kiro CLI 3.11's own hook runner and tool registry (event payloads, matcher rules, the `permissionDecision` parser, tool ids and argument names), and the self-tests replay that payload layout.

## How it was tested

Each CLI was installed from its official npm package and run headless against a local scripted model that issues fixed tool calls, so the real CLI's hook plumbing was exercised without a paid account. For each target: a write containing a credential or identifier was refused before it reached disk, `terraform destroy` was stopped, a harmless command ran, and the skills (and on Copilot the agents) were listed.

`hooks/scripts/harness_selftest.py` replays the recorded payload shapes through `gate.py` and runs in CI, along with `ports/build.py --check`, which fails if the generated ports are out of date.

## Changing the plugin

Edit `plugins/bobiverse`, then run:

```sh
python3 ports/build.py
```

and commit the regenerated `ports/`. Don't edit files under `ports/` by hand; the next build overwrites them. Install notes live in `ports/templates/`.
