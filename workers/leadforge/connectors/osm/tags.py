"""Niche keyword -> OSM tag presets, in many languages (spec §6; extended by Phase 3 niche profiles).

Keywords and synonyms are compared in a Latin form (anyascii), so "Zahnarzt", "dentista", "طبيب أسنان"
and "ڈینٹسٹ" all find dentists. A multi-word keyword also matches on its words ("dental clinic" ->
dentist + clinic). Unknown keywords add no tags; the name search still runs for them.
"""

from __future__ import annotations

import re
import unicodedata

Tag = tuple[str, str]

PRESETS: dict[str, list[Tag]] = {
    "dentist": [("amenity", "dentist"), ("healthcare", "dentist")],
    "doctor": [("amenity", "doctors"), ("healthcare", "doctor")],
    "clinic": [("amenity", "clinic"), ("healthcare", "clinic")],
    "hospital": [("amenity", "hospital")],
    "pharmacy": [("amenity", "pharmacy"), ("healthcare", "pharmacy")],
    "optician": [("shop", "optician")],
    "veterinary": [("amenity", "veterinary")],
    "restaurant": [("amenity", "restaurant")],
    "fast food": [("amenity", "fast_food")],
    "cafe": [("amenity", "cafe")],
    "bakery": [("shop", "bakery")],
    "supermarket": [("shop", "supermarket"), ("shop", "convenience")],
    "salon": [("shop", "hairdresser"), ("shop", "beauty")],
    "hairdresser": [("shop", "hairdresser")],
    "beauty": [("shop", "beauty")],
    "gym": [("leisure", "fitness_centre"), ("leisure", "sports_centre")],
    "hotel": [("tourism", "hotel"), ("tourism", "guest_house")],
    "real estate": [("office", "estate_agent")],
    "lawyer": [("office", "lawyer")],
    "accountant": [("office", "accountant")],
    "insurance": [("office", "insurance")],
    "travel agency": [("shop", "travel_agency"), ("office", "travel_agent")],
    "bank": [("amenity", "bank")],
    "car repair": [("shop", "car_repair"), ("amenity", "car_repair")],
    "car dealer": [("shop", "car")],
    "fuel": [("amenity", "fuel")],
    "school": [("amenity", "school")],
    "kindergarten": [("amenity", "kindergarten")],
    "printing": [("craft", "printer"), ("shop", "copyshop")],
    "embroidery": [("craft", "embroiderer"), ("shop", "tailor")],
    "tailor": [("shop", "tailor"), ("craft", "tailor")],
    "clothes": [("shop", "clothes")],
    "shoes": [("shop", "shoes")],
    "jewelry": [("shop", "jewelry")],
    "electronics": [("shop", "electronics")],
    "mobile phone": [("shop", "mobile_phone")],
    "computer": [("shop", "computer")],
    "furniture": [("shop", "furniture")],
    "hardware": [("shop", "hardware"), ("shop", "doityourself")],
    "florist": [("shop", "florist")],
    "books": [("shop", "books"), ("shop", "stationery")],
    "laundry": [("shop", "laundry"), ("shop", "dry_cleaning")],
    "photographer": [("craft", "photographer"), ("shop", "photo")],
}

# Synonyms in many languages -> preset key. Any script; normalised the same way as the keywords.
SYNONYMS: dict[str, list[str]] = {
    "dentist": ["dentists", "dental", "dentista", "dentistas", "dentiste", "zahnarzt", "zahnarztpraxis", "zahnärzte",
                "dis hekimi", "diş hekimi", "طبيب اسنان", "طبيب أسنان", "عيادة اسنان", "ڈینٹسٹ", "دانتوں کا ڈاکٹر", "dandan"],
    "doctor": ["doctors", "physician", "gp", "medico", "médico", "medecin", "médecin", "arzt", "ärztin", "doktor", "hekim",
               "طبيب", "ڈاکٹر", "hakeem", "hakim"],
    "clinic": ["clinics", "clinica", "clínica", "clinique", "klinik", "praxis", "عيادة", "کلینک", "مطب", "matab"],
    "hospital": ["hospitals", "hospital", "hôpital", "krankenhaus", "hastane", "مستشفى", "ہسپتال", "aspatal"],
    "pharmacy": ["pharmacies", "chemist", "drugstore", "farmacia", "pharmacie", "apotheke", "eczane", "صيدلية", "فارمیسی",
                 "medical store", "dawakhana"],
    "optician": ["optical", "optics", "optica", "óptica", "opticien", "optiker", "gozluk", "نظارات", "عینک"],
    "veterinary": ["vet", "vets", "veterinarian", "veterinario", "veterinaire", "tierarzt", "veteriner", "بيطري"],
    "restaurant": ["restaurants", "restaurante", "ristorante", "gaststätte", "lokanta", "restoran", "مطعم", "ریسٹورنٹ",
                   "dhaba", "eatery", "diner"],
    "fast food": ["burger", "pizza", "shawarma", "takeaway", "take away", "fastfood", "وجبات سريعة"],
    "cafe": ["cafes", "café", "coffee", "coffee shop", "cafeteria", "kaffee", "kafe", "kahve", "مقهى", "كافيه", "کیفے", "chai"],
    "bakery": ["bakeries", "bakers", "panaderia", "panadería", "boulangerie", "pâtisserie", "bäckerei", "baeckerei", "firin",
               "fırın", "مخبز", "بیکری"],
    "supermarket": ["grocery", "groceries", "mart", "minimarket", "supermercado", "épicerie", "supermarkt", "market",
                    "بقالة", "سوبر ماركت", "کریانہ", "karyana", "general store"],
    "salon": ["salons", "hair salon", "beauty salon", "parlour", "parlor", "beauty parlour", "peluqueria", "peluquería",
              "salon de coiffure", "friseursalon", "kuafor", "kuaför", "صالون", "بیوٹی پارلر", "سیلون"],
    "hairdresser": ["barber", "barbers", "barbershop", "coiffeur", "friseur", "berber", "حلاق", "حجام", "nai"],
    "beauty": ["spa", "nails", "nail salon", "estetica", "esthétique", "kosmetik", "güzellik", "تجميل"],
    "gym": ["gyms", "fitness", "fitness center", "fitness centre", "gimnasio", "salle de sport", "fitnessstudio", "spor salonu",
            "نادي رياضي", "جم"],
    "hotel": ["hotels", "guest house", "guesthouse", "hostel", "motel", "hotel", "otel", "فندق", "ہوٹل"],
    "real estate": ["realtor", "realtors", "estate agent", "estate agents", "property", "properties", "inmobiliaria",
                    "agence immobilière", "immobilien", "emlak", "عقارات", "پراپرٹی"],
    "lawyer": ["lawyers", "attorney", "advocate", "law firm", "solicitor", "abogado", "avocat", "rechtsanwalt", "anwalt",
               "avukat", "محامي", "وکیل"],
    "accountant": ["accountants", "accounting", "chartered accountant", "contador", "comptable", "steuerberater",
                   "muhasebe", "محاسب"],
    "insurance": ["seguros", "assurance", "versicherung", "sigorta", "تأمين", "انشورنس"],
    "travel agency": ["travel agent", "travel agents", "travels", "tours", "agencia de viajes", "reisebüro", "seyahat",
                      "سفريات", "ٹریول"],
    "bank": ["banks", "banco", "banque", "bank", "banka", "بنك", "بینک", "مصرف"],
    "car repair": ["auto repair", "mechanic", "garage", "workshop", "taller", "garage automobile", "autowerkstatt",
                   "oto tamir", "ورشة", "ورکشاپ"],
    "car dealer": ["car showroom", "showroom", "auto dealer", "concesionario", "autohaus", "galeri", "معرض سيارات"],
    "fuel": ["petrol pump", "gas station", "petrol station", "filling station", "gasolinera", "tankstelle", "benzinlik",
             "محطة وقود", "پیٹرول پمپ"],
    "school": ["schools", "academy", "colegio", "escuela", "école", "schule", "okul", "مدرسة", "اسکول"],
    "kindergarten": ["nursery", "preschool", "montessori", "guarderia", "crèche", "kita", "anaokulu", "حضانة"],
    "printing": ["print shop", "printer", "printers", "press", "imprenta", "imprimerie", "druckerei", "matbaa", "مطبعة"],
    "embroidery": ["embroiderer", "bordado", "broderie", "stickerei", "nakış", "تطريز", "کڑھائی"],
    "tailor": ["tailors", "sastre", "couturier", "schneider", "terzi", "خياط", "درزی", "darzi"],
    "clothes": ["boutique", "clothing", "garments", "fashion", "ropa", "vêtements", "kleidung", "giyim", "ملابس", "کپڑے"],
    "shoes": ["shoe", "footwear", "zapateria", "chaussures", "schuhe", "ayakkabı", "أحذية", "جوتے"],
    "jewelry": ["jewellery", "jeweller", "jeweler", "jewellers", "gold", "joyeria", "bijouterie", "juwelier", "kuyumcu",
                "مجوهرات", "جیولرز"],
    "electronics": ["electronic", "electronica", "électronique", "elektronik", "إلكترونيات"],
    "mobile phone": ["mobile", "mobiles", "cell phone", "phone shop", "telefonia", "téléphonie", "handy", "cep telefonu",
                     "موبايل", "موبائل"],
    "computer": ["computers", "laptop", "laptops", "it shop", "informatica", "informatique", "bilgisayar", "كمبيوتر"],
    "furniture": ["furnitures", "muebles", "meubles", "möbel", "mobilya", "أثاث", "فرنیچر"],
    "hardware": ["hardware store", "ferreteria", "quincaillerie", "baumarkt", "hırdavat", "عدد", "ہارڈویئر"],
    "florist": ["flowers", "flower shop", "floristeria", "fleuriste", "blumen", "çiçekçi", "زهور", "پھول"],
    "books": ["bookshop", "bookstore", "stationery", "libreria", "librairie", "buchhandlung", "kitabevi", "مكتبة", "کتب"],
    "laundry": ["dry cleaner", "dry cleaners", "lavanderia", "pressing", "wäscherei", "kuru temizleme", "مغسلة", "لانڈری"],
    "photographer": ["photography", "photo studio", "fotografo", "photographe", "fotograf", "مصور", "فوٹوگرافر"],
}


def normalise(text: str) -> str:
    """Same Latin, lower-case, single-spaced form for keywords and synonyms in any script."""
    from anyascii import anyascii

    s = anyascii(unicodedata.normalize("NFKC", text or "")).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return " ".join(s.split())


def _build_index() -> dict[str, str]:
    index = {normalise(k): k for k in PRESETS}
    for key, words in SYNONYMS.items():
        for w in words:
            index.setdefault(normalise(w), key)
    return index


_INDEX = _build_index()


def preset_for(keyword: str) -> str | None:
    return _INDEX.get(normalise(keyword))


def _keys(k: str) -> list[str]:
    """Whole keyword first; otherwise its longest known phrases ("real estate agency" -> "real estate")."""
    if k in _INDEX:
        return [_INDEX[k]]
    words = k.split()
    found: list[str] = []
    used = [False] * len(words)
    for size in range(len(words) - 1, 0, -1):
        for i in range(len(words) - size + 1):
            if any(used[i:i + size]):
                continue
            phrase = " ".join(words[i:i + size])
            if phrase in _INDEX and len(phrase) >= 3:
                found.append(_INDEX[phrase])
                used[i:i + size] = [True] * size
    return found


def tags_for(keywords: list[str]) -> list[Tag]:
    """Deduplicated OSM (key, value) pairs for the known keywords and phrases inside them."""
    out: list[Tag] = []
    for kw in keywords:
        for key in _keys(normalise(kw)):
            for t in PRESETS.get(key, []):
                if t not in out:
                    out.append(t)
    return out
