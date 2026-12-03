# Bobiverse for GitHub Copilot CLI

Generated from `plugins/bobiverse` by `ports/build.py`. Don't edit files here by hand; edit the Claude plugin and run `python3 ports/build.py`.

Tested with GitHub Copilot CLI 1.0.119. What carries over: the guards (Busters, SUDDAR, Prime Directive, the PII/PHI guards, the audit log, mission brief, Jeeves, Bobnet log), the sixteen workflows as skills, and all twenty-two Bobs as Copilot agents.

## Install

```sh
copilot plugin marketplace add cpettit/bobiverse
copilot plugin install bobiverse@bobiverse
```

Before this is merged to `main`, add the marketplace from a clone of the branch instead: `copilot plugin marketplace add ./bobiverse`.

From a clone, without installing: `copilot --plugin-dir ports/copilot`.

## Try it

```sh
copilot -p "create config.py containing k=\"AKIAQ3EGTR7Z2MPLN4XB\""
```

SUDDAR refuses the file.

```sh
copilot "run terraform destroy in ./infra"
```

Busters asks first. In `-p`, autopilot or the cloud coding agent nobody is there to ask, so it's refused instead.

`/agent` lists the Bobs as `bobiverse:<name>`, and the workflows are skills.

## What's different from Claude Code

- **Asks become denies when nobody is watching** (`-p`, autopilot, the cloud agent).
- **Tool lists are mapped** to Copilot's groups (`execute`, `read`, `edit`, `search`, `web`, `agent`), so the read-only Bobs really are read-only.
- **VS Code** reads agents and skills from the same plugin; hooks there follow VS Code's own hook support, which wasn't tested here.
