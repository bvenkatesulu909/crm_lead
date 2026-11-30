"""Request and response bodies of /api/v1/marketing. Input bodies accept only the documented
fields: the organisation, the creator and the archive time are never taken from the client; the
``version`` a screen saw is sent back only for the conflict check."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class CampaignCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    channel: str = Field(default="email", max_length=60)
    start_date: date | None = None
    end_date: date | None = None


class CampaignUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    channel: str | None = Field(default=None, max_length=60)
    start_date: date | None = None
    end_date: date | None = None
    # The description and the dates may be emptied on purpose: name the fields here.
    clear: list[str] = Field(default_factory=list, max_length=3)


class CampaignStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    status: str = Field(min_length=1, max_length=20)


class CampaignRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    channel: str
    status: str
    start_date: date | None
    end_date: date | None
    created_by: uuid.UUID
    archived_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime


class CampaignPage(BaseModel):
    items: list[CampaignRead]
    total: int
    limit: int
    offset: int


class ChannelRead(BaseModel):
    code: str
    available: bool


class CampaignSummary(BaseModel):
    """Counts for the Marketing dashboard. Agents only ever count active campaigns."""

    total: int
    by_status: dict[str, int]
    channels: list[ChannelRead]
