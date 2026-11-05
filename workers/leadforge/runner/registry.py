from __future__ import annotations

from typing import Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from leadforge.runner.context import Ctx
    from leadforge.runner.queue import Job

Handler = Callable[["Ctx", "Job"], None]

_HANDLERS: dict[str, Handler] = {}


class UnknownJobType(LookupError):
    pass


def handler(job_type: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        if job_type in _HANDLERS:
            raise ValueError(f"duplicate handler for {job_type}")
        _HANDLERS[job_type] = fn
        return fn

    return register


def get(job_type: str) -> Handler:
    try:
        return _HANDLERS[job_type]
    except KeyError:
        raise UnknownJobType(f"unknown job type: {job_type}") from None
