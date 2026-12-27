"""What differs between brands. brands.toml holds the first settings. What staff save in the console
comes before them: see api/brands/service.py."""

import tomllib
from pathlib import Path
from typing import Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

Action = Literal["reschedule", "correct_address", "pay_online", "return_to_origin"]
Language = Literal["en", "hi", "hinglish", "ta"]
Tone = Literal["standard", "friendly", "formal"]
EVERY_ACTION: frozenset[Action] = frozenset(get_args(Action))


class Brand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tone: Tone = "standard"
    actions: frozenset[Action] = EVERY_ACTION
    languages: tuple[Language, ...] = Field(default=get_args(Language), min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if "reschedule" not in self.actions:
            raise ValueError("actions must include reschedule: every other delivery needs a slot too")
        if len(set(self.languages)) != len(self.languages):
            raise ValueError("languages must not repeat")
        return self

    @property
    def restricted(self) -> bool:
        return self.actions != EVERY_ACTION

    def language(self, *wanted: str | None) -> str:
        """The first of these that the brand uses, or the one it starts in."""
        return next((code for code in wanted if code in self.languages), self.languages[0])


DEFAULT = Brand()


def brand_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def read(text: str) -> dict[str, Brand]:
    """Raises for a mistake, so that the backend does not start with half of the rules."""
    return {brand_key(name): Brand.model_validate(values) for name, values in tomllib.loads(text).items()}


BRANDS = read(Path(__file__).with_name("brands.toml").read_text(encoding="utf-8"))


def brand_rules(name: str) -> Brand:
    return BRANDS.get(brand_key(name), DEFAULT)
