# 07 — Findings from EvanLi/Github-Ranking (2026-11-06)

## What the repo is

Not a tool — an auto-generated **ranking of the most-starred / most-forked GitHub repositories**, overall and per language (top 100 × 36 categories). A small Python script (`source/process.py`, `source/common.py`) queries the **GitHub GraphQL API** (`search(query:"language:X stars:>0 sort:stars", first:50)`, 2 pages, cursor pagination, 2 s pause, 5 retries; personal access token; 5,000 points/hour) and writes Markdown tables plus a daily CSV (`Data/github-ranking-YYYY-MM-DD.csv`, 3,600 rows → 3,448 unique repos on 2026-11-05). MIT licence.

**Use for LeadForge:** a curated map of the best open-source building blocks. We filtered the latest CSV by topic. Below is every entry relevant to LeadForge, with a decision. Licences are from our knowledge — **verify before adopting anything** (our rule: no GPL/AGPL code in the core).

## Pattern worth reusing

- **GitHub GraphQL search with cursor paging + polite pauses** — the same shape fits a future `github` connector (find orgs/companies by language/topic for dev-tool niches; free token, 5,000 points/h). Already listed as rebuildable in research/02.

## Relevant projects and decisions

### Scraping / crawling (our Maps engine + site crawler are our own)

| Project | ★ | Licence | Relevance | Decision |
|---|---|---|---|---|
| microsoft/playwright | 99k | Apache-2.0 | Our Maps engine already uses it | **In use** |
| D4Vinci/Scrapling | 97k | BSD-3 | Adaptive selectors that re-find elements after layout changes | **Study idea** for parser resilience; skip its stealth/anti-bot features (our never-evade rule) |
| unclecode/crawl4ai | 87k | Apache-2.0 | HTML → clean Markdown for LLMs | **Phase 3 idea**: Markdown extraction of crawled pages for AI fit/pain classification (we keep our own crawler) |
| scrapy/scrapy | 65k | BSD-3 | Mature crawl framework | Not needed now; our crawler is small and purpose-built |
| firecrawl/firecrawl | 199k | AGPL-3.0 | Hosted/self-host crawl API | **Avoid** (AGPL, and it is a third-party service) |
| browser-use, agent-browser, obscura | — | various | AI browser agents / "stealth" browsers | **Avoid** (stealth = evasion; not needed) |
| NanmiCoder/MediaCrawler | 70k | — | Logged-in social scraping (CN platforms) | **Avoid** (ToS, logged-in scraping) |

### Local / free AI (matches research/06 gateway design)

| Project | Licence | Decision |
|---|---|---|
| ollama/ollama, ggml-org/llama.cpp | MIT | **Phase 3**: local fallback model behind the LLM gateway |
| BerriAI/litellm | MIT (core) | **Phase 3 option**: one OpenAI-compatible gateway in front of Groq/Gemini/local, with retries and per-provider limits — or keep our small gateway |
| tashfeenahmed/freellmapi, cheaper-inference/OmniRoute | MIT (stated) | **Caution**: aggregate many "free" provider tiers; ToS/stability risk. Read-only inspiration for provider lists |

### Data, search, analytics

| Project | Licence | Decision |
|---|---|---|
| duckdb/duckdb | MIT | **Phase 2**: query Foursquare OS Places parquet and Common Crawl columnar index (already in plan §4, §26) |
| pola-rs/polars | MIT | Optional for bulk CSV/parquet cleaning in workers |
| meilisearch/meilisearch | MIT | **Later**: instant fuzzy search across 100k+ leads if Postgres FTS gets slow |
| typesense | GPL-3.0 | Avoid (licence) |
| qdrant / chroma | Apache-2.0 | Not needed — pgvector covers embeddings (research/06) |
| ClickHouse / metabase | Apache / AGPL | Not needed |

### Workflow, CRM, outreach (export targets, not dependencies)

| Project | Licence | Decision |
|---|---|---|
| n8n-io/n8n | Sustainable Use (fair-code) | **Export target**: our webhook export lets users push leads into their own n8n |
| krayin/laravel-crm | MIT | **Study** its Laravel + Vue lead/pipeline UX for our Phase 3 kanban; possible export target |
| twentyhq/twenty | AGPL-3.0 | Export target only (API), never embed |
| mautic/mautic | GPL-3.0 | Export target only |
| postalserver/postal, docker-mailserver | MIT | **Phase 4+ only** if we ever send email ourselves — deliverability/IP reputation is the hard part (plan §0) |
| egulias/EmailValidator | MIT | Not needed (our verifier is in Python: `email-validator` + own SMTP stage) |

### Ops / monitoring / MCP

| Project | Licence | Decision |
|---|---|---|
| louislam/uptime-kuma | MIT | **Phase 2 (ops)**: self-hosted uptime checks for app, worker heartbeat, Maps canary, Overpass |
| grafana + prometheus | AGPL / Apache | Later, if we need metrics dashboards |
| modelcontextprotocol/servers | MIT | **Phase 4**: reference implementations for our LeadForge MCP server (with gods-eye-view's loopback/Origin checks, plan §29.1) |
| koala73/worldmonitor | (check) | "Global intelligence dashboard" like gods-eye-view — possible map/HUD inspiration only |

### UI (we stay on Vue 3 + PrimeVue + Tailwind)

- TanStack Query (MIT) — optional for request caching/dedup in the SPA later; not needed yet.
- daisyUI, vue-element-admin, filament, livewire — **not needed** (PrimeVue + our Forge design system).

## What we did NOT find

No open-source **lead-finding** engine in the top lists, no email-finder/verifier, no Maps business scraper (gosom is below the per-language top 100) — confirming LeadForge's own engines are the differentiator.
