from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.routes":
    from ..schemas.common import api_response
    from ..models import Patch
    from ..services.demo import recorded_patch
    from ..services.checkout_demo_service import CheckoutCaseUnavailable, verify_checkout_patch
    from ..services.patch_service import PatchUnavailable, export_patch, phase4_patch, verify_phase4_patch
else:
    from schemas.common import api_response
    from models import Patch
    from services.demo import recorded_patch
    from services.checkout_demo_service import CheckoutCaseUnavailable, verify_checkout_patch
    from services.patch_service import PatchUnavailable, export_patch, phase4_patch, verify_phase4_patch

from .dependencies import DatabaseId, session


router = APIRouter(prefix="/api/v1/patches", tags=["patches"])


@router.post("/{patch_id}/verify")
async def verify_patch(patch_id: DatabaseId, request: Request, db: AsyncSession = Depends(session)):
    state = request.app.state
    if state.settings.DEMO_MODE:
        return api_response(await recorded_patch(db, Patch.id == patch_id, reveal=True),
                            "Recorded verification only")
    try:
        if await phase4_patch(patch_id, db):
            patch = await verify_phase4_patch(patch_id, state.settings, db, state.log_stream)
        else:
            patch = await verify_checkout_patch(patch_id, db, state.settings)
    except (CheckoutCaseUnavailable, PatchUnavailable) as error:
        raise HTTPException(409, str(error)) from None
    if patch is None:
        raise HTTPException(404, "Patch not found")
    return api_response(patch)


@router.get("/{patch_id}/export")
async def download_patch(patch_id: DatabaseId, request: Request, db: AsyncSession = Depends(session)):
    try:
        patch = await db.get(Patch, patch_id)
        if request.app.state.settings.DEMO_MODE or (patch and patch.seed_key):
            await recorded_patch(db, Patch.id == patch_id, reveal=True)
        diff = await export_patch(patch_id, db)
    except PatchUnavailable as error:
        raise HTTPException(409, str(error)) from None
    if diff is None:
        raise HTTPException(404, "Patch not found")
    return PlainTextResponse(diff, headers={"Content-Disposition": f'attachment; filename="codescape-{patch_id}.patch"'})
