"""Tech fingerprints + site audit (Phase 2 plan Task 3)."""

from __future__ import annotations

import httpx

from leadforge.enrich import audit, crawl, robots, tech

WP_HTML = """<!doctype html><html><head><title>Smile Dental</title>
<meta name="generator" content="WordPress 6.4.2">
<link rel="stylesheet" href="/wp-content/themes/astra/style.css">
<script async src="https://www.googletagmanager.com/gtag/js?id=G-ABC123XYZ"></script>
<script>!function(f,b,e,v,n,t,s){};fbq('init', '1234567890123');</script>
<script src="https://embed.tawk.to/abc/default"></script>
</head><body><a href="https://calendly.com/smile/visit">Book</a><footer>© 2019 Smile Dental</footer></body></html>"""

MODERN_HTML = """<html><head><title>Bright</title><meta name="viewport" content="width=device-width">
<meta name="description" content="Family dentist"><script src="https://cdn.shopify.com/s/files/x.js"></script>
<script src="https://www.googletagmanager.com/gtm.js?id=GTM-K2ZZ9"></script></head>
<body>Copyright 2025–{year} Bright</body></html>"""


def names(found):
    return {t["name"] for t in found}


def test_detects_cms_analytics_pixel_chat_booking_with_ids():
    found = tech.detect(WP_HTML, {"x-powered-by": "PHP/8.1"}, set())
    assert {"WordPress", "Google Analytics 4", "Meta Pixel", "Tawk.to", "Calendly", "PHP"} <= names(found)
    by = {t["name"]: t for t in found}
    assert by["Google Analytics 4"]["id"] == "G-ABC123XYZ" and by["Meta Pixel"]["id"] == "1234567890123"
    assert by["WordPress"]["category"] == "cms" and by["WordPress"].get("version") == "6.4.2"


def test_detects_shopify_and_gtm_and_cookies():
    found = tech.detect(MODERN_HTML, {}, {"_shopify_y"})
    assert {"Shopify", "Google Tag Manager"} <= names(found)
    assert {t["name"]: t for t in found}["Google Tag Manager"]["id"] == "GTM-K2ZZ9"


def test_no_false_positives_on_plain_page():
    assert tech.detect("<html><body>Hello wordpress fans</body></html>", {}, set()) == []


def test_audit_flags_old_wordpress_site():
    a = audit.audit(WP_HTML, final_url="http://smile.pk/", ttfb_ms=2100, page_bytes=180_000, tls=None,
                    tech_found=tech.detect(WP_HTML, {}, set()), year=2026)
    assert a["https"] is False and a["copyright_year"] == 2019
    assert {"no_https", "no_viewport", "stale_copyright", "slow", "no_meta_description"} <= set(a["issues"])
    assert "no_analytics" not in a["issues"]


def test_audit_healthy_site_and_tls_expiry():
    html = MODERN_HTML.format(year=2026)
    a = audit.audit(html, final_url="https://bright.pk/", ttfb_ms=300, page_bytes=90_000,
                    tls=audit.TlsInfo(valid=True, days_left=12, error=None), tech_found=tech.detect(html, {}, set()), year=2026)
    assert a["issues"] == ["ssl_expiring"] and a["ssl_days_left"] == 12 and a["copyright_year"] == 2026


def test_audit_invalid_cert_and_no_analytics():
    html = "<html><head><title>x</title><meta name=viewport content=width=device-width><meta name=description content=d></head></html>"
    a = audit.audit(html, final_url="https://x.pk/", ttfb_ms=100, page_bytes=1000,
                    tls=audit.TlsInfo(valid=False, days_left=None, error="certificate has expired"), tech_found=[], year=2026)
    assert set(a["issues"]) == {"ssl_invalid", "no_analytics"}


def test_crawl_keeps_homepage_signals(monkeypatch):
    robots.clear_cache()
    monkeypatch.setattr(crawl, "is_public_host", lambda host: True)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, headers={"content-type": "text/html", "server": "nginx", "set-cookie": "_shopify_y=1; Path=/"},
                              text=MODERN_HTML.format(year=2026))

    r = crawl.crawl_site("https://bright.test", "PK", transport=httpx.MockTransport(handler), min_interval=0)
    assert r.status == "ok" and r.home is not None
    assert r.home.headers["server"] == "nginx" and "_shopify_y" in r.home.cookies
    assert r.home.page_bytes > 100 and r.home.ttfb_ms >= 0 and "cdn.shopify.com" in r.home.html
