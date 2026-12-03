"""The public unsubscribe link (ADR 0043, MK1). No sign-in: the signed token is the proof.

``POST`` is the one-click call mail programs make for the List-Unsubscribe header and what the
web page's button sends. ``GET`` only says whether the link is valid; it changes nothing, so a
mail scanner that opens links cannot unsubscribe anyone by accident.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import get_db_session
from app.core.errors import problem_responses
from app.modules.communications import consent_service, unsubscribe_rules

router = APIRouter(prefix="/public/unsubscribe", tags=["public"])
Db = Annotated[Session, Depends(get_db_session)]
Token = Annotated[str, Path(min_length=10, max_length=unsubscribe_rules.MAX_TOKEN_CHARS)]


class UnsubscribeStatus(BaseModel):
    status: str


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


@router.get(
    "/{token}",
    summary="Is this unsubscribe link valid? (changes nothing)",
    responses=problem_responses(400, 503),
)
def check_link(request: Request, token: Token) -> UnsubscribeStatus:
    settings = _settings(request)
    if settings.unsubscribe_secret is None:
        raise consent_service.UnsubscribeUnavailableError
    try:
        unsubscribe_rules.verify_token(
            settings.unsubscribe_secret.get_secret_value(),
            token,
            max_age_days=settings.unsubscribe_link_days,
        )
    except unsubscribe_rules.InvalidLinkError:
        raise consent_service.InvalidUnsubscribeLinkError from None
    return UnsubscribeStatus(status="valid")


@router.post(
    "/{token}",
    summary="Unsubscribe the person this link was made for",
    description="Also the one-click call of the List-Unsubscribe header. Safe to repeat.",
    responses=problem_responses(400, 503),
)
async def unsubscribe(request: Request, token: Token, session: Db) -> UnsubscribeStatus:
    settings = _settings(request)

    def work() -> None:
        consent_service.unsubscribe(session, settings, token)
        session.commit()

    await run_in_threadpool(work)
    return UnsubscribeStatus(status="unsubscribed")
