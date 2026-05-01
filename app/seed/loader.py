"""Loads seed_data_logistics.json into the database."""
import json
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bol import BillOfLading
from app.models.carrier import Carrier
from app.models.contract import CarrierContract
from app.models.shipment import Shipment

LANE_ORIGINS = {
    "DEL": "DEL", "BOM": "BOM", "BLR": "BLR", "HYD": "HYD",
    "CHN": "CHN", "KOL": "KOL", "PUN": "PUN", "AHM": "AHM",
}


def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    return date.fromisoformat(s)


def _lane_parts(lane_code: str) -> tuple[str, str]:
    parts = lane_code.split("-")
    # Handle AIR suffix: DEL-BOM-AIR → origin=DEL, dest=BOM
    if len(parts) >= 2:
        return parts[0], parts[1]
    return parts[0], parts[0]


class SeedLoader:
    def __init__(self, session: AsyncSession, seed_path: str | Path):
        self.session = session
        self.seed_path = Path(seed_path)

    async def load_all(self) -> None:
        data = json.loads(self.seed_path.read_text())
        await self._load_carriers(data["carriers"])
        await self._load_contracts(data["carrier_contracts"])
        await self._load_shipments(data["shipments"])
        await self._load_bols(data["bills_of_lading"])
        await self.session.commit()

    async def _load_carriers(self, carriers: list[dict]) -> None:
        for c in carriers:
            existing = await self.session.scalar(select(Carrier).where(Carrier.external_id == c["id"]))
            if existing:
                continue
            aliases = list({c["name"]} | set(c.get("aliases") or []))
            carrier = Carrier(
                external_id=c["id"],
                code=c["carrier_code"],
                canonical_name=c["name"],
                gstin=c.get("gstin"),
                bank_account=c.get("bank_account"),
                status=c.get("status", "active"),
                aliases=aliases,
            )
            self.session.add(carrier)
        await self.session.flush()

    async def _load_contracts(self, contracts: list[dict]) -> None:
        for c in contracts:
            carrier = await self.session.scalar(select(Carrier).where(Carrier.external_id == c["carrier_id"]))
            if not carrier:
                continue

            for idx, rate in enumerate(c["rate_card"]):
                # Each rate_card row is a separate lane; contract_number is suffixed with lane index for uniqueness
                contract_number = c["id"] if idx == 0 else f"{c['id']}-L{idx}"
                existing = await self.session.scalar(
                    select(CarrierContract).where(CarrierContract.contract_number == contract_number)
                )
                if existing:
                    continue

                lane_code = rate["lane"]
                origin, dest = _lane_parts(lane_code)
                rate_type = "ftl" if "rate_per_unit" in rate else "per_kg"
                fuel_revised_pct = rate.get("revised_fuel_surcharge_percent")
                fuel_effective_date = _parse_date(rate.get("revised_on"))

                contract = CarrierContract(
                    carrier_id=carrier.id,
                    contract_number=contract_number,
                    lane_code=lane_code,
                    lane_origin=origin,
                    lane_destination=dest,
                    rate_type=rate_type,
                    base_rate=rate.get("rate_per_unit") or rate.get("rate_per_kg"),
                    unit_capacity_kg=rate.get("unit_capacity_kg"),
                    alternate_rate_per_kg=rate.get("alternate_rate_per_kg"),
                    min_charge=rate.get("min_charge"),
                    fuel_surcharge_pct=rate.get("fuel_surcharge_percent", 0),
                    fuel_surcharge_revised_pct=fuel_revised_pct,
                    fuel_surcharge_effective_date=fuel_effective_date,
                    valid_from=_parse_date(c["effective_date"]),
                    valid_to=_parse_date(c["expiry_date"]),
                    status=c.get("status", "active"),
                    notes=c.get("notes"),
                )
                self.session.add(contract)
        await self.session.flush()

    async def _load_shipments(self, shipments: list[dict]) -> None:
        for s in shipments:
            existing = await self.session.scalar(select(Shipment).where(Shipment.shipment_ref == s["id"]))
            if existing:
                continue
            carrier = await self.session.scalar(select(Carrier).where(Carrier.external_id == s["carrier_id"]))
            contract = None
            if s.get("contract_id"):
                # Shipments reference base contract_id; pick first lane row of that contract
                contract = await self.session.scalar(
                    select(CarrierContract).where(CarrierContract.contract_number == s["contract_id"])
                )
                if not contract:
                    contract = await self.session.scalar(
                        select(CarrierContract).where(CarrierContract.contract_number.like(s["contract_id"] + "%"))
                    )
            lane_code = s["lane"]
            origin, dest = _lane_parts(lane_code)
            shipment = Shipment(
                shipment_ref=s["id"],
                carrier_id=carrier.id if carrier else None,
                contract_id=contract.id if contract else None,
                lane_code=lane_code,
                lane_origin=origin,
                lane_destination=dest,
                total_weight_kg=s["total_weight_kg"],
                shipment_date=_parse_date(s["shipment_date"]),
                status=s.get("status", "in_transit"),
                notes=s.get("notes"),
            )
            self.session.add(shipment)
        await self.session.flush()

    async def _load_bols(self, bols: list[dict]) -> None:
        for b in bols:
            existing = await self.session.scalar(select(BillOfLading).where(BillOfLading.bol_ref == b["id"]))
            if existing:
                continue
            shipment = await self.session.scalar(
                select(Shipment).where(Shipment.shipment_ref == b["shipment_id"])
            )
            if not shipment:
                continue
            bol = BillOfLading(
                bol_ref=b["id"],
                shipment_id=shipment.id,
                delivery_date=_parse_date(b.get("delivery_date")),
                actual_weight_kg=b["actual_weight_kg"],
                notes=b.get("_note") or b.get("notes"),
            )
            self.session.add(bol)
        await self.session.flush()
