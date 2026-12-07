"""Unit tests of the matching rules (no Home Assistant needed)."""

from __future__ import annotations

import pytest

from custom_components.notice_facile.matching import (
    brand_matches,
    clean_model,
    model_candidates,
    model_score,
    normalize_brand,
    pick_best,
)

from .conftest import load_fixture


@pytest.mark.parametrize(
    ("manufacturer", "expected"),
    [
        ("Bosch", "Bosch"),
        ("Sonos, Inc.", "Sonos"),
        ("Signify Netherlands B.V.", "Philips"),
        ("IKEA of Sweden", "IKEA"),
        ("Google Inc.", "Google"),
        ("Samsung Electronics", "Samsung"),
        ("LUMI", "Aqara"),
        ("Miele & Cie. KG", "Miele"),
        ("Unknown", None),
        ("", None),
        (None, None),
        ("ESPHome", None),
        ("Home Assistant", None),
    ],
)
def test_normalize_brand(manufacturer: str | None, expected: str | None) -> None:
    """Manufacturer names are reduced to the brand printed on manuals."""
    assert normalize_brand(manufacturer) == expected


def test_clean_model() -> None:
    """Brand prefixes and details in brackets are removed."""
    assert clean_model("Shelly Plus 1PM", "Shelly") == "Plus 1PM"
    assert clean_model("Hue color lamp (LCT015)", "Philips") == "Hue color lamp"
    assert clean_model("Sonos", "Sonos") is None
    assert clean_model("unknown", "Sonos") is None


def test_model_candidates() -> None:
    """Model and model_id are both used, without duplicates."""
    assert model_candidates("Sonos", "Era 100", "S39") == ["Era 100", "S39"]
    assert model_candidates("Bosch", "SMV4HCX48E", "smv4hcx48e") == ["SMV4HCX48E"]
    assert model_candidates("Unknown", None, None) == []


@pytest.mark.parametrize(
    ("wanted", "result", "score"),
    [
        ("SMV4HCX48E", "SMV4HCX48E", 100),
        ("Era 100", "Era 100", 100),
        ("Body+", "Body+", 100),
        ("Body+", "Body", 0),
        ("Beam", "Beam (Gen 2)", 90),
        ("FTXM35R", "CTXM15R2V1B / FTXM35R2V1B / ATXM50R2V1B", 80),
        ("OLED55C1", "OLED55C1AUB", 80),
        ("Powerwall 2", "Powerwall 2 AC", 80),
        ("SMV4HCX48E01", "SMV4HCX48E", 70),
        ("Orbi RBR50", "Orbi Router Model RBR50", 60),
        # Rejected: same family, different product.
        ("S7", "S7 MaxV", 0),
        ("Era 100", "Era 1000", 0),
        ("Hue color lamp", "Hue Runner", 0),
        ("SMV4HCX48E", "PRO GFR18V-25BH", 0),
    ],
)
def test_model_score(wanted: str, result: str, score: int) -> None:
    """Strict model matching."""
    assert model_score(wanted, result) == score


def test_brand_matches() -> None:
    """Brand comparison ignores case and punctuation and knows aliases."""
    assert brand_matches("TP-Link", "TP-LINK")
    assert brand_matches("Philips", "Signify")
    assert not brand_matches("Bosch", "Siemens")


def test_pick_best_prefers_exact_over_earlier_results() -> None:
    """ "Roborock S7" must not resolve to the S7 MaxV listed first."""
    results = load_fixture("search_roborock_s7_en.json")["results"]
    match = pick_best("Roborock", "S7", results, "en")
    assert match is not None
    assert match.title == "ROBOROCK S7"
    assert match.score == 100


def test_pick_best_rejects_approximate_results() -> None:
    """Approximate answers of the API (same brand, other product) are refused."""
    results = load_fixture("search_bosch_smv4hcx48e_de_approx.json")["results"]
    assert pick_best("Bosch", "SMV4HCX48E", results, "de") is None
    results = load_fixture("search_philips_hue_color_lamp_en.json")["results"]
    assert pick_best("Philips", "Hue color lamp", results, "en") is None


def test_pick_best_ignores_accessories() -> None:
    """A wall mount for a Sonos Era 100 is not the Era 100 manual."""
    results = load_fixture("search_sonos_era_100_en.json")["results"]
    match = pick_best("Sonos", "Era 100", results, "en")
    assert match is not None
    assert match.brand == "SONOS"
    assert match.manual_id == 624562


def test_pick_best_multi_model_manual() -> None:
    """A manual covering a list of references matches one of them."""
    results = load_fixture("search_daikin_ftxm35r_en.json")["results"]
    match = pick_best("Daikin", "FTXM35R", results, "en")
    assert match is not None
    assert match.score == 80
