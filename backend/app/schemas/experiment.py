"""Initial experiment metadata Pydantic schemas (foundation only)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ExperimentCreate(BaseModel):
    """Request payload for registering foundational experiment metadata."""

    name: str = Field(
        ...,
        min_length=3,
        max_length=120,
        description="Short descriptive experiment title.",
    )
    description: str = Field(
        default="",
        max_length=1000,
        description="Optional research objective or requirement summary.",
    )
    target_domain: str = Field(
        default="general",
        min_length=2,
        max_length=60,
        description="Problem domain tag (e.g., extraction, classification, general).",
    )

    @field_validator("name", "description", "target_domain", mode="before")
    @classmethod
    def strip_text(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("name")
    @classmethod
    def ensure_non_empty_name(cls, value: str) -> str:
        if len(value) < 3:
            raise ValueError("Experiment name must contain at least 3 non-space characters.")
        return value


class ExperimentMetadata(BaseModel):
    """Persisted experiment metadata record."""

    id: str
    name: str
    description: str
    target_domain: str
    status: Literal["draft"] = "draft"
    operating_mode: str
    created_at: datetime
    updated_at: datetime


class ExperimentListResponse(BaseModel):
    """Paginated/bounded list of stored experiment metadata records."""

    items: list[ExperimentMetadata]
    count: int
