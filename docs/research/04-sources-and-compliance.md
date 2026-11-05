# LeadForge: Lead Sources, Search Layer and Outreach Compliance

Date: 2026-11-06. Scope: public business data only; no logged-in scraping, no personal profiles, no CAPTCHA or anti-bot bypass.

**Verification note.** Items marked **[V]** were confirmed this session against an official page or a result quoting it. Items marked **[S]** come from secondary sources, or from prior knowledge, and must be re-checked on the vendor page before we commit money or code. Pricing moves often. This is engineering research, not legal advice; have counsel review section 5 before launch.

---

## 1. Own search layer (no SearXNG / Serper)

### 1.1 State of the official web-search APIs, November 2026

| Option | Status | Notes |
|---|---|---|
| **Bing Web Search API** | **Dead.** Retired 11 Aug 2025, no new signups [V]. [MS lifecycle notice](https://learn.microsoft.com/en-sg/lifecycle/announcements/bing-search-api-retirement) | Successor "Grounding with Bing" returns LLM answers, not raw results, and is reported at about $35 per 1k [S]. Not usable as a lead-discovery SERP. |
| **Google Programmable Search JSON API** | **Closed to new customers; shutdown 1 Jan 2027** [V via Google API overview as quoted in search results]. [Overview](https://developers.google.com/custom-search/v1/overview) | Engines created after 20 Jan 2026 cannot use "search the entire web" [S]. Do not build on it. |
| **Brave Search API** | **Live, own index.** About $5 per 1k requests, $5 monthly credit, 50 req/s [S; sources disagree whether a free plan exists]. [Brave API](https://brave.com/search/api/) | Check whether storing results is allowed on our plan (see 1.4). Also has a Place Search endpoint at about $5 per 1k [S]. |
| **Mojeek API** | Live, independent crawler. Smaller index, usage-priced [S]. [Mojeek API](https://www.mojeek.com/services/api/) | Good secondary engine; lower recall for local SMBs. |
| **DuckDuckGo HTML endpoint** | No official API; html.duckduckgo.com is a consumer UI. [DDG ToS](https://duckduckgo.com/terms) | Automated use is a ToS problem and is bot-blocked quickly. **Do not use.** |
| **Google / Bing SERP scraping** | Prohibited by ToS and protected by anti-bot measures. | Excluded by our own rules. |

The workable paid options are **Brave** plus **Mojeek**. Cost is small because search is only the third discovery layer.

### 1.2 Common Crawl as a self-hosted discovery source

- Monthly crawls of billions of pages, free on S3 (`s3://commoncrawl`) and over HTTPS. [Get started](https://commoncrawl.org/get-started); terms at [commoncrawl.org/terms-of-use](https://commoncrawl.org/terms-of-use). Page content remains the copyright of its owners, so store only extracted facts (domain, business name, public contact fields), not page copies.
- **CDX index** (`index.commoncrawl.org`): query by URL, domain or prefix. Good for "all domains under `.co.uk`" or "all `*/contact` URLs". No keyword or location search.
- **Columnar index** (Parquet, queryable with DuckDB or Athena): columns include `url_host_tld`, `url_host_registered_domain`, `content_languages`, `fetch_status`. Right tool for bulk domain lists by TLD and language. [Columnar index](https://commoncrawl.org/blog/index-to-warc-files-and-urls-in-columnar-format)
- **Keyword and location discovery** needs WET/WAT text files: stream a crawl segment, filter by niche keywords and place names, emit candidate domains. A batch job of roughly a day of CPU per crawl and a few hundred GB of transfer. Coverage is partial and weak on new sites: a recall booster, not a source of truth.
- Run self-hosted in the Python workers: DuckDB over Parquet plus `warcio` for WET.

### 1.3 Footprint queries (site:facebook.com etc.)

Footprint queries (`site:facebook.com "plumber" "Leeds"`, `site:*.myshopify.com`) are legitimate when run through a search API we are a customer of. Rules:

1. Keep only the URL, title and snippet the API returns.
2. Do **not** fetch facebook.com, instagram.com or linkedin.com pages; their robots.txt and ToS forbid automated access. Use the footprint purely as a pointer to a business name, then find the business's own website.
3. Many results include the business website directly, so one footprint query often yields a domain.

### 1.4 Recommended layers and cost

| Layer | Source | Purpose | Cost |
|---|---|---|---|
| 0 | OSM (self-hosted Overpass) | Base POI map by tag and area | Server only |
| 1 | Government registries | Legal entities, addresses | Free to low |
| 2 | Common Crawl (columnar + WET) | Domain recall by TLD, keyword, place | Compute only |
| 3 | Brave + Mojeek | Gap filling, footprint queries | About $5 per 1k |
| 4 | Own focused crawler | Enrich each domain: contact page, schema.org, sitemap | Server only |
| 5 | Google Places (New), on demand | Fallback for low-coverage grid cells | About $32 to $35 per 1k |

Rough cost for one niche in one city: about 500 Brave queries (about $2.50) plus the server. Verify Brave's caching terms before storing snippets; if not allowed, keep only the derived domain and a source tag.

---

## 2. Meta

- **Current Graph API version:** v26.0, released 29 Jul 2026; v25.0 released 18 Feb 2026 [V per changelog results]. [Changelog](https://developers.facebook.com/docs/graph-api/changelog/versions/). A version is usable about two years after its successor ships. Pin the version in config and review the changelog quarterly.
- **Pages data.** The old open Pages Search is gone. Reading public Page fields (name, category, location, phone, website) for pages we do not manage needs the **Page Public Metadata Access** feature via App Review and business verification [S]. [Docs](https://developers.facebook.com/docs/features-reference/page-public-metadata-access). Approval is slow and uncertain: stretch goal, not an MVP dependency.
- **Instagram Business Discovery.** The `business_discovery` field on our own IG professional account looks up **other professional accounts** by username. Returns `username`, `name`, `biography`, `website`, `followers_count`, `media_count`, `profile_picture_url`, recent media; never private or personal accounts. Needs an IG Business account linked to a Facebook Page plus App Review. Subject to Graph API app-level rate limits (about 200 calls per hour per user, scaling with users) [S]. [Docs](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery). Use it to enrich a username we already know, not for discovery.
- **Ad Library API (`ads_archive`)** [S]. [Docs](https://www.facebook.com/ads/library/api/).
  - Political and issue ads: returned for most countries.
  - **Commercial ads**: only EU and UK (DSA and UK transparency), with delivery data such as EU reach.
  - Fields: `page_id`, `page_name`, `ad_creative_bodies`, `ad_delivery_start_time`, `publisher_platforms`, `languages`, `ad_snapshot_url`.
  - Access: Facebook account with **identity confirmation** (facebook.com/id), then an app, then a token.
  - Rate limits are dynamic and cost-based; use small pages and back off on errors 613 and 17.
  - Value: "spends on ads" is a strong lead signal and the page name leads to the site. EU/UK targets only.
- **Risk:** medium. Official APIs but approval-gated. Never scrape facebook.com.

---

## 3. Other official and public sources

- **OpenStreetMap Overpass.** Query by tag and area (`shop=hairdresser` in an area). Public instances are fair-use only (about 10,000 queries and 1 GB per day on the main one), so we **self-host**. [Policy](https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances), [install](https://wiki.openstreetmap.org/wiki/Overpass_API/Installation). Load a country extract from [Geofabrik](https://download.geofabrik.de/) (a few GB to tens of GB). License is **ODbL**: attribution required, and a publicly shared derived database must stay ODbL. Keep an OSM flag on each record. Fields: name, address, phone, website, hours; excellent for shops and restaurants, patchy for service firms.
- **Foursquare.** Open dataset **FSQ OS Places** (Apache-2.0, Parquet on S3) [S, [docs](https://docs.foursquare.com/data-products/docs/fsq-os-places)] is a free second base layer via DuckDB. The paid Places API is about $15 CPM after a free band [S; sources disagree on the band].
- **Yelp.** Places API (formerly Fusion) is paid since 2024; plans from about $229 per month [S, sources conflict]. Terms restrict caching and require attribution. Skip for MVP.
- **Google Places API (New).** Text Search Pro about $32 per 1k, Enterprise about $35 per 1k, small free caps per SKU; the flat $200 credit is gone [S]. [Pricing](https://developers.google.com/maps/billing-and-pricing/pricing). Terms forbid storing most content beyond `place_id`. On-demand fallback only.
- **Registries.**
  - **UK Companies House API:** free, key required, about 600 requests per 5 minutes [S]; free bulk company download. [Docs](https://developer.company-information.service.gov.uk/). Open Government Licence. Gives name, number, address, SIC, status, type. Do not harvest officers (personal data).
  - **US:** no federal registry. State Secretary of State sites vary; some publish bulk files, others bar scraping. [OpenCorporates](https://opencorporates.com/) API is free only for public-benefit use. Go state by state, starting with states that publish bulk data.
  - **EU:** [BRIS](https://e-justice.europa.eu/489/EN/business_registers__search_for_a_company_in_the_eu) is search-only; prefer national open APIs (France SIRENE is open; Germany's Handelsregister is restricted).
  - **Pakistan SECP:** no open bulk API; eServices search is per-record and partly paid. Manual lookup or skip; lean on OSM and web search.
- **Shopify / Etsy / store discovery.** `*.myshopify.com` footprints via Common Crawl or Brave; read a store's public pages only where robots.txt permits. Etsy Open API needs a key and approval; [terms](https://www.etsy.com/legal/api) limit use. BuiltWith-style technology detection can be built in-house from Common Crawl plus our own crawl (script tags, headers).
- **Clutch / Upwork / Trustpilot.** ToS forbid scraping and anti-bot protection is active. Trustpilot has an official paid API. **Exclude** from MVP.
- **LinkedIn.** ToS ban automated access; *hiQ v. LinkedIn* is not a safe harbour for us [S]. **Excluded.** Only official APIs when a customer connects their own account.
- **Reddit.** Data API Terms (revised 20 Jul 2026) require a separate agreement for commercial use, with fees at Reddit's discretion [V]. [Terms](https://www.redditinc.com/policies/data-api-terms). Free tier (100 queries per minute) is non-commercial. Low B2B value. **Exclude.**
- **YouTube Data API.** Default 10,000 units per day; `search.list` costs 100 units, about 100 searches per day [S]. [Quota](https://developers.google.com/youtube/v3/determine_quota_cost). Channel about pages sometimes list a business email or site. Optional.
- **X API.** Pay-per-use since Feb 2026, about $0.005 per post read, no free tier [S; sources disagree on caps]. Little local-business value. **Exclude.**

---

## 4. Source matrix

Priority: P0 = MVP, P1 = phase 2, P2 = later or optional, X = excluded.

| Source | Data fields | Access method | Cost | Rate limit | ToS / robots stance | Risk | Priority |
|---|---|---|---|---|---|---|---|
| OSM Overpass (self-host) | name, address, phone, website, category, geo | Own Overpass + Geofabrik extract | Server only | None (own) | ODbL; attribution, share-alike | Low | **P0** |
| FSQ OS Places | name, address, category, website, phone, geo | Parquet + DuckDB | Free | None | Apache-2.0 | Low | **P0** |
| Companies House (UK) | legal name, number, address, SIC, status | REST + bulk file | Free | about 600 per 5 min | OGL | Low | **P0 (UK)** |
| Other open registries (FR SIRENE etc.) | legal entity, address, activity code | Open API / bulk | Free | Varies | Open licences | Low | P1 |
| Own crawler on business sites | contact-page email, phone, schema.org, socials, tech stack | Python fetcher, robots-aware | Server only | Own politeness | Per-site robots.txt | Low to medium | **P0** |
| Common Crawl (columnar + WET) | domains, page text for filtering | S3 / DuckDB | Compute only | n/a | Open terms; no page copies | Low | P1 |
| Brave Search API | URL, title, snippet; Place Search | REST | about $5 per 1k | 50 per second | Commercial API; check storage terms | Low | **P0** |
| Mojeek API | URL, title, snippet | REST | Usage-based | Plan-based | Commercial API | Low | P1 |
| Footprint queries via Brave | profile URLs, business names | Same API | Same | Same | Never fetch the social pages | Low | P1 |
| Google Places (New) | name, address, phone, site, rating | REST | about $32 to $35 per 1k | Quota | Storage limited to `place_id` | Medium (cost) | P2 fallback |
| Yelp Places API | name, phone, rating, categories | REST | about $229 per month and up | Plan-based | Caching and display limits | Medium | P2 |
| Foursquare Places API | enriched POIs | REST | $0 to about $15 CPM | Plan-based | Commercial | Low | P2 |
| Meta Ad Library | advertiser page name/id, ad text, dates | Graph `ads_archive` | Free | Dynamic | Official; ID verification | Medium | P2 (EU/UK) |
| Meta Page Public Metadata | page contact fields | Graph + App Review | Free | App-level | Gated feature | High (approval) | P2 |
| IG Business Discovery | bio, website, followers | Graph API | Free | about 200 per hour [S] | Official; app review | Medium | P2 |
| Etsy Open API | shop name, listings | REST | Free with key | Quota | Approval, use limits | Medium | P2 |
| Shopify store footprints | store domain, products | CC + Brave + crawl | Free | Own | Per-site robots | Low | P1 |
| YouTube Data API | channel, about links | REST | Free quota | 10k units per day | Official | Low | P2 |
| Trustpilot | reviews, company profile | Official paid API only | Paid | Plan | Scraping barred | Medium | X |
| Clutch / Upwork | agency profiles | None legitimate | n/a | n/a | Scraping barred | High | X |
| LinkedIn | company pages | None legitimate | n/a | n/a | Automated access barred | High | X |
| Reddit | posts | Data API | Commercial agreement | 100 per min (non-commercial) | Commercial needs contract | High | X |
| X | posts | Pay-per-use API | about $0.005 per read | Capped | Official | Medium | X |
| Google Search JSON / Bing API | SERP | n/a | n/a | n/a | Closed / retired | n/a | X |

---

## 5. Compliance for outreach

Discovering public business data is one thing; contacting people is regulated by where the recipient is. The tool should make the lawful route the easy one.

| Regime | B2B email rule | What we must do |
|---|---|---|
| **US CAN-SPAM** ([FTC guide](https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business)) | Opt-out model; applies to B2B | Accurate headers and subject, physical postal address, working unsubscribe honoured within 10 business days. |
| **EU GDPR** ([Art. 6](https://gdpr-info.eu/art-6-gdpr/)) | Legitimate interest can cover B2B marketing with a documented **Legitimate Interests Assessment (LIA)** | Art. 14 notice (data source) within one month or at first contact; honour objection (Art. 21) at once; support access and erasure. Prefer role mailboxes (info@, sales@) over named people. Some states (e.g. Germany, UWG) want prior consent even for B2B email. |
| **UK PECR + UK GDPR** ([ICO](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/)) | Corporate subscribers (Ltd, PLC, LLP) can be emailed without consent; sole traders and partnerships count as individuals and need consent | Check company type (Companies House gives it). Identify sender, provide opt-out, screen calls against TPS/CTPS. |
| **Canada CASL** ([CRTC](https://crtc.gc.ca/eng/com500/guide.htm)) | Opt-in; implied consent only from an existing relationship or from **conspicuously published** addresses with no "no spam" notice and a message **relevant to the recipient's role** | Store where and when the address was published and why the message is relevant. Sender ID and unsubscribe honoured within 10 business days. Highest penalties; highest risk. |
| **Australia Spam Act 2003** ([ACMA](https://www.acma.gov.au/avoid-spam)) | Consent required; inferred consent from a published work address if the message relates to the role and there is no notice against it | Same record as CASL. Sender ID, functional unsubscribe (within 5 working days). |
| **UAE** (PDPL, Decree-Law 45/2021, telecom rules) | Consent-oriented for electronic marketing [S] | Default to opt-in or skip cold email to UAE individuals; get local counsel. |
| **Pakistan** (PECA 2016; Personal Data Protection Bill still draft) [S] | PECA s.26 penalises unsolicited messages; no enacted data-protection law yet | Treat opt-out as the minimum, keep the same records, track the bill. |

### What the tool must store (per record)

- `source` (connector and URL), `source_fetched_at`, `source_licence` and any attribution needed.
- `entity_type` (company, sole trader, individual) and `contact_type` (role mailbox, named business person).
- `jurisdiction` of the recipient and `lawful_basis` (legitimate_interest, consent, implied_consent_published, soft_opt_in) with the LIA document id.
- `published_context`: page and date the address was seen and whether any "no unsolicited email" wording was present (CASL, Spam Act).
- `consent_evidence` where consent exists (timestamp, wording, IP).
- `suppressed_at`, `suppression_reason`, and a **hashed** global suppression list that survives deletion so a deleted person is not re-imported.
- Immutable audit log of every send and every opt-out.

### Required features

1. Global suppression list checked on import and again before every send.
2. One-click unsubscribe with `List-Unsubscribe` and `List-Unsubscribe-Post` headers; SLA inside the strictest statute (5 working days).
3. Data-subject tools: export, delete, stop processing per record; source-disclosure notice template.
4. Jurisdiction gate: block or warn when sending to CASL, Germany or UAE contacts without a recorded basis.
5. Retention limits: auto-purge unengaged contacts after a configurable period (suggest 12 to 24 months).
6. No personal profile data, personal social accounts or officer names; business-published fields only.
7. Crawler rules: honour robots.txt, identifiable user-agent with contact URL, per-host rate limits, no CAPTCHA bypass.

---

## 6. Proxies

- **Not needed for the core design.** OSM, FSQ, registries and Common Crawl are bulk files or official APIs; Brave and Mojeek are keyed APIs. Direct fetching is limited to one or two pages per business site, spread over millions of hosts, so no single host sees volume.
- **If an IP is blocked**, slow down, retry later or skip the site. Rotating IPs to defeat a block is anti-bot circumvention and out of scope.
- **Datacenter vs residential.** Datacenter IPs are cheap and fine for polite crawling: use a small fixed pool with reverse DNS and a published crawler info page. Residential proxy pools are often sourced without clear user consent and mainly serve to evade blocking, so we do not use them.
- **Conclusion:** official APIs + OSM + Common Crawl + a polite crawler remove the need for proxies.

---

## Design for LeadForge

### Source priority per phase

- **Phase 1 (MVP):** OSM (self-hosted Overpass) and FSQ OS Places as base layer; Companies House for UK entities; own polite crawler for website enrichment; Brave Search API for gap filling and footprint queries. The compliance data model and suppression ship in this phase, not after.
- **Phase 2:** Common Crawl columnar and WET discovery; Mojeek as second engine; more national open registries (FR SIRENE etc.); Shopify and technology-footprint detection; cross-source entity resolution and a "coverage score" per niche and grid cell (this is the "no business missed" metric).
- **Phase 3:** Google Places (New) on demand for low-coverage cells; Meta Ad Library for EU/UK ad-spend signal; IG Business Discovery and Page Public Metadata if approved; YouTube about-link enrichment; Etsy; paid Foursquare or Yelp only if gaps persist.
- **Never:** LinkedIn, Clutch, Upwork, Trustpilot scraping, Reddit and X as sources, SERP scraping, residential proxies.

### Connector list

Python 3.12 workers, one connector interface (`discover(niche, area) -> candidates`, `enrich(candidate)`), each declaring licence, rate limit and TTL.

1. `osm_overpass` (self-hosted)
2. `fsq_os_places` (DuckDB over Parquet)
3. `companies_house` (plus a registry plugin pattern for other countries)
4. `site_crawler` (robots-aware; schema.org and contact extraction)
5. `brave_search`, `mojeek_search` (shared `SearchProvider` interface so providers are swappable)
6. `commoncrawl_index` (CDX plus columnar)
7. `shopify_footprint`
8. `google_places` (fallback; stores `place_id` only)
9. `meta_adlibrary`, `ig_business_discovery` (feature-flagged)
10. Core services: entity resolver, coverage estimator, compliance service (basis, suppression, DSAR, audit log).

Laravel 12 and Vue 3 run jobs, review UI and compliance screens; PostgreSQL (with PostGIS for grid and geo matching) holds records plus provenance.

### What stays third-party and why

- **Brave (and Mojeek):** a web-scale index is not feasible to build, and the free routes (Bing API, Google CSE) are gone or closing. The one unavoidable paid dependency, at a few dollars per niche-city.
- **Google Places:** best small-business coverage and its terms forbid bulk storage, so we cannot replicate it; pay-per-use fallback only.
- **Transactional email delivery** (SES, Postmark or similar) unless we self-host an MTA: deliverability and IP reputation are costly to build. Keep it behind an interface.
- **Meta APIs:** official and free but dependent on Meta approval; optional.
- Everything else (base map, domain discovery, enrichment, tech detection, dedupe, compliance) is built in-house.

### Open items to verify before build

Brave data-storage terms; Meta Page Public Metadata approval path; current Yelp, Foursquare and Google price pages; Companies House exact rate limits; legal review of CASL, Spam Act, UAE and Pakistan notes.
