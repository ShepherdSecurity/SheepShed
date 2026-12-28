"""Pure barcode rules: one spelling per code, so a scan always finds the product it was saved on."""


def tidy(code: str) -> str:
    """Drop spaces and dashes from printed digits; write 12-digit UPCs and 0-led 14-digit case codes as their 13-digit form.

    static/app.js has the same rule (tidyCode). Change both together.
    """
    code = (code or "").strip()
    digits = code.replace(" ", "").replace("-", "")
    if not (digits.isascii() and digits.isdigit()):
        return code
    if len(digits) == 12:
        return "0" + digits
    if len(digits) == 14 and digits[0] == "0":
        return digits[1:]
    return digits


def is_retail(code: str) -> bool:
    """A real UPC / EAN: right length and right check digit. Used on digits the AI read, which it can get wrong."""
    d = tidy(code)
    if not (d.isascii() and d.isdigit()) or len(d) not in (8, 13, 14):
        return False
    total = sum(int(n) * (3 if i % 2 else 1) for i, n in enumerate(reversed(d[:-1]), start=1))
    return (10 - total % 10) % 10 == int(d[-1])
