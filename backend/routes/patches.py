from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.routes":
    from ..schemas.common import api_response
    from ..services.checkout_demo_service import CheckoutCaseUnavailable, verify_checkout_patch
else:
    from schemas.common import api_response
    from services.checkout_demo_service import CheckoutCaseUnavailable, verify_checkout_patch

from .dependencies import DatabaseId, session


router = APIRouter(prefix="/api/v1/patches", tags=["patches"])


@router.post("/{patch_id}/verify")
async def verify_patch(patch_id: DatabaseId, request: Request, db: AsyncSession = Depends(session)):
    try:
        patch = await verify_checkout_patch(patch_id, db, request.app.state.settings)
    except CheckoutCaseUnavailable as error:
        raise HTTPException(409, str(error)) from None
    if patch is None:
        raise HTTPException(404, "Checkout patch not found")
    return api_response(patch)
