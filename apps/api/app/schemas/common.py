from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


class PageParams(BaseModel):
    page: int = Field(1, ge=1, le=10_000)
    page_size: int = Field(20, ge=1, le=100)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class Strict(BaseModel):
    """Request bodies reject unknown fields (e.g. a smuggled school_id)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def _no_nul(cls, data: Any) -> Any:
        """PostgreSQL text can't hold NUL, so refuse it here as an ordinary field error."""
        if isinstance(data, dict):
            for value in data.values():
                for item in value if isinstance(value, list) else (value,):
                    if isinstance(item, str) and "\x00" in item:
                        raise ValueError("Text contains an invalid character.")
        return data
