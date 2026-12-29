"""Shared text handling. Values are compared only after normalising both sides."""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

_INVISIBLE = re.compile("[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
ADDRESS = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NUMBER = r"\d[\d,]*(?:\.\d{1,2})?(?![\d])"
_MONEY = re.compile(
    rf"(?:₹|\brs\.?|\binr\b|\brupees?\b)\s*({_NUMBER})|\b({_NUMBER})\s*(?:₹|rs\b|inr\b|rupees?\b|/-)", re.I)
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+|(?<![\w@.-])[\w-]+(?:\.[\w-]+)+/[^\s<>\"')\]]*", re.I)


def normalise(text: str) -> str:
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
    return text.replace("\u2019", "'").replace("\u2018", "'")


def count_invisible(text: str) -> int:
    return len(_INVISIBLE.findall(text))


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", normalise(text).lower())


def to_minor(number: str) -> int | None:
    try:
        return int(Decimal(number.replace(",", "")) * 100)
    except InvalidOperation:
        return None


def find_amounts(text: str) -> list[int]:
    """Amounts written as money, in minor units."""
    found = (to_minor(a or b) for a, b in _MONEY.findall(normalise(text)))
    return [amount for amount in found if amount is not None]


def canonical_url(url: str) -> str:
    url = re.sub(r"^https?://", "", normalise(url).strip(), flags=re.I).rstrip(".,;:!?")
    host, slash, rest = url.partition("/")
    return (host.lower().removeprefix("www.") + slash + rest).rstrip("/")


def find_urls(text: str) -> list[str]:
    return list(dict.fromkeys(canonical_url(u) for u in _URL.findall(normalise(text))))


def rupees(minor: int) -> str:
    return f"₹{minor // 100:,}" + (f".{minor % 100:02d}" if minor % 100 else "")
