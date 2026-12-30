from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

InboxStatus = Literal[
    "uploaded",
    "processing",
    "pending_confirmation",
    "failed",
    "confirmed",
    "dismissed",
]


class InboxItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    created_at: str
    updated_at: str
    status: InboxStatus
    image_id: str
    original_filename: str
    record: dict[str, Any] | None = None
    ocr_text: str | None = None
    error: str | None = None
    duplicate: dict[str, Any] | None = None
    written_row: int | None = None
    message: str | None = None
