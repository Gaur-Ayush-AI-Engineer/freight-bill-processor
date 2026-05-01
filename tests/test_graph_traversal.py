"""Tests for NetworkX graph traversal functions."""
from datetime import date

import networkx as nx
import pytest

from app.graph import traversal


def _make_graph() -> nx.MultiDiGraph:
    g = nx.MultiDiGraph()

    g.add_node("carrier:CAR001", type="carrier", db_id="c1", canonical_name="Safexpress", code="SFX", aliases=["Safexpress Logistics"])
    g.add_node("carrier:CAR003", type="carrier", db_id="c3", canonical_name="TCI Express", code="TCI", aliases=["TCI"])

    # CC-2024-SFX-001: DEL-BOM, active 2024-01-01 to 2025-12-31
    g.add_node("contract:CC-2024-SFX-001", type="contract", db_id="ct1",
               contract_number="CC-2024-SFX-001", lane_code="DEL-BOM",
               lane_origin="DEL", lane_destination="BOM",
               rate_type="per_kg", base_rate=12.50, status="active",
               valid_from=date(2024, 1, 1), valid_to=date(2025, 12, 31),
               fuel_surcharge_pct=8.0, fuel_surcharge_revised_pct=None,
               fuel_surcharge_effective_date=None, min_charge=5000.0,
               unit_capacity_kg=None, alternate_rate_per_kg=None)
    g.add_edge("carrier:CAR001", "contract:CC-2024-SFX-001", rel="HAS_CONTRACT")

    # CC-2024-SFX-002: DEL-BOM, active 2024-06-01 to 2025-05-31 (overlaps with 001)
    g.add_node("contract:CC-2024-SFX-002", type="contract", db_id="ct2",
               contract_number="CC-2024-SFX-002", lane_code="DEL-BOM",
               lane_origin="DEL", lane_destination="BOM",
               rate_type="per_kg", base_rate=16.00, status="active",
               valid_from=date(2024, 6, 1), valid_to=date(2025, 5, 31),
               fuel_surcharge_pct=5.0, fuel_surcharge_revised_pct=None,
               fuel_surcharge_effective_date=None, min_charge=7000.0,
               unit_capacity_kg=None, alternate_rate_per_kg=None)
    g.add_edge("carrier:CAR001", "contract:CC-2024-SFX-002", rel="HAS_CONTRACT")

    # CC-2025-SFX-003: DEL-BOM, active 2025-04-01 to 2026-03-31 (overlaps)
    g.add_node("contract:CC-2025-SFX-003", type="contract", db_id="ct3",
               contract_number="CC-2025-SFX-003", lane_code="DEL-BOM",
               lane_origin="DEL", lane_destination="BOM",
               rate_type="per_kg", base_rate=13.20, status="active",
               valid_from=date(2025, 4, 1), valid_to=date(2026, 3, 31),
               fuel_surcharge_pct=9.0, fuel_surcharge_revised_pct=None,
               fuel_surcharge_effective_date=None, min_charge=5200.0,
               unit_capacity_kg=None, alternate_rate_per_kg=None)
    g.add_edge("carrier:CAR001", "contract:CC-2025-SFX-003", rel="HAS_CONTRACT")

    # Expired TCI contract
    g.add_node("contract:CC-2023-TCI-001", type="contract", db_id="ct4",
               contract_number="CC-2023-TCI-001", lane_code="BOM-AHM",
               lane_origin="BOM", lane_destination="AHM",
               rate_type="per_kg", base_rate=7.50, status="expired",
               valid_from=date(2023, 7, 1), valid_to=date(2024, 6, 30),
               fuel_surcharge_pct=6.0, fuel_surcharge_revised_pct=None,
               fuel_surcharge_effective_date=None, min_charge=3000.0,
               unit_capacity_kg=None, alternate_rate_per_kg=None)
    g.add_edge("carrier:CAR003", "contract:CC-2023-TCI-001", rel="HAS_CONTRACT")

    # Shipment SHP-2025-001
    g.add_node("shipment:SHP-2025-001", type="shipment", db_id="s1",
               shipment_ref="SHP-2025-001", lane_code="DEL-BOM",
               lane_origin="DEL", lane_destination="BOM",
               total_weight_kg=2000.0, shipment_date=date(2025, 1, 10),
               status="partially_delivered")
    g.add_edge("carrier:CAR001", "shipment:SHP-2025-001", rel="HANDLES_SHIPMENT")
    g.add_edge("contract:CC-2024-SFX-001", "shipment:SHP-2025-001", rel="GOVERNS_SHIPMENT")

    # BOL for SHP-2025-001
    g.add_node("bol:BOL-2025-001", type="bol", db_id="b1",
               bol_ref="BOL-2025-001", actual_weight_kg=1200.0, delivery_date=date(2025, 1, 18))
    g.add_edge("shipment:SHP-2025-001", "bol:BOL-2025-001", rel="HAS_BOL")

    return g


@pytest.fixture
def g():
    return _make_graph()


def test_find_contracts_returns_3_for_ambiguous_date(g):
    """FB-2025-102: bill date 2025-04-10 overlaps 3 DEL-BOM contracts."""
    contracts = traversal.find_contracts_for_lane(g, "CAR001", "DEL-BOM", date(2025, 4, 10))
    assert len(contracts) == 3


def test_find_contracts_returns_1_before_overlap(g):
    """Only CC-2024-SFX-001 active in Jan 2025 before 002 and 003 kick in."""
    contracts = traversal.find_contracts_for_lane(g, "CAR001", "DEL-BOM", date(2025, 1, 10))
    assert len(contracts) == 2  # 001 and 002 both cover Jan 2025


def test_expired_contract_not_returned(g):
    """FB-2025-106: expired TCI contract should not appear in active results."""
    contracts = traversal.find_contracts_for_lane(g, "CAR003", "BOM-AHM", date(2025, 3, 20))
    assert len(contracts) == 0


def test_find_all_contracts_returns_expired(g):
    all_contracts = traversal.find_all_contracts_for_carrier(g, "CAR003", "BOM-AHM")
    assert len(all_contracts) == 1
    assert all_contracts[0]["status"] == "expired"


def test_find_shipment_by_ref(g):
    shipment = traversal.find_shipment_by_ref(g, "SHP-2025-001")
    assert shipment is not None
    assert shipment["total_weight_kg"] == 2000.0


def test_find_shipment_missing(g):
    assert traversal.find_shipment_by_ref(g, "SHP-9999-999") is None


def test_find_bols_for_shipment(g):
    bols = traversal.find_bols_for_shipment(g, "SHP-2025-001")
    assert len(bols) == 1
    assert bols[0]["actual_weight_kg"] == 1200.0
