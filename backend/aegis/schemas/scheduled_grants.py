"""Explicit Owner approval for scheduled execution."""

from typing import Literal
from pydantic import Field, field_validator
from aegis.schemas.workflows import StrictContract


class ScheduleAuthorization(StrictContract):
    expected_revision: int = Field(
        ge=1, le=9007199254740991,
    )

    approve: Literal[True]

    @field_validator("approve", mode="before")
    @classmethod
    def require_true(cls, value):
        if value is not True:
            raise ValueError("Explicit approval required")

        return value
