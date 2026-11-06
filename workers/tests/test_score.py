from leadforge.scoring.score import score

FULL = {"name": "Smile Dental Clinic", "categories": ["Dentist"], "website": "https://smile.pk", "enrich_note": "ok",
        "phone_e164": "+922135871234", "phone_verdict": "verified", "email": "info@smile.pk", "rating": 4.7,
        "review_count": 120, "site_audit": {"issues": ["no_https", "no_viewport", "stale_copyright", "slow", "no_meta_description"]}}


def test_v1_renormalises_over_measured_dimensions():
    contacts = [{"kind": "email", "value": "info@smile.pk", "verdict": "valid"}]
    r = score(FULL, contacts, ["dentist"])
    assert r.parts == {"fit": 5, "need": 5, "timing": None, "reach": 5, "size": 5}
    assert r.measured == ["fit", "need", "reach", "size"]
    assert r.total == 100 and r.confidence == 0.8 and r.tier == "strong" and not r.provisional


def test_v1_sparse_lead_is_provisional():
    biz = {"name": "Corner Shop", "categories": [], "website": "https://corner.pk", "enrich_note": None,
           "phone_e164": None, "rating": None, "review_count": None}
    r = score(biz, [], ["dentist"])
    # only fit (0) and reach (0) measured → 40 % of the weight
    assert r.measured == ["fit", "reach"] and r.total == 0 and r.confidence == 0.4
    assert r.provisional and r.tier == "low"


def test_v1_no_website_is_high_need():
    biz = {"name": "Bright Smiles Dental", "categories": [], "website": None, "enrich_note": "no website",
           "phone_e164": "+922100000000", "phone_verdict": "plausible", "rating": 3.5, "review_count": None}
    r = score(biz, [], ["dental clinic"])
    assert r.parts["need"] == 5 and r.parts["fit"] == 3 and r.parts["reach"] == 2 and r.parts["size"] == 2
    assert r.reasons["need"] == "no website"


def test_v1_reach_from_verdicts():
    base = {**FULL, "phone_verdict": None}
    assert score(base, [{"kind": "email", "value": "a@smile.pk", "verdict": "likely_valid"}], ["dentist"]).parts["reach"] == 4
    assert score(base, [{"kind": "email", "value": "a@smile.pk", "verdict": "invalid"}], ["dentist"]).parts["reach"] == 0
    assert score(base, [{"kind": "whatsapp", "value": "+923001234567", "verdict": None}], ["dentist"]).parts["reach"] == 3
    assert score(base, [{"kind": "social", "value": "https://facebook.com/x", "verdict": None}], ["dentist"]).parts["reach"] == 1


def test_v1_healthy_site_is_low_need():
    r = score({**FULL, "site_audit": {"issues": []}}, [], ["dentist"])
    assert r.parts["need"] == 1 and r.reasons["need"] == "website looks healthy"


def test_fit_ignores_filler_words_in_partial_matches():
    from leadforge.scoring.score import _fit
    cosmetics = {"name": "Pakeeza Products", "categories": ["Cosmetics Store"]}
    supplier = {"name": "LST Tools", "categories": ["Electrical Equipment Supplier"]}
    printer = {"name": "Zaheer Printing Company", "categories": ["Screen printer"]}
    kws = ["embroidery shop", "promotional products", "uniform supplier", "screen printing"]
    assert _fit(cosmetics, kws)[0] == 0
    assert _fit(supplier, kws)[0] == 0
    assert _fit(printer, kws) == (3, "partial keyword match")
