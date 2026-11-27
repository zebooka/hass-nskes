"""Tests for translation keys and placeholders."""
import json
from pathlib import Path
from string import Formatter

import pytest
import custom_components.nskes as integration


TRANSLATIONS = Path(integration.__file__).parent / "translations"


def leaves(data, prefix=""):
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            yield from leaves(value, path)
        else:
            yield path, value


def placeholders(value):
    return {field for _, field, _, _ in Formatter().parse(value) if field is not None}


@pytest.mark.parametrize("language", ["en", "ru"])
def test_translation_has_required_flow_and_sensor_keys(language):
    data = json.loads((TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8"))
    for step in ("user", "reauth_confirm", "reconfigure"):
        assert set(data["config"]["step"][step]["data"]) == {"username", "password"}
    assert {"cannot_connect", "invalid_auth", "unknown", "already_configured"} <= data["config"]["error"].keys()
    assert {"already_configured", "reauth_successful", "reconfigure_successful"} <= data["config"]["abort"].keys()
    assert {"meter", "meter_phase1", "meter_phase3", "company"} <= data["entity"]["sensor"].keys()
    assert placeholders(data["common"]["meter_verification_message"]) == {"serial_number", "account_id", "date_state_verification"}


def test_languages_have_same_keys_and_placeholders():
    en = dict(leaves(json.loads((TRANSLATIONS / "en.json").read_text(encoding="utf-8"))))
    ru = dict(leaves(json.loads((TRANSLATIONS / "ru.json").read_text(encoding="utf-8"))))
    assert en.keys() == ru.keys()
    for key in en:
        assert isinstance(en[key], str) and en[key]
        assert isinstance(ru[key], str) and ru[key]
        assert placeholders(en[key]) == placeholders(ru[key]), key
