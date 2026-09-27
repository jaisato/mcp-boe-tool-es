from typing import Any

from pydantic import BaseModel, Field


class JsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: str | int | None = None
    method: str
    params: dict[str, Any] = Field(default_factory=dict)

class ToolInput(BaseModel):
    query: str = Field(max_length=1000)
    lang: str = "es"
    limit: int = Field(default=5, ge=1, le=50)
