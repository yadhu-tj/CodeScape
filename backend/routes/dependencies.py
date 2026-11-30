from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Path, Request
from sqlalchemy.ext.asyncio import AsyncSession

DatabaseId = Annotated[int, Path(ge=1, le=2_147_483_647)]


async def session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.database.sessions() as db:
        yield db
