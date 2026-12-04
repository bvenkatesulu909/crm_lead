"""Pure rules of marketing sending (ADR 0043, MK4a): quiet hours, limits, unsubscribe headers and
footer, and the mail builder's header allow-list. No database."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.mail import Mail, MailRejectedError, build_message
from app.modules.marketing import sending_rules as rules

# 21:00 IST is 15:30 UTC; 08:00 IST is 02:30 UTC.
START, END = 21, 8


def ist(hour: int, minute: int = 0, day: int = 4) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=rules.IST)


@pytest.mark.parametrize(
    ("hour", "minute", "quiet"),
    [(20, 59, False), (21, 0, True), (23, 59, True), (0, 0, True), (7, 59, True), (8, 0, False)],
)
def test_quiet_hours_run_over_midnight_and_are_in_india_time(hour, minute, quiet) -> None:
    assert rules.in_quiet_hours(ist(hour, minute), START, END) is quiet
    # The same moment written in UTC gives the same answer.
    assert rules.in_quiet_hours(ist(hour, minute).astimezone(UTC), START, END) is quiet


def test_quiet_hours_inside_one_day_and_none_at_all() -> None:
    assert rules.in_quiet_hours(ist(13), 12, 14) and not rules.in_quiet_hours(ist(14), 12, 14)
    assert not any(rules.in_quiet_hours(ist(h), 9, 9) for h in range(24))


def test_sending_resumes_when_the_night_ends() -> None:
    late = rules.next_open(ist(23, 30), START, END)
    early = rules.next_open(ist(3, 0, day=5), START, END)
    assert late == early == ist(8, 0, day=5).astimezone(UTC)
    daytime = ist(12)
    assert rules.next_open(daytime, START, END) == daytime


def test_the_limits_never_allow_more_than_the_smallest_room() -> None:
    def room(**changes: int) -> int:
        values = {"sent_last_hour": 0, "sent_today": 0, "hourly": 200, "daily": 1000, "batch": 50}
        values.update(changes)
        return rules.allowance(**values)

    assert room() == 50
    assert room(sent_last_hour=180) == 20
    assert room(sent_today=990) == 10
    assert room(sent_last_hour=200) == 0
    assert room(sent_today=1000) == 0
    assert room(sent_last_hour=500, sent_today=5000) == 0  # already over: never negative
    assert room(batch=0) == 0


TOKEN = "eyJ0IjoxfQ.c2ln"  # noqa: S105 - a made-up sample, not a secret


def test_the_two_unsubscribe_addresses() -> None:
    page, one_click = rules.unsubscribe_urls(
        "https://crm.example.test/", "https://api.example.test/api/v1", TOKEN
    )
    assert page == f"https://crm.example.test/unsubscribe/{TOKEN}"
    assert one_click == f"https://api.example.test/api/v1/public/unsubscribe/{TOKEN}"


@pytest.mark.parametrize(
    "web",
    [
        "",
        "crm.example.test",
        "javascript:alert(1)",
        "ftp://x.test",
        "https://",
        "https://a b.test",
        "https://x.test/>\r\nBcc: a@b.co",
        'https://x.test/"',
    ],
)
def test_an_unusable_web_address_is_refused(web) -> None:
    with pytest.raises(ValueError):
        rules.unsubscribe_urls(web, "https://api.example.test", TOKEN)
    with pytest.raises(ValueError):
        rules.unsubscribe_urls("https://crm.example.test", web, TOKEN)


@pytest.mark.parametrize("token", ["", "a/b", "a?b", "a#b", "a b", "a\r\nBcc: x"])
def test_an_unusable_token_is_refused(token) -> None:
    with pytest.raises(ValueError):
        rules.unsubscribe_urls("https://crm.example.test", "https://api.example.test", token)


def test_the_headers_are_the_one_click_pair() -> None:
    headers = rules.unsubscribe_headers("https://api.example.test/api/v1/public/unsubscribe/x.y")
    assert headers == (
        ("List-Unsubscribe", "<https://api.example.test/api/v1/public/unsubscribe/x.y>"),
        ("List-Unsubscribe-Post", "List-Unsubscribe=One-Click"),
    )
    with pytest.raises(ValueError):
        rules.unsubscribe_headers("https://x.test/>\r\nBcc: a@b.co")


def test_the_footer_has_the_address_and_the_link() -> None:
    text = rules.with_footer(
        "Hello\n\n", "  1 Test Road,\n Hyderabad ", "https://crm.example.test/unsubscribe/x.y"
    )
    assert text.startswith(
        "Hello\n\n--\n1 Test Road, Hyderabad\nUnsubscribe: https://crm.example.test/"
    )
    assert text.endswith("x.y\n")


@pytest.mark.parametrize("address", [None, "", "   ", "x" * 501])
def test_no_footer_without_a_usable_address(address) -> None:
    with pytest.raises(ValueError):
        rules.with_footer("Hello", address, "https://crm.example.test/unsubscribe/x.y")


def test_a_message_too_long_with_its_footer_is_refused() -> None:
    with pytest.raises(ValueError):
        rules.with_footer(
            "x" * rules.BODY_MAX, "1 Test Road", "https://crm.example.test/unsubscribe/x.y"
        )


# --- the mail builder ---------------------------------------------------------------------------


def test_the_unsubscribe_headers_reach_the_message() -> None:
    mail = Mail(
        to=("a@example.test",),
        subject="Hi",
        text="Body",
        headers=rules.unsubscribe_headers("https://api.example.test/api/v1/public/unsubscribe/x.y"),
    )
    message = build_message(mail, "crm@example.test")
    assert message["List-Unsubscribe"] == "<https://api.example.test/api/v1/public/unsubscribe/x.y>"
    assert message["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


@pytest.mark.parametrize(
    "name", ["Bcc", "From", "To", "Reply-To", "X-Anything", "list-unsubscribe"]
)
def test_no_other_header_can_be_set(name) -> None:
    mail = Mail(
        to=("a@example.test",), subject="Hi", text="Body", headers=((name, "x@example.test"),)
    )
    with pytest.raises(MailRejectedError):
        build_message(mail, "crm@example.test")


def test_a_line_break_in_a_header_value_is_refused() -> None:
    mail = Mail(
        to=("a@example.test",),
        subject="Hi",
        text="Body",
        headers=(("List-Unsubscribe", "<https://x.test>\r\nBcc: a@b.co"),),
    )
    with pytest.raises(ValueError):
        build_message(mail, "crm@example.test")


def test_a_day_has_room_for_a_whole_campaign_at_the_default_limits() -> None:
    # 200 an hour over the 13 open hours is 2,600: the daily limit (1,000) is what binds.
    now = ist(8)
    sent = 0
    for _ in range(13):
        sent += rules.allowance(
            sent_last_hour=0, sent_today=sent, hourly=200, daily=1000, batch=200
        )
    assert sent == 1000
    assert rules.in_quiet_hours(now + timedelta(hours=13), START, END)
