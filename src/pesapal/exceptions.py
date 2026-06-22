"""Exceptions raised by the Pesapal SDK."""

from __future__ import annotations

from typing import Any, Optional


class PesapalError(Exception):
    """Base class for all Pesapal SDK errors."""


class PesapalConfigError(PesapalError):
    """Raised when the client is misconfigured (e.g. missing credentials)."""


class PesapalAuthError(PesapalError):
    """Raised when authentication with the Pesapal API fails."""


class PesapalAPIError(PesapalError):
    """Raised when the Pesapal API returns an error response.

    Attributes:
        message: Human readable error message.
        status_code: HTTP status code of the response, if available.
        error: The parsed ``error`` object returned by Pesapal, if any.
        response: The raw decoded JSON body of the response, if any.
    """

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        error: Optional[Any] = None,
        response: Optional[Any] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error = error
        self.response = response

    def __str__(self) -> str:  # pragma: no cover - trivial
        parts = [self.message]
        if self.status_code is not None:
            parts.append(f"(HTTP {self.status_code})")
        if self.error:
            parts.append(f"error={self.error!r}")
        return " ".join(parts)


class PesapalMobileMoneyError(PesapalError):
    """Raised when the Selenium mobile-money flow fails."""
