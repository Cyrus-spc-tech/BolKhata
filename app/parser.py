"""Rule-based parser for spoken khata commands in Hindi, Hinglish and English.

Returns a dict: {intent, name, amount} where intent is one of
credit | payment | query | summary | unknown.
"""
import re

DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

NUM_WORDS = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11,
    "barah": 12, "pandrah": 15, "bees": 20, "pachis": 25, "tees": 30, "chalis": 40,
    "pachas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
    "dedh": 150, "dhai": 250, "adhai": 250,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7,
    "आठ": 8, "नौ": 9, "दस": 10, "बीस": 20, "तीस": 30, "चालीस": 40, "पचास": 50,
    "साठ": 60, "सत्तर": 70, "अस्सी": 80, "नब्बे": 90, "डेढ़": 150, "ढाई": 250,
}
SAU = {"sau", "सौ"}
HAZAAR = {"hazaar", "hajar", "hazar", "हज़ार", "हजार", "thousand"}

PARTICLES = r"(?:ka|ki|ke|ne|ko|का|की|के|ने|को)"
PAYMENT = ["diye", "diya", "de diye", "de diya", "jama", "paid", "pay ", "returned",
           "wapas", "chukaye", "chukaya", "दिए", "दिया", "दिये", "जमा", "चुकाए", "चुकाया", "वापस"]
CREDIT = ["udhaar", "udhar", "udhari", "credit", "liya", "le gaye", "le gayi", "lega",
          "उधार", "उधारी", "लिया", "ले गए", "ले गया"]
QUERY = ["kitna", "kitne", "how much", "balance", "baaki hai", "kya baaki",
         "कितना", "कितने", "बाकी है", "बैलेंस"]
SUMMARY = ["sabka", "sab ka", "sabka hisaab", "total", "list", "kul baaki", "सबका", "सब का", "हिसाब", "कुल"]


def _words_to_number(tokens):
    total, current, found = 0, 0, False
    for t in tokens:
        if t in SAU:
            current = (current or 1) * 100
            found = True
        elif t in HAZAAR:
            total += (current or 1) * 1000
            current, found = 0, True
        elif t in NUM_WORDS:
            current += NUM_WORDS[t]
            found = True
        elif found:
            break
    return (total + current) if found else None


def extract_amount(text):
    m = re.search(r"\d+(?:\.\d+)?", text)
    if m:
        return float(m.group()) if "." in m.group() else int(m.group())
    return _words_to_number(text.split())


def extract_name(text):
    m = re.match(r"^\s*(?:add|note|likh|write)?\s*(.+?)\s+" + PARTICLES + r"(?:\s|$)", text, re.I)
    if m:
        return m.group(1).strip()
    m = re.search(r"\b(?:for|to|from)\s+(.+?)(?:\s+\d|\s+(?:ka|ne)\b|$)", text, re.I)
    return m.group(1).strip() if m else None


def has_any(text, words):
    return any(w in text for w in words)


def normalize_name(name):
    n = re.sub(r"\b(ji|जी|bhai|bhaiya|bhaiyya|ben|didi|uncle|aunty|sahab|saheb)\b", "", name.lower())
    return re.sub(r"\s+", " ", n).strip()


def parse(text):
    t = text.translate(DEV_DIGITS).lower().strip().rstrip("?.!।")
    amount = extract_amount(t)
    name = extract_name(t)

    if has_any(t, SUMMARY) and not name:
        return {"intent": "summary", "name": None, "amount": None}
    if has_any(t, QUERY) and name and amount is None:
        return {"intent": "query", "name": name, "amount": None}
    if name and amount is not None:
        if has_any(t, PAYMENT):
            return {"intent": "payment", "name": name, "amount": amount}
        if has_any(t, CREDIT) or "likh" in t or "लिख" in t:
            return {"intent": "credit", "name": name, "amount": amount}
    return {"intent": "unknown", "name": name, "amount": amount}
