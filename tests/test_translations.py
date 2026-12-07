"""All translation files must have the same keys as the English one."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import pytest
import yaml

COMPONENT = Path(__file__).parent.parent / "custom_components" / "notice_facile"
TRANSLATIONS = COMPONENT / "translations"


def _keys(data: Any, prefix: str = "") -> set[str]:
    if isinstance(data, dict):
        keys: set[str] = set()
        for key, value in data.items():
            keys |= _keys(value, f"{prefix}.{key}" if prefix else key)
        return keys
    return {prefix}


def _placeholders(data: Any) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    if isinstance(data, dict):
        for key, value in data.items():
            for sub, found in _placeholders(value).items():
                out[f"{key}.{sub}" if sub else key] = found
    elif isinstance(data, str):
        out[""] = set(re.findall(r"{(\w+)}", data))
    return out


ENGLISH = json.loads((TRANSLATIONS / "en.json").read_text(encoding="utf-8"))
OTHERS = sorted(p.stem for p in TRANSLATIONS.glob("*.json") if p.stem != "en")


def test_expected_languages() -> None:
    """The integration ships the announced languages."""
    assert OTHERS == ["de", "es", "fr", "it", "nl", "pl"]


@pytest.mark.parametrize("language", OTHERS)
def test_same_keys_and_placeholders(language: str) -> None:
    """Same structure and placeholders as English."""
    data = json.loads((TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8"))
    assert _keys(data) == _keys(ENGLISH)
    assert _placeholders(data) == _placeholders(ENGLISH)


def test_services_are_translated() -> None:
    """Every field of services.yaml has a translated name and description."""
    services = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
    for service, definition in services.items():
        translated = ENGLISH["services"][service]
        assert set(definition["fields"]) == set(translated["fields"])
