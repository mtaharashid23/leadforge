"""Stage 2: role / free-provider / disposable lists. Small in-repo lists (our own, no licence issue)."""

from __future__ import annotations

ROLE = frozenset("""
info contact contacts hello hi office admin administrator sales support help enquiries enquiry inquiries inquiry
booking bookings appointments appointment reception frontdesk team mail email marketing accounts billing finance
hr jobs careers service services customerservice care orders order shop store clinic hospital dental dentist
""".split())

FREE = frozenset("""
gmail.com googlemail.com yahoo.com yahoo.co.uk yahoo.co.in ymail.com rocketmail.com hotmail.com hotmail.co.uk
outlook.com live.com msn.com icloud.com me.com mac.com aol.com proton.me protonmail.com gmx.com gmx.net gmx.de
yandex.com yandex.ru mail.ru zoho.com zohomail.com mail.com web.de inbox.com hey.com fastmail.com tutanota.com
""".split())

DISPOSABLE = frozenset("""
mailinator.com guerrillamail.com guerrillamail.net sharklasers.com 10minutemail.com tempmail.com temp-mail.org
yopmail.com trashmail.com getnada.com dispostable.com maildrop.cc throwawaymail.com fakeinbox.com mintemail.com
mohmal.com emailondeck.com tempail.com burnermail.io spamgourmet.com mailnesia.com moakt.com tempr.email
""".split())


def is_role(local: str) -> bool:
    return local.lower().split("+")[0] in ROLE


def is_free(domain: str) -> bool:
    return domain.lower() in FREE


def is_disposable(domain: str) -> bool:
    return domain.lower() in DISPOSABLE
