"""Niche keyword -> OSM tag presets (practical subset, extend as needed)."""

from __future__ import annotations

Tag = tuple[str, str]

PRESETS: dict[str, list[Tag]] = {
    "dentist": [("amenity", "dentist"), ("healthcare", "dentist")],
    "doctor": [("amenity", "doctors"), ("healthcare", "doctor")],
    "clinic": [("amenity", "clinic"), ("healthcare", "clinic")],
    "hospital": [("amenity", "hospital")],
    "pharmacy": [("amenity", "pharmacy"), ("healthcare", "pharmacy")],
    "restaurant": [("amenity", "restaurant")],
    "cafe": [("amenity", "cafe")],
    "bakery": [("shop", "bakery")],
    "salon": [("shop", "hairdresser"), ("shop", "beauty")],
    "hairdresser": [("shop", "hairdresser")],
    "beauty": [("shop", "beauty")],
    "gym": [("leisure", "fitness_centre"), ("leisure", "sports_centre")],
    "hotel": [("tourism", "hotel"), ("tourism", "guest_house")],
    "real estate": [("office", "estate_agent")],
    "lawyer": [("office", "lawyer")],
    "accountant": [("office", "accountant")],
    "car repair": [("shop", "car_repair"), ("amenity", "car_repair")],
    "school": [("amenity", "school")],
    "printing": [("craft", "printer"), ("shop", "copyshop")],
    "embroidery": [("craft", "embroiderer"), ("shop", "tailor")],
    "tailor": [("shop", "tailor"), ("craft", "tailor")],
    "clothes": [("shop", "clothes")],
}

ALIASES: dict[str, str] = {
    "dentists": "dentist", "dental": "dentist", "doctors": "doctor", "clinics": "clinic",
    "hospitals": "hospital", "pharmacies": "pharmacy", "chemist": "pharmacy",
    "restaurants": "restaurant", "cafes": "cafe", "coffee shop": "cafe", "bakeries": "bakery",
    "salons": "salon", "hair salon": "hairdresser", "barber": "hairdresser", "spa": "beauty",
    "gyms": "gym", "fitness": "gym", "hotels": "hotel", "realtor": "real estate",
    "estate agent": "real estate", "property": "real estate", "lawyers": "lawyer",
    "attorney": "lawyer", "law firm": "lawyer", "accountants": "accountant",
    "accounting": "accountant", "auto repair": "car repair", "mechanic": "car repair",
    "garage": "car repair", "schools": "school", "print shop": "printing", "printer": "printing",
    "tailors": "tailor", "boutique": "clothes", "clothing": "clothes",
}


def tags_for(keywords: list[str]) -> list[Tag]:
    """Deduplicated OSM (key, value) pairs for the known keywords; unknown ones are skipped."""
    out: list[Tag] = []
    for kw in keywords:
        k = " ".join(kw.lower().split())
        k = ALIASES.get(k, k)
        for t in PRESETS.get(k, []):
            if t not in out:
                out.append(t)
    return out
