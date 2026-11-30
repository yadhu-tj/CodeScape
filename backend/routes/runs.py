from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.routes":
    from ..schemas.common import api_response
    from ..services.checkout_demo_service import read_checkout_run
else:
    from schemas.common import api_response
    from services.checkout_demo_service import read_checkout_run

from .dependencies import DatabaseId, session


router = APIRouter(prefix="/api/v1/runs", tags=["runs"])


@router.get("/{run_id}")
async def checkout_run(run_id: DatabaseId, db: AsyncSession = Depends(session)):
    run = await read_checkout_run(run_id, db)
    if run is None:
        raise HTTPException(404, "Checkout run not found")
    return api_response(run)
