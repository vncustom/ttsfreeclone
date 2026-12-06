"""Tiny in-memory background job runner with progress, polled by the UI."""
import asyncio
import traceback
import uuid
from typing import Any, Awaitable, Callable


class Job:
    def __init__(self, kind: str, total: int = 0):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.status = "running"  # running | done | error
        self.total = total
        self.done = 0
        self.message = ""
        self.result: Any = None
        self.error = ""

    def step(self, n: int = 1):
        self.done += n

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "status": self.status, "total": self.total,
                "done": self.done, "message": self.message, "result": self.result, "error": self.error}


JOBS: dict[str, Job] = {}
_tasks: set[asyncio.Task] = set()


def start(kind: str, work: Callable[[Job], Awaitable[Any]], total: int = 0) -> Job:
    job = Job(kind, total)
    JOBS[job.id] = job
    # keep only the 50 most recent jobs
    for old in list(JOBS)[:-50]:
        JOBS.pop(old, None)

    async def run():
        try:
            job.result = await work(job)
            job.status = "done"
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            job.error = str(e) or type(e).__name__
            job.status = "error"

    t = asyncio.create_task(run())
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return job
