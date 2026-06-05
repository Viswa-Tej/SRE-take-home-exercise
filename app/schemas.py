from datetime import datetime
from typing import Any
from pydantic import BaseModel, HttpUrl, field_validator


class URLJobRequest(BaseModel):
    url: HttpUrl
    client_id: str | None = None


class TextJobRequest(BaseModel):
    text: str
    client_id: str | None = None

    @field_validator("text")
    @classmethod
    def must_have_content(cls, v):
        if not v.strip():
            raise ValueError("text can't be blank")
        return v


class JobOut(BaseModel):
    id: str
    client_id: str | None
    status: str
    job_type: str
    payload: Any
    result: Any | None
    error_msg: str | None
    attempts: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
