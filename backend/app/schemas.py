import re
from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.config import get_settings
from app.services import media

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _plain(value: str) -> str:
    return _CONTROL.sub("", value).strip()


def _genre_list(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        genre = _plain(value).lower()
        if not 1 <= len(genre) <= 40:
            raise ValueError("Each genre must be 1-40 characters")
        if genre not in cleaned:
            cleaned.append(genre)
    if len(cleaned) > 8:
        raise ValueError("At most 8 genres")
    return cleaned


PlainText = Annotated[str, AfterValidator(_plain)]
Genres = Annotated[list[str], AfterValidator(_genre_list), Field(max_length=16)]


class DTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    display_name: PlainText = Field(min_length=1, max_length=60)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(DTO):
    id: int
    email: str
    display_name: str
    is_admin: bool
    favorite_genres: list[str]


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str


class PreferencesIn(BaseModel):
    favorite_genres: Genres


# ---------- catalog ----------
class Availability(BaseModel):
    playable: bool
    reason: str
    kind: str | None = None


class MovieSummary(BaseModel):
    id: int
    title: str
    synopsis: str
    release_year: int | None
    genres: list[str]
    language: str
    poster_path: str | None
    poster_url: str | None = None
    availability: Availability
    average_rating: float | None
    rating_count: int


class ProgressOut(DTO):
    position_seconds: float
    duration_seconds: float | None
    completed: bool
    updated_at: datetime


class MovieDetail(MovieSummary):
    rights_source: str
    duration_seconds: float | None
    video_url: str | None
    video_path: str | None
    subtitle_path: str | None
    subtitle_url: str | None = None
    my_rating: int | None = None
    in_watchlist: bool | None = None
    progress: ProgressOut | None = None


class MoviePage(BaseModel):
    items: list[MovieSummary]
    total: int
    page: int
    page_size: int


class Recommendation(BaseModel):
    movie: MovieSummary
    score: float | None = None
    reasons: list[str]


class RecommendationSet(BaseModel):
    mode: str  # personalized_ratings | personalized_genres | popular | editorial
    personalized: bool
    label: str
    items: list[Recommendation]


class ContinueItem(BaseModel):
    movie: MovieSummary
    progress: ProgressOut


# ---------- admin ----------
class MovieAdminIn(BaseModel):
    title: PlainText = Field(min_length=1, max_length=200)
    synopsis: PlainText = Field(default="", max_length=4000)
    release_year: int | None = Field(default=None, ge=1888, le=2100)
    genres: Genres = []
    language: PlainText = Field(default="en", min_length=2, max_length=10)
    poster_ref: str | None = Field(default=None, max_length=300)
    video_ref: str | None = Field(default=None, max_length=500)
    subtitle_ref: str | None = Field(default=None, max_length=300)
    duration_seconds: float | None = Field(default=None, gt=0, le=86400, allow_inf_nan=False)
    is_active: bool = True
    rights_source: PlainText = Field(default="", max_length=1000)

    @field_validator("poster_ref", "video_ref", "subtitle_ref", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("poster_ref")
    @classmethod
    def _poster(cls, v):
        if v is None or media.is_valid_object_ref(v, "poster"):
            return v
        if err := media.check_local_ref_syntax(v, media.POSTER_EXTENSIONS):
            raise ValueError(err)
        return v

    @field_validator("subtitle_ref")
    @classmethod
    def _subtitle(cls, v):
        if v is None or media.is_valid_object_ref(v, "subtitle"):
            return v
        if err := media.check_local_ref_syntax(v, media.SUBTITLE_EXTENSIONS):
            raise ValueError(err)
        return v

    @field_validator("video_ref")
    @classmethod
    def _video(cls, v):
        if v is None or media.is_valid_object_ref(v, "video"):
            return v
        if media.is_remote(v):
            if not media.is_trusted_remote(v, get_settings()):
                raise ValueError(
                    "Remote video must be an https .mp4 URL on an origin listed in TRUSTED_VIDEO_ORIGINS"
                )
        elif err := media.check_local_ref_syntax(v, media.VIDEO_EXTENSIONS):
            raise ValueError(err)
        return v

    @model_validator(mode="after")
    def _rights_required_for_video(self):
        if self.video_ref and not self.rights_source:
            raise ValueError("rights_source is required when a video is configured")
        return self


class MovieAdminOut(DTO):
    id: int
    seed_key: str | None
    title: str
    synopsis: str
    release_year: int | None
    genres: list[str]
    language: str
    poster_ref: str | None
    video_ref: str | None
    subtitle_ref: str | None
    duration_seconds: float | None
    is_active: bool
    rights_source: str
    availability: Availability | None = None


class UploadLimits(BaseModel):
    kind: str
    max_bytes: int
    extensions: list[str]


class UploadConfig(BaseModel):
    storage: str
    min_rights_length: int
    limits: list[UploadLimits]


class UploadedAsset(BaseModel):
    kind: str
    ref: str
    size_bytes: int
    content_type: str
    replaced: bool


class UploadResult(BaseModel):
    movie: MovieAdminOut
    asset: UploadedAsset
    warnings: list[str] = []


# ---------- me ----------
class RatingIn(BaseModel):
    value: int = Field(ge=1, le=5, strict=True)


class RatingOut(BaseModel):
    movie_id: int
    value: int


class ProgressIn(BaseModel):
    position_seconds: float = Field(ge=0, le=86400, allow_inf_nan=False)
    duration_seconds: float | None = Field(default=None, gt=0, le=86400, allow_inf_nan=False)
    ended: bool = False
