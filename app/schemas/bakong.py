from typing import Any

from pydantic import BaseModel


class BakongResponse(BaseModel):
    responseCode: int
    responseMessage: str | None = None
    errorCode: int | None = None
    data: Any = None
