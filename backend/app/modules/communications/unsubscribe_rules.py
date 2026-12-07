"""Pure rules for unsubscribe links and the suppression list (ADR 0043, MK1). No database.

A link carries who it is for (organisation, one contact or one lead, a channel) and when it was
made, signed with a server key. Nothing in it is secret, but nothing in it can be changed: a
forged, edited or old link is refused and changes nothing.
"""

import base64
import hashlib
import hmac
import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

SUPPRESSION_REASONS = ("unsubscribed", "bounced", "complained", "manual")
_ADDRESS = re.compile(r"^[^@\s]+@[^@\s]+$")
_VERSION = "1"
MAX_TOKEN_CHARS = 600


class InvalidLinkError(Exception):
    """The link is forged, damaged, from another key or too old. Never says which."""


@dataclass(frozen=True)
class UnsubscribeLink:
    tenant_id: uuid.UUID
    contact_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    channel: str
    issued_at: datetime


def normalise_address(address: str) -> str:
    """Lower-case, no spaces; "" when it is not an address. One person, one spelling."""
    cleaned = address.strip().lower()
    return cleaned if _ADDRESS.fullmatch(cleaned) else ""


def address_hash(address: str) -> str:
    """SHA-256 of the normalised address: the suppression list holds no plain address."""
    cleaned = normalise_address(address)
    if not cleaned:
        raise ValueError("not an e-mail address")
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(secret: str, body: str) -> str:
    return _b64(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())


def make_token(
    secret: str,
    *,
    tenant_id: uuid.UUID,
    contact_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    channel: str = "email",
    now: datetime | None = None,
) -> str:
    if (contact_id is None) == (lead_id is None):
        raise ValueError("a link is for exactly one contact or one lead")
    issued = int((now or datetime.now(UTC)).timestamp())
    payload = {
        "v": _VERSION,
        "t": str(tenant_id),
        "c": str(contact_id) if contact_id else None,
        "l": str(lead_id) if lead_id else None,
        "ch": channel,
        "iat": issued,
    }
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{body}.{_sign(secret, body)}"


def verify_token(
    secret: str, token: str, *, max_age_days: int, now: datetime | None = None
) -> UnsubscribeLink:
    """The link's content, or ``InvalidLinkError``. The signature is checked first, in constant
    time, before anything inside is read."""
    if not token or len(token) > MAX_TOKEN_CHARS or token.count(".") != 1:
        raise InvalidLinkError
    body, signature = token.split(".")
    if not hmac.compare_digest(signature, _sign(secret, body)):
        raise InvalidLinkError
    try:
        data = json.loads(_unb64(body))
        if data["v"] != _VERSION:
            raise InvalidLinkError
        contact = uuid.UUID(data["c"]) if data["c"] else None
        lead = uuid.UUID(data["l"]) if data["l"] else None
        issued = datetime.fromtimestamp(int(data["iat"]), UTC)
        link = UnsubscribeLink(uuid.UUID(data["t"]), contact, lead, str(data["ch"]), issued)
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidLinkError from exc
    if (link.contact_id is None) == (link.lead_id is None):
        raise InvalidLinkError
    current = now or datetime.now(UTC)
    if issued > current + timedelta(minutes=5) or current - issued > timedelta(days=max_age_days):
        raise InvalidLinkError
    return link
