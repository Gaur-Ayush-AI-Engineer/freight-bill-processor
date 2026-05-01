"""Tests for _json_safe — ensures no date objects reach the JSONB column."""
from datetime import date, datetime

from app.agent.nodes import _json_safe


def test_date_in_dict_converted():
    result = _json_safe({"shipment_date": date(2025, 2, 5)})
    assert result["shipment_date"] == "2025-02-05"


def test_date_in_nested_dict_converted():
    result = _json_safe({
        "matched_shipment": {
            "shipment_ref": "SHP-001",
            "shipment_date": date(2025, 1, 10),
            "total_weight_kg": 850.0,
        }
    })
    assert result["matched_shipment"]["shipment_date"] == "2025-01-10"
    assert result["matched_shipment"]["total_weight_kg"] == 850.0


def test_date_in_list_converted():
    result = _json_safe([date(2025, 3, 1), date(2025, 4, 1)])
    assert result == ["2025-03-01", "2025-04-01"]


def test_datetime_converted():
    result = _json_safe({"created_at": datetime(2025, 3, 10, 12, 0, 0)})
    assert result["created_at"] == "2025-03-10T12:00:00"


def test_normal_values_pass_through():
    obj = {
        "bill_number": "SFX/001",
        "total_amount": 16552.50,
        "billed_weight_kg": 850,
        "carrier": None,
        "passed": True,
    }
    result = _json_safe(obj)
    assert result == obj


def test_deeply_nested_structure():
    obj = {
        "matched_contract": {
            "valid_from": date(2024, 1, 1),
            "valid_to": date(2025, 12, 31),
            "rates": [{"lane": "DEL-BLR", "effective": date(2024, 6, 1)}],
        },
        "evidence_chain": [],
    }
    result = _json_safe(obj)
    assert result["matched_contract"]["valid_from"] == "2024-01-01"
    assert result["matched_contract"]["valid_to"] == "2025-12-31"
    assert result["matched_contract"]["rates"][0]["effective"] == "2024-06-01"
