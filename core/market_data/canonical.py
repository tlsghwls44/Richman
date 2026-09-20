"""Deterministic canonical serialization and hashing for P2-01 contracts."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import cast
from uuid import UUID

from pydantic import BaseModel

from core.market_data.contracts import DatasetManifest, RawArtifactIdentity

type CanonicalScalar = None | bool | int | str
type CanonicalValue = CanonicalScalar | list[CanonicalValue] | dict[str, CanonicalValue]


def _canonical_datetime(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _canonical_decimal(value: Decimal) -> str:
    if not value.is_finite():
        raise ValueError("Decimal must be finite")
    if value == 0:
        return "0"
    rendered = format(value.normalize(), "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered


def _canonicalize(value: object) -> CanonicalValue:
    if isinstance(value, BaseModel):
        dumped = cast(object, value.model_dump(mode="python", exclude_none=False))
        return _canonicalize(dumped)
    if isinstance(value, StrEnum):
        return unicodedata.normalize("NFC", value.value)
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        raise TypeError("float values are not canonicalizable")
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, UUID):
        return {"$uuid": str(value)}
    if isinstance(value, datetime):
        return {"$datetime": _canonical_datetime(value)}
    if isinstance(value, date):
        return {"$date": value.isoformat()}
    if isinstance(value, Decimal):
        return {"$decimal": _canonical_decimal(value)}
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise TypeError("byte values are not canonicalizable")
    if isinstance(value, (set, frozenset)):
        raise TypeError("set values are not canonicalizable")
    if isinstance(value, Mapping):
        normalized: dict[str, CanonicalValue] = {}
        for key, nested_value in value.items():
            if not isinstance(key, str):
                raise TypeError("canonical mapping keys must be strings")
            normalized_key = unicodedata.normalize("NFC", key)
            if normalized_key.startswith("$"):
                raise ValueError("mapping keys beginning with '$' are reserved")
            if normalized_key in normalized:
                raise ValueError("mapping keys collide after Unicode NFC normalization")
            normalized[normalized_key] = _canonicalize(nested_value)
        return normalized
    if isinstance(value, (list, tuple)):
        return [_canonicalize(item) for item in value]
    raise TypeError(f"unsupported canonical value type: {type(value).__name__}")


def canonical_json_bytes(value: object) -> bytes:
    """Return canonical UTF-8 JSON bytes for the supported bounded value domain."""

    normalized = _canonicalize(value)
    return json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def sha256_bytes(payload: bytes) -> str:
    """Hash raw payload bytes without source, request, or credential metadata."""

    if not isinstance(payload, bytes):
        raise TypeError("payload must be bytes")
    return hashlib.sha256(payload).hexdigest()


def raw_artifact_identity(payload: bytes) -> RawArtifactIdentity:
    """Create immutable byte-level identity for a captured raw artifact."""

    return RawArtifactIdentity(content_sha256=sha256_bytes(payload), content_length=len(payload))


def canonical_sha256(value: object) -> str:
    """Hash a value after bounded canonical serialization."""

    return sha256_bytes(canonical_json_bytes(value))


def manifest_sha256(manifest: DatasetManifest) -> str:
    """Hash the complete manifest; the manifest has no self-referential hash field."""

    return canonical_sha256(manifest)
