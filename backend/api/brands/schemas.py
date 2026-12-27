from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from core.brands import Action, Brand, Language, Tone


class SaveBrand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand: str = Field(min_length=1, max_length=200)
    version: int = Field(ge=0)  # the one that was shown, so nobody overwrites a change they did not see
    rules: Brand


class BrandOut(BaseModel):
    brand: str
    version: int  # 0 when nothing was saved in the console yet
    tone: Tone
    actions: list[Action]
    languages: list[Language]
    changed_by: str | None
    changed_at: datetime | None


class ChangeOut(BaseModel):
    brand: str
    tone: Tone
    actions: list[Action]
    languages: list[Language]
    operator: str
    at: datetime


class BrandsOut(BaseModel):
    brands: list[BrandOut]
    changes: list[ChangeOut]  # the latest first
    greetings: dict[Tone, str]  # how a chat starts in English
