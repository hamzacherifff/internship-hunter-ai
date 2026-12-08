"""Request and response models (validated by pydantic: bad input -> 422, never a crash)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from hunter_ai.core.security import MAX_PASSWORD, MIN_PASSWORD

ApplicationStatus = Literal[
    "saved", "applied", "screening", "interview", "offer", "accepted", "rejected", "withdrawn"
]
FeedbackLabel = Literal["like", "dislike", "hide"]
ShortText = Field(max_length=100)


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD, max_length=MAX_PASSWORD)


class EmailOnly(BaseModel):
    email: EmailStr


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)


class PasswordReset(TokenIn):
    password: str = Field(min_length=MIN_PASSWORD, max_length=MAX_PASSWORD)


class SignUp(Credentials):
    display_name: str = Field(default="", max_length=100)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    display_name: str
    created_at: datetime
    email_verified_at: datetime | None = None


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str


def _clean_list(values: list[str], limit: int) -> list[str]:
    out: list[str] = []
    for v in values:
        v = v.strip()
        if v and v not in out:
            out.append(v[:100])
    return out[:limit]


class ProfileIn(BaseModel):
    summary: str = Field(default="", max_length=4000)
    skills: list[str] = Field(default_factory=list)
    learning_skills: list[str] = Field(default_factory=list)
    preferred_domains: list[str] = Field(default_factory=list)
    avoided_domains: list[str] = Field(default_factory=list)
    earliest_start: date | None = None
    latest_start: date | None = None
    duration_min: int = Field(default=4, ge=1, le=24)
    duration_max: int = Field(default=6, ge=1, le=24)
    languages: list[str] = Field(default_factory=list)
    target_countries: list[str] = Field(default_factory=list)
    authorized_countries: list[str] = Field(default_factory=list)
    blocked_companies: list[str] = Field(default_factory=list)
    final_year: bool = False
    degree_level: Literal["bachelor", "master", "phd"] | None = None

    @field_validator(
        "skills", "learning_skills", "preferred_domains", "avoided_domains",
        "languages", "blocked_companies",
    )  # fmt: skip
    @classmethod
    def _lists(cls, v: list[str]) -> list[str]:
        return _clean_list(v, 60)

    @field_validator("target_countries", "authorized_countries")
    @classmethod
    def _countries(cls, v: list[str]) -> list[str]:
        codes = _clean_list([c.upper() for c in v], 60)
        if any(len(c) != 2 or not c.isalpha() for c in codes):
            raise ValueError("countries are ISO-2 codes, e.g. FR, US")
        return codes

    @model_validator(mode="after")
    def _ranges(self) -> ProfileIn:
        if self.duration_min > self.duration_max:
            raise ValueError("duration_min > duration_max")
        if self.earliest_start and self.latest_start and self.earliest_start > self.latest_start:
            raise ValueError("earliest_start > latest_start")
        return self


class ProfileOut(ProfileIn):
    model_config = ConfigDict(from_attributes=True)
    updated_at: datetime | None = None


class ResumeOut(BaseModel):
    id: str
    filename: str
    uploaded_at: datetime
    skills: list[str]
    languages: list[str]
    sections: list[str]
    warnings: list[str]
    characters: int


class CheckOut(BaseModel):
    name: str
    verdict: str
    detail: str
    evidence: str | None
    hard: bool


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    company_name: str
    location: str
    country: str | None
    remote: bool
    url: str | None
    posted_at: date | None
    first_seen: datetime
    expired_at: datetime | None


class JobDetail(JobOut):
    description: str
    sources: list[str]


class RecommendationOut(BaseModel):
    job: JobOut
    score: int
    confidence: str
    breakdown: dict[str, float | None]
    matched_skills: list[str]
    learning_skills: list[str]
    missing_skills: list[str]
    checks: list[CheckOut]
    explanation: list[str]
    feedback: str | None


class FeedbackIn(BaseModel):
    label: FeedbackLabel


class ApplicationIn(BaseModel):
    job_id: str | None = None
    company: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=300)
    url: str | None = Field(default=None, max_length=1000)
    status: ApplicationStatus = "saved"
    notes: str = Field(default="", max_length=5000)

    @field_validator("url")
    @classmethod
    def _http(cls, v: str | None) -> str | None:
        if v and not v.startswith(("https://", "http://")):
            raise ValueError("url must start with http(s)://")
        return v or None


class ApplicationPatch(BaseModel):
    status: ApplicationStatus | None = None
    notes: str | None = Field(default=None, max_length=5000)
    event_note: str = Field(default="", max_length=500)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    status: str
    note: str
    at: datetime


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    job_id: str | None
    company: str
    title: str
    url: str | None
    status: str
    notes: str
    created_at: datetime
    updated_at: datetime
    events: list[EventOut]


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    website: str | None
    country: str | None
    is_startup: bool
    batch: str | None
    industries: list[str]
    description: str
    team_size: int | None
    source: str
    open_internships: int = 0


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: str
    slug: str
    enabled: bool
    last_run_at: datetime | None
    last_ok_at: datetime | None
    last_status: str
    last_error: str
    consecutive_failures: int
    last_count: int
    last_duration_s: float
