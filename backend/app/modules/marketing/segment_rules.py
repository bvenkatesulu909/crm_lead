"""Pure rules of audience segments (Marketing Sprint 2): which conditions a segment may hold.

A segment is a saved set of conditions over contacts. The list of conditions is fixed here (no free
query language), so a segment can never reach a field it should not. Whoever is reachable is decided
by one rule that no condition can switch off: an e-mail address and a *granted* e-mail consent.
No database in this file.
"""

import re
import uuid
from dataclasses import dataclass
from typing import Any

NAME_MAX = 120
MAX_LANGUAGES = 5
_LANGUAGE = re.compile(r"^[a-z]{2}$")
MAX_COMPANY_VALUES = 10
COMPANY_VALUE_MAX = 100
# Conditions about the company the contact works at.
COMPANY_KEYS = ("countries", "regions", "cities", "industries", "account_segments")
ALLOWED_KEYS = frozenset(
    {"preferred_languages", "owner_id", "primary_only", "has_account", *COMPANY_KEYS}
)
_COUNTRY = re.compile(r"^[A-Z]{2}$")

# Why a matching contact cannot be written to. The order is the order the reasons are checked in.
UNREACHABLE_REASONS = ("no_email", "consent_unknown", "consent_withdrawn")


class InvalidSegmentError(ValueError):
    """A condition that cannot be accepted; the message is shown to the person."""


@dataclass(frozen=True)
class Conditions:
    preferred_languages: tuple[str, ...] = ()
    owner_id: uuid.UUID | None = None
    primary_only: bool = False
    has_account: bool | None = None
    countries: tuple[str, ...] = ()
    regions: tuple[str, ...] = ()
    cities: tuple[str, ...] = ()
    industries: tuple[str, ...] = ()
    account_segments: tuple[str, ...] = ()

    @property
    def company(self) -> dict[str, tuple[str, ...]]:
        """The company conditions that are set."""
        return {key: getattr(self, key) for key in COMPANY_KEYS if getattr(self, key)}

    def as_json(self) -> dict[str, Any]:
        """Only what is set, so the stored document stays small and stable."""
        data: dict[str, Any] = {}
        if self.preferred_languages:
            data["preferred_languages"] = list(self.preferred_languages)
        if self.owner_id is not None:
            data["owner_id"] = str(self.owner_id)
        if self.primary_only:
            data["primary_only"] = True
        if self.has_account is not None:
            data["has_account"] = self.has_account
        data.update({key: list(values) for key, values in self.company.items()})
        return data


def _company_values(raw: dict[str, Any], key: str) -> tuple[str, ...]:
    """A short list of words. Free-text values are compared ignoring capitals."""
    items = raw.get(key) or []
    if not isinstance(items, list) or len(items) > MAX_COMPANY_VALUES:
        raise InvalidSegmentError(f"{key}: choose at most {MAX_COMPANY_VALUES} values, as a list.")
    values: set[str] = set()
    for item in items:
        text = item.strip() if isinstance(item, str) else ""
        if not 1 <= len(text) <= COMPANY_VALUE_MAX or not text.isprintable():
            raise InvalidSegmentError(f"{key}: each value is 1 to {COMPANY_VALUE_MAX} characters.")
        if key == "countries":
            if not _COUNTRY.fullmatch(text):
                raise InvalidSegmentError("A country is a two-letter capital code, like IN.")
        else:
            text = text.lower()
        values.add(text)
    return tuple(sorted(values))


def parse_conditions(raw: dict[str, Any] | None) -> Conditions:
    """Check a conditions document (from a screen or from the database) and make it a value."""
    raw = raw or {}
    unknown = set(raw) - ALLOWED_KEYS
    if unknown:
        raise InvalidSegmentError(f"Unknown condition: {sorted(unknown)[0]}.")

    languages: list[str] = []
    for item in raw.get("preferred_languages") or []:
        if not isinstance(item, str) or not _LANGUAGE.fullmatch(item):
            raise InvalidSegmentError("A language is a two-letter lower-case code, like en or hi.")
        if item not in languages:
            languages.append(item)
    if len(languages) > MAX_LANGUAGES:
        raise InvalidSegmentError(f"Choose at most {MAX_LANGUAGES} languages.")

    owner: uuid.UUID | None = None
    if raw.get("owner_id") is not None:
        try:
            owner = uuid.UUID(str(raw["owner_id"]))
        except ValueError:
            raise InvalidSegmentError("The owner is not a valid id.") from None

    primary = raw.get("primary_only", False)
    has_account = raw.get("has_account")
    if not isinstance(primary, bool) or (
        has_account is not None and not isinstance(has_account, bool)
    ):
        raise InvalidSegmentError("Yes/no conditions must be true or false.")

    company = {key: _company_values(raw, key) for key in COMPANY_KEYS}
    if has_account is False and any(company.values()):
        raise InvalidSegmentError("Company conditions cannot be used for people without a company.")

    return Conditions(
        countries=company["countries"],
        regions=company["regions"],
        cities=company["cities"],
        industries=company["industries"],
        account_segments=company["account_segments"],
        preferred_languages=tuple(sorted(languages)),
        owner_id=owner,
        primary_only=primary,
        has_account=has_account,
    )


def describe(conditions: Conditions) -> list[str]:
    """The conditions in plain words, for the screen. Everyone in a segment also has an address
    and has said yes to e-mail: that line is always there."""
    lines = ["Has an e-mail address and has agreed to receive e-mail"]
    if conditions.preferred_languages:
        lines.append("Prefers: " + ", ".join(conditions.preferred_languages))
    if conditions.owner_id is not None:
        lines.append("Owned by one chosen person")
    if conditions.primary_only:
        lines.append("Primary contacts only")
    if conditions.has_account is True:
        lines.append("Works at a customer account")
    elif conditions.has_account is False:
        lines.append("Not linked to an account")
    words = {
        "countries": "Company country",
        "regions": "Company region",
        "cities": "Company city",
        "industries": "Company industry",
        "account_segments": "Customer segment",
    }
    lines += [f"{words[key]}: " + ", ".join(values) for key, values in conditions.company.items()]
    return lines
