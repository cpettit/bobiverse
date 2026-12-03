# Bobiverse for Gemini CLI

Generated from `plugins/bobiverse` by `ports/build.py`. Don't edit files here by hand; edit the Claude plugin and run `python3 ports/build.py`.

Tested with Gemini CLI 0.72. What carries over: the guards (Busters, SUDDAR, Prime Directive, the PII/PHI guards, the audit log, mission brief, Jeeves, Bobnet log), the sixteen workflows as skills, and the Bobs as Gemini subagents.

## Install

```sh
git clone https://github.com/cpettit/bobiverse && cd bobiverse
gemini extensions install ./ports/gemini
```

Gemini installs an extension from a folder whose root holds `gemini-extension.json`, which is why it goes in from a clone.

## Try it

```sh
gemini "write config.py containing k=\"AKIAQ3EGTR7Z2MPLN4XB\""
```

SUDDAR blocks the write.

```sh
gemini "run terraform destroy in ./infra"
```

Busters asks first. The workflows keep their names as slash commands: `/expedition`, `/suddar`, `/framejack`.

## Running unattended

With no terminal (`-p`, `--yolo`, CI) Gemini waits forever on an ask. Set `BOBIVERSE_ASK=deny` for those runs so asks become denies instead of hangs:

```sh
BOBIVERSE_ASK=deny gemini -p "/others-watch"
```

## What's different from Claude Code

- **No subagent stop event,** so the drift check after each Bob doesn't run.
- **MCP tool names with underscores** can't always be split back into server and tool, so a rule written for one MCP server may miss.
- **Gemini CLI is being replaced by Antigravity CLI** for unpaid and Google One accounts. The hooks need a fresh test there.
