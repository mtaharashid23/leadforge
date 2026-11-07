"""Public review signals from the business's own structured data (Phase 4 plan Task 4)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from leadforge.enrich import reviews
from leadforge.enrich.extract import extract
from leadforge.scoring.score import score


def ld(obj) -> str:
    return f'<script type="application/ld+json">{json.dumps(obj)}</script>'


def test_aggregate_rating_and_newest_review_date_from_nested_json_ld():
    html = ld({"@type": "Restaurant", "name": "Grill", "aggregateRating": {"@type": "AggregateRating", "ratingValue": "4.6", "reviewCount": "120"},
               "review": [{"@type": "Review", "datePublished": "2026-05-02", "reviewRating": {"ratingValue": 5}},
                          {"@type": "Review", "datePublished": "2026-01-10", "reviewRating": {"ratingValue": 2}}]})
    r = reviews.from_jsonld(extract(html, "https://grill.test/", "US").jsonld, "https://grill.test/")
    assert r["rating"] == 4.6 and r["count"] == 120 and r["newest"] == datetime(2026, 5, 2, tzinfo=timezone.utc)
    assert r["summary"] == "4.6★ from 120 reviews on its website (newest May 2026)"
    assert r["evidence_url"] == "https://grill.test/"


def test_ratings_on_other_scales_are_normalised_and_junk_is_ignored():
    ten = ld({"@type": "LocalBusiness", "aggregateRating": {"ratingValue": 9, "bestRating": 10, "ratingCount": 40}})
    assert reviews.from_jsonld(extract(ten, "https://a.test/", "US").jsonld, "https://a.test/")["rating"] == 4.5
    for bad in ({"@type": "LocalBusiness", "aggregateRating": {"ratingValue": "great", "reviewCount": "many"}},
                {"@type": "LocalBusiness", "aggregateRating": {"ratingValue": 7, "reviewCount": 3}},  # out of range on a 5 scale
                {"@type": "LocalBusiness", "name": "No reviews"}):
        assert reviews.from_jsonld(extract(ld(bad), "https://a.test/", "US").jsonld, "https://a.test/") is None


def test_site_review_count_fills_size_when_maps_has_none():
    biz = {"name": "Grill", "categories": ["Restaurant"], "website": "https://grill.test", "enrich_note": None,
           "site_audit": {"issues": []}, "rating": 4.5, "review_count": None}
    sig = {"kind": "reviews", "source": "site", "summary": "4.6★ from 120 reviews on its website", "observed_at": None,
           "data": {"rating": 4.6, "count": 120}}
    without = score(biz, [], ["restaurant"])
    with_site = score(biz, [], ["restaurant"], signals=[sig])
    assert without.parts["size"] == 2 and with_site.parts["size"] == 5
    assert with_site.reasons["size"] == "120 reviews (published on its website)"
    assert score({**biz, "review_count": 8}, [], ["restaurant"], signals=[sig]).parts["size"] == 2  # a counted source wins
