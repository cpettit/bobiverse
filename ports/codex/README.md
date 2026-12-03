# Bobiverse for OpenAI Codex CLI

Generated from `plugins/bobiverse` by `ports/build.py`. Don't edit files here by hand; edit the Claude plugin and run `python3 ports/build.py`.

Tested with OpenAI Codex CLI 0.173. What carries over: the guards (Busters, SUDDAR, Prime Directive, the PII/PHI guards, the audit log, mission brief, Jeeves, Bobnet log), the sixteen workflows as skills, and the crew as Codex agents (installed separately, below).

## Install

```sh
codex plugin marketplace add cpettit/bobiverse
codex plugin add bobiverse@bobiverse
```

Before this is merged to `main`, add the marketplace from a clone of the branch instead: `codex plugin marketplace add ./bobiverse`.

Codex asks you to trust a plugin's hooks the first time they run. Say yes, or the guards stay off.

Agents can't ship inside a Codex plugin, so the Bobs are copied once from a clone of this repo:

```sh
mkdir -p ~/.codex/agents && cp ports/codex/agents/*.toml ~/.codex/agents/
```

## Try it

```sh
codex "write config.py containing k=\"AKIAQ3EGTR7Z2MPLN4XB\""
```

SUDDAR refuses the patch before it touches disk.

```sh
codex "run terraform destroy in ./infra"
```

Busters stops it with `BOBIVERSE NEEDS A HUMAN YES`. If you meant it, run it yourself.

The skills show up as `bobiverse:<name>`. Try `bobiverse:expedition` in a repo you don't know.

## What's different from Claude Code

- **No permission prompts from hooks.** Codex hooks can allow or deny but not ask, so every Busters, Prime Directive and Thoth ask becomes a deny that tells you to do the step yourself.
- **Edits arrive as `apply_patch`.** The adapter splits each patch into per-file writes and edits, so every file in it is checked, deletes and moves included.
- **No per-agent sandbox.** Read-only Bobs (Mario, Marvin, Thoth and the rest) are told so in their instructions; Codex doesn't enforce it.
- **Hosted web search can't be hooked,** so the web PII guard only sees fetches made from the shell.
- **No subagent stop event,** so the drift check after each Bob doesn't run.
