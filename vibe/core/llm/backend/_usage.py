from __future__ import annotations

from collections.abc import Mapping
from typing import TypedDict


class CacheUsage(TypedDict):
    cached_tokens: int
    cached_tokens_reported: bool


def cache_usage(details: object, field: str = "cached_tokens") -> CacheUsage:
    """Keep missing/invalid cache usage distinct from an explicit zero.

    SDK extras can be mappings or objects, and older gateways use digit strings.
    Only a nonnegative integer is evidence of a reported cache count.
    """
    value = (
        details.get(field)
        if isinstance(details, Mapping)
        else getattr(details, field, None)
    )
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            value = None
    if type(value) is int and value >= 0:
        return {"cached_tokens": value, "cached_tokens_reported": True}
    return {"cached_tokens": 0, "cached_tokens_reported": False}
