---
name: project-status-and-home-pc
description: "LeadForge is at end of Phase 4 (pushed, CI green); work continues on the user's home PC; open items live in docs/STATUS.md"
metadata:
  type: project
---

As of 2026-11-07, Phases 0–4 are done and pushed (Phase 4 Task 9 Meta skipped by the user: no Meta app). The user will continue the project on their **home PC**, not this work machine.

Open items and gate weak spots are kept in `docs/STATUS.md` (new_domain 83 % and careers-page hiring 71 % precision → evidence only; JobPosting/ATS hiring and weekly watch not yet measured; user to rotate the Gemini key and the Sheets SHARED_KEY; real Claude Desktop MCP question still to do). Moving steps and what to carry (.env, .env.testing, DB dump in `_home-pc-transfer/`, optional `workers/data`) are in `docs/HOME-PC-SETUP.md`. Copies of these memory notes are in `docs/agent-notes/` so a fresh Claude on the home PC has them.

**Why:** the user asked to note everything and keep all notes inside the project because they will work from the home PC.
**How to apply:** on a new session, read `CLAUDE.md`, `docs/STATUS.md` and `docs/agent-notes/` first; if `docs/STATUS.md` changes, keep it the single list of open items. The PHP path in `CLAUDE.md` may differ on the home PC: check before using it. Related: [[local-llm-on-home-pc]], [[testing-vary-niche-push-at-phase-end]].
