# Phase 3 — Intelligence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (skills/subagent-driven-development/subagent-driven-development.md) or superpowers:executing-plans (skills/executing-plans/executing-plans.md). Steps use checkbox (`- [ ]`) syntax.

**Goal:** LeadForge learns what a good lead is for *this* user's offer: searches start from a niche profile (keywords in many languages, what counts as a need), leads can be kept/rejected and the score adapts, leads move through a pipeline, searches re-run on a schedule and report only new businesses, leads go out to the user's tools, and low-coverage cells get searched harder automatically.

**Architecture:** A `niche_profiles` row drives a search (keywords + synonyms + exclusions + need signals + offer text). The worker expands keywords with rules (multilingual synonyms from `connectors/osm/tags.py`) and, when an AI provider is configured, with the LLM gateway (`workers/leadforge/llm/`: provider chain, cache, PII scrubber, JSON validation, usage log). Score v2 = v1 dimensions with the profile's need signals + a learned adjustment from the workspace's keep/maybe/reject feedback (smoothed log-odds per feature, ±10, active after 5 labels). Saved searches run from the Laravel scheduler and mark businesses first seen in that run. Exports are pushes to user-owned endpoints (webhook, Google Sheets via Apps Script web app, HubSpot, Pipedrive, Instantly) with keys stored encrypted per workspace. After coverage, cells that are low/insufficient and were capped get one boost round (deeper zoom + profile synonyms).

**Spec:** [LEADFORGE-ARCHITECTURE.md](../../LEADFORGE-ARCHITECTURE.md) §6, §10, §19 Phase 3, §23.1, §24 (offers → customers), §25 (LLM_MODE), §27 (free AI), §28, §33.

## Global Constraints

- Everything from Phases 0–2 still holds (migrations own DDL, server-stamped `workspace_id`, `can:` gate per route, no GPL/AGPL in our code, never evade blocks, provenance, §28 UI bar, live tests rotate niche + city, push only at phase end).
- **Zero cost by default.** `LLM_MODE=off` (rules only) works fully. AI providers (`groq`, `gemini`, `local` OpenAI-compatible server such as Ollama/llama.cpp) switch on only with the user's own free key or local server; model downloads need the user's OK.
- Free cloud AI only ever sees public business text: emails, phones and personal names are scrubbed before a prompt leaves the machine (§27).
- AI output is validated (JSON schema); invalid → one retry → rule fallback. Every call is cached and logged (`llm_usage`).
- Feedback never turns one reject into an industry-wide rule without the user confirming (§10).
- Integration secrets are stored encrypted (Laravel `encrypted` cast), never returned by the API, never logged.

## Rulings (my calls)

- Profiles: workspace-owned rows plus built-in presets copied on first use (Web design → businesses needing a website; Embroidery digitizing → embroidery/uniform/promo shops; Local services; Restaurants & cafés; Clinics & dentists; Real estate). Authors/advertisers presets wait for Phase 4 sources.
- Need signals per profile, chosen from: `no_website`, `site_issues` (audit issues), `no_analytics`, `no_booking`, `low_rating` (< 4.0), `no_social`. Default profile = Phase 2 behaviour.
- Learned adjustment features: category tokens, has website, CMS/builder, has booking widget, rating bucket, source, tier of `need`. Weight = smoothed log-odds of good (keep + ½ maybe) vs reject *relative to the workspace's own keep rate* (`learn.py` docstring; the plain `log((keep+1+0.5·maybe)/(reject+1))` was replaced after the gate run showed it gave every Google lead +10); adjustment = clamp(Σ w × 2, −10, +10); active after 5 labels in the workspace (per profile when the search has one).
- Schedules: daily / weekly / monthly; "new" = business whose `first_seen_at` is inside that run and not rejected/contacted before.
- Coverage boost: at most one extra round per search, only cells with band `low` or `insufficient` whose Maps cells were capped; budget ≤ 16 extra Maps navigations.

## Gate (spec §19)

1. Top-20 % score tier: user "keep" rate ≥ 60 % (and above the bottom tiers' rate) on a labelled sample from at least two different niches.
2. A scheduled run returns only businesses not seen before (test + one live re-run).

---

### Task 1: Niche profiles + rule expansion
- [x] Migration `niche_profiles`; presets; API CRUD (`can:profiles.manage`, list/view `can:searches.view`); search accepts `profile_id`; worker expands keywords with multilingual synonyms (rules) and profile synonyms; exclusions drop matches; UI: profile picker on New search + Profiles page.

### Task 2: LLM gateway (off by default)
- [x] `workers/leadforge/llm/{gateway,scrub,tasks}.py` (one OpenAI-compatible client for all providers), tables `llm_cache`, `llm_usage`; tasks `expand_keywords`, `classify_fit`, `icebreaker`; MockTransport tests; Settings page shows provider status (no secrets).

### Task 3: Score v2 (profile need signals + fit classification)
- [x] Need from profile signals; fit from rules (category/keyword/exclusion) and, when AI is on, `classify_fit` for unsure leads; tests.

### Task 4: Feedback learning
- [x] `lead_feedback` (keep/maybe/reject + reason chips); learned weights per workspace/profile; adjustment in score with "why"; "what changed" summary; suggested exclusions (user confirms); drawer + table quick actions; tests.

### Task 5: Kanban pipeline
- [x] Workspace-wide leads board by status (drag & drop, keyboard accessible), filters by search/profile; API reuses status update.

### Task 6: Saved searches, schedules, new-only
- [x] `saved_searches`, started by the worker loop (no extra scheduler process on Windows); run marks `is_new`; in-app notification count; "New only" filter; tests incl. a re-run returning only unseen businesses.

### Task 7: Exports to user tools
- [x] `integrations` (encrypted config); webhook (HMAC-signed), Google Sheets (Apps Script web-app URL, template in docs), HubSpot, Pipedrive, Instantly clients with MockTransport tests; "Send to…" action on filtered leads.

### Task 8: Icebreakers
- [x] Template opener from evidence (site issues, rating, category, offer) always; AI-written when a provider is on; shown + copy in drawer.

### Task 9: Coverage boost
- [x] Post-stage `coverage.boost` after the first coverage report, then round 1 re-runs dedupe + coverage; tests; live check on a low-coverage area.

### Task 10: Gate + docs + push
- [x] Live searches on new niches/cities (Karachi DHA local services, Lahore Anarkali embroidery); sample labelled (by the agent at the user's request, blind to score); recorded in §34; push.
