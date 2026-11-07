# LeadForge — status and open items

Last updated: 2026-11-07, end of Phase 4 (pushed, CI green: 103 Laravel + 274 worker tests).
Read this first when picking the project up again (on any machine). Setup on a new PC: [HOME-PC-SETUP.md](HOME-PC-SETUP.md).

## Where the project stands

| Phase | Status | Gate result |
|---|---|---|
| 0 Foundations | done | (no separate gate section; CI + live job) |
| 1 Maps + OSM + crawl | done | spec §31 |
| 2 Contactable + coverage | done | spec §32 |
| 3 Intelligence (profiles, AI, scoring, feedback, pipeline, schedules, exports) | done | spec §34 (top-tier keep rate passes at 95 % confidence) |
| 4 Signals (hiring, new listing, new domain, reviews, watch, Common Crawl, Companies House, MCP) | done except Task 9 | spec §35 |

Plans per phase: `docs/superpowers/plans/`. The design is `docs/LEADFORGE-ARCHITECTURE.md`.

## Open items

### Skipped on purpose
- **Phase 4 Task 9, Meta Ad Library + Instagram Business Discovery.** Needs the user's own Meta developer app. Not built (no empty interfaces). Build only after the user has the app; behind a flag.

### Signals below the 90 % precision bar (spec §35)
- **new_domain** (RDAP registration < 1 year): 15/18 true (83 %). Misses: lapsed domains bought by others, "brand revival" mockups, aggregators, all of which copy the business name (and sometimes the phone). Shown as evidence only; it is **not** in `signals.TIMING_KINDS`, so it never moves a score.
- **hiring from a careers page** (undated): 10/14 true (71 %). Misses: job lists that have not changed for years, role-category cards. Undated, so it never scored. Ideas: use page `Last-Modified` / sitemap `lastmod`, compare with an older crawl, Wayback first-seen date.

### Not measured yet (no live examples so far)
- hiring from JobPosting JSON-LD and public ATS boards (Greenhouse, Lever, Ashby, Workable): dated, does score.
- site_changed from the weekly watch of pipeline leads: does score.
Measure both on the next live searches where they appear (independent check of evidence, like §35).

### For the user (outside the code)
- **Rotate the Gemini API key** (it was pasted in chat once). New key goes in `.env` as `GEMINI_API_KEY`.
- **Change the Google Sheets Apps Script `SHARED_KEY`** and paste the new web-app URL (with `?key=`) in LeadForge → Integrations.
- **Ask a real question in Claude Desktop through the LeadForge MCP server** (Integrations → AI assistants → create token → copy the Claude Desktop snippet). The §35 MCP check used an agent as the MCP client; this is the real proof.
- Optional: label some leads yourself (Keep / Maybe / Reject) so the learned score follows your taste (the labels so far are agents').
- Optional: live tests of the webhook / HubSpot / Pipedrive / Instantly integrations with your own accounts.

### Infrastructure notes
- **Local AI (Ollama, qwen3:4b) goes on the home PC**, not the work machine. Steps in HOME-PC-SETUP.md.
- **OpenStreetMap for the UK** uses the public Overpass mirrors (our own Overpass has Pakistan + GCC only). The public mirrors timed out during the Phase 4 gate. Adding `europe/great-britain` to our Overpass is a large download (ask first): `php artisan leadforge:osm-regions add europe/great-britain`.
- **Common Crawl** discovery does not support the US (.com is ~45 % of the index); other country TLDs work.
- **Companies House** (UK) runs only when `COMPANIES_HOUSE_API_KEY` is set (free key from developer.company-information.service.gov.uk).

## Ideas for Phase 5 (not planned yet)
- Raise new_domain / careers-page precision (above), then let them score again.
- UK Overpass region; more Foursquare countries on demand.
- Meta signals (Task 9) once the Meta app exists.
- Brave Search connector (paid, behind a flag) from spec §19 if wanted.
