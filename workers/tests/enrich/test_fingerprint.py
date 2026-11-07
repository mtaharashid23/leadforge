"""Website change detection for watched leads (Phase 4 plan Task 5)."""

from __future__ import annotations

from leadforge.enrich import fingerprint as fp


def make(**kw):
    base = {"ok": True, "title": "Stitch House | Embroidery in Lahore", "builder": ["WordPress"], "issues": ["no_ssl", "slow"],
            "emails": ["info@stitch.pk"], "phones": ["+924200000000"], "fails": 0}
    return {**base, **kw}


def test_first_crawl_has_nothing_to_compare():
    changes, stored = fp.diff(None, make())
    assert changes == [] and stored == make()


def test_rebuild_new_contacts_and_fixed_problems_are_reported():
    changes, _ = fp.diff(make(), make(builder=["Shopify"], emails=["info@stitch.pk", "orders@stitch.pk"], issues=["slow"],
                                    title="Stitch House | Custom patches & uniforms"))
    assert changes == [
        "Website rebuilt: WordPress → Shopify",
        "Website title changed to “Stitch House | Custom patches & uniforms”",
        "New contact published: orders@stitch.pk",
        "Fixed website problems: no ssl",
    ]


def test_small_title_edits_and_unchanged_sites_are_quiet():
    assert fp.diff(make(), make(title="Stitch House | Embroidery in Lahore 2026"))[0] == []
    assert fp.diff(make(), make())[0] == []


def test_offline_only_after_two_failed_checks_and_back_online():
    first_fail, stored = fp.diff(make(), {"ok": False})
    assert first_fail == [] and stored["fails"] == 1 and stored["builder"] == ["WordPress"]  # keep the last good view
    second_fail, stored = fp.diff(stored, {"ok": False})
    assert second_fail == ["Website went offline (failed two checks in a row)"] and stored["fails"] == 2
    assert fp.diff(stored, {"ok": False})[0] == []  # said once
    back, stored = fp.diff(stored, make())
    assert back == ["Website is back online"] and stored["fails"] == 0


def test_summary_is_short_and_says_how_many_more():
    assert fp.summary(["A", "B", "C", "D"]) == "A; B (+2 more)"
    long = fp.summary(["x" * 300])
    assert len(long) <= 200 and long.endswith("…")


def test_page_speed_is_not_a_website_change():
    """Gate check: "Fixed website problems: slow" between two crawls an hour apart was network noise."""
    slow = fp.make(True, "<title>A</title>", [], {"issues": ["slow", "no_https"]})
    fast = fp.make(True, "<title>A</title>", [], {"issues": ["no_https"]})
    assert slow["issues"] == ["no_https"]
    assert fp.diff(slow, fast)[0] == []
    stored_before_the_fix = {**fast, "issues": ["no_https", "slow"]}
    assert fp.diff(stored_before_the_fix, fast)[0] == []
