from pathlib import Path

from leadforge.enrich.extract import extract

FIX = Path(__file__).parent.parent / "fixtures" / "html"
BASE = "https://www.acme-dental.com/"


def load(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_mailto_and_obfuscated():
    r = extract(load("contact.html"), BASE, "US")
    assert "info@acme-dental.com" in r.emails  # mailto, ?subject stripped
    o = extract(load("obfuscated.html"), BASE, "US")
    assert {"sales@acme-dental.com", "help@ok.org", "reception@acme-dental.com"} <= o.emails


def test_cfemail_decode():
    html = '<a data-cfemail="3a53545c557a5b59575f175e5f544e5b5614595557">[email&#160;protected]</a>'
    assert extract(html, BASE, None).emails == {"info@acme-dental.com"}
    html2 = '<a href="/cdn-cgi/l/email-protection#3a53545c557a5b59575f175e5f544e5b5614595557">x</a>'
    assert extract(html2, BASE, None).emails == {"info@acme-dental.com"}


def test_jsonld_contacts():
    r = extract(load("contact.html"), BASE, "US")
    assert {"hello@acme-dental.com", "billing@acme-dental.com"} <= r.emails
    assert "+14155550199" in r.phones
    assert r.socials["instagram"] == "https://www.instagram.com/acmedental"
    assert any(n.get("@type") == "Dentist" for n in r.jsonld)


def test_phone_e164_with_region():
    r = extract(load("phones.html"), "https://clinic.pk/", "PK")
    assert "+922134567890" in r.phones
    assert "+923001234567" in r.phones
    assert all(len(p) > 8 for p in r.phones)
    c = extract(load("contact.html"), BASE, "US")
    assert "+14155550132" in c.phones  # tel: link and visible text collapse to one


def test_whatsapp_links():
    r = extract(load("contact.html"), BASE, "US")
    assert r.whatsapp == {"+14155550177", "+442071838750"}
    # numbers in plain text are never promoted to WhatsApp
    assert extract("<p>WhatsApp us on +1 415 555 0177</p>", BASE, "US").whatsapp == set()


def test_socials_ignore_share_links():
    r = extract(load("contact.html") + load("home.html"), BASE, "US")
    assert r.socials["linkedin"] == "https://www.linkedin.com/company/acme-dental"
    assert r.socials["youtube"] == "https://www.youtube.com/@acmedental"
    assert r.socials["facebook"] == "https://www.facebook.com/acmedental"
    assert "x" not in r.socials and "twitter" not in r.socials


def test_drops_asset_like_emails():
    o = extract(load("obfuscated.html"), BASE, "US")
    assert not any(
        bad in e for e in o.emails for bad in ("example.", "sentry", "wixpress", "@2x", ".png", ".jpg")
    )


def test_contact_links_same_site_only():
    r = extract(load("home.html"), BASE, None)
    assert "https://www.acme-dental.com/contact-us" in r.contact_links
    assert "https://www.acme-dental.com/about" in r.contact_links
    assert not any("other.example.org" in u or "blog" in u for u in r.contact_links)



def test_whatsapp_rejects_truncated_numbers():
    from leadforge.enrich.extract import extract
    html = '<a href="https://wa.me/92329216">chat</a><a href="https://wa.me/923002296732">chat</a>'
    assert extract(html, "https://x.pk/", "PK").whatsapp == {"+923002296732"}


def test_email_search_stays_fast_on_long_text_without_emails():
    """Live (Austin run): a page whose text had a very long run of letters/digits froze the worker in the
    email regex (quadratic scan). Only the text around each "@" is searched now."""
    import time

    from leadforge.enrich.extract import _emails_in

    for text in ("a" * 200_000, "x@" + "a-" * 60_000, "x@" + "a." * 60_000, ("b" * 5000 + "@") * 40, " " * 300_000, "\n \t" * 100_000):
        t = time.monotonic()
        _emails_in(text)
        assert time.monotonic() - t < 1.0, text[:20]
    assert _emails_in("a" * 50_000 + " write to sales@stitch.pk or info [at] stitch [dot] pk " + "z" * 50_000) == {"sales@stitch.pk", "info@stitch.pk"}


def test_obfuscated_emails_split_over_lines_are_found_again():
    """Review finding: bounding the whitespace around [at]/[dot] (to stop a slow path) lost
    pretty-printed forms that the old code found."""
    from leadforge.enrich.extract import _emails_in

    assert _emails_in("info\n            [at]\n            plumb.co.uk") == {"info@plumb.co.uk"}
    assert _emails_in("info    [at]    site    [dot]    com") == {"info@site.com"}
    assert _emails_in("info\n\n\n\n(at)\nsite.com") == {"info@site.com"}


def test_email_search_stays_fast_on_pages_dense_with_at_signs():
    import time

    from leadforge.enrich.extract import _emails_in

    for text in (("a" * 20 + "@") * 90_000, "a@" * 500_000, ("a" * 64 + "@") * 30_000):
        t = time.monotonic()
        _emails_in(text)
        assert time.monotonic() - t < 3.0, text[:30]


def test_contact_links_win_over_careers_words():
    """Review finding: "Book a job" (trades sites) was taken as a careers link, so the contact page was
    never crawled and its emails were lost."""
    html = '<a href="/careers">Careers</a><a href="/contact">Book a job</a><a href="/request-a-job">Request a job</a><a href="/join-us">Join us</a>'
    ex = extract(html, "https://plumb.test/", "GB")
    assert "https://plumb.test/contact" in ex.contact_links
    assert ex.careers_links == ["https://plumb.test/careers", "https://plumb.test/join-us"]
