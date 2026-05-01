"""Graph traversal functions for entity matching."""
from datetime import date

import networkx as nx


def find_contracts_for_lane(
    graph: nx.MultiDiGraph,
    carrier_external_id: str,
    lane_code: str,
    bill_date: date,
) -> list[dict]:
    """Return all contracts from carrier that cover the given lane and are valid on bill_date."""
    carrier_node = f"carrier:{carrier_external_id}"
    if not graph.has_node(carrier_node):
        return []

    results = []
    for _, contract_node, edge_data in graph.out_edges(carrier_node, data=True):
        if edge_data.get("rel") != "HAS_CONTRACT":
            continue
        node_data = graph.nodes[contract_node]
        if node_data.get("lane_code") != lane_code:
            continue
        if node_data.get("status") != "active":
            continue
        valid_from = node_data.get("valid_from")
        valid_to = node_data.get("valid_to")
        if valid_from and valid_to and valid_from <= bill_date <= valid_to:
            results.append(dict(node_data))
    return results


def find_all_contracts_for_carrier(
    graph: nx.MultiDiGraph,
    carrier_external_id: str,
    lane_code: str,
) -> list[dict]:
    """Return all contracts (any status/date) for a carrier+lane — used for expired contract detection."""
    carrier_node = f"carrier:{carrier_external_id}"
    if not graph.has_node(carrier_node):
        return []

    results = []
    for _, contract_node, edge_data in graph.out_edges(carrier_node, data=True):
        if edge_data.get("rel") != "HAS_CONTRACT":
            continue
        node_data = graph.nodes[contract_node]
        if node_data.get("lane_code") != lane_code:
            continue
        results.append(dict(node_data))
    return results


def find_shipment_by_ref(graph: nx.MultiDiGraph, shipment_ref: str) -> dict | None:
    node_id = f"shipment:{shipment_ref}"
    if graph.has_node(node_id):
        return dict(graph.nodes[node_id])
    return None


def find_bols_for_shipment(graph: nx.MultiDiGraph, shipment_ref: str) -> list[dict]:
    """Return all BOL nodes linked to the shipment."""
    shipment_node = f"shipment:{shipment_ref}"
    if not graph.has_node(shipment_node):
        return []
    results = []
    for _, bol_node, edge_data in graph.out_edges(shipment_node, data=True):
        if edge_data.get("rel") == "HAS_BOL":
            results.append(dict(graph.nodes[bol_node]))
    return results


def get_carrier_node(graph: nx.MultiDiGraph, external_id: str) -> dict | None:
    node_id = f"carrier:{external_id}"
    if graph.has_node(node_id):
        return dict(graph.nodes[node_id])
    return None


def find_carrier_by_name(graph: nx.MultiDiGraph, canonical_name: str) -> dict | None:
    """Lookup carrier node by canonical name (case-insensitive)."""
    name_lower = canonical_name.lower().strip()
    for node_id, data in graph.nodes(data=True):
        if data.get("type") != "carrier":
            continue
        if data.get("canonical_name", "").lower() == name_lower:
            return dict(data) | {"node_id": node_id}
        aliases = data.get("aliases") or []
        if any(a.lower() == name_lower for a in aliases):
            return dict(data) | {"node_id": node_id}
    return None
