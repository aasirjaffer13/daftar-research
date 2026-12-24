"""Domain-level exceptions mapped to HTTP responses in main.py."""

from __future__ import annotations


class DaftarError(Exception):
    """Base class for expected, user-facing errors."""

    status_code = 400

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


class NotFoundError(DaftarError):
    status_code = 404


class ValidationError(DaftarError):
    status_code = 422


class UpstreamError(DaftarError):
    """An external API (Crossref/OpenAlex/arXiv/HF) failed. We surface it instead of guessing."""

    status_code = 502


class ConflictError(DaftarError):
    status_code = 409
