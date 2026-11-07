"""What a business website looked like at a crawl, and what changed since the previous one (Phase 4
Task 5, change monitoring). Changes worth a salesperson's attention: a rebuild on another platform, a new
title (repositioning), new contact details, fixed problems, and the site going offline or coming back.
One failed check is not "offline" (networks blip): it takes two in a row."""

from __future__ import annotations

import re

from selectolax.parser import HTMLParser

_SITE_TECH = ("cms", "builder", "ecommerce")
# Measured per visit, so they flip with network noise (gate check: "Fixed website problems: slow" between two
# crawls an hour apart). Not a change in the website itself.
_VOLATILE_ISSUES = frozenset({"slow"})
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def make(ok: bool, home_html: str | None = None, tech_found: list[dict] | None = None, site_audit: dict | None = None,
         emails: set[str] | None = None, phones: set[str] | None = None) -> dict:
    if not ok:
        return {"ok": False}
    title = ""
    if home_html:
        node = HTMLParser(home_html).css_first("title")
        title = " ".join((node.text() if node else "").split())[:200]
    return {
        "ok": True,
        "title": title,
        "builder": sorted({t["name"] for t in tech_found or [] if t.get("category") in _SITE_TECH}),
        "issues": sorted(i for i in (site_audit or {}).get("issues") or [] if i not in _VOLATILE_ISSUES),
        "emails": sorted(emails or []),
        "phones": sorted(phones or []),
        "fails": 0,
    }


def _words(title: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(title or "")}


def diff(old: dict | None, new: dict) -> tuple[list[str], dict]:
    """(human-readable changes, fingerprint to store)."""
    if not new.get("ok"):
        if old is None:
            return [], {"ok": False, "fails": 1}
        fails = int(old.get("fails", 0)) + 1
        stored = {**old, "fails": fails}  # keep the last good view to compare with when it comes back
        return (["Website went offline (failed two checks in a row)"] if fails == 2 else []), stored
    if old is None:
        return [], new

    changes: list[str] = []
    if int(old.get("fails", 0)) >= 2:
        changes.append("Website is back online")
    if old.get("ok", True) and old.get("title") is not None:
        before, after = old.get("builder") or [], new["builder"]
        if after and set(after) != set(before):
            changes.append(f"Website rebuilt: {', '.join(before)} → {', '.join(after)}" if before
                           else f"Website now built on {', '.join(after)}")
        a, b = _words(old.get("title", "")), _words(new["title"])
        if a and b and len(a & b) / len(a | b) < 0.5:
            changes.append(f"Website title changed to “{new['title']}”")
        added = [c for c in new["emails"] if c not in (old.get("emails") or [])] + \
                [c for c in new["phones"] if c not in (old.get("phones") or [])]
        changes += [f"New contact published: {c}" for c in added[:3]]
        fixed = [i for i in old.get("issues") or [] if i not in new["issues"] and i not in _VOLATILE_ISSUES]  # old fingerprints may still hold "slow"
        if fixed:
            changes.append("Fixed website problems: " + ", ".join(i.replace("_", " ") for i in fixed[:4]))
    return changes, new


def summary(changes: list[str]) -> str:
    """One line for the drawer and the bell: the first two changes, then how many more (full list in data)."""
    text = "; ".join(changes[:2])
    if len(text) > 200:
        text = text[:199].rstrip() + "…"
    return text + (f" (+{len(changes) - 2} more)" if len(changes) > 2 else "")
