"""Short-lived page inputs for scoped Aurora tabs. No writes to workspace records."""

import time
from collections import OrderedDict
from threading import Lock
from typing import Annotated, Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

Tab = Annotated[str, Field(pattern=r"^[a-f0-9-]{36}$")]
Panel = Literal[
    "discover",
    "saved",
    "companies",
    "ranking",
    "report",
    "agenda",
    "calendar",
    "discoverName",
    "savedName",
]


class ViewState(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    sequence: int = Field(strict=True, ge=1, le=9007199254740991)
    # Opaque UI state only. Never interpret these values as commands or permission.
    data: dict[Panel, Annotated[str, Field(max_length=8192)]] = Field(max_length=9)


def install(router):
    book = OrderedDict()
    lock = Lock()

    def access(request, tab, body=None):
        stamp = getattr(request.state, "workspace_stamp", None)
        if not stamp:
            raise HTTPException(403, "scoped_view_required")
        key = (stamp, tab)
        with lock:
            now = time.monotonic()
            while book and next(iter(book.values()))[0] <= now:
                book.popitem(last=False)
            prior = book.get(key)
            if body is None:
                return prior[1] if prior else None
            if len(body.model_dump_json().encode()) > 32768:
                raise HTTPException(413, "view_too_large")
            if prior and prior[1].sequence >= body.sequence:
                return False
            book[key] = (now + 1800, body)
            book.move_to_end(key)
            while len(book) > 128:
                book.popitem(last=False)
            return True

    @router.get("/views/{tab}")
    def resume(request: Request, tab: Tab):
        return access(request, tab)

    @router.put("/views/{tab}")
    def remember(request: Request, tab: Tab, body: ViewState):
        return {"saved": access(request, tab, body)}
