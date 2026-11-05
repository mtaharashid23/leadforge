# 02 - Social Connectors and Prospect Scoring (research)

Sources studied (shallow clones, read-only, nothing executed):

- `Panniantong/Agent-Reach` (Python CLI/skill, channel + backend dispatcher), cloned to `scratchpad/repos/agent-reach/`
- `Kappaemme-git/codex-first-customer-finder-skill` (LLM skill plus stdlib Python helpers), cloned to `scratchpad/repos/first-customer-finder/`

We port ideas only. No runtime dependency on either repo. Paths below are relative to each repo root.

---

## 1. Agent-Reach: how it is built

Agent-Reach is a thin router. Every platform is a `Channel` subclass declaring `actions`; each `Action` lists an ordered tuple of `(backend_label, method_name)`. The dispatcher (`agent_reach/runtime/dispatch.py`) validates params, tries backends in order, and falls back on retryable errors. Most non-trivial platforms (Reddit, X, Facebook, Instagram, LinkedIn, BOSS, Xiaohongshu) are served by **OpenCLI driving a dedicated Chrome profile in which the user has logged in** (`channels/_opencli_site.py`, `backends/opencli.py`). That is session/cookie scraping, which is outside LeadForge policy.

### Channel matrix

| Channel | Primary | Fallback | Endpoints / libs | Login or cookies | Rate-limit handling | Data returned | LeadForge verdict |
|---|---|---|---|---|---|---|---|
| Web read (`channels/web.py`) | Jina Reader `https://r.jina.ai/<url>` | Exa hosted MCP `web_fetch_exa` (`https://mcp.exa.ai/mcp`, JSON-RPC, no key) | urllib; 5 MB response cap; anti-bot-page detector `_is_antibot_page` | None | Exa 429 mapped to `RATE_LIMITED`; no retry on 429/403 | title, url, published, markdown text | Rebuild with own fetcher (httpx + trafilatura/readability), robots.txt aware. Do not call Jina/Exa at runtime |
| Web search | Exa `web_search_exa` | none | same MCP | None | Hosted free limit surfaced as RATE_LIMITED | title/url/author/published/highlights | Replace with self-hosted SearXNG or a Brave/Bing API key |
| Reddit (`channels/reddit.py`) | `public_web` first: site-scoped web search/read (`reddit.com/r/`) | OpenCLI browser actions search/read/subreddit | OpenCLI; no direct API use | Optional; docstring says a blocked anonymous JSON endpoint is not proof of login requirement | 10 s pacing between searches, 1 h cooldown on 429 | posts, top ~20 comments, author | Rebuild via official Reddit API (OAuth app-only token) or public `.rss`/`.json` at low volume. No login scraping |
| X/Twitter (`channels/twitter.py`) | `public_web` search (`x.com/`, `twitter.com/`) | OpenCLI in logged-in browser (search/profile/tweets/thread); level "experimental" | OpenCLI | Yes for browser path | same pacing/cooldown | tweets, profile | Too risky. Only the official (paid) X API would be acceptable. Skip in MVP |
| YouTube (`channels/youtube.py`) | yt-dlp (`--dump-json`, `ytsearchN:`, `--write-subs`) | Whisper transcription (Groq/OpenAI key) | yt-dlp subprocess | None; "sign in to confirm you're not a bot" mapped to `PLATFORM_BLOCKED` and request stops | 429 mapped to RATE_LIMITED | title, channel, date, description, view/like counts, subtitle text | Rebuild with YouTube Data API v3 (`search.list`, `videos.list`, `channels.list`, `commentThreads.list`) plus channel RSS `feeds/videos.xml?channel_id=`. Skip yt-dlp |
| GitHub (`channels/github.py`) | `gh api` | REST `https://api.github.com` (`/search/repositories`, `/repos/..`, `/readme`, `/issues/N/comments`) | token optional (`GH_TOKEN`) | None required | 60 req/h unauthenticated; 403 with `X-RateLimit-Remaining: 0` or `Retry-After` mapped to RATE_LIMITED | repo metadata, README (50k char cap), issue + 50 comments | Rebuild as-is with a token. Low risk. Good for "issue requesting a tool" signals |
| LinkedIn jobs (`channels/linkedin.py`) | `public_web` search scoped to `linkedin.com/jobs/view/` (regex `/jobs/view/(?:slug-)?(\d+)`) | OpenCLI `search` / `job-detail` in logged-in browser | OpenCLI | Optional; `li_at` cookie check yields NEED_LOGIN | search pacing 10 s | job title, company, JD text | Partial: public job pages as hiring-trigger signal via a search API; never log in; no profiles |
| Facebook (`channels/facebook.py`) | `public_web` search `facebook.com/` | OpenCLI search/profile | OpenCLI | Yes (experimental) | pacing | snippets, profile | Too risky. Skip |
| Instagram (`channels/instagram.py`) | none public | OpenCLI search users/profile/posts | OpenCLI | Yes (experimental) | pacing | profile, post captions | Too risky. Skip |
| V2EX, Bilibili, Xueqiu, BOSS, Xiaohongshu, Xiaoyuzhou | public JSON APIs and/or CLI tools | OpenCLI or native | various | mixed | mixed | threads, posts, jobs | Out of scope (regional). V2EX/Bilibili only illustrate the "public API then browser" ladder |

Evidence: `channels/*.py`, `runtime/public_web.py`, and the repo's own `skill/references/capabilities.md`, which states these are declared capabilities, not verified results, and that Reddit/X/Facebook/Instagram completeness is not guaranteed.

### Things we must NOT copy

- `backends/cloak.py` and `docs/cloakbrowser.md`: CloakBrowser is a stealth Chrome build for evading bot detection. Excluded.
- The OpenCLI logged-in-browser backend and `login_url`, `login_cookie`, `sync_login`, `legacy_state` (importing the user's existing cookies): authenticated scraping. Excluded.
- Hosted Jina/Exa as runtime dependencies (data leaves our box, third-party quotas). Reimplement locally.

### Patterns worth copying

1. **Channel/Action/Backend registry** (`channels/base.py`): `can_handle(url)`, `actions: tuple[Action]`, `Action.backends = ((label, method), ...)`, typed `Param`s, and a `live_test` fixture used by a health-check command. In LeadForge each source becomes a `Connector` with declared capabilities.
2. **Normalized item** (`runtime/result.py: make_item(title,url,author,published_at,text,raw)`): missing is `null`, upstream payload kept in `raw`. Becomes `source_docs`.
3. **Error taxonomy**: `NEED_SETUP, NEED_LOGIN, UPSTREAM_BROKEN, TIMEOUT, RATE_LIMITED, PLATFORM_BLOCKED, NOT_FOUND, BAD_INPUT`, with a final-codes set that stops fallback. `PLATFORM_BLOCKED` means stop, do not evade.
4. **Backend health memory** (`dispatch.py`): pause a failing backend (TIMEOUT 60 s, UPSTREAM_BROKEN 120 s, NEED_SETUP 60 s) and a per-channel cooldown of 3600 s after a confirmed RATE_LIMITED. Implement with Redis TTL keys.
5. **Pacing**: `BROWSER_SEARCH_INTERVAL = 10 s` per channel under a lock. Implement as a Redis token bucket per connector.
6. **Honest completeness metadata** (`runtime/public_web.py`): stamps `content_scope`, `access: public`, `completeness_verified: false`; `_readable()` rejects login walls, "just a moment", Cloudflare challenge pages. Copy the wall detector and provenance stamp.
7. **Deadline wrapper** (`_call_with_deadline`) and URL safety (`utils/url.py: normalize_public_http_url`; `tests/test_url_security.py`). Copy the SSRF guard.

### Rebuildable without login

| Source | Official/public route | Verdict |
|---|---|---|
| Company sites / general web | HTTP GET + robots.txt, sitemap, JSON-LD, contact page | Yes (core) |
| Web search | SearXNG self-hosted or paid search API | Yes |
| Reddit | Official API app-only OAuth (~100 queries/min/client) or `.rss`/`.json` | Yes, low volume, honest User-Agent |
| YouTube | Data API v3 (10k units/day default; `search.list` costs 100) + channel RSS | Yes |
| GitHub | REST/GraphQL with token (5k/h authenticated) | Yes |
| Hacker News | Firebase / Algolia public API (not in Agent-Reach; worth adding) | Yes |
| Job pages | `JobPosting` JSON-LD, public ATS feeds (Greenhouse/Lever/Ashby JSON) | Yes, as hiring-timing signal |
| Reviews / maps | Official APIs only | Maybe, per API terms |
| LinkedIn | Public `/jobs/view/` pages reached via search results only; no profiles/companies | Minimal |
| X, Facebook, Instagram | Login-gated, hostile to scraping | No |

---

## 2. first-customer-finder: extracted model

Files: `first-customer-finder/SKILL.md`, `references/research-framework.md`, `references/feedback-and-history.md`, `references/report-artifact.md`, `scripts/prospect_data.py` (validation, scoring, ID, state, filtering), `scripts/prospect_history.py` (feedback CLI). Query generation and judging are done by the host LLM; the Python only validates and persists.

### 2.1 Scoring model (exact)

Source: `references/research-framework.md`; implemented in `scripts/prospect_data.py` (`WEIGHTS`, `normalize_report`).

| Dimension | Weight | Rubric (from source) |
|---|---|---|
| pain_strength | 25 | directness, severity, repetition, and cost of the stated problem |
| product_fit | 25 | how directly the startup solves the evidenced job |
| timing | 20 | freshness and presence of a current trigger |
| reachability | 15 | a natural, relevant public or professional contact path exists |
| evidence_quality | 15 | specificity, source reliability, confidence the signal belongs to the prospect |

Each dimension is 0-5 (finite number, bools rejected). `score = round(sum(dim/5 * weight))`, range 0-100.

| Score | Meaning |
|---|---|
| 80-100 | strong first-customer candidate |
| 65-79 | promising, validate quickly |
| 50-64 | plausible but missing a material signal |
| < 50 | not in primary shortlist (validator raises) |

Hard caps in code: undated signal means `timing <= 2`; `contact_route.status == not_found` means `reachability <= 1`; a verified route needs `url`, `source_url`, `label`, `checked_at`; the opener must contain the CTA verbatim; `checked_at` (when we opened the page) is separate from `signal_date`, with `signal_date <= checked_at <= generated_at`. Only `evidence_status == "verified"` (original page actually opened, not a snippet) enters the shortlist. Counter-evidence (already solved, author is selling, wrong buyer) overrides a high score; that is a prose rule in SKILL.md step 4, not code.

### 2.2 Signal taxonomy

Query buckets (`research-framework.md`): (1) explicit demand ("looking for", "alternative to"), (2) pain ("takes hours", "manual"), (3) workaround (spreadsheets, copy-paste, VAs), (4) switching (cancellation, migration, competitor frustration), (5) timing (launch, hiring, expansion, regulation, integration).

Stages (validated enum `stage`): **High intent** (requesting/switching), **Problem aware** (describes pain), **Trigger present** (business event). "Potential fit" (ICP match, no evidence) stays out of the shortlist and goes into `limits`.

Other fields: `source_type` (free text), `role_basis` observed|inferred, `suggested_channel`, `caution` (likely objection), `additional_sources[]`.

### 2.3 Prospect ID and dedupe

`prospect_id = "p_" + sha256(canonical_url(entity_url))[:14]`. `canonical_url`: force https, lowercase host, strip `www.`, alias `twitter.com`/`mobile.*` to `x.com`, drop default ports and fragment, strip trailing slash, remove `utm_*`/`fbclid`/`gclid`, sort query params. `entity_url` must be the company homepage or the specific profile, never a shared platform host. A duplicate ID within a run raises "consolidate its signals into one prospect". Names are never used to merge. Cross-run dedupe is the same ID looked up in `state.prospects`. Report ranks (P1, P2) are display-only.

### 2.4 State and feedback loop

File: `outputs/first-customer-finder/<product-slug>/state.json` (one per product; a different `project_key` is rejected; demo and real data cannot share). Writes use an exclusive lock file plus tempfile and `os.replace`. Shape: `{schema_version, project_key, demo, profile:{prefer[],avoid[]}, prospects:{id:{id, first_seen, last_seen, status, feedback, feedback_reason, feedback_at, status_updated_at, latest:{snapshot}}}, updated_at}`. Each run's report and analysis JSON go in a dated run folder.

| Item | Values |
|---|---|
| feedback | `keep`, `maybe`, `reject` (reason mandatory) |
| status (outcome) | `new`, `contacted`, `replied`, `not_interested`, `customer` (set only by the user; drafting is never "contacted") |

`prepare_history()` filter order: feedback `reject` excluded; status other than `new` excluded; already seen with `--new-only` excluded; otherwise included, labeled "New discovery" or "Previously seen", `latest` snapshot overwritten. `keep` does not reset status. When anything is filtered out, the verdict, patterns and outreach plan are discarded as stale.

**How feedback changes future searches:** deliberately shallow. Rejected/contacted entities are excluded mechanically. Per-prospect reasons are not generalized automatically. Only an explicit user preference becomes `profile.prefer/avoid` strings (full-list replace semantics), which the LLM reads before the next search and states back as "what changed". The source says "learning" means a visible local preference update, not model training. Section 4.4 improves on this.

---

## 3. build-your-own-x (codecrafters-io), relevant categories

Not cloned. Relevant: **Web crawler** (frontier queue, politeness delay, robots.txt, URL canonicalization, fingerprint dedupe); **Search engine / TF-IDF / BM25** (inverted index and ranking; maps to our keyword ranking plus `pg_trgm` and Postgres FTS); **Bot** (scheduled pollers, rate limiting, worker loops). Marginal: Database (index intuition). Skip emulators, 3D, games.

---

## 4. Design for LeadForge

### 4.1 Connector abstraction (Python workers)

```python
@dataclass(frozen=True)
class Capability:             # one per (connector, action)
    name: str                 # "search" | "read" | "jobs" | "profile"
    params: tuple[Param, ...]
    backends: tuple[str, ...] # ordered, e.g. ("reddit_api", "reddit_rss", "web_search")
    access: Literal["official_api", "public_page", "feed"]  # no "logged_in" value exists

class Connector(Protocol):
    name: str
    def can_handle(self, url: str) -> bool: ...
    def run(self, cap: str, params: dict, ctx: Ctx) -> list[SourceDoc]: ...
```

`SourceDoc` mirrors `make_item`: `(connector, external_id, url, title, author_handle, published_at, text, raw jsonb, access, completeness_verified, fetched_at)`. A `run_action()` loop tries backends in order, classifies errors with the taxonomy above (plus `ROBOTS_DISALLOWED`), stops on `PLATFORM_BLOCKED`/`NEED_LOGIN` (never evade), and records health in Redis: `health:{connector}:{cap}:{backend}` TTL 60-120 s; `cooldown:{connector}` TTL 3600 s on 429. Rate limit via a Redis token bucket per connector (Reddit about 1 req/s, YouTube by quota-unit budget, GitHub by `X-RateLimit-Remaining`). All outbound URLs pass an SSRF guard (public IPs only, http/https, 5 MB cap, timeout).

MVP connectors: `web` (own fetch + robots + JSON-LD), `search` (SearXNG/API), `reddit`, `youtube`, `github`, `hn`, `jobs` (ATS JSON + JobPosting JSON-LD). Deferred or never: X, Facebook, Instagram, LinkedIn profiles.

### 4.2 Postgres schema (PG16, pg_trgm)

```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE products (               -- one ICP brief per search project
  id bigserial PRIMARY KEY, workspace_id bigint NOT NULL,
  project_key text NOT NULL, name text, brief jsonb NOT NULL,
  UNIQUE (workspace_id, project_key));

CREATE TABLE entities (               -- deduped companies / profiles
  id text PRIMARY KEY,                -- 'p_' || left(sha256(canonical_url),14)
  product_id bigint REFERENCES products, canonical_url text NOT NULL,
  display_name text, domain text,
  first_seen timestamptz DEFAULT now(), last_seen timestamptz,
  status text NOT NULL DEFAULT 'new'
    CHECK (status IN ('new','contacted','replied','not_interested','customer')),
  status_updated_at timestamptz,
  UNIQUE (product_id, canonical_url));
CREATE INDEX entities_name_trgm   ON entities USING gin (display_name gin_trgm_ops);
CREATE INDEX entities_domain_trgm ON entities USING gin (domain gin_trgm_ops);

CREATE TABLE source_docs (            -- raw normalized fetches
  id bigserial PRIMARY KEY, connector text, external_id text, url text NOT NULL,
  title text, author_handle text, published_at timestamptz, text text, raw jsonb,
  access text, completeness_verified bool DEFAULT false,
  fetched_at timestamptz DEFAULT now(), content_hash bytea,
  UNIQUE (connector, external_id));
CREATE INDEX source_docs_fts ON source_docs
  USING gin (to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(text,'')));

CREATE TABLE signals (                -- evidence ledger
  id bigserial PRIMARY KEY, entity_id text REFERENCES entities,
  source_doc_id bigint REFERENCES source_docs,
  bucket text CHECK (bucket IN ('explicit_demand','pain','workaround','switching','timing')),
  stage  text CHECK (stage IN ('high_intent','problem_aware','trigger_present')),
  excerpt text, signal_date date, checked_at date NOT NULL,
  evidence_status text CHECK (evidence_status IN ('verified','snippet_only','unavailable')),
  author_attribution text, counter_evidence text, role_hint text, role_basis text);

CREATE TABLE contact_routes (
  id bigserial PRIMARY KEY, entity_id text REFERENCES entities,
  status text CHECK (status IN ('verified','not_found')),
  kind text, url text, source_url text, note text, checked_at date);

CREATE TABLE scores (                 -- immutable score history
  id bigserial PRIMARY KEY, entity_id text REFERENCES entities, run_id bigint,
  model_version text, pain numeric(2,1), fit numeric(2,1), timing numeric(2,1),
  reach numeric(2,1), evidence numeric(2,1), base_score smallint,
  adjusted_score numeric(5,2), caps_applied text[], created_at timestamptz DEFAULT now());

CREATE TABLE feedback (
  id bigserial PRIMARY KEY, entity_id text REFERENCES entities, user_id bigint,
  verdict text CHECK (verdict IN ('keep','maybe','reject')),
  reason text NOT NULL, reason_tags text[], created_at timestamptz DEFAULT now());

CREATE TABLE search_profile (         -- explicit preferences, versioned
  product_id bigint, version int, prefer text[], avoid text[],
  learned jsonb, created_at timestamptz DEFAULT now(),
  PRIMARY KEY (product_id, version));

CREATE TABLE search_runs (
  id bigserial PRIMARY KEY, product_id bigint, mode text, new_only bool,
  queries jsonb, excluded jsonb, started_at timestamptz, finished_at timestamptz);
```

Dedupe flow: port `canonical_url()` verbatim (add eTLD+1 normalization for company homepages) and upsert `entities`. If there is no exact hit, a fuzzy check (`similarity(display_name, :n) > 0.6 OR domain = :d`) yields a merge suggestion for human review, never an automatic merge (matches the source's "never merge by name").

### 4.3 Scoring function (pseudocode)

```python
W = dict(pain=25, fit=25, timing=20, reach=15, evidence=15)    # inputs 0..5

def score(p, today):
    d = p.dims
    if p.evidence_status != "verified": return Rejected("unverified")
    if p.counter_evidence:              return Rejected("contradicted")   # overrides numbers
    if p.signal_date is None:           d.timing = min(d.timing, 2)
    else:
        age = (today - p.signal_date).days
        d.timing = min(d.timing, 5 if age <= 14 else 4 if age <= 45 else 3 if age <= 120 else 1)
    if p.route.status != "verified":    d.reach = min(d.reach, 1)
    base = round(sum(d[k] / 5 * W[k] for k in W))
    adj  = clamp(base + learned_adjustment(p), 0, 100)             # section 4.4, bounded +/-10
    return Result(base, adj, tier(base))      # >=80 strong, >=65 promising, >=50 plausible, else drop
```

Store `model_version` and `caps_applied` for reproducibility. Compute pain/fit/evidence by rules where possible (bucket keyword hits, stage, source-reliability table, trigram/embedding similarity to the ICP brief) and use an LLM judge only for pain and fit, with the source rubric text as the prompt.

### 4.4 Feedback learning (beyond the source's manual profile)

1. **Hard filters (as source):** `reject` or status other than `new` excluded from shortlists; `new_only` excludes seen entities.
2. **Tagged reasons:** on reject, offer chips (too large, wrong industry, wrong geography, selling not buying, already solved) stored in `feedback.reason_tags`.
3. **Soft learning:** per product, for each feature (industry, size band, geography, source type, bucket, stage, role) compute smoothed log-odds `w_f = log((keep + 1 + 0.5*maybe) / (reject + 1))`. `learned_adjustment = clamp(sum(w_f over p's features), -10, +10)`, persisted in `search_profile.learned`. Activate only after about 5 feedback rows.
4. **Query steering:** tag counts and weights feed query generation: boost source types and buckets with positive weight, append negative keywords from `avoid`. Show a "what changed" diff before the next run (the source's transparency rule) and store it in `search_runs.queries`.
5. **No silent generalization:** one rejection never becomes an industry rule; suggest it and let the user confirm.
6. **Outcome calibration (later):** once users mark `replied`/`customer`, fit a logistic regression on the five dimensions and offer a re-weighted `model_version` as an opt-in.

### 4.5 Guardrails to encode

Public sources only; no login, cookies, or stealth browsers; honor robots.txt and `Retry-After`; stop on `PLATFORM_BLOCKED`; no personal email/phone discovery and no sensitive-trait inference; a contact route is a verified public URL or `not_found` (never guessed); drafts are never sent automatically; `checked_at` and `signal_date` stay distinct; every shortlisted lead links at least one inspected, dated source.
