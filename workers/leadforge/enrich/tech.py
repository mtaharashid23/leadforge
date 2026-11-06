"""Own technology fingerprints (spec §7 stage 5a). Small, explicit rules over HTML, response headers
and cookie names. Each hit records what matched so the UI can show the evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    name: str
    category: str  # cms | builder | ecommerce | analytics | ads | chat | booking | server | framework
    html: str | None = None  # regex over raw HTML
    header: tuple[str, str] | None = None  # (header name, regex over its value)
    cookie: str | None = None  # regex over cookie names
    id_re: str | None = None  # regex with one group: the account/container id
    version_re: str | None = None


RULES: list[Rule] = [
    Rule("WordPress", "cms", html=r"/wp-content/|/wp-includes/|<meta[^>]+generator[^>]+WordPress",
         version_re=r"<meta[^>]+generator[^>]+WordPress\s*([\d.]+)"),
    Rule("Joomla", "cms", html=r"<meta[^>]+generator[^>]+Joomla|/media/jui/"),
    Rule("Drupal", "cms", html=r"<meta[^>]+generator[^>]+Drupal|/sites/default/files/", header=("x-generator", r"Drupal")),
    Rule("Wix", "builder", html=r"static\.wixstatic\.com|wix-code|<meta[^>]+generator[^>]+Wix", header=("x-wix-request-id", r".")),
    Rule("Squarespace", "builder", html=r"static1\.squarespace\.com|Squarespace\.Constants"),
    Rule("Webflow", "builder", html=r"assets\.website-files\.com|data-wf-page|<meta[^>]+generator[^>]+Webflow"),
    Rule("GoDaddy Website Builder", "builder", html=r"img1\.wsimg\.com/isteam|godaddy\.com/websites"),
    Rule("Shopify", "ecommerce", html=r"cdn\.shopify\.com|Shopify\.theme", cookie=r"^_shopify_"),
    Rule("WooCommerce", "ecommerce", html=r"woocommerce|wc-ajax"),
    Rule("Google Analytics 4", "analytics", html=r"gtag/js\?id=G-[A-Z0-9]+|gtag\(\s*['\"]config['\"]\s*,\s*['\"]G-",
         id_re=r"\b(G-[A-Z0-9]{6,12})\b"),
    Rule("Universal Analytics", "analytics", html=r"\bUA-\d{4,10}-\d{1,4}\b", id_re=r"\b(UA-\d{4,10}-\d{1,4})\b"),
    Rule("Google Tag Manager", "analytics", html=r"googletagmanager\.com/gtm\.js|GTM-[A-Z0-9]{4,9}", id_re=r"\b(GTM-[A-Z0-9]{4,9})\b"),
    Rule("Meta Pixel", "ads", html=r"fbq\(\s*['\"]init['\"]|connect\.facebook\.net/[^\"']*/fbevents\.js",
         id_re=r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{8,20})['\"]"),
    Rule("Google Ads", "ads", html=r"googleadservices\.com|gtag/js\?id=AW-|['\"]AW-\d{6,12}['\"]", id_re=r"\b(AW-\d{6,12})\b"),
    Rule("Hotjar", "analytics", html=r"static\.hotjar\.com|hotjar\.com/c/hotjar-"),
    Rule("Tawk.to", "chat", html=r"embed\.tawk\.to"),
    Rule("Intercom", "chat", html=r"widget\.intercom\.io|intercomSettings"),
    Rule("Crisp", "chat", html=r"client\.crisp\.chat"),
    Rule("WhatsApp widget", "chat", html=r"wa\.me/\d+|api\.whatsapp\.com/send"),
    Rule("Calendly", "booking", html=r"calendly\.com/"),
    Rule("Setmore", "booking", html=r"setmore\.com/"),
    Rule("Booksy", "booking", html=r"booksy\.com/"),
    Rule("Fresha", "booking", html=r"fresha\.com/"),
    Rule("Practo", "booking", html=r"practo\.com/"),
    Rule("Marham", "booking", html=r"marham\.pk/"),
    Rule("Cloudflare", "server", header=("server", r"cloudflare")),
    Rule("Nginx", "server", header=("server", r"nginx")),
    Rule("Apache", "server", header=("server", r"apache")),
    Rule("LiteSpeed", "server", header=("server", r"litespeed")),
    Rule("PHP", "framework", header=("x-powered-by", r"php")),
    Rule("ASP.NET", "framework", header=("x-powered-by", r"asp\.net")),
    Rule("Next.js", "framework", html=r"/_next/static/|__NEXT_DATA__"),
    Rule("React", "framework", html=r"data-reactroot|react-dom(\.production)?\.min\.js"),
]

_COMPILED = [(r, re.compile(r.html, re.I) if r.html else None) for r in RULES]


def detect(html: str, headers: dict[str, str], cookies: set[str]) -> list[dict]:
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    found: list[dict] = []
    for rule, html_re in _COMPILED:
        evidence = None
        if html_re is not None and (m := html_re.search(html or "")):
            evidence = m.group(0)[:80]
        elif rule.header and re.search(rule.header[1], headers.get(rule.header[0], ""), re.I):
            evidence = f"{rule.header[0]}: {headers[rule.header[0]][:60]}"
        elif rule.cookie and any(re.search(rule.cookie, c) for c in cookies):
            evidence = "cookie " + next(c for c in cookies if re.search(rule.cookie, c))
        if evidence is None:
            continue
        hit = {"name": rule.name, "category": rule.category, "evidence": evidence}
        if rule.id_re and (m := re.search(rule.id_re, html or "")):
            hit["id"] = m.group(1)
        if rule.version_re and (m := re.search(rule.version_re, html or "", re.I)):
            hit["version"] = m.group(1)
        found.append(hit)
    return found
