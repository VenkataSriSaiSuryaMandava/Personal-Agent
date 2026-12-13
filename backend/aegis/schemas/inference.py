from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from aegis.security.prompts import PromptId


class InferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_id: PromptId
    approved: Literal[True]

    @field_validator("approved", mode="before")
    @classmethod
    def _strict_approval(cls, value):
        if value is not True:
            raise ValueError("Explicit approval required")
        return value


class InferenceResponse(BaseModel):
    status: Literal["completed"] = "completed"
    provider: Literal["gemini"] = "gemini"
    model: str
    message: str
    transmitted: Literal[True] = True
    executed: Literal[False] = False
