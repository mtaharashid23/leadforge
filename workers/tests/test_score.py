from leadforge.scoring.score import score


def test_score_v0_breakdown_full_marks():
    biz = {"name": "Smile Dental Clinic", "categories": ["Dentist"], "website": "https://smile.pk",
           "phone_e164": "+922135871234", "email": "info@smile.pk", "rating": 4.7, "review_count": 120}
    contacts = [{"kind": "email", "value": "info@smile.pk"}, {"kind": "whatsapp", "value": "+923001234567"}]

    total, parts = score(biz, contacts, ["dentist"])

    assert parts == {"reach": 40, "website": 15, "evidence": 25, "fit": 20}
    assert total == 100


def test_score_v0_sparse_lead():
    biz = {"name": "Corner Shop", "categories": [], "website": None, "phone_e164": None, "email": None,
           "rating": None, "review_count": None}
    total, parts = score(biz, [], ["dentist"])
    assert total == 0 and parts == {"reach": 0, "website": 0, "evidence": 0, "fit": 0}


def test_score_partial_keyword_and_rating_only():
    biz = {"name": "Bright Smiles Dental", "categories": [], "website": None, "phone_e164": "+922100000000",
           "email": None, "rating": 3.5, "review_count": None}
    total, parts = score(biz, [], ["dental clinic"])
    assert parts["reach"] == 10 and parts["evidence"] == 5 and parts["fit"] == 10
    assert total == 25
