"""Deterministic canonical serialization and hashing for P2-01 contracts."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import TYPE_CHECKING, cast
from uuid import UUID

from pydantic import BaseModel

from core.market_data.contracts import RawArtifactIdentity

if TYPE_CHECKING:
    from core.market_data.dataset_publication import DatasetPublicationManifest

type CanonicalScalar = None | bool | int | str
type CanonicalValue = CanonicalScalar | list[CanonicalValue] | dict[str, CanonicalValue]
type DecodedCanonicalScalar = None | bool | int | str | UUID | datetime | date | Decimal
type DecodedCanonicalValue = (
    DecodedCanonicalScalar | list[DecodedCanonicalValue] | dict[str, DecodedCanonicalValue]
)

MAX_CANONICAL_DECODE_BYTES = 8 * 1024 * 1024
_MAX_CANONICAL_DECODE_DEPTH = 64
_MAX_CANONICAL_DECODE_NODES = 100_000
_HARD_CANONICAL_DECODE_BYTES = 64 * 1024 * 1024
_HARD_CANONICAL_DECODE_NODES = 3_000_000
_CANONICAL_DATETIME_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}Z$"
)
_CANONICAL_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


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


def _ensure_bounded_decimal_expansion(value: Decimal) -> None:
    sign, digits, exponent = value.as_tuple()
    if not any(digits):
        return
    if not isinstance(exponent, int):
        raise ValueError("finite Decimal exponent must be an integer")
    significant_digits = list(digits)
    while len(significant_digits) > 1 and significant_digits[-1] == 0:
        significant_digits.pop()
        exponent += 1
    sign_length = int(bool(sign))
    if exponent >= 0:
        expanded_length = sign_length + len(significant_digits) + exponent
    else:
        integer_length = max(1, len(significant_digits) + exponent)
        expanded_length = sign_length + integer_length + 1 - exponent
    if expanded_length > MAX_CANONICAL_DECODE_BYTES:
        raise ValueError("Decimal tag expansion exceeds the canonical decode byte limit")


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


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object keys are forbidden")
        result[key] = value
    return result


def _reject_json_float(_value: str) -> object:
    raise ValueError("JSON floating-point numbers are not canonicalizable")


def _reject_json_constant(_value: str) -> object:
    raise ValueError("non-standard JSON numeric constants are forbidden")


def _decode_canonical_value(
    value: object, *, depth: int, budget: list[int], max_nodes: int
) -> DecodedCanonicalValue:
    budget[0] += 1
    if budget[0] > max_nodes:
        raise ValueError("canonical JSON exceeds the decoded node limit")
    if depth > _MAX_CANONICAL_DECODE_DEPTH:
        raise ValueError("canonical JSON exceeds the nesting limit")
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        raise ValueError("JSON floating-point numbers are not canonicalizable")
    if isinstance(value, str):
        try:
            value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise ValueError("JSON strings must contain valid Unicode scalar values") from exc
        return value
    if isinstance(value, list):
        return [
            _decode_canonical_value(item, depth=depth + 1, budget=budget, max_nodes=max_nodes)
            for item in value
        ]
    if isinstance(value, dict):
        for key in value:
            if not isinstance(key, str):
                raise ValueError("JSON object keys must be strings")
            try:
                key.encode("utf-8", errors="strict")
            except UnicodeEncodeError as exc:
                raise ValueError("JSON keys must contain valid Unicode scalar values") from exc
        tag_keys = tuple(key for key in value if key.startswith("$"))
        if tag_keys:
            if len(value) != 1 or len(tag_keys) != 1:
                raise ValueError("canonical tag objects must contain exactly one tag key")
            tag = tag_keys[0]
            tagged_value = value[tag]
            if tag == "$uuid":
                if not isinstance(tagged_value, str):
                    raise ValueError("UUID tag value must be a string")
                try:
                    parsed_uuid = UUID(tagged_value)
                except (ValueError, AttributeError) as exc:
                    raise ValueError("malformed canonical UUID tag") from exc
                if str(parsed_uuid) != tagged_value:
                    raise ValueError("UUID tag must use its canonical lowercase form")
                return parsed_uuid
            if tag == "$datetime":
                if not isinstance(tagged_value, str) or not _CANONICAL_DATETIME_RE.fullmatch(
                    tagged_value
                ):
                    raise ValueError("malformed canonical datetime tag")
                try:
                    parsed_datetime = datetime.strptime(
                        tagged_value, "%Y-%m-%dT%H:%M:%S.%fZ"
                    ).replace(tzinfo=UTC)
                except ValueError as exc:
                    raise ValueError("malformed canonical datetime tag") from exc
                if _canonical_datetime(parsed_datetime) != tagged_value:
                    raise ValueError("datetime tag must use canonical UTC microsecond-Z form")
                return parsed_datetime
            if tag == "$date":
                if not isinstance(tagged_value, str) or not _CANONICAL_DATE_RE.fullmatch(
                    tagged_value
                ):
                    raise ValueError("malformed canonical date tag")
                try:
                    parsed_date = date.fromisoformat(tagged_value)
                except ValueError as exc:
                    raise ValueError("malformed canonical date tag") from exc
                if parsed_date.isoformat() != tagged_value:
                    raise ValueError("date tag must use canonical ISO form")
                return parsed_date
            if tag == "$decimal":
                if not isinstance(tagged_value, str):
                    raise ValueError("Decimal tag value must be a string")
                try:
                    parsed_decimal = Decimal(tagged_value)
                except (InvalidOperation, ValueError) as exc:
                    raise ValueError("malformed canonical Decimal tag") from exc
                if not parsed_decimal.is_finite():
                    raise ValueError("Decimal tag must be finite")
                _ensure_bounded_decimal_expansion(parsed_decimal)
                if _canonical_decimal(parsed_decimal) != tagged_value:
                    raise ValueError("Decimal tag must use canonical fixed-point form")
                return parsed_decimal
            raise ValueError("unknown canonical tag")
        normalized_keys: set[str] = set()
        decoded_mapping: dict[str, DecodedCanonicalValue] = {}
        for key, nested_value in value.items():
            normalized_key = unicodedata.normalize("NFC", key)
            if normalized_key in normalized_keys:
                raise ValueError("mapping keys collide after Unicode NFC normalization")
            normalized_keys.add(normalized_key)
            decoded_mapping[key] = _decode_canonical_value(
                nested_value, depth=depth + 1, budget=budget, max_nodes=max_nodes
            )
        return decoded_mapping
    raise TypeError(f"unsupported canonical decoded value type: {type(value).__name__}")


def decode_canonical_json_bytes(
    payload: bytes,
    *,
    max_bytes: int = MAX_CANONICAL_DECODE_BYTES,
    max_nodes: int = _MAX_CANONICAL_DECODE_NODES,
) -> DecodedCanonicalValue:
    """Decode canonical JSON with defaults unchanged and optional hard-capped limits."""

    if not isinstance(payload, bytes):
        raise TypeError("canonical JSON payload must be bytes")
    if (
        type(max_bytes) is not int
        or not 1 <= max_bytes <= _HARD_CANONICAL_DECODE_BYTES
        or type(max_nodes) is not int
        or not 1 <= max_nodes <= _HARD_CANONICAL_DECODE_NODES
    ):
        raise ValueError("canonical decoder limits are outside the supported bounds")
    if len(payload) > max_bytes:
        raise ValueError("canonical JSON payload exceeds the byte limit")
    try:
        text = payload.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError("canonical JSON payload must be valid UTF-8") from exc
    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_float=_reject_json_float,
            parse_constant=_reject_json_constant,
        )
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("invalid or excessively nested canonical JSON") from exc
    return _decode_canonical_value(parsed, depth=0, budget=[0], max_nodes=max_nodes)


def _json_lists_to_tuples(value: object) -> object:
    if isinstance(value, list):
        return tuple(_json_lists_to_tuples(item) for item in value)
    if isinstance(value, dict):
        return {key: _json_lists_to_tuples(item) for key, item in value.items()}
    return value


def decode_p2_09_manifest(payload: bytes) -> DatasetPublicationManifest:
    """Decode a p2-09-v1 manifest only when its canonical bytes round-trip exactly."""

    from core.market_data.dataset_publication import DatasetPublicationManifest

    decoded = decode_canonical_json_bytes(payload)
    if not isinstance(decoded, dict):
        raise ValueError("p2-09 manifest must decode to a JSON object")
    manifest = DatasetPublicationManifest.model_validate(
        _json_lists_to_tuples(decoded), strict=False
    )
    if canonical_json_bytes(manifest) != payload:
        raise ValueError("p2-09 manifest bytes are not the exact canonical representation")
    return manifest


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


def manifest_sha256(manifest: BaseModel) -> str:
    """Hash a complete typed manifest; it must not contain a self-hash field."""

    return canonical_sha256(manifest)
