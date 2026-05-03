"""POST /freight-bills, GET /freight-bills/{id}"""
import asyncio
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.runner import run_agent
from app.database import AsyncSessionLocal, get_db
from app.models.carrier import Carrier
from app.models.freight_bill import FreightBill
from app.schemas.freight_bill import FreightBillIngest, FreightBillResponse

router = APIRouter(prefix="/freight-bills", tags=["freight-bills"])
logger = logging.getLogger(__name__)


@router.post("", status_code=202)
async def ingest_freight_bill(
    payload: FreightBillIngest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    existing = await db.scalar(select(FreightBill).where(FreightBill.external_id == payload.id))
    if existing:
        raise HTTPException(400, detail=f"Freight bill {payload.id} already submitted")

    # Resolve the external carrier code to the internal carrier UUID foreign key.
    carrier_id = None
    if payload.carrier_external_id:
        carrier = await db.scalar(select(Carrier).where(Carrier.external_id == payload.carrier_external_id))
        if carrier:
            carrier_id = carrier.id

    fb = FreightBill(
        external_id=payload.id,
        bill_number=payload.bill_number,
        carrier_name=payload.carrier_name,
        carrier_id=carrier_id,
        shipment_ref_raw=payload.shipment_reference,
        lane=payload.lane,
        billed_weight_kg=payload.billed_weight_kg,
        rate_per_kg=payload.rate_per_kg,
        base_charge=payload.base_charge,
        fuel_surcharge=payload.fuel_surcharge,
        gst_amount=payload.gst_amount,
        total_amount=payload.total_amount,
        bill_date=payload.bill_date,
        billing_unit=payload.billing_unit,
        status="pending",
    )
    db.add(fb)
    await db.commit()

    background_tasks.add_task(_run_agent_bg, payload.id)

    return {"id": payload.id, "status": "accepted", "message": "Agent processing started"}


async def _run_agent_bg(freight_bill_external_id: str) -> None:
    async with AsyncSessionLocal() as db:
        try:
            await run_agent(freight_bill_external_id, db)
        except Exception as e:
            logger.error(f"Background agent failed for {freight_bill_external_id}: {e}", exc_info=True)


@router.get("/{freight_bill_id}", response_model=FreightBillResponse)
async def get_freight_bill(freight_bill_id: str, db: AsyncSession = Depends(get_db)):
    fb = await db.scalar(select(FreightBill).where(FreightBill.external_id == freight_bill_id))
    if not fb:
        raise HTTPException(404, detail=f"Freight bill {freight_bill_id} not found")
    return fb
