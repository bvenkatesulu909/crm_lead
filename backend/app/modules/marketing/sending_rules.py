"""Pure rules of marketing sending (ADR 0043, MK4). No database, no clock of its own.

Quiet hours are India time (no daylight saving there, so a fixed offset is exact). The limits say
how many more messages one organisation may send now. The unsubscribe headers and the footer are
built here so every marketing e-mail carries them, and a message that cannot carry them is refused.
"""

from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import urlsplit

IST = timezone(timedelta(hours=5, minutes=30))
ONE_CLICK_VALUE = "List-Unsubscribe=One-Click"
BODY_MAX = 50_000  # the database's own limit on a stored message body
ADDRESS_MAX = 500


def in_quiet_hours(now: datetime, start_hour: int, end_hour: int) -> bool:
    """True while sending is paused for the night. ``start == end`` means there are none; a start
    after the end (21 to 8) runs over midnight."""
    if start_hour == end_hour:
        return False
    hour = now.astimezone(IST).hour
    if start_hour < end_hour:
        return start_hour <= hour < end_hour
    return hour >= start_hour or hour < end_hour


def next_open(now: datetime, start_hour: int, end_hour: int) -> datetime:
    """When sending may continue: ``now`` itself outside quiet hours, else the moment they end."""
    if not in_quiet_hours(now, start_hour, end_hour):
        return now
    local = now.astimezone(IST)
    opening = local.replace(hour=end_hour, minute=0, second=0, microsecond=0)
    if opening <= local:
        opening += timedelta(days=1)
    return opening.astimezone(UTC)


def allowance(*, sent_last_hour: int, sent_today: int, hourly: int, daily: int, batch: int) -> int:
    """How many messages may go out in this batch: never more than the batch size, and never past
    the hourly or the daily limit (counts already sent in this organisation)."""
    left = min(hourly - sent_last_hour, daily - sent_today, batch)
    return max(left, 0)


def _web_url(value: str) -> str:
    """A link for a mail header or footer: http(s) with a host, no spaces, brackets or quotes."""
    text = value.strip()
    parts = urlsplit(text)
    if (
        parts.scheme not in ("http", "https")
        or not parts.netloc
        or any(c in text for c in ' <>"\r\n\t')
    ):
        raise ValueError("not a usable web address")
    return text


def unsubscribe_urls(web_base: str, api_base: str, token: str) -> tuple[str, str]:
    """(the page a person opens, the address mail programs call for one-click unsubscribe)."""
    if not token or any(c in token for c in "/?# \r\n"):
        raise ValueError("not a usable token")
    page = f"{_web_url(web_base).rstrip('/')}/unsubscribe/{token}"
    one_click = f"{_web_url(api_base).rstrip('/')}/public/unsubscribe/{token}"
    return page, one_click


def unsubscribe_headers(one_click_url: str) -> tuple[tuple[str, str], ...]:
    """``List-Unsubscribe`` and ``List-Unsubscribe-Post`` (RFC 8058): the mail program's own
    unsubscribe button calls the API's POST, which changes consent only on a POST."""
    return (
        ("List-Unsubscribe", f"<{_web_url(one_click_url)}>"),
        ("List-Unsubscribe-Post", ONE_CLICK_VALUE),
    )


def with_footer(body: str, postal_address: str | None, page_url: str) -> str:
    """The body plus a footer with the sender's address and the unsubscribe link. A campaign
    without an address is refused (ValueError) rather than sent without a footer."""
    address = " ".join((postal_address or "").split())
    if not address or len(address) > ADDRESS_MAX:
        raise ValueError("the sender's postal address is missing or too long")
    result = f"{body.rstrip()}\n\n--\n{address}\nUnsubscribe: {_web_url(page_url)}\n"
    if len(result) > BODY_MAX:
        raise ValueError("the message with its footer is too long")
    return result
