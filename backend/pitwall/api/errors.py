"""Errors that tell the user what to do next."""

import structlog

from pitwall.api.schemas import Problem
from pitwall.data.errors import DataError
from pitwall.models.fitted import NotEnoughDataError

log = structlog.get_logger(__name__)


class ApiError(Exception):
    def __init__(self, status: int, error: str, next_step: str) -> None:
        super().__init__(error)
        self.status = status
        self.problem = Problem(error=error, next_step=next_step)


def as_problem(error: Exception) -> Problem:
    """A readable problem for any exception. Unexpected ones are logged, not shown."""
    if isinstance(error, ApiError):
        return error.problem
    if isinstance(error, DataError):
        return Problem(error=error.message, next_step=error.hint)
    if isinstance(error, NotEnoughDataError):
        return Problem(error=str(error), next_step="Fetch an earlier season, then try again.")
    if isinstance(error, ValueError):
        return Problem(error=str(error), next_step="Change the request and try again.")
    log.error("unexpected error", exc_info=error)
    return Problem(
        error="Something went wrong on the server.",
        next_step="Try again. If it keeps happening, report it with the server log.",
    )
