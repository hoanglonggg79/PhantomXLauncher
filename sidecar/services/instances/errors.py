from __future__ import annotations

from typing import Optional


class InstanceError(Exception):
    """
    Bad request from the client: invalid name, unknown instance, or conflict.

    `status` lets a call site pin the HTTP code instead of leaving the API layer
    to infer it from the message text (see `api/instances.py:_fail`).
    """

    def __init__(self, message: str, *, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status
