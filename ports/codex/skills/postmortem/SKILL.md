---
name: postmortem
description: "Postmortem — Riker reconstructs the timeline and contributing factors from evidence; Howard writes the blameless narrative people will actually read. Produces POSTMORTEM-<date>.md."
---

> Ported from the Bobiverse plugin for Claude Code. Where this says to spawn a Bob (`milo`, `riker`, …), use Codex's subagents (spawn an agent with that role if the Bobiverse crew is installed in ~/.codex/agents). If that Bob isn't available, do that part yourself in that Bob's role: their brief is in `agents/` in this plugin. The Bobnet guards (Busters, the Prime Directive, SUDDAR, PHI guard, data zones, egress) run as hooks either way.

Postmortem for: **the request the user gave with this skill (expected: `<incident: title, ticket, or short description> [--from <time>] [--to <time>]`)**

You are Bob. Two phases, sequential.

## Phase 1 — Timeline & analysis (spawn `riker`)
Riker reconstructs what happened from **evidence**: git log and deploy history in the window, logs/alerts the human has pointed to, CI runs, chat excerpts or notes the human pasted. He does not speculate; gaps in the timeline are marked as gaps.

He produces:
- **Timeline** — timestamped, each entry sourced (commit SHA, log line, "per Chloe's note"). Detection time, mitigation time, resolution time called out.
- **Impact** — who/what was affected, for how long, how badly. Numbers if available (`hugh` can be spawned if there's data to query).
- **Contributing factors** — plural, always. "Human error" is not a contributing factor; the condition that made the error easy and undetected is. Each factor: what, why it mattered, evidence.
- **What went well** — detection, response, anything that limited blast radius.
- **Action items** — each with: what, why it prevents recurrence (or shortens detection/mitigation), suggested owner, suggested priority. Fewer, better items beat a long list nobody does.

## Phase 2 — Narrative (spawn `howard`)
Howard takes Riker's analysis and writes `POSTMORTEM-<YYYY-MM-DD>-<slug>.md`:

```markdown
# Postmortem: <title>
Date · Severity · Duration · Author(s) · Status: draft

## Summary            (3–5 sentences a VP could read and understand)
## Impact
## Timeline           (Riker's, cleaned up for reading)
## What happened      (narrative — cause and effect, no blame, no passive-voice hiding)
## Contributing factors
## What went well
## Action items       (table: item · owner · priority · due · status)
## Lessons            (the 2–3 things worth remembering a year from now)
## Appendix           (raw evidence pointers)
```

Howard's rules for this doc: blameless means *systems and conditions*, not *people and mistakes*; name roles, not individuals, unless the individuals ask to be named; the doc should be readable in five minutes by someone who wasn't there.

## Report back (you)
Path to the doc, the one-paragraph summary, and the top action item. Note that the doc is a draft — the people involved should review it before it's final. Suggest `/log` to record it in the Bobnet journal.
