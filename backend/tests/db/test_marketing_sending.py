# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Sprint 4, steps 2 and 3: starting a campaign queues messages, and the worker sends them to the
LOCAL inbox only, within limits. The mail server is a memory stand-in: nothing leaves the test.

Times are passed to the worker step as ``now`` so quiet hours never make a test depend on the
clock: 12:00 India time is open, 22:00 India time is quiet (the default quiet hours are 21 to 8).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Connection, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import bind_tenant
from app.core.mail import MailRejectedError, MailUnavailableError, MemoryMailer
from app.core.outbox import OutboxJob
from app.modules.contacts.models import Contact
from app.modules.marketing import sending_service, sending_worker
from app.modules.marketing.message_models import (
    CampaignMember,
    MarketingDeliveryEvent,
    MarketingMessage,
)
from app.modules.marketing.models import Campaign
from tests.auth_helpers import TEST_ISSUER
from tests.conftest import UNREACHABLE_DATABASE_URL
from tests.db.conftest import forget_request_user, session_factory_for
from tests.db.test_campaign_consent_check import contact, mail, tenant
from tests.db.test_marketing_api import URL, _ready_for_approval, made, move, moved
from tests.db.test_quotes_api import World, api, auth, code_of, ok, world

SEGMENTS = "/api/v1/marketing/segments"
SETTINGS_URL = "/api/v1/marketing/settings"
ADDRESS = "12 Park Road, Hyderabad 500001"
OPEN = datetime(2026, 12, 15, 6, 30, tzinfo=UTC)  # 12:00 India time
QUIET = datetime(2026, 12, 15, 16, 30, tzinfo=UTC)  # 22:00 India time


def settings(**changes: Any) -> Settings:
    base: dict[str, Any] = {
        "marketing_local_sending": True,
        "unsubscribe_secret": SecretStr("s" * 48),
    }
    return Settings(
        _env_file=None,
        database_url=UNREACHABLE_DATABASE_URL,
        oidc_issuer=TEST_ISSUER,
        **(base | changes),
    )


@pytest.fixture
def sending(api: TestClient) -> TestClient:
    """The API with the local-test switch on, the way a developer's PC has it."""
    app = cast(FastAPI, api.app)
    app.state.settings = app.state.settings.model_copy(
        update={"marketing_local_sending": True, "unsubscribe_secret": SecretStr("s" * 48)}
    )
    return api


def save_address(api: Any, auth: Any) -> None:
    ok(
        api.put(
            SETTINGS_URL,
            json={"postal_address": ADDRESS, "version": 0},
            headers=auth("alpha.admin"),
        )
    )


def audience(api: Any, auth: Any, **kinds: Any) -> dict[str, Any]:
    """A company whose contacts are: yes (can be written to), plus the ones asked for."""
    headers = auth("alpha.manager")
    town = f"Town {uuid.uuid4().hex[:6]}"
    company = str(
        ok(
            api.post(
                "/api/v1/accounts",
                json={"name": f"Co {uuid.uuid4().hex[:8]}", "city": town},
                headers=headers,
            ),
            201,
        )["id"]
    )
    ids = {"yes": contact(api, auth, company, email=mail(), email_consent="granted")}
    if kinds.get("second"):
        ids["second"] = contact(api, auth, company, email=mail(), email_consent="granted")
    if kinds.get("others"):
        ids["unknown"] = contact(api, auth, company, email=mail())
        ids["withdrawn"] = contact(api, auth, company, email=mail(), email_consent="withdrawn")
        ids["no_email"] = contact(api, auth, company, email_consent="granted")
    segment = ok(
        api.post(
            SEGMENTS,
            json={"name": f"S {uuid.uuid4().hex[:8]}", "conditions": {"cities": [town]}},
            headers=headers,
        ),
        201,
    )
    return {"ids": ids, "segment": segment}


def scheduled(api: Any, auth: Any, people: dict[str, Any]) -> dict[str, Any]:
    """An approved ("scheduled") campaign for these people."""
    item = made(api, auth, name=f"C {uuid.uuid4().hex[:8]}", segment_id=people["segment"]["id"])
    out: dict[str, Any] = moved(api, auth, item, "scheduled")
    return out


def start(api: Any, auth: Any, item: dict[str, Any], who: str = "alpha.manager") -> Any:
    return move(api, auth, item, "active", who)


def send_jobs(db_session: Session) -> int:
    found = db_session.scalars(select(OutboxJob).where(OutboxJob.kind == sending_service.SEND_JOB))
    return len(found.all())


def messages(db_session: Session, world: World, item: dict[str, Any]) -> list[MarketingMessage]:
    bind_tenant(db_session, tenant(world, db_session))
    return list(
        db_session.scalars(
            select(MarketingMessage)
            .where(MarketingMessage.campaign_id == uuid.UUID(item["id"]))
            .order_by(MarketingMessage.seq)
        )
    )


def campaign_row(db_session: Session, world: World, item: dict[str, Any]) -> Campaign:
    bind_tenant(db_session, tenant(world, db_session))
    db_session.expire_all()
    found = db_session.get(Campaign, uuid.UUID(item["id"]))
    assert found is not None
    return found


def step(
    db_connection: Connection,
    world: World,
    item: dict[str, Any],
    mailer: MemoryMailer,
    now: datetime = OPEN,
    **changes: Any,
) -> sending_worker.StepResult:
    """One sending step exactly as the worker runs it: its own transaction, tenant bound."""
    factory = session_factory_for(db_connection)
    with factory() as fresh, fresh.begin():
        forget_request_user(fresh)
    with factory() as session, session.begin():
        tenant_id = world.users["alpha.admin"].tenant_id
        bind_tenant(session, tenant_id)
        return sending_worker.run_step(
            session, tenant_id, uuid.UUID(item["id"]), settings(**changes), mailer, now
        )


# --- the switch ------------------------------------------------------------------------------


def test_with_the_switch_off_starting_sends_nothing(
    api: Any, auth: Any, world: World, db_session: Session
) -> None:
    """The real server: the campaign can still move to "active", but nothing is queued."""
    people = audience(api, auth)
    item = scheduled(api, auth, people)
    started = ok(start(api, auth, item))
    assert started["status"] == "active"
    assert messages(db_session, world, item) == []


def test_the_switch_is_refused_in_production() -> None:
    with pytest.raises(ValueError, match="marketing_local_sending"):
        Settings(
            _env_file=None,
            database_url=UNREACHABLE_DATABASE_URL,
            oidc_issuer="https://login.example.org/realms/crm",
            environment="production",
            files_s3_secure=True,
            marketing_local_sending=True,
        )


def test_a_real_mail_server_is_not_a_local_one() -> None:
    assert sending_service.sending_problem(settings()) is None
    assert sending_service.sending_problem(settings(smtp_host="smtp-relay.brevo.com")) is not None
    assert sending_service.sending_problem(settings(marketing_local_sending=False)) is not None
    assert sending_service.sending_problem(settings(unsubscribe_secret=None)) is not None


# --- starting --------------------------------------------------------------------------------


def test_starting_queues_a_message_for_each_reachable_person(
    sending: Any, auth: Any, world: World, db_session: Session
) -> None:
    save_address(sending, auth)
    people = audience(sending, auth, second=True, others=True)
    item = scheduled(sending, auth, people)
    started = ok(start(sending, auth, item))
    assert started["status"] == "active"

    queued = messages(db_session, world, item)
    assert len(queued) == 2
    assert {m.status for m in queued} == {"queued"}
    members = {
        m.contact_id: m
        for m in db_session.scalars(
            select(CampaignMember).where(CampaignMember.campaign_id == uuid.UUID(item["id"]))
        )
    }
    assert len(members) == 5
    by_name = {name: members[uuid.UUID(cid)] for name, cid in people["ids"].items()}
    assert by_name["yes"].status == "pending" and by_name["second"].status == "pending"
    assert by_name["unknown"].skip_reason == "consent_unknown"
    assert by_name["withdrawn"].skip_reason == "consent_withdrawn"
    assert by_name["no_email"].skip_reason == "no_email"
    assert {m.added_via for m in members.values()} == {"segment"}
    # One job is waiting, and each queued message has a "queued" event.
    jobs = db_session.scalars(
        select(OutboxJob).where(OutboxJob.kind == sending_service.SEND_JOB)
    ).all()
    assert len(jobs) == 1
    events = db_session.scalars(
        select(MarketingDeliveryEvent).where(
            MarketingDeliveryEvent.message_id.in_([m.id for m in queued])
        )
    ).all()
    assert [e.event_type for e in events] == ["queued", "queued"]


def test_the_words_are_filled_in_for_each_person(
    sending: Any, auth: Any, world: World, db_session: Session
) -> None:
    save_address(sending, auth)
    people = audience(sending, auth)
    item = scheduled(sending, auth, people)
    ok(start(sending, auth, item))
    (message,) = messages(db_session, world, item)
    assert message.subject == "Hello Asha"
    assert "{{" not in message.subject + message.body


def test_a_campaign_without_a_sender_address_is_refused(
    sending: Any, auth: Any, world: World, db_session: Session
) -> None:
    people = audience(sending, auth)
    item = scheduled(sending, auth, people)
    response = start(sending, auth, item)
    assert response.status_code == 422
    assert code_of(response) == (422, "postal_address_missing")
    assert messages(db_session, world, item) == []
    assert campaign_row(db_session, world, item).status == "scheduled"


def test_a_campaign_nobody_can_receive_does_not_start(
    sending: Any, auth: Any, world: World, db_session: Session
) -> None:
    save_address(sending, auth)
    headers = auth("alpha.manager")
    town = f"Town {uuid.uuid4().hex[:6]}"
    company = str(
        ok(
            sending.post(
                "/api/v1/accounts",
                json={"name": f"Co {uuid.uuid4().hex[:8]}", "city": town},
                headers=headers,
            ),
            201,
        )["id"]
    )
    contact(sending, auth, company, email=mail())  # consent unknown
    segment = ok(
        sending.post(
            SEGMENTS,
            json={"name": f"S {uuid.uuid4().hex[:8]}", "conditions": {"cities": [town]}},
            headers=headers,
        ),
        201,
    )
    item = scheduled(sending, auth, {"segment": segment})
    response = start(sending, auth, item)
    assert response.status_code == 422
    assert code_of(response) == (422, "no_reachable_recipients")
    assert campaign_row(db_session, world, item).status == "scheduled"
    assert messages(db_session, world, item) == []


def test_only_a_manager_may_start_a_campaign(sending: Any, auth: Any) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth))
    assert start(sending, auth, item, "alpha.agent1").status_code in (403, 404)
    assert start(sending, auth, item, "beta.admin").status_code in (403, 404)
    assert start(sending, auth, item, "alpha.support").status_code in (403, 404)


def test_a_stale_version_does_not_start_it(sending: Any, auth: Any) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth))
    response = move(sending, auth, item | {"version": item["version"] + 5}, "active")
    assert response.status_code == 409


# --- the sending step ------------------------------------------------------------------------


def test_the_worker_sends_with_footer_and_unsubscribe_headers(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    people = audience(sending, auth, second=True)
    item = scheduled(sending, auth, people)
    ok(start(sending, auth, item))
    mailer = MemoryMailer()
    result = step(db_connection, world, item, mailer)

    assert result.sent == 2 and result.finished
    assert len(mailer.sent) == 2
    first = mailer.sent[0]
    assert ADDRESS in first.text and "Unsubscribe: " in first.text
    headers = dict(first.headers)
    assert headers["List-Unsubscribe"].startswith("<http")
    assert headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    sent = messages(db_session, world, item)
    assert {m.status for m in sent} == {"sent"}
    assert all(m.sent_at is not None and m.provider == "local-smtp" for m in sent)
    assert campaign_row(db_session, world, item).status == "completed"


def test_nothing_is_sent_in_quiet_hours(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth))
    ok(start(sending, auth, item))
    mailer = MemoryMailer()
    result = step(db_connection, world, item, mailer, QUIET)
    assert result.sent == 0 and mailer.sent == []
    assert result.next_run is not None and result.next_run > QUIET
    # 08:00 India time the next morning.
    assert result.next_run == datetime(2026, 12, 16, 2, 30, tzinfo=UTC)
    assert {m.status for m in messages(db_session, world, item)} == {"queued"}


def test_the_hourly_limit_holds_messages_back(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth, second=True))
    ok(start(sending, auth, item))
    mailer = MemoryMailer()
    first = step(db_connection, world, item, mailer, marketing_hourly_limit=1)
    assert first.sent == 1 and not first.finished and first.next_run is not None
    # The limit is used up: the next step (still the same hour) sends nothing more.
    again = step(db_connection, world, item, mailer, marketing_hourly_limit=1)
    assert again.sent == 0 and len(mailer.sent) == 1
    assert [m.status for m in messages(db_session, world, item)].count("queued") == 1


def test_a_person_who_withdrew_after_starting_is_not_written_to(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    people = audience(sending, auth, second=True)
    item = scheduled(sending, auth, people)
    ok(start(sending, auth, item))
    bind_tenant(db_session, tenant(world, db_session))
    db_session.execute(
        update(Contact)
        .where(Contact.id == uuid.UUID(people["ids"]["second"]))
        .values(email_consent="withdrawn")
    )
    db_session.flush()
    mailer = MemoryMailer()
    result = step(db_connection, world, item, mailer)
    assert result.sent == 1 and result.skipped == 1
    assert len(mailer.sent) == 1
    states = {m.status for m in messages(db_session, world, item)}
    assert states == {"sent", "suppressed"}


def test_a_paused_campaign_sends_nothing_and_resuming_queues_the_work_again(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth))
    started = ok(start(sending, auth, item))
    paused = ok(move(sending, auth, started, "paused"))
    mailer = MemoryMailer()
    assert step(db_connection, world, item, mailer).sent == 0 and mailer.sent == []
    before = send_jobs(db_session)
    resumed = ok(move(sending, auth, paused, "active"))
    assert resumed["status"] == "active"
    after = send_jobs(db_session)
    assert after == before + 1
    assert step(db_connection, world, item, mailer).sent == 1


def test_finishing_a_campaign_early_never_sends_what_is_still_queued(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth, second=True))
    started = ok(start(sending, auth, item))
    ok(move(sending, auth, started, "completed"))
    sent = messages(db_session, world, item)
    assert {(m.status, m.error_code) for m in sent} == {("failed", "campaign_stopped")}
    mailer = MemoryMailer()
    assert step(db_connection, world, item, mailer).sent == 0 and mailer.sent == []


def test_a_mail_server_that_is_down_leaves_the_messages_queued(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth))
    ok(start(sending, auth, item))
    mailer = MemoryMailer()
    mailer.fail_with = MailUnavailableError("down")
    result = step(db_connection, world, item, mailer)
    assert result.sent == 0 and result.next_run is not None
    assert {m.status for m in messages(db_session, world, item)} == {"queued"}


def test_a_refused_message_fails_for_that_person_only(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth))
    ok(start(sending, auth, item))
    mailer = MemoryMailer()
    mailer.fail_with = MailRejectedError("no")
    result = step(db_connection, world, item, mailer)
    assert result.failed == 1
    (message,) = messages(db_session, world, item)
    assert (message.status, message.error_code) == ("failed", "rejected")


def test_a_changed_server_setting_pauses_a_running_campaign(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    """If the mail server is no longer the local one, the next step sends nothing and pauses."""
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth))
    ok(start(sending, auth, item))
    mailer = MemoryMailer()
    result = step(db_connection, world, item, mailer, smtp_host="smtp-relay.example.com")
    assert result.sent == 0 and mailer.sent == []
    assert campaign_row(db_session, world, item).status == "paused"
    assert {m.status for m in messages(db_session, world, item)} == {"queued"}


def test_the_job_asks_for_the_next_step_while_work_is_left(
    sending: Any, auth: Any, world: World, db_session: Session, db_connection: Connection
) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth, second=True))
    ok(start(sending, auth, item))
    result = step(db_connection, world, item, MemoryMailer(), marketing_batch_size=1)
    assert result.sent == 1 and not result.finished
    assert result.next_run == OPEN + timedelta(seconds=30)


# --- what the screens read -------------------------------------------------------------------


def test_the_report_says_whether_this_server_would_send(api: Any, sending: Any, auth: Any) -> None:
    save_address(sending, auth)
    item = scheduled(sending, auth, audience(sending, auth))
    ok(start(sending, auth, item))
    report = ok(sending.get(f"{URL}/{item['id']}/report", headers=auth("alpha.manager")))
    assert report["sending_available"] is True and report["sending_note"] is None
    assert report["messages"].get("queued") == 1
    # The same server with the switch off says so, in words.
    sending.app.state.settings = sending.app.state.settings.model_copy(
        update={"marketing_local_sending": False}
    )
    off = ok(sending.get(f"{URL}/{item['id']}/report", headers=auth("alpha.manager")))
    assert off["sending_available"] is False
    assert "switched off" in off["sending_note"]
