"""Tests for carrier name normalization — fuzzy matching and LLM fallback edge cases."""
import pytest

from app.llm.normalizer import _fuzzy_match, normalize_carrier_name

KNOWN_CARRIERS = [
    {"canonical_name": "Safexpress", "external_id": "CAR001", "aliases": ["Safexpress Logistics", "SFX"], "db_id": "1"},
    {"canonical_name": "BlueDart", "external_id": "CAR002", "aliases": ["Blue Dart Express", "BlueDart Express Ltd"], "db_id": "2"},
    {"canonical_name": "Delhivery", "external_id": "CAR003", "aliases": ["Delhivery Courier", "Delhivery Ltd"], "db_id": "3"},
]


# --- Fuzzy match tests (no API calls) ---

def test_exact_name_match():
    result = _fuzzy_match("Safexpress", KNOWN_CARRIERS)
    assert result is not None
    assert result["external_id"] == "CAR001"


def test_alias_match():
    result = _fuzzy_match("Blue Dart Express", KNOWN_CARRIERS)
    assert result is not None
    assert result["external_id"] == "CAR002"


def test_typo_match():
    result = _fuzzy_match("Delhiverry", KNOWN_CARRIERS)
    assert result is not None
    assert result["external_id"] == "CAR003"


def test_empty_raw_name_returns_none():
    result = _fuzzy_match("", KNOWN_CARRIERS)
    assert result is None


def test_empty_carriers_list_returns_none():
    result = _fuzzy_match("Safexpress", [])
    assert result is None


def test_completely_unknown_name_returns_none():
    result = _fuzzy_match("Random Transport Co XYZ", KNOWN_CARRIERS)
    assert result is None


# --- normalize_carrier_name with mocked LLM ---

async def test_fuzzy_match_skips_llm():
    carrier, llm_used = await normalize_carrier_name("Safexpress", KNOWN_CARRIERS)
    assert carrier is not None
    assert llm_used is False


async def test_empty_carriers_no_crash():
    carrier, llm_used = await normalize_carrier_name("Safexpress", [])
    assert carrier is None
    assert llm_used is True


async def test_llm_malformed_json_returns_none(monkeypatch):
    async def fake_create(**kwargs):
        class FakeMsg:
            content = "not valid json at all {{{"
        class FakeChoice:
            message = FakeMsg()
        class FakeResp:
            choices = [FakeChoice()]
        return FakeResp()

    from app.llm import client as llm_client
    fake_client = type("C", (), {"chat": type("Ch", (), {"completions": type("Co", (), {"create": staticmethod(fake_create)})()})()})()
    monkeypatch.setattr(llm_client, "_client", fake_client)

    carrier, llm_used = await normalize_carrier_name("SFX Logistics Unknown", KNOWN_CARRIERS)
    assert carrier is None
    assert llm_used is True


async def test_llm_unknown_canonical_returns_none(monkeypatch):
    import json

    async def fake_create(**kwargs):
        class FakeMsg:
            content = json.dumps({"canonical_name": "NonExistentCarrier", "confidence": 0.9, "reasoning": "test"})
        class FakeChoice:
            message = FakeMsg()
        class FakeResp:
            choices = [FakeChoice()]
        return FakeResp()

    from app.llm import client as llm_client
    fake_client = type("C", (), {"chat": type("Ch", (), {"completions": type("Co", (), {"create": staticmethod(fake_create)})()})()})()
    monkeypatch.setattr(llm_client, "_client", fake_client)

    carrier, llm_used = await normalize_carrier_name("SFX Logistics Unknown", KNOWN_CARRIERS)
    assert carrier is None


@pytest.mark.live
async def test_llm_matches_mangled_name_live():
    """Real OpenAI call — skipped by default. Run with: pytest -m live"""
    carrier, llm_used = await normalize_carrier_name("Safexpresss Logisticss Pvt Ltd", KNOWN_CARRIERS)
    assert carrier is not None
    assert carrier["external_id"] == "CAR001"
    assert llm_used is True
