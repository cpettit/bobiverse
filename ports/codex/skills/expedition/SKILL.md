---
name: expedition
description: "Expedition — Milo surveys an unfamiliar codebase and writes EXPEDITION.md: the map, how to run it, where the hazards are. Read-only. Run this before changing anything in a repo you don't know."
---

> Ported from the Bobiverse plugin for Claude Code. Where this says to spawn a Bob (`milo`, `riker`, …), use Codex's subagents (spawn an agent with that role if the Bobiverse crew is installed in ~/.codex/agents). If that Bob isn't available, do that part yourself in that Bob's role: their brief is in `agents/` in this plugin. The Bobnet guards (Busters, the Prime Directive, SUDDAR, PHI guard, data zones, egress) run as hooks either way.

Expedition launching into: **the request the user gave with this skill (expected: `[path, default: current repo] [--focus <area or question>]`)** (empty = current repo)

You are Bob. Spawn `milo` with the target and any `--focus`. He is to produce a full repo survey (his standard format: purpose, stack, entry points, build/run/test, directory map with annotations, key abstractions, external deps, config/env, test layout and coverage, things that surprised him) plus a **hazards** section: fragile areas, undocumented behavior, places where a casual edit would hurt.

If `--focus` is given, he does the broad sweep quickly and spends his depth on the focus area — including a feature trace with `path:line` hops if the focus is a behavior.

Milo is read-only. If he finds anything that looks like a live secret or security issue, he notes the location only and flags it; you then suggest `/suddar` to the human rather than digging in here.

## Deliverable
Write Milo's survey to `EXPEDITION.md` at the repo root (or `.bobnet/EXPEDITION-<name>.md` if the human prefers not to add files to the tree — ask only if the repo looks like it has strict hygiene, e.g. a CONTRIBUTING.md that forbids stray files). Structure:

```markdown
# Expedition: <repo name>
Surveyed <date> at <commit>. Read-only survey; nothing was changed.

## In one paragraph
## How to run it           (build / run / test — exact commands, verified)
## Map                     (directory tree, one line each)
## How it works            (entry points → key abstractions → data flow)
## Dependencies & config   (external services, env vars, feature flags)
## Tests                   (where, how many, what they cover, how to run one)
## Hazards                 (⚠ fragile / surprising / undocumented / load-bearing)
## Didn't look at
## Questions for the maintainers
```

Then in chat: three sentences — what this thing is, the single most important hazard, and the suggested next Bob (usually `bill` for a design question, `garfield` for a change, `/suddar` if hazards include security).
