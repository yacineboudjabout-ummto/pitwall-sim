"""Errors raised by the data layer. Each one says what to do next."""


class DataError(Exception):
    """Base class. `hint` tells the user how to move on."""

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(f"{message} {hint}")
        self.message = message
        self.hint = hint


class ProviderUnavailableError(DataError):
    """The source could not be reached or kept failing."""


class AuthenticationRequiredError(DataError):
    """The source needs a login that is missing or was refused."""


class RaceNotFoundError(DataError):
    """No such race, or it has not finished yet."""


class SchemaError(DataError):
    """Data did not match the normalized schema."""
