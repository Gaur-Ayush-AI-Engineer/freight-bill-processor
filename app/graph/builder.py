"""Builds the NetworkX MultiDiGraph from DB state."""
import networkx as nx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bol import BillOfLading
from app.models.carrier import Carrier
from app.models.contract import CarrierContract
from app.models.shipment import Shipment


async def build_graph(session: AsyncSession) -> nx.MultiDiGraph:
    g = nx.MultiDiGraph()

    carriers = (await session.scalars(select(Carrier))).all()
    for c in carriers:
        g.add_node(f"carrier:{c.external_id}", type="carrier", db_id=str(c.id),
                   canonical_name=c.canonical_name, code=c.code, aliases=c.aliases or [])

    contracts = (await session.scalars(select(CarrierContract))).all()
    carrier_ext_map = {c.id: c.external_id for c in carriers}
    for ct in contracts:
        node_id = f"contract:{ct.contract_number}"
        g.add_node(node_id, type="contract", db_id=str(ct.id),
                   contract_number=ct.contract_number,
                   lane_code=ct.lane_code,
                   lane_origin=ct.lane_origin,
                   lane_destination=ct.lane_destination,
                   rate_type=ct.rate_type,
                   base_rate=float(ct.base_rate) if ct.base_rate else None,
                   unit_capacity_kg=float(ct.unit_capacity_kg) if ct.unit_capacity_kg else None,
                   alternate_rate_per_kg=float(ct.alternate_rate_per_kg) if ct.alternate_rate_per_kg else None,
                   min_charge=float(ct.min_charge) if ct.min_charge else None,
                   fuel_surcharge_pct=float(ct.fuel_surcharge_pct) if ct.fuel_surcharge_pct else 0.0,
                   fuel_surcharge_revised_pct=float(ct.fuel_surcharge_revised_pct) if ct.fuel_surcharge_revised_pct else None,
                   fuel_surcharge_effective_date=ct.fuel_surcharge_effective_date,
                   valid_from=ct.valid_from,
                   valid_to=ct.valid_to,
                   status=ct.status)
        carrier_ext_id = carrier_ext_map.get(ct.carrier_id)
        if carrier_ext_id:
            g.add_edge(f"carrier:{carrier_ext_id}", node_id, rel="HAS_CONTRACT")

        lane_node = f"lane:{ct.lane_code}"
        if not g.has_node(lane_node):
            g.add_node(lane_node, type="lane", origin=ct.lane_origin, destination=ct.lane_destination)
        g.add_edge(node_id, lane_node, rel="COVERS_LANE")

    shipments = (await session.scalars(select(Shipment))).all()
    for s in shipments:
        node_id = f"shipment:{s.shipment_ref}"
        g.add_node(node_id, type="shipment", db_id=str(s.id),
                   shipment_ref=s.shipment_ref,
                   lane_code=s.lane_code,
                   lane_origin=s.lane_origin,
                   lane_destination=s.lane_destination,
                   total_weight_kg=float(s.total_weight_kg),
                   shipment_date=s.shipment_date,
                   status=s.status)
        carrier_ext_id = carrier_ext_map.get(s.carrier_id)
        if carrier_ext_id:
            g.add_edge(f"carrier:{carrier_ext_id}", node_id, rel="HANDLES_SHIPMENT")
        if s.contract_id:
            contract = next((ct for ct in contracts if ct.id == s.contract_id), None)
            if contract:
                g.add_edge(f"contract:{contract.contract_number}", node_id, rel="GOVERNS_SHIPMENT")

    bols = (await session.scalars(select(BillOfLading))).all()
    shipment_ext_map = {s.id: s.shipment_ref for s in shipments}
    for b in bols:
        node_id = f"bol:{b.bol_ref}"
        g.add_node(node_id, type="bol", db_id=str(b.id),
                   bol_ref=b.bol_ref,
                   actual_weight_kg=float(b.actual_weight_kg),
                   delivery_date=b.delivery_date)
        shipment_ref = shipment_ext_map.get(b.shipment_id)
        if shipment_ref:
            g.add_edge(f"shipment:{shipment_ref}", node_id, rel="HAS_BOL")

    return g
