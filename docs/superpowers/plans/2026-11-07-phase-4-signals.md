# Phase 4 — Signals Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (skills/subagent-driven-development/subagent-driven-development.md) or superpowers:executing-plans (skills/executing-plans/executing-plans.md). Steps use checkbox (`- [ ]`) syntax.

**Goal:** LeadForge knows *when* a business is ready to buy, not only *whether* it fits: dated, evidence-linked signals (hiring, newly opened, new domain, website changed, bad public reviews) fill the score's Timing dimension (20 points, unmeasured until now); a free discovery source built from Common Crawl finds business websites the map sources miss (incl. Shopify stores); kept leads are watched for changes; and an MCP server lets the user ask a chat assistant about their leads.

**Architecture:** One table `business_signals` (kind, source, observed_at, evidence_url, summary, data) written by workers; `score.py` turns signals into Timing with age decay (spec §10: ≤14 d = 5, ≤45 d = 4, ≤120 d = 3, older 1, undated capped at 2) and shows evidence in the drawer. Signal producers are small, separate jobs/extractors that reuse the crawler (no new browser traffic). Common Crawl is queried remotely with DuckDB `httpfs` over its columnar index (selective range reads, nothing bulk-downloaded), candidates are verified by our own crawl before they become leads. The MCP server lives in Laravel (same auth, gates and workspace scope as the API).

**Spec:** [LEADFORGE-ARCHITECTURE.md](../../LEADFORGE-ARCHITECTURE.md) §4.2 (source matrix), §10 (Timing), §19 Phase 4, §26 (LeadForge Index), §27, §30.

## Global Constraints

- Everything from Phases 0–3 holds (migrations own DDL, server-stamped `workspace_id`, `can:` gate per route, never evade blocks, provenance + date on every field, live tests rotate niche + city, push only at phase end).
- **Zero cost by default.** Every Phase 4 source here is free. Sources that need the user's own account (Meta, Companies House, Brave) stay behind a flag and are only built when the user has the key.
- A signal without a date never scores above 2 on Timing; every signal links to the public page it came from.
- Signals are public business facts only (a job post, a listing date, a website). No personal data, no logged-in pages.
- Remote dataset queries (Common Crawl) must state their size up front; anything over ~1 GB of transfer per search asks the user first.

## Rulings (my calls)

- **Timing scoring:** only signals from the last 120 days score (5 / 4 / 3 by age); older and undated ones are shown as evidence but leave Timing unmeasured. With renormalisation (§23.1) a low Timing value would otherwise rank a lead with an old job post below a lead with no signal at all. No signal = Timing unmeasured, so today's scores and tiers do not move. After review: a signal is also left unscored when even a recent one would lower a lead's renormalised score (it only ever adds); expired job posts (validThrough) stop counting; the first date seen for a piece of evidence wins (sites that print today's date on every view); a re-crawl removes site/ATS hiring evidence that is gone; a daily `signals.decay` job rescores leads with signals from the last 130 days so Timing steps down; merges move signals to the survivor and unmerge gives them back; evidence links are http(s) only.
- **Hiring** = JobPosting JSON-LD on the business's own site, a careers/jobs page found by the crawler, or a public ATS board linked from the site (Greenhouse, Lever, Ashby, Workable public JSON). Dated by `datePosted` when present.
- **Newly opened** = Foursquare `date_created`, OSM `start_date`/`opening_date`, or first seen in a scheduled re-run. **New domain** = RDAP registration date (public, free) under 12 months.
- **Website changed / closed** = weekly re-crawl of leads in the pipeline (shortlist, contacted, replied) comparing a fingerprint (title, tech, audit issues, contacts, hiring); "permanently closed" from Maps/OSM tags. In-app notification, never an email.
- **Review mining** is limited to public structured data (`Review`/`AggregateRating` JSON-LD on the business's own site) and the Maps rating we already have; Google hides review lists from logged-out visitors and we do not dig them out.
- **Multi-language** matching shipped in §33; Phase 4 only adds signal keywords (careers/jobs words) in the same languages.
- **MCP server:** Laravel, Streamable HTTP, Sanctum personal access token with abilities; read tools first (list searches, find leads, lead detail, pipeline summary), one write tool (start a search) behind `searches.run`.
- **Meta Ad Library / IG Business Discovery:** only after the user finishes Meta developer setup (spec §2.2 #4). Until then: not built (no empty interfaces).

## Gate (spec §19)

1. A yield + precision report per signal connector: share of leads with the signal, and precision on a hand-checked sample (≥ 90 % of sampled signals are true and correctly dated).
2. MCP: a chat assistant connected to the LeadForge MCP server answers a real question about the user's leads ("best 10 uniform shops in Lahore with email") with correct data.

---

### Task 1: Signals foundation + Timing score
- [x] Migration `business_signals`; worker `signals.record()`; Timing from signals with age decay and undated cap; evidence in score reasons; `LeadResource.signals`; `has_signal`/`signal` lead filter; drawer "Signals" section; contract; tests.

### Task 2: Hiring signals
- [x] Extractor: JobPosting JSON-LD, careers/jobs pages (multilingual words), ATS board links → public ATS JSON (Greenhouse/Lever/Ashby/Workable) with job count + newest date; runs inside `enrich.site`; tests with fixtures.

### Task 3: Newly opened + new domain
- [x] FSQ `date_created` (extracts re-downloaded with the column), OSM `start_date`/`opening_date`, scheduled-run first-seen → `new_listing`; RDAP lookup (rdap.org → registry, cached 180 days in `domain_registrations`) → `new_domain`; tests.

### Task 4: Public review signals
- [x] `Review`/`AggregateRating` JSON-LD on own site (rating normalised to 5, count, newest review date) → `reviews` signal (evidence; not Timing); the published count fills Size only when no independent source has a count; replaced on every crawl; tests. Live sample: 1 of 12 Austin sites publishes it.

### Task 5: Change monitoring
- [x] Site fingerprint stored per crawl; weekly re-check of pipeline leads as unlinked `enrich.site` jobs (worker loop, 5/min, lowest priority); diff → `site_changed` signal (rebuilt, retitled, new contacts, fixed problems, offline after two failures, back online) + bell notification that opens the lead. `closed` is not claimed: no source here states it reliably.

### Task 6: LeadForge Index — Common Crawl discovery + Shopify footprint
- [x] Connector `commoncrawl`: latest crawl's columnar index, file row-group SURT ranges mapped once per crawl (~27 s, `data/cc`), a country TLD reads only its row groups (US/.com not supported: ~45% of the index); ≤30 candidate domains (niche word in the domain first, simple stems); `cc.site` crawls each and adds it only when its map location (+1 km), structured address or landline area code places it in the searched place (country name excluded); names from structured data / og:site_name / non-generic title / domain; source toggle; 1 GB read guard. Shopify footprint = `platform` lead filter on detected tech + chip. Live (Karachi furniture): 30 candidates → 4 Karachi businesses (city-level, not mapped).

### Task 7: Registry plugins
- [x] `Registry` interface + Companies House (UK, user's free key, flag) for legal name, status, SIC, incorporation date (`new_company` signal); off without a key.
  - `connectors/registry` (Registry protocol, `for_country`); Companies House client (Basic auth, ≥0.55 s between calls, 429 → defer 5 min, 401/403 → search note); match = same name without legal suffixes + registered office at the lead's postcode / district / town; ties never match; a dissolved company never matches, but one with the same name at the exact postcode (and no live one) marks the lead `dissolved` + `closed` signal ("listing may be out of date"); `business_registrations` (kept 90 days, moved on merge, restored on unmerge); `new_company` ≤ 365 days; drawer "Company registry" card; worker notes (Common Crawl, registry) shown on the search page.
  - Live: Leeds florists (21) → 0 matched (market stalls/sole traders; same-name companies in London/Warrington rejected), 1 dissolved 4 days earlier (Gt Flowers Limited, exact postcode). Manchester accountants (125) → 30 matched (18 same postcode, 3 district, 9 town; all checked by hand, none wrong), 5 dissolved. No new_company in either (none incorporated in the last year).
  - Found on the way: Foursquare files florists as "Flower Store", so "florist" found 1 of 25 → preset synonyms now match Foursquare categories (whole phrases, never names).

### Task 8: MCP server
- [x] Laravel MCP server (Streamable HTTP) with token auth + abilities; tools: list_searches, find_leads, get_lead, pipeline_summary, start_search; workspace-scoped, gated; Settings page to create/revoke the token with copy-paste setup for Claude Desktop/Code; tests; live chat query.
  - `laravel/mcp` (official, MIT) at `POST /mcp` (routes/ai.php). Sanctum tokens with abilities `mcp:read` / `mcp:write` and a `workspace_id` column: the request runs in the token's workspace (in memory, the browser's choice is untouched); `BindMcpToken` refuses sessions and other tokens, a user removed from the workspace gets 403; route gated `can:exports.run` (MCP reads everything, like an export). Tools are listed only when the role has the permission (and, for start_search, the token has mcp:write); hidden tools are not callable. REST API refuses every access token (`RejectAccessTokens`), so an AI token can never edit, delete or export.
  - start_search geocodes the place with the shared `Geocoder` (same chain as the area picker), refuses whole countries/regions, 10 per hour per user. find_leads works per search or across the workspace (`LeadQuery::forWorkspace`); pipeline_summary shares `PipelineQuery` with the Pipeline page.
  - Integrations → AI assistants: create (read / read + start searches), token shown once, copy-paste setup for Claude Code (`claude mcp add --transport http`) and Claude Desktop (`mcp-remote`), revoke with confirm.
  - Live: token made in the UI → initialize, tools/list (4 tools, start_search hidden), list_searches, find_leads (Manchester, deliverable email: 35), get_lead, find_leads signal=closed (6), pipeline_summary; last-used shown; revoked in the UI → 401. The chat question itself is part of the Task 10 gate.

### Task 9: Meta Ad Library + IG Business Discovery (only with the user's Meta app)
- [ ] Ask before building; behind flags. **Skipped by the user (2026-11-07): no Meta app yet; not built (no empty interfaces).**

### Task 10: Gate + docs + push
- [x] Live searches on new niches/cities; per-signal yield/precision report; MCP live question; record §35; push.
  - Result in spec §35: Gate 2 (MCP) pass; Gate 1 pass for Foursquare listings and Companies House, new_domain (83 %) and careers-page hiring (71 %) stay below 90 % and are evidence only. The gate found and fixed the Maps second-locale crash, hijacked-domain data, careers-page false positives, speed noise in change detection, Foursquare category synonyms and category text search.
