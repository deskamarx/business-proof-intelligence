"""Shared API dependencies and helpers."""
from __future__ import annotations

from fastapi import Query, Request


class Pagination:
    def __init__(
        self,
        page: int = Query(1, ge=1),
        size: int = Query(50, ge=1, le=200),
    ):
        self.page = page
        self.size = size


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
