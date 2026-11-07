# Agent notes (copied from Claude Code memory, 2026-11-07)

These are the working agreements and facts Claude Code kept in its memory while building LeadForge on the work PC.
They are copied here so a fresh Claude session on another machine (the home PC) knows them too.

| Note | What it says |
|---|---|
| [user-profile](user-profile.md) | Replies in Roman Urdu; Laravel + Vue; PrimeVue (license key on request); the work PC's specs |
| [build-in-house-zero-cost](build-in-house-zero-cost.md) | Build every engine ourselves at $0; third-party only when impossible, free defaults behind flags |
| [ui-quality-and-pwa](ui-quality-and-pwa.md) | Zero known UI/UX issues; installable PWA; never cache `/api` |
| [db-safety-check-target](db-safety-check-target.md) | Confirm the target database before any destructive artisan command |
| [testing-vary-niche-push-at-phase-end](testing-vary-niche-push-at-phase-end.md) | New niche + city on every live test; push only when a whole phase is done (or the user says "push") |
| [local-llm-on-home-pc](local-llm-on-home-pc.md) | The local AI model (Ollama, qwen3:4b) goes on the home PC |
| [project-status-and-home-pc](project-status-and-home-pc.md) | Phases 0–4 done; open items live in `docs/STATUS.md` |

**On the home PC:** `CLAUDE.md` points here, so Claude reads these at the start of work. To make them Claude Code memory
again (optional), copy the files into `C:\Users\<you>\.claude\projects\<project-path-slug>\memory\` and add one line per
note to `MEMORY.md` there. Keep `docs/STATUS.md` as the one list of open items; update these notes when an agreement changes.
