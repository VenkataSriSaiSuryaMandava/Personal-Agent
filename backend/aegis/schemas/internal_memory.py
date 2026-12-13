from pydantic import BaseModel, ConfigDict, Field


class RecallRequest(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
    )

    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=8, ge=1, le=8)
