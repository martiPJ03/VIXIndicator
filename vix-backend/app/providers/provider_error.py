"""Failure while fetching or parsing provider data."""


class ProviderError(Exception):
    """`retryable` is True for rate limiting, server errors and network failures."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable
