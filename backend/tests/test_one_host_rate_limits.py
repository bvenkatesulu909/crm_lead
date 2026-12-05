"""Request limits at the front door of the one-server deployment (docs/edge-rate-limits.md).

Nothing here starts Docker. The tests read the proxy's files and check the promises of the design:
which paths are limited and how hard, that one visitor means one address (IPv6 grouped by /64),
that staff traffic (which arrives from the web host's few addresses) only meets a high ceiling, and
that the third-party module is pinned. The rehearsal smoke test proves the behaviour on a PC.
"""

import re
from pathlib import Path

import pytest
import yaml  # type: ignore[import-untyped]  # no stubs; used only to read the compose file

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "deploy" / "one-host"
CADDYFILE = FOLDER / "Caddyfile"
DOCKERFILE = FOLDER / "caddy" / "Dockerfile"
SMOKE = FOLDER / "rehearsal" / "smoke.sh"

MODULE = "github.com/mholt/caddy-ratelimit"
EXPECTED = {
    "reset": (5, "10m"),
    "signin": (30, "1m"),
    "ceiling_login": (500, "10s"),
    "anonymous": (60, "1m"),
    "webhook": (120, "1m"),
    "ceiling_api": (500, "10s"),
}


def block(text: str, opening: str) -> str:
    """The text between the braces of the first block that starts with ``opening``."""
    start = text.index(opening) + len(opening)
    depth = 1
    for position in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[position], 0)
        if depth == 0:
            return text[start:position]
    raise AssertionError(f"unclosed block {opening!r}")


def caddyfile() -> str:
    lines = CADDYFILE.read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.strip().startswith("#"))


def site(host: str) -> str:
    return block(caddyfile(), "{$" + host + "} {")


def zones(host: str) -> dict[str, str]:
    limits = block(site(host), "rate_limit {")
    names = re.findall(r"zone (\w+) \{", limits)
    return {name: block(limits, f"zone {name} {{") for name in names}


def all_zones() -> dict[str, str]:
    return {**zones("API_HOST"), **zones("LOGIN_HOST")}


def test_each_host_has_exactly_its_zones() -> None:
    assert set(zones("LOGIN_HOST")) == {"reset", "signin", "ceiling_login"}
    assert set(zones("API_HOST")) == {"anonymous", "webhook", "ceiling_api"}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_each_zone_has_its_limit_and_counts_per_visitor_address(name: str) -> None:
    zone = all_zones()[name]
    events, window = EXPECTED[name]
    assert re.search(rf"\bevents {events}\b", zone)
    assert re.search(rf"\bwindow {window}\b", zone)
    assert re.search(r"\bkey \{remote_host\}", zone), "one bucket per visitor, not one for all"
    assert re.search(r"\bipv6_prefix 64\b", zone), "one machine must not rotate IPv6 addresses"


def test_the_sign_in_limits_only_count_form_submissions() -> None:
    reset = zones("LOGIN_HOST")["reset"]
    signin = zones("LOGIN_HOST")["signin"]
    assert "method POST" in reset and "method POST" in signin
    assert "/realms/*/login-actions/reset-credentials*" in reset
    assert "/realms/*/login-actions/*" in signin


def test_the_token_address_only_meets_the_ceiling() -> None:
    # The web app's server exchanges and refreshes tokens for ALL staff from a few addresses.
    for name in ("reset", "signin"):
        assert "openid-connect" not in zones("LOGIN_HOST")[name]
    assert "match" not in zones("LOGIN_HOST")["ceiling_login"]


def test_the_anonymous_limit_never_touches_signed_in_staff_or_machine_callers() -> None:
    anonymous = zones("API_HOST")["anonymous"]
    assert "not header Authorization *" in anonymous
    excluded = re.search(r"not path (.+)", anonymous)
    assert excluded
    assert set(excluded.group(1).split()) == {
        "/api/v1/health",
        "/api/v1/health/*",
        "/api/v1/public/*",
        "/api/v1/integrations/razorpay/*",
    }


def test_the_webhook_limit_covers_only_the_payment_webhook() -> None:
    assert "path /api/v1/integrations/razorpay/*" in zones("API_HOST")["webhook"]


def test_health_checks_are_never_limited() -> None:
    assert "not path /api/v1/health /api/v1/health/*" in zones("API_HOST")["ceiling_api"]


@pytest.mark.parametrize("host", ["API_HOST", "LOGIN_HOST"])
def test_no_visitor_address_goes_into_metrics_or_extra_log_fields(host: str) -> None:
    limits = block(site(host), "rate_limit {")
    assert "disable_metrics" in limits, "the module labels metrics with the key (the address)"
    assert "log_key" not in limits


def test_the_proxy_is_built_from_pinned_versions() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    froms = re.findall(r"^FROM (\S+)", text, re.MULTILINE)
    assert len(froms) == 2
    builder, final = froms
    assert re.fullmatch(r"caddy:\d+\.\d+\.\d+-builder-alpine", builder)
    assert final == builder.replace("-builder", ""), "build and run the same Caddy version"
    pinned = re.search(rf"--with {re.escape(MODULE)}@([0-9a-f]+)", text)
    assert pinned and len(pinned.group(1)) == 40, "a full commit, never a branch or 'latest'"
    version = final.split(":")[1].removesuffix("-alpine")
    assert f"xcaddy build v{version}" in text


def test_compose_builds_that_proxy_and_the_rehearsal_uses_it_too() -> None:
    services = yaml.safe_load((FOLDER / "docker-compose.yml").read_text(encoding="utf-8"))[
        "services"
    ]
    caddy = services["caddy"]
    assert caddy["build"] == {"context": "./caddy"}
    final = re.findall(r"^FROM (\S+)", DOCKERFILE.read_text(encoding="utf-8"), re.MULTILINE)[-1]
    assert caddy["image"] == "crm-lead-caddy:" + final.split(":")[1].removesuffix("-alpine")


@pytest.mark.parametrize(
    "path",
    [
        "/login-actions/reset-credentials",
        "/login-actions/authenticate",
        "/protocol/openid-connect/token",
        "/api/v1/integrations/razorpay/webhook",
        "/api/v1/health",
    ],
)
def test_the_rehearsal_smoke_test_tries_each_limit_and_what_must_stay_open(path: str) -> None:
    text = SMOKE.read_text(encoding="utf-8")
    assert "Request limits" in text and "429" in text
    assert path in text


def test_refusals_and_other_proxy_errors_carry_the_security_headers_too() -> None:
    # Found in the rehearsal (2026-12-04): a 429 was sent without HSTS and with "Server: Caddy",
    # because the proxy's own error answers skip the headers of the site.
    errors = block(block(caddyfile(), "(security_headers) {"), "handle_errors {")
    assert "Strict-Transport-Security" in errors and "X-Content-Type-Options nosniff" in errors
    assert "Referrer-Policy no-referrer" in errors and "-Server" in errors
    assert 'respond "{err.status_code} {err.status_text}"' in errors
