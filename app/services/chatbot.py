import json
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session, joinedload
from app.config import settings
from app.models import ChatMessage, Order, Product
from app.services import business


def detect_language(text: str, preferred: str = "auto") -> str:
    if preferred in ("te", "hi", "en"):
        return preferred
    # Unicode script detection (most reliable)
    if re.search(r"[\u0C00-\u0C7F]", text):
        return "te"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"

    low = text.lower()
    te_words = (
        "eroju", "eeroju", "entha", "ammakalu", "jarigayi", "billu", "dhara",
        "dharalu", "unnayi", "takkuva", "chupinchu", "kavali", "chey", "cheyyi",
        "biyyam", "pappu", "chekkera", "paalu", "nune", "nela", "vaaram",
    )
    hi_words = (
        "aaj", "kitna", "kitni", "bikri", "hui", "hua", "banao", "dikhao",
        "daam", "kimat", "keemat", "kam", "samaan", "mahine", "hafte", "chawal",
        "cheeni", "doodh", "tel", "kal", "jodo", "banado", "kardo",
    )
    te_score = sum(1 for w in te_words if re.search(rf"\b{w}\b", low))
    hi_score = sum(1 for w in hi_words if re.search(rf"\b{w}\b", low))
    if te_score > hi_score and te_score > 0:
        return "te"
    if hi_score > te_score and hi_score > 0:
        return "hi"
    return "en"


def _fmt_money(amount: float, symbol: str = "₹") -> str:
    return f"{symbol}{amount:,.2f}".rstrip("0").rstrip(".") if amount == int(amount) else f"{symbol}{amount:,.2f}"


def _localized_prod_name(p: Product, lang: str) -> str:
    if lang == "te" and p.name_te:
        return f"{p.name_te} ({p.name_en})"
    if lang == "hi" and p.name_hi:
        return f"{p.name_hi} ({p.name_en})"
    return p.name_en


def _extract_order_ref(text: str) -> Optional[str]:
    m = re.search(r"\b(ORD-\d+)\b", text, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    m = re.search(r"\b(?:order|ఆర్డర్|ऑर्डर)\s*#?\s*(\d{3,6})\b", text, re.IGNORECASE)
    if m:
        return f"ORD-{m.group(1)}"
    return None


SPOKEN_NUMBERS = [
    # Telugu (multi-char/specific first)
    ("అర", "0.5"),
    ("ఒకటి", "1"),
    ("ఒక్క", "1"),
    ("ఒక", "1"),
    ("రెండు", "2"),
    ("మూడు", "3"),
    ("నాలుగు", "4"),
    ("ఐదు", "5"),
    ("ఆరు", "6"),
    ("ఏడు", "7"),
    ("ఎనిమిది", "8"),
    ("తొమ్మిది", "9"),
    ("పది", "10"),
    # Hindi
    ("आधा", "0.5"),
    ("डेढ़", "1.5"),
    ("ढाई", "2.5"),
    ("एक", "1"),
    ("दो", "2"),
    ("तीन", "3"),
    ("चार", "4"),
    ("पांच", "5"),
    ("पाँच", "5"),
    ("छह", "6"),
    ("छः", "6"),
    ("सात", "7"),
    ("आठ", "8"),
    ("नौ", "9"),
    ("दस", "10"),
    # English
    ("half", "0.5"),
    ("one", "1"),
    ("two", "2"),
    ("three", "3"),
    ("four", "4"),
    ("five", "5"),
    ("six", "6"),
    ("seven", "7"),
    ("eight", "8"),
    ("nine", "9"),
    ("ten", "10"),
]


def _normalize_spoken_numbers(text: str) -> str:
    """Convert spoken Telugu, Hindi, and English number words to digits."""
    out = text
    for word, digit in SPOKEN_NUMBERS:
        if word.isascii():
            out = re.sub(rf"\b{re.escape(word)}\b", digit, out, flags=re.IGNORECASE)
        else:
            # Match Telugu/Devanagari word bounded by whitespace, start/end, or punctuation
            out = re.sub(
                rf"(?<![\u0C00-\u0C7F\u0900-\u097F]){re.escape(word)}(?![\u0C00-\u0C7F\u0900-\u097F])",
                digit,
                out,
            )
    return out


def _extract_customer_name(text: str) -> str:
    bad_names = {
        "me", "today", "tomorrow", "now", "shop", "all", "this", "that",
        "walk-in", "customer", "items", "order", "stock",
        "ఈరోజు", "ఈ", "నాకు", "మనకు", "ఇవాళ", "నిన్న", "రేపు", "అన్ని",
        "आज", "मुझे", "हमें", "कल", "सभी",
    }

    # English: "for Ramesh" / "for Ramesh Kumar"
    m = re.search(
        r"\b(?:for|to|customer|under)\s+([A-Za-z][A-Za-z\s]{1,28}?)(?:\s*$|[.,;]|(?:\s+(?:add|order|with|items|paid|unpaid|not|pending|due|credit|baaki|baki|udhaar|udhar|pay|\d)))",
        text,
        re.IGNORECASE,
    )
    if m:
        candidate = m.group(1).strip()
        if candidate.lower() not in bad_names:
            return candidate.title()

    # Romanized Telugu / Hindi: "ramesh ki ...", "suresh ku ...", "ramesh ke liye ..."
    m = re.search(
        r"(?:^|[,\s])([A-Za-z]{2,20})\s+(?:ki|ku|kosam|ke\s+liye|ko)\b",
        text,
        re.IGNORECASE,
    )
    if m:
        candidate = m.group(1).strip()
        if candidate.lower() not in bad_names:
            return candidate.title()

    # Telugu: "రమేష్ కి ...", "రమేష్‌కి ...", "రమేష్ పేరు మీద ...", "రమేష్ కోసం ..."
    m = re.search(
        r"([\u0C00-\u0C7F]{2,20})\s*\u200c?(?:పేరు\s*మీద|పేరుతో|కోసం|కి|కు)(?=\s|$|,|\.)",
        text,
    )
    if m:
        candidate = m.group(1).strip()
        if candidate not in bad_names:
            return candidate

    # Hindi: "रमेश के लिए ...", "रमेश के नाम पर ...", "रमेश को ..."
    m = re.search(
        r"([\u0900-\u097F]{2,20})\s*(?:के\s*लिए|के\s*नाम\s*पर|के\s*नाम|को|का)(?=\s|$|,|\.)",
        text,
    )
    if m:
        candidate = m.group(1).strip()
        if candidate not in bad_names:
            return candidate

    return "Walk-in Customer"


def _parse_order_items(db: Session, text: str) -> List[Dict[str, Any]]:
    """Parse typed or spoken orders like '2 Basmati Rice, 1 Sugar' or 'రెండు కిలోల బియ్యం ఒక చక్కెర'."""
    products = db.query(Product).filter(Product.is_active == True).all()
    # Build sorted list of (alias_term, product) preferring longer specific phrases
    term_map: List[Tuple[str, Product]] = []
    for p in products:
        for t in business.product_search_terms(p):
            if len(t) >= 2:
                term_map.append((t, p))
    term_map.sort(key=lambda x: -len(x[0]))

    # Strip order numbers and normalize spoken Telugu/Hindi/English number words
    clean = re.sub(r"\bORD-\d+\b", " ", text, flags=re.IGNORECASE)
    clean = _normalize_spoken_numbers(clean)
    low = clean.lower()

    unit_noise = (
        r"(?:kg|kgs|kilo|kilos|g|gm|gms|gram|grams|l|ltr|litre|litres|liter|liters|"
        r"pack|packs|packet|packets|pcs|pc|piece|pieces|bottle|bottles|bag|bags|"
        r"కేజీ|కేజీల|కేజీలు|కిలో|కిలోల|కిలోలు|గ్రాములు|లీటర్|లీటర్ల|లీటర్లు|"
        r"ప్యాకెట్|ప్యాకెట్ల|ప్యాకెట్లు|పాకెట్|డబ్బా|బాటిల్|పీస్|"
        r"किलो|लीटर|पैकेट|पीस|डिब्बा|बोतल|ग्राम|x|of)?"
    )
    found: Dict[int, Dict[str, Any]] = {}

    # Slice between consecutive numbers so spoken sentences without commas parse cleanly!
    # Example: "రమేష్ కి 2 కిలోల బియ్యం 1 కిలో చక్కెర ఆర్డర్ చెయ్"
    # -> slice 1: "2 కిలోల బియ్యం", slice 2: "1 కిలో చక్కెర ఆర్డర్ చెయ్"
    qty_matches = list(re.finditer(r"(\d+(?:\.\d+)?)\s*" + unit_noise + r"\s*", low))
    for i, qm in enumerate(qty_matches):
        qty = float(qm.group(1))
        if qty <= 0 or qty > 500:
            continue
        next_start = qty_matches[i + 1].start() if i + 1 < len(qty_matches) else len(low)
        slice_text = low[qm.end():next_start].strip(" ,;.+&")
        # Remove trailing customer clause like "for ramesh"
        slice_text = re.sub(r"\b(?:for|to|customer|under)\s+[a-z\s]+$", "", slice_text).strip()
        if not slice_text:
            continue

        matched_prod = None
        for term, prod in term_map:
            if slice_text.startswith(term):
                matched_prod = prod
                break
        if not matched_prod:
            for term, prod in term_map:
                if term in slice_text:
                    matched_prod = prod
                    break
        if matched_prod:
            if matched_prod.id in found:
                found[matched_prod.id]["quantity"] += qty
            else:
                found[matched_prod.id] = {
                    "product_id": matched_prod.id,
                    "quantity": qty,
                    "name_en": matched_prod.name_en,
                }

    # Secondary pass if no "<qty> <product>" matched: look for "<product> <qty>"
    if not found:
        for term, prod in term_map:
            m = re.search(re.escape(term) + r"\s*[-:]?\s*(\d+(?:\.\d+)?)", low)
            if m:
                qty = float(m.group(1))
                if 0 < qty <= 500 and prod.id not in found:
                    found[prod.id] = {
                        "product_id": prod.id,
                        "quantity": qty,
                        "name_en": prod.name_en,
                    }
    return list(found.values())


def _extract_payment_status(text: str, default: Optional[str] = "paid") -> Optional[str]:
    """Detect paid vs unpaid/credit/baaki in Telugu, Hindi, Tenglish, Hinglish, and English."""
    low = text.lower()

    # 1. Check explicit "paid/cleared the due/baaki" phrases FIRST
    #    (so "Suresh paid due", "రమేష్ బాకీ కట్టాడు", "रमेश ने उधार चुका दिया" => PAID!)
    settled_due_phrases = (
        "paid due", "paid the due", "paid balance", "paid the balance",
        "cleared due", "cleared the due", "cleared balance", "cleared credit",
        "settled due", "due cleared", "due paid", "credit cleared", "no due",
        "paid baaki", "baaki paid", "baki paid", "udhar paid", "udhaar paid",
        "settled baaki", "cleared baaki",
        # Telugu
        "బాకీ కట్టాడు", "బాకీ కట్టారు", "బాకీ కట్టింది", "బాకీ తీర్చాడు", "బాకీ తీర్చారు",
        "బాకీ ఇచ్చాడు", "బాకీ ఇచ్చారు", "బాకీ ఇచ్చేశాడు", "బాకీ చెల్లించాడు", "బాకీ చెల్లించారు",
        "అప్పు తీర్చాడు", "అప్పు తీర్చారు", "అప్పు కట్టాడు", "అప్పు కట్టారు",
        "డ్యూ క్లియర్", "బాకీ లేదు",
        "baaki kattadu", "baaki kattaru", "baaki teerchadu", "baaki ichadu",
        "appu teerchadu", "due paid", "due cleared",
        # Hindi
        "उधार चुका दिया", "बाकी चुका दिया", "बाकी दे दिया", "बाकी दे दिए",
        "बकाया चुका दिया", "बकाया दे दिया", "बकाया भर दिया", "हिसाब चुकता",
        "बाकी नहीं", "उधार खत्म", "उधार क्लियर", "बकाया क्लियर",
        "baaki chuka diya", "udhar chuka diya", "baki de diya", "baaki de diya",
    )
    if any(p in low for p in settled_due_phrases):
        return "paid"

    # 2. Check UNPAID / negative forms before generic "paid" so "not paid" never matches "paid"!
    unpaid_phrases = (
        "not paid", "unpaid", "non paid", "no payment", "not yet paid", "didn't pay",
        "did not pay", "payment pending", "payment due", "due", "pending payment",
        "credit", "udhaar", "udhar", "baaki", "baki", "pay later", "not payed",
        # Telugu
        "చెల్లించలేదు", "డబ్బులు ఇవ్వలేదు", "డబ్బు ఇవ్వలేదు", "కట్టలేదు", "పే చేయలేదు",
        "ఇంకా ఇవ్వలేదు", "ఇవ్వలేదు", "బాకీ", "అప్పు", "ఉధార్", "పెండింగ్ పేమెంట్",
        "పేమెంట్ పెండింగ్", "పేమెంట్ కాలేదు", "డ్యూ",
        "ivvaledu", "kattaledu", "chellinchaledu", "pay cheyaledu", "baaki", "appu",
        # Hindi
        "नहीं दिया", "नहीं दिए", "भुगतान नहीं", "पेमेंट नहीं", "पैसे नहीं दिए",
        "पैसे नहीं", "अन्पेड", "उधार", "बाकी", "बकाया", "पेंडिंग पेमेंट", "पेमेंट बाकी",
        "nahi diya", "nahi diye", "paisa nahi", "paise nahi",
    )
    if any(p in low for p in unpaid_phrases):
        return "unpaid"

    # 3. General PAID / money received phrases
    paid_phrases = (
        "paid", "payment done", "payment received", "settled", "cash paid", "upi paid",
        "gave money", "gave cash", "returned money", "money received", "received money",
        "received payment", "amount paid", "bill paid", "paid money", "paid the money",
        "paid amount", "cleared", "payment completed", "payed",
        # Telugu
        "చెల్లించారు", "చెల్లించాడు", "చెల్లించింది", "కట్టారు", "కట్టాడు", "కట్టింది",
        "కట్టేశాడు", "కట్టేసాడు", "కట్టేశారు", "తీర్చాడు", "తీర్చారు",
        "ఇచ్చేశారు", "ఇచ్చేశాడు", "ఇచ్చేసాడు", "ఇచ్చారు", "ఇచ్చాడు",
        "పేమెంట్ అయింది", "పేమెంట్ వచ్చింది", "పేమెంట్ చేశాడు", "పేమెంట్ చేశారు", "పేమెంట్ ఇచ్చాడు",
        "డబ్బులు ఇచ్చాడు", "డబ్బులు ఇచ్చారు", "డబ్బులు కట్టాడు", "డబ్బులు కట్టారు",
        "డబ్బులు చెల్లించాడు", "డబ్బు ఇచ్చాడు", "డబ్బు ఇచ్చారు", "డబ్బులు తిరిగి ఇచ్చాడు",
        "అమౌంట్ ఇచ్చాడు", "అమౌంట్ కట్టాడు", "పే చేశారు", "పే చేశాడు", "పే చేసింది",
        "kattaru", "kattadu", "icharu", "ichadu", "dabbulu ichadu", "dabbulu icharu",
        "money ichadu", "money icharu", "amount ichadu", "amount kattadu",
        "pay chesaru", "pay chesadu", "bill kattadu", "payment ayyindi", "payment ayindi",
        # Hindi
        "भुगतान हो गया", "भुगतान किया", "पेमेंट हो गया", "पेमेंट कर दिया", "पेमेंट मिल गया",
        "पैसे दे दिए", "पैसे दिए", "पैसा दे दिया", "पैसा मिल गया", "पैसे लौटा दिए",
        "पैसे मिल गए", "चुका दिया", "जमा कर दिया", "जमा", "रकम दे दी", "बिल भर दिया", "भर दिया",
        "de diye", "de diya", "mil gaye", "mil gaya", "chuka diya", "bhar diya",
    )
    if any(p in low for p in paid_phrases):
        return "paid"

    return default


def _wants_settle_all(text: str) -> bool:
    low = text.lower()
    return any(
        p in low
        for p in (
            "paid all", "all paid", "all due", "clear all", "settled all", "full amount", "full payment",
            "అన్నీ కట్టాడు", "అన్నీ ఇచ్చాడు", "మొత్తం కట్టాడు", "మొత్తం ఇచ్చాడు", "మొత్తం బాకీ",
            "सारा बाकी", "सब दे दिया", "पूरा भुगतान", "पूरा दे दिया", "सभी का भुगतान",
        )
    )


def _find_latest_order_by_customer(
    db: Session,
    name_query: str,
    prefer_current_payment: Optional[str] = None,
) -> Optional[Order]:
    """Find the most relevant non-cancelled order for a customer.

    When marking PAID, prioritize their most recent UNPAID order so paying
    an older due works even if the customer placed a newer paid order later.
    """
    q = name_query.strip()
    if not q or q.lower() == "walk-in customer":
        return None
    base = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .filter(Order.customer_name.ilike(f"%{q}%"), Order.status != "cancelled")
    )
    if prefer_current_payment in ("paid", "unpaid"):
        match = (
            base.filter(Order.payment_status == prefer_current_payment)
            .order_by(Order.created_at.desc())
            .first()
        )
        if match:
            return match
    return base.order_by(Order.created_at.desc()).first()


def _extract_customer_for_payment(db: Session, text: str) -> Optional[str]:
    """Extract customer name from payment update commands like 'రమేష్ డబ్బులు ఇచ్చాడు' or 'Ramesh paid the money'."""
    # First reuse explicit patterns (e.g., 'రమేష్ కి', 'for Ramesh', 'रमेश के लिए')
    cand = _extract_customer_name(text)
    if cand != "Walk-in Customer":
        return cand

    # Check if any existing customer's name appears directly in the text (prefer customers with unpaid orders on tie)
    low = text.lower()
    rows = db.query(Order.customer_name, Order.payment_status).filter(Order.status != "cancelled").all()
    unpaid_names = {r[0] for r in rows if r[0] and r[1] == "unpaid" and r[0].lower() != "walk-in customer"}
    all_names = sorted(
        {r[0] for r in rows if r[0] and r[0].lower() != "walk-in customer"},
        key=lambda n: (0 if n in unpaid_names else 1, -len(n)),
    )
    for full_name in all_names:
        if full_name.lower() in low:
            return full_name
        first_part = full_name.split()[0]
        if len(first_part) >= 3 and first_part.lower() in low:
            return first_part
    return None


def _parse_single_number(text: str) -> Optional[float]:
    clean = re.sub(r"\bORD-\d+\b", " ", text, flags=re.IGNORECASE)
    clean = _normalize_spoken_numbers(clean)
    m = re.search(r"(\d+(?:\.\d+)?)", clean)
    return float(m.group(1)) if m else None


def _try_gemini_intent(db: Session, message: str, lang: str) -> Optional[Dict[str, Any]]:
    """Optional Gemini REST API intent classifier for free-form multilingual prompts."""
    if not settings.GEMINI_API_KEY:
        return None
    products = db.query(Product).filter(Product.is_active == True).all()
    catalog_lines = [
        f"id={p.id}: {p.name_en} | te={p.name_te} | hi={p.name_hi} | ₹{p.price}/{p.unit} | stock={p.stock_qty}"
        for p in products
    ]
    prompt = f"""You are an intent router for an Indian small-business (Kirana) management assistant supporting Telugu (te), Hindi (hi), and English (en).
Classify the user message and return ONLY valid JSON matching this schema:
{{
  "language": "te" | "hi" | "en",
  "intent": "sales_summary" | "low_stock" | "product_info" | "create_order" | "update_stock" | "list_orders" | "order_status" | "generate_invoice" | "top_products" | "list_products" | "help",
  "period": "today" | "yesterday" | "week" | "month" | "all",
  "customer_name": string | null,
  "items": [{{"product_id": int, "quantity": float}}],
  "product_id": int | null,
  "stock_delta": float | null,
  "order_ref": string | null,
  "new_status": "pending" | "confirmed" | "completed" | "cancelled" | null,
  "payment_status": "paid" | "unpaid",
  "new_payment_status": "paid" | "unpaid" | null
}}

Product Catalog:
{chr(10).join(catalog_lines)}

User preferred language hint: {lang}
User message: {message}
"""
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text_out = body["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text_out)
        if isinstance(parsed, dict) and parsed.get("intent"):
            return parsed
    except (urllib.error.URLError, KeyError, IndexError, json.JSONDecodeError, TimeoutError):
        return None
    return None


def _local_classify_intent(db: Session, message: str) -> Dict[str, Any]:
    low = message.lower().strip()
    order_ref = _extract_order_ref(message)

    # 1. Invoice generation (skip if the user is reporting a payment like "Ramesh paid the bill" / "రమేష్ బిల్లు కట్టాడు")
    if (
        any(k in low for k in ("invoice", "bill", "receipt", "బిల్", "బిల్లు", "ఇన్వాయిస్", "बिल", "इनवॉइस", "रसीद"))
        and _extract_payment_status(message, default=None) is None
    ):
        if order_ref or any(k in low for k in ("generate", "create", "make", "show", "ఇవ్వు", "చూపించు", "బిల్లు", "बनाओ", "दिखाओ")):
            return {"intent": "generate_invoice", "order_ref": order_ref}

    # 2. Update/check specific order status (by ORD-XXXX)
    if order_ref:
        new_status = None
        new_payment = _extract_payment_status(message, default=None)
        if any(k in low for k in ("complete", "done", "deliver", "పూర్తి", "पूर्ण", "हो गया")):
            new_status = "completed"
        elif any(k in low for k in ("cancel", "రద్దు", "रद्द")):
            new_status = "cancelled"
        elif any(k in low for k in ("confirm", "నిర్ధారించు", "कन्फर्म")):
            new_status = "confirmed"
        elif any(k in low for k in ("pending", "పెండింగ్", "पेंडिंग")) or new_payment == "unpaid":
            new_status = "pending"
        if new_payment == "paid" and not new_status:
            new_status = "completed"
        return {
            "intent": "order_status",
            "order_ref": order_ref,
            "new_status": new_status,
            "new_payment_status": new_payment,
        }

    # 3. Create order (check before generic stock/product queries!)
    order_verbs = (
        "add order", "new order", "create order", "place order", "sell ",
        "order for", "order add", "order chey", "order pettu", "add chey", "add cheyyi",
        "ఆర్డర్ యాడ్", "ఆర్డర్ చేయి", "ఆర్డర్ చెయ్", "ఆర్డర్ చేయండి", "ఆర్డర్ పెట్టు", "ఆర్డర్ పెట్టండి",
        "ఆర్డర్ వేయి", "ఆర్డర్ వేయండి", "ఆర్డర్ ఇవ్వండి", "యాడ్ చెయ్", "యాడ్ చేయండి", "కావాలి",
        "ऑर्डर बनाओ", "ऑर्डर जोड़ो", "ऑर्डर करें", "ऑर्डर डालो", "ऑर्डर लगाओ", "ऑर्डर कर दो",
        "बिक्री जोड़ो",
    )
    has_order_num = bool(_parse_single_number(low))
    has_order_word = any(k in low for k in ("order", "ఆర్డర్", "ऑर्डर"))
    not_listing = not any(k in low for k in ("show", "list", "recent", "all", "status", "చూపించు", "ఇటీవలి", "दिखाओ", "ताजा"))
    has_customer_for_order = (
        _extract_customer_name(message) != "Walk-in Customer"
        and has_order_num
        and not any(k in low for k in ("stock", "స్టాక్", "स्टॉक", "price", "ధర", "दाम"))
    )
    is_order_verb = (
        any(k in low for k in order_verbs)
        or (has_order_word and not_listing and has_order_num)
        or has_customer_for_order
    )
    if is_order_verb:
        items = _parse_order_items(db, message)
        if items:
            payment_status = _extract_payment_status(message, default="paid")
            return {
                "intent": "create_order",
                "customer_name": _extract_customer_name(message),
                "items": items,
                "payment_status": payment_status,
                "status": "pending" if payment_status == "unpaid" else "completed",
            }

    # 3b. Update payment status for an existing customer's order (supports mentioning amount too, e.g., "Suresh paid 718")
    # e.g., "రమేష్ డబ్బులు ఇవ్వలేదు", "Ramesh not paid", "రమేష్ బాకీ కట్టాడు", "Suresh paid the money"
    explicit_payment = _extract_payment_status(message, default=None)
    if explicit_payment:
        cust_name = _extract_customer_for_payment(db, message)
        if cust_name:
            return {
                "intent": "order_status",
                "customer_name": cust_name,
                "new_payment_status": explicit_payment,
                "new_status": "pending" if explicit_payment == "unpaid" else "completed",
                "settle_all": _wants_settle_all(message) if explicit_payment == "paid" else False,
            }

    # 4. Update/add stock (supports "Add 20 stock to Sugar", "चीनी में 20 स्टॉक जोड़ो", "చక్కెరలో 20 స్టాక్ పెంచు")
    stock_update_verbs = (
        "add stock", "restock", "update stock", "increase stock", "stock add",
        "స్టాక్ పెంచు", "స్టాక్ యాడ్", "స్టాక్ జోడించు", "स्टॉक जोड़ो", "स्टॉक बढ़ाओ", "रिस्टॉक",
    )
    has_stock_word = any(k in low for k in ("stock", "స్టాక్", "स्टॉक"))
    has_update_action = any(
        k in low
        for k in ("add", "increase", "update", "plus", "restock", "పెంచు", "యాడ్", "జోడించు", "जोड़ो", "बढ़ाओ", "बढ़ा", "डालो")
    )
    if any(k in low for k in stock_update_verbs) or (has_stock_word and has_update_action and bool(_parse_single_number(message))):
        matches = business.find_best_product_matches(db, message, limit=1)
        qty = _parse_single_number(message)
        if matches and qty:
            return {
                "intent": "update_stock",
                "product_id": matches[0].id,
                "stock_delta": qty,
            }

    # 5. Low stock alert
    if any(
        k in low
        for k in (
            "low stock", "out of stock", "shortage", "running low",
            "తక్కువ స్టాక్", "స్టాక్ అయిపో", "takkuva stock",
            "कम स्टॉक", "खत्म होने", "kam stock",
        )
    ):
        return {"intent": "low_stock"}

    # 6. Top selling products
    if any(
        k in low
        for k in (
            "top selling", "best selling", "most sold", "top product", "popular",
            "ఎక్కువ అమ్మ", "టాప్ ప్రొడక్ట్", "सबसे ज्यादा बिकने", "टॉप प्रोडक्ट",
        )
    ):
        return {"intent": "top_products"}

    # 7. Sales summary (today/yesterday/week/month/all)
    if any(
        k in low
        for k in (
            "sale", "sales", "revenue", "earning", "turnover", "income", "report",
            "అమ్మకాలు", "అమ్మకం", "ఆదాయం", "ammakalu", "aadayam",
            "बिक्री", "सेल", "कमाई", "आमदनी", "bikri",
        )
    ):
        period = "today"
        if any(k in low for k in ("yesterday", "నిన్న", "ninna", "कल")):
            period = "yesterday"
        elif any(k in low for k in ("week", "వారం", "vaaram", "हफ्ते", "सप्ताह", "hafte")):
            period = "week"
        elif any(k in low for k in ("month", "నెల", "nela", "महीने", "माह", "mahine")):
            period = "month"
        elif any(k in low for k in ("total", "overall", "all time", "మొత్తం", "कुल")):
            period = "all"
        return {"intent": "sales_summary", "period": period}

    # 8. List recent orders
    if any(
        k in low
        for k in (
            "orders", "recent order", "order list", "show order",
            "ఆర్డర్లు", "ఇటీవలి ఆర్డర్", "ऑर्डर दिखाओ", "ताजा ऑर्डर", "सभी ऑर्डर",
        )
    ):
        return {"intent": "list_orders"}

    # 9. List all products / catalog
    if any(
        k in low
        for k in (
            "all product", "show product", "list product", "menu", "catalog", "inventory",
            "అన్ని వస్తువులు", "వస్తువులు చూపించు", "ఇన్వెంటరీ", "सभी सामान", "सभी उत्पाद", "इन्वेंट्री",
        )
    ):
        return {"intent": "list_products"}

    # 10. Specific product price/stock check
    matches = business.find_best_product_matches(db, message, limit=2)
    if matches:
        return {"intent": "product_info", "product_id": matches[0].id}

    # 11. Help / greetings
    if any(k in low for k in ("hi", "hello", "hey", "namaste", "help", "నమస్కారం", "సహాయం", "नमस्ते", "मदद", "హలో")):
        return {"intent": "help"}

    return {"intent": "help"}


def _period_label(period: str, lang: str) -> str:
    labels = {
        "en": {"today": "Today", "yesterday": "Yesterday", "week": "Last 7 Days", "month": "Last 30 Days", "all": "All Time"},
        "te": {"today": "ఈ రోజు", "yesterday": "నిన్న", "week": "గత 7 రోజులు", "month": "గత 30 రోజులు", "all": "మొత్తం"},
        "hi": {"today": "आज", "yesterday": "कल", "week": "पिछले 7 दिन", "month": "पिछले 30 दिन", "all": "कुल"},
    }
    return labels.get(lang, labels["en"]).get(period, labels["en"]["today"])


def _execute_intent(
    db: Session, spec: Dict[str, Any], lang: str
) -> Tuple[str, str, Optional[str], Optional[Dict[str, Any]]]:
    """Execute the classified intent against real DB and return (reply, intent, action_type, payload)."""
    shop = business.get_shop_settings(db)
    sym = shop.currency_symbol or "₹"
    intent = spec.get("intent", "help")

    if intent == "sales_summary":
        period = spec.get("period") or "today"
        s = business.get_sales_summary(db, period)
        plabel = _period_label(period, lang)
        rev = _fmt_money(s["revenue"], sym)
        avg = _fmt_money(s["avg_order_value"], sym)
        tax = _fmt_money(s["tax_collected"], sym)

        if lang == "te":
            reply = (
                f"{plabel} అమ్మకాల వివరాలు:\n"
                f"• మొత్తం అమ్మకాలు: {rev}\n"
                f"• ఆర్డర్ల సంఖ్య: {s['order_count']} (చెల్లించినవి: {s['paid_orders']})\n"
                f"• సగటు ఆర్డర్ విలువ: {avg} | GST: {tax}"
            )
        elif lang == "hi":
            reply = (
                f"{plabel} की बिक्री रिपोर्ट:\n"
                f"• कुल बिक्री: {rev}\n"
                f"• कुल ऑर्डर: {s['order_count']} (भुगतान हो गए: {s['paid_orders']})\n"
                f"• औसत ऑर्डर मूल्य: {avg} | GST: {tax}"
            )
        else:
            reply = (
                f"{plabel} sales summary:\n"
                f"• Total Revenue: {rev}\n"
                f"• Orders: {s['order_count']} ({s['paid_orders']} paid)\n"
                f"• Avg Order Value: {avg} | GST Collected: {tax}"
            )
        return reply, intent, "sales_summary", {**s, "period_label": plabel, "currency": sym}

    if intent == "low_stock":
        items = business.get_low_stock_products(db)
        if not items:
            msgs = {
                "te": "శుభవార్త! ప్రస్తుతం తక్కువ స్టాక్ ఉన్న వస్తువులు ఏవీ లేవు.",
                "hi": "बढ़िया! अभी किसी भी सामान का स्टॉक कम नहीं है।",
                "en": "Great news! No products are currently below their low-stock threshold.",
            }
            return msgs[lang], intent, "low_stock", {"items": []}

        count = len(items)
        if lang == "te":
            reply = f"{count} వస్తువులు తక్కువ స్టాక్‌లో ఉన్నాయి. త్వరగా రీస్టాక్ చేయండి:"
        elif lang == "hi":
            reply = f"{count} उत्पाद कम स्टॉक में हैं। कृपया जल्दी रीस्टॉक करें:"
        else:
            reply = f"{count} product(s) are running low on stock and need restocking:"
        return reply, intent, "low_stock", {"items": [business.serialize_product(p) for p in items]}

    if intent == "product_info":
        pid = spec.get("product_id")
        prod = db.query(Product).filter(Product.id == pid).first() if pid else None
        if not prod:
            return _help_reply(lang)
        name = _localized_prod_name(prod, lang)
        price_str = _fmt_money(prod.price, sym)
        status_te = "తక్కువ స్టాక్ ⚠️" if prod.stock_qty <= prod.low_stock_threshold else "అందుబాటులో ఉంది"
        status_hi = "कम स्टॉक ⚠️" if prod.stock_qty <= prod.low_stock_threshold else "उपलब्ध"
        status_en = "Low Stock ⚠️" if prod.stock_qty <= prod.low_stock_threshold else "In Stock"
        if lang == "te":
            reply = f"{name} — ధర: {price_str}/{prod.unit}, GST: {prod.gst_rate:.0f}%, స్టాక్: {prod.stock_qty:g} {prod.unit} ({status_te})."
        elif lang == "hi":
            reply = f"{name} — दाम: {price_str}/{prod.unit}, GST: {prod.gst_rate:.0f}%, स्टॉक: {prod.stock_qty:g} {prod.unit} ({status_hi})."
        else:
            reply = f"{name} — Price: {price_str}/{prod.unit}, GST: {prod.gst_rate:.0f}%, Stock: {prod.stock_qty:g} {prod.unit} ({status_en})."
        return reply, intent, "product_info", business.serialize_product(prod)

    if intent == "create_order":
        items = spec.get("items") or []
        customer = spec.get("customer_name") or "Walk-in Customer"
        payment_status = spec.get("payment_status") if spec.get("payment_status") in ("paid", "unpaid") else "paid"
        order_status = spec.get("status") if spec.get("status") in ("pending", "confirmed", "completed") else (
            "pending" if payment_status == "unpaid" else "completed"
        )
        if not items:
            msgs = {
                "te": "ఆర్డర్ చేయడానికి దయచేసి వస్తువు మరియు పరిమాణం చెప్పండి. ఉదా: \"రమేష్ కి 2 బియ్యం, 1 చక్కెర ఆర్డర్ యాడ్ చెయ్\"",
                "hi": "ऑर्डर बनाने के लिए कृपया सामान और मात्रा बताएं। उदा: \"रमेश के लिए 2 चावल, 1 चीनी का ऑर्डर बनाओ\"",
                "en": "Please mention item quantities to create an order. Example: \"Add order: 2 Basmati Rice, 1 Sugar for Ramesh\"",
            }
            return msgs[lang], intent, None, None
        try:
            order = business.create_order(
                db=db,
                customer_name=customer,
                items_input=items,
                source="chat",
                auto_invoice=True,
                status=order_status,
                payment_status=payment_status,
                notes="Created via VyaparAI multilingual chat",
            )
            serialized = business.serialize_order(order)
            tot = _fmt_money(order.total_amount, sym)
            inv_num = order.invoice.invoice_number if order.invoice else ""
            if payment_status == "unpaid":
                if lang == "te":
                    reply = f"ఆర్డర్ {order.order_number} ({order.customer_name}) బాకీ / చెల్లించలేదు (Unpaid) గా నమోదైంది! మొత్తం: {tot}. బిల్లు {inv_num} సిద్ధంగా ఉంది."
                elif lang == "hi":
                    reply = f"ऑर्डर {order.order_number} ({order.customer_name}) बकाया / भुगतान नहीं (Unpaid) के रूप में दर्ज हुआ! कुल राशि: {tot}. इनवॉइस {inv_num} तैयार है।"
                else:
                    reply = f"Order {order.order_number} for {order.customer_name} created as UNPAID (Pending)! Total: {tot}. Invoice {inv_num} has been generated."
            else:
                if lang == "te":
                    reply = f"ఆర్డర్ {order.order_number} ({order.customer_name}) విజయవంతంగా నమోదైంది (Paid)! మొత్తం: {tot}. బిల్లు {inv_num} సిద్ధంగా ఉంది."
                elif lang == "hi":
                    reply = f"ऑर्डर {order.order_number} ({order.customer_name}) सफलतापूर्वक बन गया (Paid)! कुल राशि: {tot}. इनवॉइस {inv_num} तैयार है।"
                else:
                    reply = f"Order {order.order_number} for {order.customer_name} created (Paid)! Total: {tot}. Invoice {inv_num} has been generated automatically."
            return reply, intent, "order_created", serialized
        except ValueError as err:
            if lang == "te":
                return f"ఆర్డర్ చేయలేకపోయాను: {err}", intent, "error", {"error": str(err)}
            if lang == "hi":
                return f"ऑर्डर नहीं बन सका: {err}", intent, "error", {"error": str(err)}
            return f"Could not create order: {err}", intent, "error", {"error": str(err)}

    if intent == "update_stock":
        pid = spec.get("product_id")
        delta = spec.get("stock_delta")
        prod = db.query(Product).filter(Product.id == pid).first() if pid else None
        if not prod or delta is None:
            return _help_reply(lang)
        prod.stock_qty = round(max(0.0, float(prod.stock_qty) + float(delta)), 2)
        db.commit()
        db.refresh(prod)
        name = _localized_prod_name(prod, lang)
        if lang == "te":
            reply = f"{name} స్టాక్ +{delta:g} {prod.unit} పెంచబడింది. కొత్త స్టాక్: {prod.stock_qty:g} {prod.unit}."
        elif lang == "hi":
            reply = f"{name} के स्टॉक में +{delta:g} {prod.unit} जोड़ा गया। नया स्टॉक: {prod.stock_qty:g} {prod.unit}।"
        else:
            reply = f"Added +{delta:g} {prod.unit} to {name}. Updated stock: {prod.stock_qty:g} {prod.unit}."
        return reply, intent, "product_info", business.serialize_product(prod)

    if intent == "list_orders":
        orders = (
            db.query(Order)
            .options(joinedload(Order.items), joinedload(Order.invoice))
            .order_by(Order.created_at.desc())
            .limit(6)
            .all()
        )
        data = [business.serialize_order(o) for o in orders]
        if lang == "te":
            reply = f"ఇటీవలి {len(data)} ఆర్డర్లు ఇక్కడ ఉన్నాయి:"
        elif lang == "hi":
            reply = f"यहाँ आपके ताज़ा {len(data)} ऑर्डर हैं:"
        else:
            reply = f"Here are your {len(data)} most recent orders:"
        return reply, intent, "order_list", {"orders": data, "currency": sym}

    if intent == "order_status":
        ref = spec.get("order_ref") or ""
        cust_name = spec.get("customer_name") or ""
        new_status = spec.get("new_status")
        new_payment = spec.get("new_payment_status")
        settle_all = bool(spec.get("settle_all"))

        # Handle "Suresh paid all" / "రమేష్ మొత్తం బాకీ కట్టాడు"
        if settle_all and cust_name and new_payment == "paid" and not ref:
            unpaid_orders = (
                db.query(Order)
                .options(joinedload(Order.items), joinedload(Order.invoice))
                .filter(
                    Order.customer_name.ilike(f"%{cust_name.strip()}%"),
                    Order.status != "cancelled",
                    Order.payment_status == "unpaid",
                )
                .order_by(Order.created_at.desc())
                .all()
            )
            if unpaid_orders:
                total_settled = round(sum(float(o.total_amount) for o in unpaid_orders), 2)
                for uo in unpaid_orders:
                    business.update_order(db, uo, status="completed", payment_status="paid")
                tot_str = _fmt_money(total_settled, sym)
                latest_o = unpaid_orders[0]
                if lang == "te":
                    reply = f"{latest_o.customer_name} యొక్క {len(unpaid_orders)} బాకీ ఆర్డర్లు ({tot_str}) చెల్లించినట్లు (Paid) అప్‌డేట్ చేయబడ్డాయి. 'Not Paid' జాబితా నుండి తీసివేయబడ్డాయి."
                elif lang == "hi":
                    reply = f"{latest_o.customer_name} के सभी {len(unpaid_orders)} बकाया ऑर्डर ({tot_str}) भुगतान (Paid) के रूप में अपडेट हो गए।"
                else:
                    reply = f"Marked all {len(unpaid_orders)} unpaid order(s) for {latest_o.customer_name} ({tot_str}) as PAID and removed them from the Not Paid list."
                return reply, intent, "order_created", business.serialize_order(latest_o)

        if ref:
            order = business.get_order_by_ref(db, ref)
        elif cust_name:
            # Prefer updating an UNPAID order when marking PAID (and vice versa)
            prefer_current = "unpaid" if new_payment == "paid" else ("paid" if new_payment == "unpaid" else None)
            order = _find_latest_order_by_customer(db, cust_name, prefer_current_payment=prefer_current)
        else:
            order = None
        if not order:
            target = ref or cust_name
            msgs = {
                "te": f"{target} ఆర్డర్ కనుగొనబడలేదు.",
                "hi": f"ऑर्डर {target} नहीं मिला।",
                "en": f"Order for {target} was not found.",
            }
            return msgs[lang], intent, None, None
        if new_status or new_payment:
            order = business.update_order(db, order, status=new_status, payment_status=new_payment)
            # Check if this customer still has any other unpaid orders
            remaining_unpaid = (
                db.query(Order)
                .filter(
                    Order.customer_name.ilike(order.customer_name),
                    Order.status != "cancelled",
                    Order.payment_status == "unpaid",
                )
                .all()
            )
            rem_note_en = ""
            rem_note_te = ""
            rem_note_hi = ""
            if order.payment_status == "paid":
                if remaining_unpaid:
                    rem_amt = _fmt_money(sum(float(o.total_amount) for o in remaining_unpaid), sym)
                    rem_note_en = f" ({len(remaining_unpaid)} more unpaid order(s) left: {rem_amt}.)"
                    rem_note_te = f" (ఇంకా {len(remaining_unpaid)} బాకీ ఆర్డర్లు ఉన్నాయి: {rem_amt}.)"
                    rem_note_hi = f" (अभी {len(remaining_unpaid)} बकाया ऑर्डर और हैं: {rem_amt}।)"
                else:
                    rem_note_en = " Removed from the Not Paid list."
                    rem_note_te = " 'Not Paid' జాబితా నుండి తీసివేయబడింది."
                    rem_note_hi = " 'Not Paid' सूची से हटा दिया गया।"
            pay_te = "చెల్లించారు (Paid)" if order.payment_status == "paid" else "బాకీ / చెల్లించలేదు (Unpaid)"
            pay_hi = "भुगतान हो गया (Paid)" if order.payment_status == "paid" else "बकाया / भुगतान नहीं (Unpaid)"
            if lang == "te":
                reply = f"ఆర్డర్ {order.order_number} ({order.customer_name}) అప్‌డేట్ చేయబడింది: స్థితి = {order.status}, చెల్లింపు = {pay_te}.{rem_note_te}"
            elif lang == "hi":
                reply = f"ऑर्डर {order.order_number} ({order.customer_name}) अपडेट हो गया: स्थिति = {order.status}, भुगतान = {pay_hi}।{rem_note_hi}"
            else:
                reply = f"Order {order.order_number} ({order.customer_name}) updated: status = {order.status}, payment = {order.payment_status.upper()}.{rem_note_en}"
        else:
            tot = _fmt_money(order.total_amount, sym)
            if lang == "te":
                reply = f"ఆర్డర్ {order.order_number} ({order.customer_name}): {tot}, స్థితి = {order.status}, చెల్లింపు = {order.payment_status}."
            elif lang == "hi":
                reply = f"ऑर्डर {order.order_number} ({order.customer_name}): {tot}, स्थिति = {order.status}, भुगतान = {order.payment_status}।"
            else:
                reply = f"Order {order.order_number} ({order.customer_name}): {tot}, status = {order.status}, payment = {order.payment_status}."
        return reply, intent, "order_created", business.serialize_order(order)

    if intent == "generate_invoice":
        ref = spec.get("order_ref")
        if ref:
            order = business.get_order_by_ref(db, ref)
        else:
            order = (
                db.query(Order)
                .options(joinedload(Order.items), joinedload(Order.invoice))
                .order_by(Order.created_at.desc())
                .first()
            )
        if not order:
            msgs = {
                "te": "ఇన్వాయిస్ కోసం సరైన ఆర్డర్ నంబర్ ఇవ్వండి (ఉదా: ORD-1001).",
                "hi": "इनवॉइस के लिए सही ऑर्डर नंबर बताएं (उदा: ORD-1001)।",
                "en": "Please specify a valid order number to generate an invoice (e.g., ORD-1001).",
            }
            return msgs[lang], intent, None, None
        inv = business.generate_invoice_for_order(db, order)
        inv = (
            db.query(type(inv))
            .options(joinedload(type(inv).order).joinedload(Order.items))
            .filter_by(id=inv.id)
            .first()
        )
        inv_data = business.serialize_invoice(inv)
        tot = _fmt_money(inv.total_amount, sym)
        if lang == "te":
            reply = f"ఇన్వాయిస్ {inv.invoice_number} (ఆర్డర్ {order.order_number}) సిద్ధంగా ఉంది. మొత్తం: {tot}."
        elif lang == "hi":
            reply = f"इनवॉइस {inv.invoice_number} (ऑर्डर {order.order_number}) तैयार है। कुल राशि: {tot}।"
        else:
            reply = f"Invoice {inv.invoice_number} for {order.order_number} is ready. Total: {tot}."
        return reply, intent, "invoice", inv_data

    if intent == "top_products":
        top = business.get_top_products(db, limit=5)
        if lang == "te":
            reply = "అత్యధికంగా అమ్ముడవుతున్న టాప్ 5 వస్తువులు:"
        elif lang == "hi":
            reply = "सबसे ज्यादा बिकने वाले टॉप 5 उत्पाद:"
        else:
            reply = "Here are your top 5 best-selling products:"
        return reply, intent, "top_products", {"items": top, "currency": sym}

    if intent == "list_products":
        products = db.query(Product).filter(Product.is_active == True).order_by(Product.category, Product.name_en).all()
        if lang == "te":
            reply = f"మీ దుకాణంలో {len(products)} వస్తువులు అందుబాటులో ఉన్నాయి:"
        elif lang == "hi":
            reply = f"आपकी दुकान में कुल {len(products)} उत्पाद उपलब्ध हैं:"
        else:
            reply = f"You have {len(products)} active products in your inventory:"
        return reply, intent, "product_list", {"items": [business.serialize_product(p) for p in products[:12]], "total": len(products)}

    return _help_reply(lang)


def _help_reply(lang: str) -> Tuple[str, str, str, Dict[str, Any]]:
    if lang == "te":
        reply = (
            "నమస్కారం! నేను మీ వ్యాపార AI సహాయకుడిని. మీరు తెలుగు, హిందీ లేదా ఇంగ్లీష్‌లో ఏదైనా అడగవచ్చు:\n"
            "• \"ఈ రోజు ఎంత అమ్మకాలు జరిగాయి?\"\n"
            "• \"తక్కువ స్టాక్ ఉన్న వస్తువులు ఏవి?\"\n"
            "• \"బియ్యం ధర ఎంత?\"\n"
            "• \"రమేష్ కి 2 బియ్యం, 1 చక్కెర ఆర్డర్ యాడ్ చెయ్\""
        )
    elif lang == "hi":
        reply = (
            "नमस्ते! मैं आपका बिज़नेस AI असिस्टेंट हूँ। आप हिन्दी, तेलुगु या इंग्लिश में कुछ भी पूछ सकते हैं:\n"
            "• \"आज कितनी बिक्री हुई?\"\n"
            "• \"कम स्टॉक वाले सामान दिखाओ\"\n"
            "• \"चीनी का दाम क्या है?\"\n"
            "• \"रमेश के लिए 2 चावल, 1 चीनी का ऑर्डर बनाओ\""
        )
    else:
        reply = (
            "Hi! I'm VyaparAI, your multilingual shop assistant. Try asking in Telugu, Hindi, or English:\n"
            "• \"How many sales happened today?\"\n"
            "• \"Show low stock items\"\n"
            "• \"What is the price of sugar?\"\n"
            "• \"Add order: 2 Basmati Rice, 1 Sugar for Ramesh\""
        )
    suggestions = [
        {"lang": "te", "text": "ఈ రోజు ఎంత అమ్మకాలు జరిగాయి?"},
        {"lang": "hi", "text": "आज कितनी बिक्री हुई?"},
        {"lang": "en", "text": "Show low stock items"},
        {"lang": "en", "text": "Top selling products"},
    ]
    return reply, "help", "welcome", {"suggestions": suggestions}


def process_chat_message(db: Session, message: str, preferred_lang: str = "auto") -> Dict[str, Any]:
    lang = detect_language(message, preferred_lang)

    # Save user message
    user_msg = ChatMessage(role="user", language=lang, content=message.strip())
    db.add(user_msg)
    db.commit()

    # Try Gemini API if configured; fallback gracefully to local offline NLU
    engine = "local"
    spec = _try_gemini_intent(db, message, lang)
    if spec:
        engine = "gemini"
        if preferred_lang == "auto" and spec.get("language") in ("te", "hi", "en"):
            lang = spec["language"]
    else:
        spec = _local_classify_intent(db, message)

    reply, intent, action_type, action_payload = _execute_intent(db, spec, lang)

    assistant_msg = ChatMessage(
        role="assistant",
        language=lang,
        content=reply,
        intent=intent,
        action_type=action_type,
        action_payload=json.dumps(action_payload, ensure_ascii=False) if action_payload is not None else None,
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return {
        "id": assistant_msg.id,
        "role": assistant_msg.role,
        "language": assistant_msg.language,
        "content": assistant_msg.content,
        "intent": assistant_msg.intent,
        "action_type": assistant_msg.action_type,
        "action_payload": action_payload,
        "engine": engine,
        "created_at": assistant_msg.created_at,
    }
