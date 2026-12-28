"""Pure receipt rules: which product a line is, and reading its date and price."""
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation


def words(text: str) -> str:
    """The same words however they're punctuated or capitalised: what a remembered receipt line is filed under."""
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def code(part_number: str) -> str:
    return words(part_number).replace(" ", "")


def match(line: dict, products: list, remembered: dict, suggested=None) -> tuple:
    """(product id or None, sure). What Bruce saved for this wording before wins, then the part number, then the name.

    `remembered` is {words(line text): product id} for this receipt's vendor. `suggested` is the AI's pick, never sure.
    """
    ids = {p["id"] for p in products}
    before = remembered.get(words(line.get("text", "")))
    if before in ids:
        return before, True
    part = code(line.get("part_number", ""))
    name = words(line.get("name", ""))
    for found in ([p for p in products if len(part) >= 3 and code(p["part_number"]) == part],
                  [p for p in products if name and words(p["name"]) == name]):
        if found:  # two of the same (truck and shop): the one that's on the order list, and ask him to check
            best = next((p for p in found if p["level"] == "order"), found[0])
            return best["id"], len(found) == 1
    return (suggested, False) if suggested in ids else (None, True)


def day(text: str, today: date) -> str:
    """YYYY-MM-DD, or "" if it isn't a real date that has happened."""
    try:
        d = date.fromisoformat((text or "").strip())
    except ValueError:
        return ""
    return d.isoformat() if date(2000, 1, 1) <= d <= today + timedelta(days=1) else ""


def cents(text: str):
    """"$1,189.00" -> 118900. None if it isn't a price."""
    try:
        n = Decimal(re.sub(r"[$,\s]|USD", "", text or ""))
    except InvalidOperation:
        return None
    return int((n * 100).quantize(Decimal(1))) if n.is_finite() and 0 <= n < 1_000_000 else None


def count(text: str):
    """A whole number of them, or None."""
    m = re.fullmatch(r"\s*(\d{1,5})(\.0+)?\s*", text or "")
    return int(m[1]) if m and int(m[1]) else None
