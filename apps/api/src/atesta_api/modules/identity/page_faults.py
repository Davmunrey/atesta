"""A console page that broke in someone's browser (launch-readiness spec, #772).

One log line. It says what kind of error
and on which page, never whose. Only a signed-in person can write it, and the shape is closed.
"""

import json
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from atesta_api.modules.identity.deps import CurrentCaller

router = APIRouter()
PER_MINUTE = 20


class PageFaultIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(pattern=r"^[A-Za-z]{1,60}$")  # the error's class name, never its message
    route: str = Field(max_length=100, pattern=r"^/app(/[a-z]+(-[a-z]+)*){0,3}$")


class Budget:
    """At most `PER_MINUTE` lines a minute, so that a page broken for everybody costs no more."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._spent: deque[float] = deque()
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            now = self._clock()
            while self._spent and now - self._spent[0] >= 60:
                self._spent.popleft()
            if len(self._spent) >= PER_MINUTE:
                return False
            self._spent.append(now)
            return True


budget = Budget()


@router.post("/page-faults", status_code=204)
def report_page_fault(body: PageFaultIn, _caller: CurrentCaller) -> Response:
    if budget.take():
        line = {"event": "page.fault", "app": "web", "kind": body.kind, "route": body.route}
        print(json.dumps(line), flush=True)
    return Response(status_code=204)
