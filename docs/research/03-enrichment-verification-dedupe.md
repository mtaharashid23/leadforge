# LeadForge Research 03: Enrichment, Verification, Dedupe

Scope: public business data only, no third-party services, open-source libraries allowed. Python 3.12 workers, PostgreSQL 16 (pg_trgm, PostGIS), Redis. Items marked [verify] come from memory and need a check before they become hard requirements.

Sources read this session: reacherhq/check-if-email-exists README and LICENSE (MIT as fetched; the README itself says the HTTP backend needs outbound port 25 and that volume use needs SOCKS5 proxies), enthec/webappanalyzer README and LICENSE (GPL-3.0). Everything else cites the RFC or project named inline.

---

## 1. Email verifier

### 1.1 Pipeline

| # | Stage | Method | Result on failure |
|---|---|---|---|
| 1 | Syntax | Practical subset of RFC 5321 s4.1.2 / RFC 5322 (below) | invalid |
| 2 | Normalise | lowercase domain, IDNA (`idna` lib) to A-label, strip whitespace; keep local part case but compare lowercased | - |
| 3 | List checks | disposable, role, free-provider, known-bad-TLD | flags, not verdicts (disposable = risky/invalid by policy) |
| 4 | DNS | MX (RFC 5321 s5.1); if none, implicit MX = A/AAAA; null MX (RFC 7505: `MX 0 .`) = invalid | invalid / unknown on SERVFAIL |
| 5 | SMTP probe | connect to lowest-preference MX, EHLO, MAIL FROM, RCPT TO, QUIT, never DATA | per 1.4 |
| 6 | Catch-all probe | RCPT TO random local part on same MX | catch-all flag |
| 7 | Verdict + confidence | taxonomy in 1.8 | - |

Syntax subset (accept): local part max 64 octets, total max 254; atoms `[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]`, no leading/trailing/consecutive dots; reject quoted strings, comments, IP-literals and obs- forms (legal but never real business mail). Domain: LDH labels, <=63 octets each, at least one dot, TLD not all-numeric. Use `email-validator` (Python, Unlicense) with `check_deliverability=False` rather than hand-rolling; it already handles IDNA and length rules.

DNS: use `dnspython` with our own recursive resolver (Unbound on the worker host) so we control caching and avoid public resolvers rate-limiting us. Cache MX 1h, negative 15min. Sort by preference, try up to 2 hosts. Reject MX targets that resolve to private/loopback addresses (SSRF and honeypot guard).

### 1.2 SMTP handshake (RFC 5321)

```
connect mx:25 (timeout 10s) -> expect 220
EHLO probe.<our-fqdn>               # fallback HELO if 502/500
[STARTTLS if offered, then EHLO again]   # opportunistic; some MX demand it before MAIL
MAIL FROM:<postmaster@our-fqdn>     # or <> (null sender); prefer real, SPF-aligned domain
RCPT TO:<candidate>                 # 250/251 accept; 550/551/553 reject; 4xx defer
RSET                                # reuse connection for catch-all probe
RCPT TO:<random-16hex@domain>
QUIT
```

Reply-code interpretation (RFC 5321 s4.2; enhanced codes RFC 3463, e.g. 5.1.1 = bad mailbox, 5.2.2 = mailbox full, 5.7.1 = policy):

| Reply | Meaning for us |
|---|---|
| 250 / 251 | accepted (valid unless catch-all) |
| 550 5.1.1 / 5.1.10 / 551 / 553 | mailbox does not exist: invalid |
| 552 or 452 4.2.2 | mailbox full: risky (exists) |
| 550 5.7.x, 554 "blocked/spam/blacklist/PTR" | OUR IP blocked: unknown, never invalid; mark MX/ip pair, back off |
| 421 / 4xx at connect | rate limited or busy: unknown, retry |
| 450/451/452 4.7.1 with "greylist" | greylisting: retry |
| timeout / reset | unknown |

Classify by enhanced status code first, text regex second. Reacher does similar message-pattern matching; keep our patterns in a data file with tests.

### 1.3 Catch-all detection
Send RCPT for `lf-<16 random hex>@domain`. 250 means catch-all: the real address result is meaningless, so verdict = risky (`catch_all`). Cache per domain 7 days. Edge: some gateways accept all at RCPT and bounce later (accept-then-bounce); can't be detected via RCPT, so confidence stays capped for gateway MX (Proofpoint, Mimecast, Barracuda, Microsoft EOP in front of mailbox). Detect by MX hostname suffix and cap confidence.

### 1.4 Greylisting
Greylisting returns 450/451 on first contact from a (client IP, sender, recipient) triple and accepts after a delay (typically 1-15 min, per the original Harris greylisting design [verify]). Policy: on 4xx at RCPT, requeue with delays 5 min, 20 min, 60 min (max 3 attempts, same source IP and same MAIL FROM, otherwise the triple changes). After the final 4xx, verdict unknown with reason `greylisted`. Never retry 5xx. Never loop faster than the delay.

### 1.5 Lists

| List | Source | License [verify] | Use |
|---|---|---|---|
| Disposable | `disposable-email-domains/disposable-email-domains` | CC0 | flag; update weekly |
| Disposable | `disposable/disposable` (daily-updated) | MIT-style | secondary |
| Role | RFC 2142 (abuse, postmaster, hostmaster, webmaster, info, sales, support...) plus own list (admin, office, contact, hello, team, billing, hr, jobs, noreply) | own | flag `role`; role mailboxes are deliverable but lower value |
| Free provider | own curated list (gmail, yahoo, outlook/hotmail/live, icloud, proton, aol, gmx, mail.ru, yandex, qq, 163) | own | flag `free`; skip catch-all, relevant to B2B scoring |
| Public suffix | publicsuffix.org PSL via `tldextract` | MPL-2.0 | registrable domain |

Vendor lists as git-tracked data files with a pinned commit and license note; do not fetch at runtime.

### 1.6 Provider behaviour (from general knowledge, [verify] empirically with a test corpus)

| Provider | RCPT probe behaviour | Policy |
|---|---|---|
| Gmail / Google Workspace (`gmail-smtp-in.l.google.com`, `aspmx.l.google.com`) | Historically returns 550 5.1.1 for unknown users; strict on PTR/rDNS and rate; Workspace domains behave the same; blocks fast on abuse | probe works, low rate (a few per minute per IP), expect temp blocks |
| Microsoft 365 / Outlook (`*.mail.protection.outlook.com`) | Frequently accepts RCPT for nonexistent users (directory-based rejection is tenant-config; many tenants accept-then-NDR) and blocks IPs lacking reputation (5.7.x) | treat 250 as weak: confidence cap 0.5, label `risky` unless corroborated |
| Consumer Outlook/Hotmail | Rejects unknown users but aggressively blocks unknown IPs | unknown if blocked |
| Yahoo / AOL (`mta*.am0.yahoodns.net`) | Often 4xx/5xx rate limit; historically not reliably revealing; greylist-like deferrals | treat results as low confidence; Reacher marks these specially [verify in its source] |
| Proofpoint/Mimecast/Barracuda | Accept all at RCPT | cap |

Rule: verdicts for hosted-mail "giant" MX come with lowered confidence; never claim `valid` from RCPT alone for Microsoft or Yahoo, instead `risky` with `reason=unverifiable_provider` unless we have corroboration (address found on the company's own site).

### 1.7 Infrastructure and avoiding blacklists
- Outbound TCP 25 is blocked by most clouds/ISPs (AWS, GCP, Azure, DigitalOcean default). Need a VPS/provider that allows it or a request to unblock. Laragon/dev machines at home: do not probe from residential IPs.
- Dedicated probe IPs (2+ for rotation), static, with PTR matching an A record of our HELO FQDN (FCrDNS), SPF record for the MAIL FROM domain, and a real postmaster/abuse mailbox. HELO name must be that FQDN, never an IP literal or `localhost`.
- Keep probe IPs separate from any IP that sends real mail.
- Behave like an MTA: one RCPT per connection when possible, <=3 RCPTs per session, clean QUIT, no DATA ever, no dictionary scanning against one domain.
- Per-MX limits (Redis token bucket keyed by MX host and by /24): 1 concurrent connection per MX host, <=1 connection per 5s, <=20 RCPT/hour per Gmail-class host per IP, global cap per IP. Auto-penalty: 2 consecutive 5.7.x blocks from an MX -> pause that (IP, MX) pair 6h; blocks across many MX -> pause IP and alert.
- Monitor DNSBL status of own IPs (Spamhaus, SpamCop, Barracuda lookups via DNS) daily.
- Optional fallback: SOCKS5 egress to a VPS we run (Reacher supports proxying; same idea).

### 1.8 Taxonomy and confidence

| Verdict | Condition | Confidence |
|---|---|---|
| valid | syntax ok, MX ok, RCPT 250, not catch-all, not gateway/giant, not disposable | 0.90-0.95 |
| valid (soft) | as above but giant provider or corroborated by site scrape | 0.6-0.75 |
| risky | catch-all, role, disposable, full mailbox, 250 on giant provider | 0.3-0.6 |
| invalid | syntax fail, no MX/A, null MX, 5.1.1 rejection, disposable (policy) | 0.9+ |
| unknown | timeouts, blocks (5.7.x), greylist exhausted, DNS SERVFAIL | n/a, retry later |

Mirrors Reacher's `safe/risky/invalid/unknown`; we rename safe->valid. Store raw SMTP transcript code, MX used, probe IP, timestamp. Re-verify by TTL: valid 30d, risky 14d, unknown 3d (max 3 retries).

Libraries: `dnspython`, `aiosmtplib` (supports raw `execute_command` and STARTTLS control; use `smtplib` in a thread pool if finer control is needed), `email-validator`, `tldextract`.

---

## 2. Email discovery

Priority of sources: (1) addresses found on the company's own site (section 3), (2) pattern guesses verified by SMTP, (3) nothing.

Pattern set (for person `First Last`, ASCII-folded via `unidecode`, strip diacritics, drop apostrophes/hyphens variants):

| Pattern | Prior (generic SMB guess) |
|---|---|
| first.last | 0.28 |
| first | 0.20 |
| flast | 0.14 |
| firstlast | 0.10 |
| firstl | 0.05 |
| last | 0.04 |
| f.last | 0.05 |
| last.first, first_last, lastf | 0.02-0.03 each |

Priors are placeholders; calibrate from our own verified hits.

```
def discover(domain, people):
    if catch_all(domain): return only_site_found + role_addresses(mark unverifiable)
    known = emails_found_on_site(domain)             # strongest evidence
    pat = infer_domain_pattern(known, people)        # e.g. 2 hits of first.last => pattern prob 0.9
    cands = rank(pattern_candidates(person), prior = pat or global_prior)
    for c in cands[:4]:                              # cap probes
        r = verify(c)
        if r.valid: return c
        if r.unknown: stop, retry later
    return None
```
Cap 3-4 probes per person per domain, skip on catch-all. Per-domain pattern is learned: once one verified `first.last` exists, boost it to 0.9 for all other staff. Public team pages (name + title) feed `people`; take from schema.org `Person`, `team`/`about` DOM cards (heading + role text), and LinkedIn is NOT scraped (ToS, and not in scope). Score: `score = pattern_prob * verify_conf`; store `source = 'guess'` vs `'site'`. Gmail-style provider domains are never guessed. Mind legal context: GDPR/ePrivacy treat named personal business addresses as personal data; keep generic role addresses prioritised for EU leads and store the lawful-basis note and provenance [legal review recommended].

---

## 3. Website contact extraction

### 3.1 Crawl strategy
Budget per domain: <=12 pages, <=3 MB each, depth 1, 20s total soft time.

```
fetch robots.txt (cache 24h; urllib.robotparser or protego)  -> respect Disallow, Crawl-delay
fetch homepage (follow <=5 redirects, same registrable domain only)
candidates = links whose href/text match
  /(contact|kontakt|contacto|contatti|about|ueber-uns|team|impressum|imprint|legal|mentions-legales|aviso-legal|staff|people|locations|find-us)/i
plus sitemap.xml (robots Sitemap: lines, sitemap index, gz) filtered by same regex
rank: contact > impressum/legal > about/team > locations; fetch top N
```
Impressum (DE/AT, TMG/DDG s5) and legal notice pages legally must contain a reachable email, phone, and the legal entity: high-yield. Politeness: honest `User-Agent` with contact URL, per-domain 1 req/2s (honour Crawl-delay if larger), global concurrency per host 1, Redis lock per domain; exponential backoff on 429/503 and honour `Retry-After`; skip on 401/403 blocks (do not evade). Do not circumvent CAPTCHAs/Cloudflare challenges.

### 3.2 Extraction

| Signal | Technique |
|---|---|
| mailto | `a[href^=mailto:]`, strip `?subject=`, split on commas |
| plain text | regex `[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}` over visible text |
| obfuscated | normalise `[at]`, `(at)`, ` at `, `{at}`, `[dot]`, `(punkt)`, `&#64;`, HTML entities, then regex; also `<span>` splitting and reversed text via CSS `direction: rtl` (rare) |
| Cloudflare email protection | `<a class="__cf_email__" data-cfemail="HEX">` and `/cdn-cgi/l/email-protection#HEX`. Decode: first byte = key; each following byte XOR key. `key=int(h[:2],16); ''.join(chr(int(h[i:i+2],16)^key) for i in range(2,len(h),2))` |
| JS-concat | `'info'+'@'+'domain.com'` in inline script: regex for adjacent quoted string joins; optional |
| JSON-LD | `script[type="application/ld+json"]`; walk `@graph`; types Organization, LocalBusiness and subtypes (Restaurant, Dentist...), fields `email`, `telephone`, `address` (PostalAddress), `sameAs`, `geo`, `openingHoursSpecification`, `contactPoint[].email/telephone/contactType` |
| Phones | `a[href^=tel:]`, JSON-LD, then text regex candidates fed to `phonenumbers.PhoneNumberMatcher(text, default_region)` |
| WhatsApp | hrefs `wa.me/<digits>`, `api.whatsapp.com/send?phone=`, `web.whatsapp.com/send?phone=`; digits -> E.164 |
| Social | hrefs on facebook, instagram, linkedin (company only), x/twitter, youtube, tiktok; drop share/intent/sharer URLs; canonicalise (strip query, trailing slash) |
| Address | JSON-LD, `<address>`, microdata `itemprop`, Impressum block |

Filter junk: image-filename emails (`@2x.png`), `sentry.io`, `example.com`, `wixpress.com` hash emails, emails whose domain differs from site and is a free provider (keep, flagged), placeholder `name@domain.com`. Use `selectolax` or `lxml` for parsing, `extruct` for microdata/JSON-LD.

### 3.3 Escalation httpx -> Playwright

| Trigger | Action |
|---|---|
| Body < ~2 KB text after stripping, or `<div id="root"></div>` / `__NEXT_DATA__` / `ng-app` with no contacts | render |
| Known SPA/builder fingerprint (Wix, Squarespace 7.0, Webflow ok, Elementor ok, React/Vue with empty body) | render |
| 0 contacts found across homepage + contact page but links exist | render contact page |
| Cloudflare/Akamai challenge page | do not render; mark `blocked` |

Playwright: Chromium headless, block images/fonts/media via route handler, `wait_until='domcontentloaded'` then 3s idle cap, one browser per worker with contexts per job, max 2-3 concurrent, 25s hard cap. Roughly 10x cost of httpx, so gate it behind the triggers above and record `rendered=true`. Also hit common XHR JSON only if cheap; skip.

---

## 4. Tech-stack detection

### 4.1 How Wappalyzer-style fingerprinting works
Each technology is a JSON entry of patterns; a match yields name, categories, optional version, confidence; `implies` chains add dependent techs (e.g., WooCommerce implies WordPress, PHP, MySQL); `excludes`/`requires` prune.

Fields per the enthec README: `cats`, `website` (required); `cookies`, `headers`, `html`, `scriptSrc`, `scripts`, `js`, `dom`, `meta`, `dns`, `text`, `css`, `url`, `xhr`, `robots`, `probe`, `certIssuer`; `implies`, `requires`, `requiresCategory`, `excludes`; pattern tags `\;confidence:50` and `\;version:\1`. Layout: `src/technologies/<letter>.json` plus `categories.json`, `groups.json`, `schema.json`.

Pattern string grammar: `regex\;version:\1\;confidence:50`. Empty pattern means "presence". Patterns are case-insensitive regexes.

| Signal | Where we read it |
|---|---|
| headers | response headers (`X-Powered-By`, `Server`, `X-Shopify-Stage`) |
| cookies | `Set-Cookie` names |
| meta | `<meta name=generator content=...>` |
| scriptSrc | `script[src]` URLs |
| html | raw HTML regex (e.g., `wp-content/`) |
| js | browser globals (`window.Shopify`, `fbq`) needs rendering |
| dom | CSS selector presence/attribute/text |
| dns | MX/TXT/NS/CNAME (e.g., MX to `aspmx.l.google.com` = Google Workspace; SPF includes) |

### 4.2 License implications
enthec/webappanalyzer is GPL-3.0 (LICENSE fetched; it says nothing specific about data). Original Wappalyzer was GPL-3.0 until it went private in August 2023 (per the enthec README). Consequences for LeadForge:
- Copying/bundling the JSON into a self-hosted product we distribute makes the data a GPL work; combining it into a distributed larger program risks copyleft on the combination. If LeadForge is purely server-side and never distributed (self-hosted SaaS for ourselves), GPL's obligations are not triggered by use, but anyone who receives a copy would be. GPLv3 is not AGPL, so network use alone does not require disclosure. [Legal review: if LeadForge is ever sold as installable software, avoid.]
- Safe route: write our own fingerprints from observed public facts (facts and short regexes like `wp-content` are weakly copyrightable, but wholesale copying is a derivative). Use enthec only as an unconsumed reference for ideas, or run it as a separate, optional, user-installed plug-in file (keeps our code license clean).
- Use the same schema shape (so an optional GPL pack can be dropped in), but ship only our own entries under our license.

### 4.3 Our matcher

```
load fingerprints -> compile regexes once (re.I), index:
   by_header[name], by_cookie[name], by_meta[name], script_patterns[], html_patterns[]
def detect(resp, html, dom, dns):
    hits = {}
    for each signal source: for each matching pattern: hits[tech].add(evidence, conf, version)
    resolve implies (BFS), apply excludes/requires
    conf = 1 - prod(1 - c_i)   # combine independent evidences
    return techs with conf >= 0.5
```
Safeguards: regex timeouts (use `regex` lib with timeout or cap HTML at 1.5 MB; avoid catastrophic patterns by reviewing), version extraction only from capture group 1.

### 4.4 Starter set (own fingerprints; evidence patterns)

| Category | Tech | Key evidence |
|---|---|---|
| CMS | WordPress | `/wp-content/`, `/wp-includes/`, meta generator `WordPress ?([\d.]+)`, `wp-json` link rel |
| CMS | Joomla | meta generator Joomla, `/media/jui/` |
| CMS | Drupal | header `X-Generator: Drupal`, `/sites/default/files` |
| CMS/Builder | Wix | `static.parastorage.com`, `wixstatic.com`, `X-Wix-Request-Id` header |
| Builder | Squarespace | `static1.squarespace.com`, `squarespace.com` assets, generator meta |
| Builder | Webflow | `data-wf-site`, `assets.website-files.com`, `webflow.js` |
| Builder | GoDaddy Website Builder | `img1.wsimg.com`, `GoDaddy` generator |
| Builder | Elementor | `elementor-` classes, `/plugins/elementor/` |
| Ecommerce | Shopify | `cdn.shopify.com`, `window.Shopify`, `X-ShopId` header, cookie `_shopify_s` |
| Ecommerce | WooCommerce | `woocommerce` classes, `/plugins/woocommerce/` |
| Ecommerce | Magento | cookie `mage-cache-sessid`, `/static/frontend/`, `Mage.Cookies` |
| Ecommerce | PrestaShop | meta generator PrestaShop, `/modules/` + `prestashop` global |
| Ecommerce | BigCommerce | `cdn11.bigcommerce.com` |
| Analytics | Google Analytics 4 | script `googletagmanager.com/gtag/js?id=G-` |
| Analytics | Universal Analytics | `google-analytics.com/analytics.js`, `UA-\d+-\d+` |
| Tag mgr | Google Tag Manager | `googletagmanager.com/gtm.js?id=GTM-XXXX`, `GTM-` in html (store ID) |
| Ads | Meta Pixel | `connect.facebook.net/.*/fbevents.js`, `fbq('init','\d+')` (store pixel ID) |
| Ads | Google Ads | `AW-\d+` in gtag, `googleadservices.com/pagead/conversion` |
| Ads | TikTok Pixel | `analytics.tiktok.com/i18n/pixel` |
| Chat | Intercom, Tidio, Drift, HubSpot chat, LiveChat | script hosts |
| CRM/forms | HubSpot | `js.hs-scripts.com`, `hs-banner` |
| Booking | Calendly | `assets.calendly.com`, `calendly.com/` iframe |
| Booking | Booksy / Fresha / Treatwell | outbound links/iframes |
| Booking | OpenTable / Resy / SevenRooms | iframe/script |
| Booking | Acuity, SimplyBook.me, Setmore, Mindbody | script hosts/iframes |
| Booking | Cal.com | `cal.com/embed` |
| Email provider (DNS) | Google Workspace / M365 | MX host suffix |
| CDN/Host | Cloudflare | `cf-ray` header, `Server: cloudflare` |
| Security | reCAPTCHA | `google.com/recaptcha` |

Keep entries in `fingerprints/*.json` with tests (fixture HTML snippets). Store pixel IDs (GTM, Meta, GA) as extracted attributes: strong signal that a business runs ads.

---

## 5. Website audit signals (self-measured)

| Signal | Method |
|---|---|
| SSL validity | `ssl` + `socket` handshake: notAfter, hostname match, chain verifies, protocol >= TLS1.2; flag expiring <14d; HTTP->HTTPS redirect present; HSTS header |
| Mobile viewport | `<meta name=viewport content*="width=device-width">` present |
| Page weight | sum of Content-Length for HTML + referenced CSS/JS/images from one render or HEAD requests (cap 30 assets); httpx path gives HTML-only weight |
| Load timing | TTFB and total HTML time from httpx (`response.elapsed`); with Playwright use `performance.timing`/`PerformanceNavigationTiming`, LCP via `PerformanceObserver` (lab approximation, label it as such) |
| Copyright staleness | regex `(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d{2}|19\d{2})` in footer; flag if max year <= current-2 |
| Broken links | HEAD (fallback GET) on up to 20 internal + social links; 404/410/DNS fail; skip rate-limited hosts |
| Other cheap signals | no `<title>`/meta description, no favicon, mixed content (http:// resources on https page), outdated generator version (WP < N-2), no Open Graph, no sitemap/robots |
| Optional | PageSpeed Insights API as an opt-in fallback only (key required; off by default) |

Output a numeric `audit_score` plus a list of issue codes (feeds outreach angle: "no mobile viewport", "expired SSL"). Run audit after contact extraction using the same fetched HTML to avoid refetching.

---

## 6. Phones and WhatsApp

- `phonenumbers` (python port of libphonenumber, Apache-2.0): `parse(raw, region)`, `is_possible_number`, `is_valid_number`, `format_number(n, E164)`, `number_type` (MOBILE, FIXED_LINE, TOLL_FREE, VOIP...). Region hint order: number's own `+` prefix, then business country from address/geocode, then crawl TLD. Store `e164`, `type`, `region`, `valid`. Extension split off; unlimited false positives avoided by using `PhoneNumberMatcher` with `Leniency.VALID`.
- Dedupe key = E164 (strip extension).
- Carrier lookups (`phonenumbers.carrier`) are offline prefix data and unreliable post-portability; use only as hint.

WhatsApp presence:

| Option | Allowed? |
|---|---|
| `wa.me/<number>` or `api.whatsapp.com/send?phone=` link found on the business's own site | Allowed: strong signal, record as `whatsapp_source=site_link` |
| Business states "WhatsApp" text/icon next to a mobile number | Allowed, weak signal; flag `whatsapp_likely` for mobile-type numbers in markets where common (heuristic) |
| Checking registration by hitting `wa.me/<number>` or WhatsApp Web, or using unofficial libraries (Baileys, whatsapp-web.js, yowsup) to query contacts | NOT allowed: WhatsApp Terms of Service prohibit automated/unofficial access and bulk number harvesting; ban risk and legal exposure [verify current terms] |
| Contact-sync trick (adding numbers to a phone address book) | NOT allowed (same reason) |
| Official WhatsApp Business Platform / Cloud API | Is a Meta-hosted service (violates "no third party"), and does not offer an existence check anyway |
Mark `whatsapp = site_link | likely | unknown`, never `confirmed_registered` from probing.

---

## 7. Entity resolution and dedupe

### 7.1 Match cascade (strongest first)

| Level | Key | Notes |
|---|---|---|
| 1 | Source IDs: Google `place_id`/CID, OSM `type+id`, source-specific | exact; place_id can change over time, so keep history table |
| 2 | Registrable domain (via `tldextract`) of website | skip for aggregators (facebook.com, linktr.ee, wix subdomains, booking platforms); chains share a domain: require address/geo proximity as well when domain has >1 location |
| 3 | E.164 phone | skip phones shared by >3 entities (switchboards, call-tracking) |
| 4 | Fuzzy name + address | below |

### 7.2 Fuzzy stage (PostgreSQL)

```sql
CREATE EXTENSION pg_trgm; CREATE EXTENSION postgis;
CREATE INDEX lead_name_trgm ON lead USING gin (name_norm gin_trgm_ops);
CREATE INDEX lead_geo ON lead USING gist (geog);  -- geography(Point,4326)

SELECT b.id, similarity(a.name_norm,b.name_norm) AS ns,
       similarity(a.addr_norm,b.addr_norm) AS as_,
       ST_Distance(a.geog,b.geog) AS meters
FROM lead b
WHERE b.name_norm % :name_norm                       -- uses GIN (threshold via set_limit / pg_trgm.similarity_threshold)
  AND ST_DWithin(b.geog, :geog, 150)                 -- candidate block
```
Score: `0.5*ns + 0.3*as_ + 0.2*geo_score` where geo_score = 1 at <=30 m falling to 0 at 150 m; same city/postcode required when no geo. Auto-merge >=0.85; 0.65-0.85 goes to `review` queue (never silently merge); <0.65 distinct. A phone or domain match plus ns >= 0.4 is enough to merge. Chains: same name but different address (>150 m) are distinct locations under one `organization_id`.

Name normalisation: lowercase, `unidecode`, strip punctuation, remove legal suffixes (LLC, Ltd, GmbH, SARL, S.A., Inc, e.K.) and generic stopwords (the, and, &), collapse whitespace; keep a second `name_core` without business-type words for blocking.
Address normalisation: expand/abbreviate street tokens (St/Street, Str./Strasse), lowercase, drop unit/suite, normalise postcode. `libpostal` (MIT) gives best parsing/normalisation (`pypostal` binding, ~2 GB model data, needs a C build); recommended as an optional worker for address parse only, with `usaddress`/regex fallback. `pg_trgm` word_similarity helps when one address is a substring of another.

### 7.3 Merge rules and survivorship

```
entity(canonical_id)  <- merged from lead_source_record(*)   # keep every raw record, never overwrite
field value = best by: verified > source-trust rank > most recent last_checked
```

| Field | Survivor rule |
|---|---|
| name | source rank: own website JSON-LD > Google Maps > OSM > directory; keep aliases |
| phone | set of E.164 values; primary = valid + type preferred (mobile for WhatsApp) + seen on own site |
| email | verified valid > site-found unverified > guessed; keep all with state |
| website | the one that returns 200 and matches name/phone; resolves redirects to canonical |
| address/geo | geocoded Maps > OSM > text-parsed; geo precision recorded |
| category | union, keep primary from highest-trust source |
| hours, rating | most recent `last_checked` |

Provenance table: `field_value(entity_id, field, value, source, source_url, first_seen, last_checked, confidence, method)`. Unmerge support: keep `merge_log` so a merge can be reverted.

---

## Design for LeadForge

### Modules (Python workers)

| Module | Responsibility |
|---|---|
| `enrich.crawl` | robots, fetch (httpx), Playwright escalation, per-domain rate lock |
| `enrich.extract` | emails/phones/social/JSON-LD/wa.me, cfemail decode |
| `enrich.techdetect` | fingerprint loader + matcher, own fingerprint JSON |
| `enrich.audit` | TLS, viewport, weight, timing, copyright, link check |
| `enrich.phone` | phonenumbers normalise/classify |
| `email.syntax/dns/smtp/catchall/lists/verdict` | verifier |
| `email.discover` | pattern gen, scoring, probe planner |
| `resolve` | blocking, scoring, merge, survivorship |
| `ratelimit` | Redis token buckets (per domain, per MX, per probe IP) |

### Data model (PostgreSQL)

- `lead(id, org_id, name, name_norm, addr_raw, addr_norm, geog, website_url, domain, primary_phone_e164, status, merged_into, created_at)`
- `lead_source_record(id, lead_id, source, source_id, payload jsonb, fetched_at)`; unique `(source, source_id)`
- `lead_phone(lead_id, e164, type, region, valid, whatsapp_state, source, last_checked)`
- `lead_email(lead_id, email, kind site|guess, role bool, free bool, disposable bool, verdict, confidence, reason, smtp_code, mx_host, probe_ip, source_url, last_checked, next_check_at)`
- `domain_email_profile(domain, mx_hosts[], provider, catch_all, gateway bool, pattern, pattern_conf, checked_at)`
- `lead_social(lead_id, network, url, source)`
- `lead_tech(lead_id, tech, category, version, confidence, evidence, last_checked)`; `tech_ids` jsonb for GTM/Meta/GA IDs
- `lead_audit(lead_id, ssl_valid, ssl_expires, viewport bool, html_bytes, page_bytes, ttfb_ms, load_ms, copyright_year, broken_links int, issues text[], score, rendered bool, checked_at)`
- `field_provenance` and `merge_log` as in 7.3; `crawl_log(domain, url, status, bytes, at)`; `review_queue(lead_a, lead_b, score)`

### Job ordering (Redis queue, per-lead DAG)

1. `normalise` (phone/address/name) 
2. `resolve_pass1` (place_id, domain, phone) 
3. `crawl_site` (httpx; escalate to Playwright if triggers) 
4. `extract` (contacts, JSON-LD, social, wa.me) 
5. `techdetect` and `audit` (reuse crawl artifacts, run in parallel; DNS detect here too) 
6. `email_discover` (needs people/domain profile; catch-all check first) 
7. `email_verify` (probe queue, separate worker pool on port-25 hosts) 
8. `resolve_pass2` (fuzzy with enriched phone/domain) and survivorship 
9. `score/export`

### Failure handling

- All jobs idempotent, keyed by `(lead_id, stage, input_hash)`; retries with exponential backoff and jitter, max 3-5; dead-letter queue after.
- Crawl: DNS/connect/TLS failure -> record `site_unreachable`, retry once in 24h; 403/429/challenge -> `blocked`, never evade; robots disallow -> skip with log.
- Verifier: `unknown` (blocked/greylist/timeout) rescheduled with `next_check_at`, never turned into `invalid`; circuit breaker per MX and per probe IP; pause the pool if IP appears on DNSBL.
- Playwright: crash/timeout -> fall back to httpx result, mark `render_failed`.
- Partial results saved per stage so a later stage failure doesn't discard earlier data; `last_checked` and `source` written on every field.
- Compliance: per-domain opt-out/suppression list checked at every outbound stage; honour contact-removal requests; store provenance for DSAR responses.
