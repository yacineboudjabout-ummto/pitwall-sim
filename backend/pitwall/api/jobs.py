"""Background jobs in this process: a small queue, progress, and kept results."""

import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import structlog
from pydantic import BaseModel

from pitwall.api.errors import ApiError, as_problem
from pitwall.api.schemas import JobView, Problem

log = structlog.get_logger(__name__)
WORKERS = 2
MAX_WAITING = 12
KEPT_JOBS = 200

Report = Callable[[float, str], None]
Work = Callable[[Report], BaseModel | None]


@dataclass
class Job:
    job_id: str
    key: str
    state: str = "queued"
    progress: float = 0.0
    message: str = "Waiting for a free slot"
    result: BaseModel | None = None
    problem: Problem | None = None
    created: float = field(default_factory=time.monotonic)

    def view(self) -> JobView:
        return JobView.model_validate(
            {
                "job_id": self.job_id,
                "state": self.state,
                "progress": self.progress,
                "message": self.message,
                "problem": self.problem,
            }
        )


class Jobs:
    """The same request twice gives the same job, so a reload does not start work again."""

    def __init__(self, workers: int = WORKERS) -> None:
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix="job")
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._by_key: dict[str, str] = {}
        self._lock = threading.Lock()

    def submit(self, key: str, work: Work) -> Job:
        with self._lock:
            known = self._jobs.get(self._by_key.get(key, ""))
            if known is not None and known.state != "failed":
                return known
            waiting = sum(j.state in ("queued", "running") for j in self._jobs.values())
            if waiting >= MAX_WAITING:
                raise ApiError(
                    429, "The server is busy with other simulations.", "Try again in a minute."
                )
            job = Job(uuid.uuid4().hex, key)
            self._jobs[job.job_id] = job
            self._by_key[key] = job.job_id
            while len(self._jobs) > KEPT_JOBS:
                _, old = self._jobs.popitem(last=False)
                if self._by_key.get(old.key) == old.job_id:
                    del self._by_key[old.key]
        self._pool.submit(self._run, job, work)
        return job

    def _run(self, job: Job, work: Work) -> None:
        def report(progress: float, message: str) -> None:
            job.progress, job.message = min(1.0, max(job.progress, progress)), message

        job.state = "running"
        try:
            job.result = work(report)
        except Exception as error:  # noqa: BLE001, the job must end and tell the user why
            job.problem = as_problem(error)
            job.message = job.problem.error
            job.state = "failed"
            log.warning("job failed", key=job.key, error=str(error))
        else:
            job.progress, job.message, job.state = 1.0, "Done", "done"

    def get(self, job_id: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise ApiError(404, "This job does not exist any more.", "Start it again.")
        return job

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
