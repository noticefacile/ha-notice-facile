"""Matching helpers: turn a Home Assistant device into a search query and pick
the right manual among the search results.

This module has no Home Assistant dependency so it can be unit tested on its own.

The Notice Facile search endpoint may return *approximate* results (same brand,
different product) when nothing matches exactly. Showing the wrong manual is
worse than showing none, so a result is only accepted when both the brand and
the model match strictly.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

# Legal suffixes and filler words removed from manufacturer names.
_LEGAL_SUFFIXES = {
    "ab",
    "ag",
    "as",
    "bv",
    "cie",
    "co",
    "company",
    "corp",
    "corporation",
    "gmbh",
    "inc",
    "incorporated",
    "kg",
    "limited",
    "llc",
    "ltd",
    "nv",
    "oy",
    "plc",
    "pty",
    "sa",
    "sarl",
    "sas",
    "spa",
    "srl",
}

# Manufacturer names reported by integrations -> brand printed on the manual.
# Keys are normalized (see ``_norm_words``).
BRAND_ALIASES: dict[str, str] = {
    "signify": "Philips",
    "signify netherlands": "Philips",
    "philips lighting": "Philips",
    "ikea of sweden": "IKEA",
    "allterco robotics": "Shelly",
    "shelly group": "Shelly",
    "lumi": "Aqara",
    "lumi united technology": "Aqara",
    "samsung electronics": "Samsung",
    "samsungsmartthings": "SmartThings",
    "google": "Google",
    "google nest": "Google",
    "ubiquiti networks": "Ubiquiti",
    "ubiquiti inc": "Ubiquiti",
    "tp link": "TP-Link",
    "tplink": "TP-Link",
    "avm": "AVM",
    "avm berlin": "AVM",
    "lg electronics": "LG",
    "sony corporation": "Sony",
    "itead": "Sonoff",
    "beijing roborock technology": "Roborock",
    "xiaomi home": "Xiaomi",
    "dreame": "Dreame",
    "dreametech": "Dreame",
    "ecovacs robotics": "Ecovacs",
    "bsh hausgerate": "Bosch",
}

# Manufacturer values that carry no useful information.
_UNKNOWN_VALUES = {"", "unknown", "none", "null", "n/a", "na", "generic", "-", "?"}

# Software projects and DIY firmwares: there is no printed manual to find.
_SOFTWARE_MANUFACTURERS = {
    "home assistant",
    "nabu casa",
    "esphome",
    "espressif",
    "tasmota",
    "zigbee2mqtt",
    "openmqttgateway",
    "node red",
    "music assistant",
}

_SPLIT_VARIANTS = re.compile(r"\s*(?:/|,|;|\|| - | \u2013 )\s*")


def _norm_words(value: str) -> str:
    """Lowercase, strip accents-insensitive punctuation, collapse spaces."""
    value = value.lower()
    value = value.replace("ä", "a").replace("ö", "o").replace("ü", "u")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def _compact(value: str) -> str:
    """Lowercase alphanumeric and ``+`` only (``"Era 100"`` -> ``"era100"``)."""
    return re.sub(r"[^a-z0-9+]", "", value.lower())


def is_unknown(value: str | None) -> bool:
    """Return True when a manufacturer/model value is empty or meaningless."""
    return value is None or value.strip().lower() in _UNKNOWN_VALUES


def normalize_brand(manufacturer: str | None) -> str | None:
    """Return the brand to search for, or None if the manufacturer is unusable."""
    if is_unknown(manufacturer):
        return None
    words = _norm_words(manufacturer or "")
    if words in _SOFTWARE_MANUFACTURERS:
        return None
    if words in BRAND_ALIASES:
        return BRAND_ALIASES[words]
    tokens = words.split()
    while len(tokens) > 1 and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    # "B.V." becomes "b v" after normalisation: drop single letters at the end.
    while len(tokens) > 1 and len(tokens[-1]) == 1:
        tokens.pop()
        while len(tokens) > 1 and tokens[-1] in _LEGAL_SUFFIXES:
            tokens.pop()
    stripped = " ".join(tokens)
    if stripped in BRAND_ALIASES:
        return BRAND_ALIASES[stripped]
    if not stripped:
        return None
    # Keep the original casing of the kept words when possible.
    original = (manufacturer or "").strip()
    original_tokens = re.split(r"[\s,]+", original)
    kept = original_tokens[: len(tokens)]
    if _norm_words(" ".join(kept)) == stripped:
        return " ".join(kept).strip(" ,.")
    return stripped


def clean_model(model: str | None, brand: str | None) -> str | None:
    """Return the model without the brand prefix and parenthesised details."""
    if is_unknown(model):
        return None
    value = re.sub(r"\([^)]*\)", " ", model or "")
    value = " ".join(value.split())
    if brand:
        brand_re = re.escape(brand)
        value = re.sub(rf"^{brand_re}[\s\-_:]+", "", value, flags=re.IGNORECASE)
    value = value.strip(" -_:")
    if not value or _compact(value) == _compact(brand or ""):
        return None
    return value


def model_candidates(
    manufacturer: str | None, model: str | None, model_id: str | None = None
) -> list[str]:
    """Return the distinct model strings worth searching for, best first."""
    brand = normalize_brand(manufacturer)
    out: list[str] = []
    for raw in (model, model_id):
        cleaned = clean_model(raw, brand)
        if cleaned and _compact(cleaned) not in {_compact(c) for c in out}:
            out.append(cleaned)
    return out


@dataclass(slots=True, frozen=True)
class Match:
    """A manual accepted for a device."""

    manual_id: int
    brand: str
    model: str
    title: str
    category: str
    url: str
    languages: tuple[str, ...]
    score: int

    @classmethod
    def from_result(cls, result: dict[str, Any], score: int) -> Match:
        """Build a match from one ``search.php`` result."""
        return cls(
            manual_id=int(result["id"]),
            brand=str(result.get("brand") or ""),
            model=str(result.get("model") or ""),
            title=str(result.get("title") or ""),
            category=str(result.get("category") or ""),
            url=str(result.get("url") or ""),
            languages=tuple(result.get("languages") or ()),
            score=score,
        )

    def as_dict(self) -> dict[str, Any]:
        """Serialize for storage."""
        return {
            "id": self.manual_id,
            "brand": self.brand,
            "model": self.model,
            "title": self.title,
            "category": self.category,
            "url": self.url,
            "languages": list(self.languages),
            "score": self.score,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Match:
        """Deserialize from storage."""
        return cls.from_result(data, int(data.get("score", 0)))


def brand_matches(wanted: str, result_brand: str) -> bool:
    """Return True if the brand of a search result is the wanted brand."""
    a, b = _compact(wanted), _compact(result_brand)
    if not a or not b:
        return False
    if a == b:
        return True
    alias = BRAND_ALIASES.get(_norm_words(result_brand))
    return alias is not None and _compact(alias) == a


def _words(value: str) -> list[str]:
    """Lowercase words, ``+`` kept (``Body+`` is not ``Body``)."""
    return re.findall(r"[a-z0-9+]+", value.lower())


def _type_change(short: str, long: str) -> bool:
    """True if ``long`` continues ``short`` with a letter/digit switch.

    ``FTXM35R`` -> ``FTXM35R2V1B`` (R|2) or ``OLED55C1`` -> ``OLED55C1AUB``
    (1|A) are suffixes of the same reference; ``ERA100`` -> ``ERA1000`` is not.
    """
    return short[-1].isdigit() != long[len(short)].isdigit()


def model_score(wanted: str, result_model: str) -> int:
    """Score how well a result model matches the wanted model (0 = reject).

    100: identical model (ignoring case, spaces and punctuation).
     90: identical once details in brackets are removed (``Beam (Gen 2)``).
     80: the result is a longer reference of the wanted one, e.g. the device
         reports ``FTXM35R`` and the manual covers ``FTXM35R2V1B``, or
         ``Powerwall 2`` and ``Powerwall 2 AC``.
     70: the device reports a longer reference, e.g. ``SMV4HCX48E01`` vs
         ``SMV4HCX48E``.
     60: every word of the wanted model appears in the result and one of them
         is a strong reference, e.g. ``Orbi RBR50`` in ``Orbi Router RBR50``.
    Partial rules only apply when the wanted model is a reference (at least
    5 characters mixing letters and digits), so ``S7`` never matches
    ``S7 MaxV``.
    """
    w = _compact(wanted)
    if not w:
        return 0
    wanted_words = _words(wanted)
    wanted_is_ref = _is_reference(w)
    strong_word = any(_is_reference(word) for word in wanted_words)
    best = 0
    variants = [result_model, *_SPLIT_VARIANTS.split(result_model)]
    for variant in variants:
        v = _compact(variant)
        if not v:
            continue
        if v == w:
            return 100
        if _compact(re.sub(r"\([^)]*\)", " ", variant)) == w:
            best = max(best, 90)
            continue
        variant_words = _words(variant)
        if (
            wanted_is_ref
            and v.startswith(w)
            and len(v) - len(w) <= 6
            and (_type_change(w, v) or variant_words[: len(wanted_words)] == wanted_words)
        ):
            best = max(best, 80)
            continue
        if _is_reference(v) and w.startswith(v) and len(w) - len(v) <= 4 and _type_change(v, w):
            best = max(best, 70)
            continue
        if strong_word and set(wanted_words) <= set(variant_words):
            best = max(best, 60)
    return best


def _is_reference(value: str) -> bool:
    """A manufacturer reference: long enough and mixing letters and digits."""
    return len(value) >= 5 and any(c.isdigit() for c in value) and any(c.isalpha() for c in value)


def pick_best(brand: str, model: str, results: list[dict[str, Any]], language: str) -> Match | None:
    """Return the best strictly matching result, or None."""
    best: tuple[int, int, int, Match] | None = None
    for position, result in enumerate(results):
        if not isinstance(result, dict) or "id" not in result:
            continue
        if not brand_matches(brand, str(result.get("brand") or "")):
            continue
        score = model_score(model, str(result.get("model") or ""))
        if not score:
            continue
        in_language = 1 if language in (result.get("languages") or ()) else 0
        key = (score, in_language, -position)
        if best is None or key > best[:3]:
            best = (*key, Match.from_result(result, score))
    return best[3] if best else None
