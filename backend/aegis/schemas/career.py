"""Strict schemas for private career information."""

import unicodedata
from typing import Annotated, Literal
from datetime import date

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

ShortText = Annotated[str, Field(max_length=300)]

MAX_REVISION = 9007199254740991
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_RESUME_VERSIONS = 20
MAX_EXTRACTED_TEXT = 100000
MAX_TARGET_ROLES = 30

MediaType = Literal[
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
]


def clean_text(value: str) -> str:
    value.encode("utf-8", errors="strict")

    if any(
        unicodedata.category(char) in {"Cc", "Cf"}
        and char not in "\n\r\t"
        for char in value
    ):
        raise ValueError("Invalid text")

    return value.strip()


class ProfileFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("*")
    @classmethod
    def validate_text(cls, value):
        return clean_text(value) if isinstance(value, str) else value


class ProfileAddress(ProfileFields):
    line1: ShortText = ""
    line2: ShortText = ""
    city: ShortText = ""
    region: ShortText = ""
    country: ShortText = ""
    postal_code: ShortText = ""


class HistoryDates(ProfileFields):
    start_date: ShortText = ""
    end_date: ShortText = ""
    current: bool = False

    @model_validator(mode="after")
    def validate_dates(self):
        dates = [date.fromisoformat(value) if value else None
                 for value in (self.start_date, self.end_date)]
        if any(parsed and parsed.isoformat() != value
               for parsed, value in zip(dates, (self.start_date, self.end_date))):
            raise ValueError("Use YYYY-MM-DD dates")
        if all(dates) and dates[0] > dates[1] and not self.current:
            raise ValueError("End date precedes start date")
        return self


class ProfileEducation(HistoryDates):
    school: ShortText = ""
    degree: ShortText = ""
    field: ShortText = ""
    gpa: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    grading_scale: float | None = Field(default=None, gt=0, le=100, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_scale(self):
        if self.gpa is not None and self.grading_scale is not None and self.gpa > self.grading_scale:
            raise ValueError("GPA exceeds grading scale")
        return self


class ProfileExperience(HistoryDates):
    company: ShortText = ""
    title: ShortText = ""
    location: ShortText = ""
    employment_type: Literal["", "full_time", "part_time", "contract", "internship", "temporary", "volunteer", "other"] = ""
    description: str = Field(default="", max_length=4000)


class ProfileProject(ProfileFields):
    title: ShortText = ""
    description: str = Field(default="", max_length=4000)


class CareerProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    full_name: ShortText = ""
    first_name: Annotated[str, Field(max_length=149)] = ""
    last_name: Annotated[str, Field(max_length=150)] = ""
    email: ShortText = ""
    phone: ShortText = ""
    location: ShortText = ""
    headline: ShortText = ""
    address: ProfileAddress = Field(default_factory=ProfileAddress)

    summary: str = Field(default="", max_length=8000)

    skills: list[ShortText] = Field(
        default_factory=list, max_length=100
    )

    education: str = Field(default="", max_length=12000)
    experience: str = Field(default="", max_length=20000)
    projects: str = Field(default="", max_length=12000)
    education_records: list[ProfileEducation] = Field(default_factory=list, max_length=30)
    experience_records: list[ProfileExperience] = Field(default_factory=list, max_length=30)
    project_records: list[ProfileProject] = Field(default_factory=list, max_length=30)

    target_roles: list[ShortText] = Field(
        default_factory=list, max_length=MAX_TARGET_ROLES
    )

    target_locations: list[ShortText] = Field(
        default_factory=list, max_length=30
    )

    work_mode: Literal[
        "any", "remote", "hybrid", "onsite"
    ] = "any"

    employment_type: Literal[
        "any", "full_time", "part_time",
        "contract", "internship"
    ] = "any"

    work_authorization: str = Field(
        default="", max_length=1000
    )

    sponsorship_required: Literal[
        "unknown", "yes", "no"
    ] = "unknown"

    salary_currency: str = Field(
        default="USD", pattern=r"^[A-Z]{3}$"
    )

    salary_min: int | None = Field(
        default=None, ge=0, le=10000000
    )

    salary_max: int | None = Field(
        default=None, ge=0, le=10000000
    )

    linkedin_url: str = Field(default="", max_length=2000)
    portfolio_url: str = Field(default="", max_length=2000)
    github_url: str = Field(default="", max_length=2000)

    @field_validator("*")
    @classmethod
    def validate_text(cls, value, info):
        if isinstance(value, str):
            return clean_text(value)

        if isinstance(value, list):
            if info.field_name not in {"skills", "target_roles", "target_locations"}:
                return value
            cleaned = [clean_text(item) for item in value]
            if info.field_name == "skills":
                unique = {}
                for item in cleaned:
                    label = " ".join(item.split())
                    if label:
                        unique.setdefault(label.casefold(), label)
                return list(unique.values())
            return list(dict.fromkeys(
                item for item in cleaned if item
            ))

        return value

    @model_validator(mode="after")
    def validate_salary(self):
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_min > self.salary_max
        ):
            raise ValueError("Invalid salary range")

        return self


class CareerProfileUpdate(CareerProfile):
    expected_revision: int = Field(
        ge=0, le=MAX_REVISION
    )


class ResumeMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: str = Field(min_length=1, max_length=160)
    media_type: MediaType

    @field_validator("title")
    @classmethod
    def validate_title(cls, value):
        value = clean_text(value)

        if not value or any(
            char in value for char in "\n\r\t"
        ):
            raise ValueError("Invalid resume title")

        return value


class ResumeTextUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    extracted_text: str = Field(
        max_length=MAX_EXTRACTED_TEXT
    )

    @field_validator("extracted_text")
    @classmethod
    def validate_content(cls, value):
        return clean_text(value)
