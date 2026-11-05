# 05 - REA Runtime Findings (Google Maps + Meta Ad Library)

Date: 2026-11-06. Method: REA `capture_browser_scenario` (Playwright, provider-owned headless Chromium/Edge 156.0.4314.58, fresh empty profile, 1280x720, en-US, UTC, service workers blocked). Logged-out only. No logins and no form submissions; the only interactions were waiting, focusing feed items to scroll, and one click on a result card. In total there were 5 Maps page loads (one of them stopped at its first step) and 1 Ad Library page load. No consent page and no CAPTCHA appeared. The client IP was in Pakistan, which probably explains why neither site showed a cookie banner.

Labels: **[O]** = observed in the captured bytes, **[I]** = inferred (not proven).

## Evidence IDs

| Evidence ID | What it holds |
|---|---|
| `ev_a2b04951d446c39e59e09f4199c0d247d79da75f8262c3e92ad771d5c3306336` | Maps smoke load: no consent page; URL rewritten to `/@24.876,67.061,13z/data=!3m1!4b1?...&entry=ttu&g_ep=...` |
| `ev_17297846751b7531f303314757ad2c7d44dbaf29670e1024bf0fea37ad0286b5` | Maps load + click, network metadata only (805 events dropped by budget), end screenshot |
| `ev_69822c9ed875d97d1c45598336d7ff9b8eb69adece42971950097c52a0b58e31` | Maps with bodies: HTML document, `/search?tbm=map`, `/maps/preview/place`, batchexecute |
| `ev_3235ce2ea5f5255f8fec35f998af79ea61628b1689473d3aa13e1982d304965d` | Maps load with sponsored entries in the first search response (locator step failed after that) |
| `ev_47cd7d655f26966dad44a2e39fb30081966e9633061dfea7962d3e86caeb9783` | Maps scroll-to-end: no extra search XHR; "limited view" banner in screenshot |
| `ev_8a0d23994b56db5eb191002c8b7100d09371e58de34d0565f579653bdd4b862d` | Meta Ad Library: 403 challenge, inline first page, two `AdLibrarySearchPaginationQuery` calls |

All six records were exported to `C:\Users\Sameed\AppData\Local\Temp\claude\2251eaad4a80efb9\a89bd82c-d800-49f6-a6cf-d956a7216af5\scratchpad\bundle3.json`. This is a scratch location, so copy the file if you want to keep it.

## 1. Google Maps

### Endpoints

| Endpoint | Method | Role | Format |
|---|---|---|---|
| `/maps/search/<q>/?hl=en` | GET document | App shell. Contains `APP_OPTIONS`, `APP_INITIALIZATION_STATE` (viewport + tile config, ~39 KB) and `APP_FLAGS`. **No result data inline** [O]: the business names are absent from the HTML | HTML |
| `/search?tbm=map&authuser=0&hl=en&q=<q>&pb=<...>` | GET | **Result list.** The first `<link ... rel="preload">` in the HTML `<head>` names this URL, so it is fetched in parallel with the shell [O] | `)]}'\n` + JSON array (no `{"c":..,"d":..}` wrapper) [O] |
| `/maps/preview/place?authuser=0&hl=en&q=<name>&pb=<...>` | GET XHR | **Place detail**, fired by clicking a card [O] | `)]}'\n` + JSON array, ~49 KB |
| `/maps/_/MapsWizUi/data/batchexecute?rpcids=hspqX` | POST | Photos / Street View imagery for the place [O] | `)]}'` + `wrb.fr` envelope |
| `batchexecute?rpcids=T4jwAf`, `r4skrb` | POST | Unknown; both aborted (`net::ERR_ABORTED`) [O] | - |
| `/maps/preview/passiveassist`, `/maps/preview/pegman` | GET | UI helpers, ~200 B, no business data [O] | JSON |
| `/maps/vt/pb=...`, `/maps/vt/stream/...` | GET | Map tiles: about 250 of the ~470 requests in a load [O] | protobuf/images |
| `/maps/preview/log204`, `play.google.com/log` | GET/POST | Telemetry [O] | - |
| `/js/bg/<hash>.js` | GET | BotGuard script [O]. That it is anti-abuse attestation is [I] | JS |

### Search `pb` parameter (first page, decoded)

`!1s<query>!7i20!10b1!12m61...!19m4...!20m57...!22m5!1s<ei>!7e81!14m1!3s<ei>!15i9937!24m107...!26m4...!30m28...!34m19...!37m1!1e81!42b1!49m10...!50m3...!61b1!67m5...!69i802!77b1` (1,660 chars).

- `!1s` = query text [O]. `!7i20` = page size 20 [O: 20 organic entries returned; I: that this field is the size].
- **No `!4m` viewport and no offset field on the first request** [O]. The server geocoded "Karachi" and returned the viewport in `d[1]` = `[[57914.17, 67.0619, 24.8763], [0,0,0], [1024,768], 13.1]` [O]. Older scrapers put the offset in `!8i<n>`; this run never produced a page-2 request, so that remains [I].
- `!22m5!1s<ei>` / `!14m1!3s<ei>` = per-session event id. It changed on every load and appears again in response `d[0]` [O].
- `!69i802` and place `!37i802` match the tile version prefix `802568xxx` [I: a client/data version pin].
- The large `!12m`, `!20m`, `!24m`, `!30m` and `!34m` blocks are feature flags, photo sizes (`!1i203!2i100`, `!1i86!2i86`, `!1i408!2i240`) and screen layout rectangles [I].

### Place `pb` parameter

`!1m24!1s<fid>!3m12!1m3!1d<altitude>!2d<lng>!3d<lat>...!3m2!1i440!2i720!4f13.1!4m2!3d<lat>!4d<lng>!15m6!1m5!1s<fid>!4s/g/<kgmid>!5s<ChIJ place_id>!6s<numeric id>!7s<owner gaia id>!6s<original query>...!14m2!1s<ei>!7e81...!38s<base64 search context>!39s<name>` [O]. The detail call therefore carries every identifier from the list entry. The `!38s` blob is the same string as list field `[209]` [O].

### Field index paths

Root of the search response = `d`. Results are in `d[64]` (length 20, or 22 when there are ads) [O]. Each entry is `e = d[64][i]`; the organic place array is `p = e[1]` (length 260) [O]. **Ad-only entries have `e[1] = null`; the ad payload is in `e[5]`, its place array is in `e[5][15]`, and its click URLs are `/aclk?...`** [O, run `ev_3235...`, where two ad entries came first]. The place detail response uses **the same 260-slot schema at `d[6]`** [O]. The detail version has 12 extra populated slots and none missing.

| Field | Path in `p` | Example / note |
|---|---|---|
| Name | `[11]` | "Zia Dental Care & Aesthetics" [O] |
| Full address | `[18]` (name + address), `[39]` (address only) | [O] |
| Address parts | `[2]` (lines), `[82]` [neighborhood, street, street, city], `[183]` (structured), `[14]` neighborhood, `[166]` "Karachi, Pakistan", `[243]` "PK" | [O] |
| Phone | `[178][0][0]` "+92 300 2278864"; `[178][0][3]` digits; `[178][0][1]` national/intl variants | 19 of 20 entries had one [O] |
| Website | `[7][0]` URL, `[7][1]` domain | 17 of 20 [O]. Values include WhatsApp, Instagram and Netlify URLs, so normalise them [O] |
| Rating | `[4][7]` (4.9) | 20 of 20 [O] |
| Review count | `[4][8]` (1341); `[4][3][1]` "1,341 reviews"; `[4][3][0]` reviews URL with `placeid=` | [O] |
| Categories | `[13]` list, primary = `[13][0]` | [O] |
| Type enum | `[88][1]` "SearchResult.TYPE_DENTIST" | [O] |
| Lat / lng | `[9][2]`, `[9][3]` | [O] |
| Feature id | `[10]` "0x3eb33dd977094077:0xf991a85dab6d0f0f" | [O] |
| Place id | `[78]` "ChIJ..." | [O] |
| KG mid | `[89]` "/g/11jp0bs3_g" | [O] |
| ID bundle | `[227][0]` = [fid, -, -, kgmid, place_id, numeric id, owner gaia id] | [O] |
| CID | int(second half of fid) = 17983339907328577295 | [I]. The numeric id at `[227][0][5]` (1729...) is **not** equal to this |
| Owner | `[57][1]` "(Owner)" label, `[57][2]` gaia id | [O] |
| Hours | `[203]` (weekly), `[118]` online service hours | [O] |
| Timezone | `[30]` | [O] |
| Booking link | `[75]` | [O] |
| Photos / logo | `[37]`, `[72]`, `[157]` | [O] |
| Description (detail only) | `[154][0][0]` | [O] |
| Canonical place URL (detail only) | `[42]` | [O] |

### Pagination and scrolling mechanics

- The first page arrives by the preloaded `/search?tbm=map` request with 20 organic results [O].
- In run `ev_47cd...`, focusing the last card twice (5 s waits) scrolled the feed to its end. **No further `/search` or `/maps/preview` request fired** [O]. The feed ended with a "Back to top" button and the banner *"You're seeing a limited view of Google Maps"* (screenshot) [O].
- That banner text was not found in any captured body. It is probably rendered from a lazily loaded module or from message ids [I].
- Pressing End on `div[role=feed]` (runs 1 and 2) did nothing [O].
- **Conclusion:** in a logged-out, fresh-profile, headless session, the list is capped at the first 20 results [O for this query/IP]. Whether a headed browser, a warmed profile or another region lifts the cap is unknown.

### Anti-bot and variability signals (Maps)

- No CAPTCHA, no `/sorry/` page and no consent page. Status 200 throughout [O].
- BotGuard `/js/bg/*.js` loads on every visit [O].
- An inline error reporter tests `navigator.userAgent` against `/HeadlessChrome|PhantomJS|.../`. It appears to suppress error reports only, not to block [I from code context]. Edge headless passed.
- Result order changed between loads: indices 5–8 swapped between run 2 and run 4 [O]. Sponsored entries appeared in one load out of three [O].
- The "limited view" mode is itself a degradation signal [O].
- `pb` strings embed client/data versions (`!69i802`) and session `ei` tokens [O]. A replayed static URL will age [I].

## 2. Meta Ad Library (logged out)

**Loads without login [O].** The cookie banner did not appear from this IP.

### Endpoints

| Step | Request | Observation |
|---|---|---|
| 1 | GET `/ads/library/?...` | **HTTP 403** with a ~480 B page that POSTs `/__rd_verify_<token>?challenge=3` and then calls `location.reload()` [O]. A JS cookie challenge; the browser cleared it automatically |
| 2 | GET `/ads/library/?...` (reload) | 200, 758 KB HTML. **The first page of ads is inline** in `<script type="application/json" data-sjs>` → `ScheduledServerJS` → `ad_library_main.search_results_connection` with `count: 9677` and 30 results [O]. The same blob also has `"xfb_ad_library_is_captcha_required": false` and the `LSD` token [O] |
| 3 | POST `/api/graphql/` `fb_api_req_friendly_name=AdLibraryFilterContextProviderQuery`, `doc_id=29650582277919185` | Filter facets (`dynamic_filter_options`: languages, pages with counts) [O] |
| 4 | POST `/api/graphql/` `AdLibrarySearchPaginationQuery`, `doc_id=24922295957467452` | Fired twice on scroll. Variables include `cursor` (= the previous `page_info.end_cursor`), `first: 10`, `queryString`, `countries:["GB"]`, `activeStatus`, `searchType:"keyword_unordered"`, `sessionID` (UUID), `v:"2b24b8"` [O] |

Form fields on every GraphQL POST: `av=0`, `__user=0`, `__a=1`, `__comet_req=94`, `lsd`, `jazoest`, `__dyn`, `__csr`, `__hs`, `__hsi`, `__rev`, `__spin_r/b/t`, `__s`, `__req`, `server_timestamps`, `doc_id`, `variables` [O]. The response is plain JSON (`{"data":..., "extensions":{"is_final":true}}`) served as `text/html`, with no `for (;;);` prefix [O].

### Fields per ad (`edges[].node.collated_results[]`) [O]

`ad_archive_id`, `collation_id`, `collation_count`, `page_id`, `page_name`, `is_active`, `start_date` / `end_date` (unix seconds), `publisher_platform` (e.g. FACEBOOK, INSTAGRAM, AUDIENCE_NETWORK), `categories`, `gated_type`, `spend`/`reach_estimate`/`currency` (null for commercial ads), `targeted_or_reached_countries`.

`snapshot` adds: `page_profile_uri`, `page_categories`, `page_like_count`, `page_profile_picture_url`, `body.text`, `title`, `caption`, `cta_text`, `cta_type`, `link_url`, `link_description`, `display_format`, `images[]`, `videos[]`, `cards[]`.

Pagination is cursor-based with `page_info {end_cursor, has_next_page}` [O].

## Explicit unknowns

1. The Maps page-2 request shape: the offset field and whether `/search?tbm=map` or batchexecute is used. It was never triggered.
2. Whether the 20-result "limited view" cap also applies in headed mode, with a warmed profile, from other countries, or after sign-in.
3. Only 16 cards were visible above the banner in run 4, but the response held 20. It is unclear whether the UI drops some entries in limited view.
4. What `[227][0][5]` (the numeric id) and `[61]`, `[67]`, `[258]` mean. CID derivation is [I].
5. What `T4jwAf` and `r4skrb` do (both aborted).
6. How long the Meta `doc_id` values, the `v` hash and the `__rd_verify` challenge stay valid. Whether non-browser clients can reuse the challenge cookie was **not tested**, on purpose.
7. The Meta consent flow for UK/EU IPs. No banner was shown here.

## Implications for LeadForge's Maps engine

- **Parse responses inside the browser.** Playwright workers should load the real search URL and intercept the `/search?tbm=map` and `/maps/preview/place` responses with `page.on("response")`. Then strip `)]}'` and walk `d[64][i][1]` (or `d[6]` for a detail response). Do not scrape the DOM. One schema covers list and detail, and phone, website, rating, review count, coordinates, categories and all IDs are already in the list response. A detail request is only needed for description, canonical URL and some extras.
- **Avoid direct-request replay for now.** The `pb` strings are 1.6 KB, carry session `ei` and version pins, and the page also loads BotGuard. Replaying the URL without a browser is likely to age quickly or get flagged [I]. Treat it as a later optimisation that needs its own canary tests.
- **Plan around the 20-result cap.** Logged-out sessions here received exactly one page. To cover a city, split the work geographically, for example a grid of `/maps/search/<q>/@lat,lng,zoom` or narrower queries per neighbourhood. Do not count on infinite scroll. Deduplicate on feature id / `place_id`.
- **Fragile points, ranked:**
  1. The numeric array indices (`64`, `[4][7]`, `[178][0][0]`, ...). Build a schema-probe test that checks known anchors on a canary query every day.
  2. Ad entries mixed into `d[64]`. Skip entries where `e[1]` is null.
  3. The limited-view cap.
  4. Result-order drift. Don't use position as an identity.
  5. CSS selectors like `a.hfpxzc` and `div[role=feed]`, needed only for scrolling and clicking.
  6. The headless UA, which is currently tolerated but visible to the page.
- **Keep the volume low and the behaviour polite.** Run one worker per IP with jittered waits, and stop on `/sorry/`, a CAPTCHA, or responses with an empty `d[64]`.
- **Treat Meta Ad Library as a separate connector.** It is reachable logged out but gated by a JS challenge. Data is inline on the first page and comes from cursor GraphQL after that, keyed on `page_id`. Evaluate the official Ad Library API before scraping.
