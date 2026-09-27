"""Synthetic tests for the storage-independent P2-01 contracts."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from importlib.metadata import distribution
from uuid import UUID

import pytest
from pydantic import ValidationError

from core.market_data import (
    ArtifactCaptureRef,
    DatasetGrade,
    DatasetManifest,
    DatasetVersionRef,
    IngestionRunIdentity,
    LicenseStatus,
    PinnedDatasetRef,
    PublicationState,
    RawArtifactIdentity,
    RequestParameter,
    RightsDecisionCode,
    RightsPolicy,
    SanitizedRequestIdentity,
    SourcePolicyRef,
    SourceResource,
    ValidationDisposition,
    ValidationFinding,
    ValidationSeverity,
    canonical_json_bytes,
    canonical_sha256,
    evaluate_rights,
    manifest_sha256,
    raw_artifact_identity,
    sha256_bytes,
)

SHA_A = "a" * 64
SHA_B = "b" * 64
GIT_SHA = "c" * 40
RUN_ID = UUID("00000000-0000-0000-0000-000000000001")
CAPTURE_ID = UUID("00000000-0000-0000-0000-000000000002")
FINDING_ID = UUID("00000000-0000-0000-0000-000000000003")
NOW = datetime(2026, 1, 2, 3, 4, 5, 6000, tzinfo=UTC)


def make_resource() -> SourceResource:
    return SourceResource(source_key="krx", resource_key="kospi.daily")


def make_policy_ref() -> SourcePolicyRef:
    return SourcePolicyRef(source_key="krx", policy_version="2026-01")


def make_rights_policy(**overrides: object) -> RightsPolicy:
    values: dict[str, object] = {
        "policy": make_policy_ref(),
        "license_status": LicenseStatus.ACTIVE,
        "valid_from": NOW - timedelta(days=1),
        "valid_until": NOW + timedelta(days=1),
        "permitted_purposes": ("research",),
        "permitted_storage": ("memory",),
        "retention_class": "temporary",
        "purge_dependency": "policy.expiry",
    }
    values.update(overrides)
    return RightsPolicy.model_validate(values)


def make_run() -> IngestionRunIdentity:
    return IngestionRunIdentity(
        run_id=RUN_ID,
        policy=make_policy_ref(),
        started_at=NOW,
        request_set_sha256=SHA_A,
    )


def make_artifact() -> RawArtifactIdentity:
    return RawArtifactIdentity(content_sha256=SHA_B, content_length=7)


def make_capture(**overrides: object) -> ArtifactCaptureRef:
    values: dict[str, object] = {
        "capture_id": CAPTURE_ID,
        "run": make_run(),
        "resource": make_resource(),
        "request_sha256": SHA_A,
        "artifact": make_artifact(),
        "fetched_at": NOW,
        "source_revision": None,
        "artifact_format": "json",
    }
    values.update(overrides)
    return ArtifactCaptureRef.model_validate(values)


def manifest_values() -> dict[str, object]:
    return {
        "manifest_schema_version": "p2-01-v1",
        "dataset": DatasetVersionRef(dataset_id="krx.daily", dataset_version="v1"),
        "created_at": NOW,
        "git_sha": GIT_SHA,
        "dependency_lock_sha256": SHA_A,
        "captures": (make_capture(),),
        "validation_finding_ids": (),
        "normalization_version": "v1",
        "validation_rule_version": "v1",
        "calendar_version": "verified-2026-01",
        "pit_rule_version": "p2-01",
        "coverage_start": date(2025, 1, 1),
        "coverage_end": date(2025, 1, 31),
        "markets": ("KOSPI",),
        "restrictions": ("NONPRODUCTION_RESEARCH",),
        "observation_count": 10,
        "excluded_observation_count": 1,
        "quarantine_count": 1,
        "known_gaps": (),
        "research_grade": DatasetGrade.BOUNDED_RESEARCH,
        "publication_state": PublicationState.DRAFT,
    }


def make_manifest(**overrides: object) -> DatasetManifest:
    values = manifest_values()
    values.update(overrides)
    return DatasetManifest.model_validate(values)


def test_canonical_same_model_produces_same_bytes() -> None:
    assert canonical_json_bytes(make_manifest()) == canonical_json_bytes(make_manifest())


def test_canonical_mapping_order_does_not_change_bytes_or_hash() -> None:
    left = {"alpha": 1, "beta": {"x": True, "y": None}}
    right = {"beta": {"y": None, "x": True}, "alpha": 1}
    assert canonical_json_bytes(left) == canonical_json_bytes(right)
    assert canonical_sha256(left) == canonical_sha256(right)


def test_canonical_unicode_nfc_equivalence() -> None:
    assert canonical_json_bytes("e\u0301") == canonical_json_bytes("\u00e9")


def test_canonical_equal_instants_with_different_offsets_match() -> None:
    utc_value = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    kst_value = datetime(2026, 1, 1, 9, 0, tzinfo=timezone(timedelta(hours=9)))
    assert canonical_json_bytes(utc_value) == canonical_json_bytes(kst_value)
    assert b"2026-01-01T00:00:00.000000Z" in canonical_json_bytes(utc_value)


def test_canonical_naive_datetime_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        canonical_json_bytes(datetime(2026, 1, 1))


@pytest.mark.parametrize("value", [1.0, float("nan"), float("inf"), -float("inf")])
def test_canonical_float_rejected(value: float) -> None:
    with pytest.raises(TypeError, match="float"):
        canonical_json_bytes(value)


@pytest.mark.parametrize("value", [b"bytes", {"item"}, frozenset({"item"}), {1: "value"}])
def test_canonical_ambiguous_types_rejected(value: object) -> None:
    with pytest.raises(TypeError):
        canonical_json_bytes(value)


def test_canonical_nfc_mapping_key_collision_rejected() -> None:
    with pytest.raises(ValueError, match="collide"):
        canonical_json_bytes({"e\u0301": 1, "\u00e9": 2})


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        (Decimal("1.0"), Decimal("1.00"), b'{"$decimal":"1"}'),
        (Decimal("0"), Decimal("-0.000"), b'{"$decimal":"0"}'),
    ],
)
def test_canonical_decimal_equivalence(left: Decimal, right: Decimal, expected: bytes) -> None:
    assert canonical_json_bytes(left) == expected
    assert canonical_json_bytes(right) == expected


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity")])
def test_canonical_non_finite_decimal_rejected(value: Decimal) -> None:
    with pytest.raises(ValueError, match="finite"):
        canonical_json_bytes(value)


def test_hash_same_bytes_is_stable_lowercase_sha256() -> None:
    digest = sha256_bytes(b"payload")
    assert digest == sha256_bytes(b"payload")
    assert len(digest) == 64
    assert digest == digest.lower()


def test_hash_changed_bytes_changes_identity() -> None:
    assert sha256_bytes(b"payload-a") != sha256_bytes(b"payload-b")


def test_hash_empty_bytes_identity_is_deterministic() -> None:
    identity = raw_artifact_identity(b"")
    assert identity.content_length == 0
    assert identity.content_sha256 == (
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )


def test_installed_wheel_contains_market_data_package() -> None:
    installed_files = distribution("richman").files
    assert installed_files is not None
    paths = {str(path) for path in installed_files}
    assert {
        "core/market_data/__init__.py",
        "core/market_data/backtesting.py",
        "core/market_data/canonical.py",
        "core/market_data/contracts.py",
        "core/brokers/__init__.py",
        "core/brokers/kis_paper/adapter.py",
    } <= paths


def test_request_normal_parameter_accepted() -> None:
    parameter = RequestParameter(name="bas_dd", value="20260102")
    request = SanitizedRequestIdentity(
        resource=make_resource(), operation="daily.query", parameters=(parameter,)
    )
    assert request.parameters == (parameter,)


@pytest.mark.parametrize(
    "name",
    [
        "API_KEY",
        "api-key",
        "Auth.Key",
        "service key",
        "Authorization",
        "x-amz-signature",
        "ACCOUNT_NO",
        "cano",
    ],
)
def test_request_secret_name_variants_rejected_without_value_leak(name: str) -> None:
    marker = "TEST_ONLY_REJECTED_VALUE"
    with pytest.raises(ValidationError) as exc_info:
        RequestParameter(name=name, value=marker)
    assert marker not in str(exc_info.value)


@pytest.mark.parametrize(
    "value",
    [
        "https://example.invalid/resource?plain=1",
        "//example.invalid/resource",
        "opaque?X-Amz-Signature=TEST_ONLY_VALUE",
    ],
)
def test_request_raw_or_signed_url_value_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        RequestParameter(name="resource", value=value)


@pytest.mark.parametrize("extra", ["headers", "body", "raw_url"])
def test_request_arbitrary_secret_channels_rejected(extra: str) -> None:
    values: dict[str, object] = {
        "resource": make_resource(),
        "operation": "daily.query",
        "parameters": (),
        extra: "TEST_ONLY_REJECTED_VALUE",
    }
    with pytest.raises(ValidationError) as exc_info:
        SanitizedRequestIdentity.model_validate(values)
    assert "TEST_ONLY_REJECTED_VALUE" not in str(exc_info.value)


def test_request_parameter_order_and_duplicates_normalize_hash() -> None:
    first = RequestParameter(name="market", value="KOSPI")
    second = RequestParameter(name="bas_dd", value="20260102")
    left = SanitizedRequestIdentity(
        resource=make_resource(), operation="daily.query", parameters=(first, second, first)
    )
    right = SanitizedRequestIdentity(
        resource=make_resource(), operation="daily.query", parameters=(second, first)
    )
    assert left == right
    assert canonical_sha256(left) == canonical_sha256(right)


def test_request_identity_preserves_distinct_legal_parameter_names() -> None:
    parameters = tuple(
        RequestParameter(name=name, value="same")
        for name in ("foo-bar", "foo_bar", "foo.bar", "foo bar")
    )
    request = SanitizedRequestIdentity(
        resource=make_resource(), operation="identity.test", parameters=parameters
    )
    assert tuple(parameter.name for parameter in request.parameters) == tuple(
        sorted(parameter.name for parameter in parameters)
    )
    assert len(request.parameters) == 4
    assert len({canonical_sha256(parameter) for parameter in request.parameters}) == 4


@pytest.mark.parametrize(
    "name",
    [
        "krx_api_key",
        "provider-client-secret",
        "my.auth.key",
        "broker_account_no",
    ],
)
def test_request_prefixed_credential_suffixes_rejected(name: str) -> None:
    with pytest.raises(ValidationError):
        RequestParameter(name=name, value="TEST_ONLY_REJECTED_VALUE")


def test_request_benign_pagination_token_boundary_accepted() -> None:
    parameter = RequestParameter(name="pagination_token", value="page-2")
    assert parameter.name == "pagination_token"


def test_rights_active_policy_is_eligible() -> None:
    assert (
        evaluate_rights(make_rights_policy(), as_of=NOW, purpose="research", storage="memory")
        is RightsDecisionCode.ELIGIBLE
    )


@pytest.mark.parametrize(
    "status", [LicenseStatus.INACTIVE, LicenseStatus.REVOKED, LicenseStatus.UNKNOWN]
)
def test_rights_non_active_status_is_denied(status: LicenseStatus) -> None:
    decision = evaluate_rights(
        make_rights_policy(license_status=status),
        as_of=NOW,
        purpose="research",
        storage="memory",
    )
    assert decision is RightsDecisionCode.LICENSE_NOT_ACTIVE


def test_rights_not_yet_valid_is_denied() -> None:
    policy = make_rights_policy(valid_from=NOW + timedelta(seconds=1))
    assert (
        evaluate_rights(policy, as_of=NOW, purpose="research", storage="memory")
        is RightsDecisionCode.NOT_YET_VALID
    )


def test_rights_as_of_equal_to_valid_until_is_expired() -> None:
    policy = make_rights_policy(valid_until=NOW)
    assert (
        evaluate_rights(policy, as_of=NOW, purpose="research", storage="memory")
        is RightsDecisionCode.EXPIRED
    )


def test_rights_no_expiry_is_eligible() -> None:
    policy = make_rights_policy(valid_until=None)
    assert (
        evaluate_rights(policy, as_of=NOW, purpose="research", storage="memory")
        is RightsDecisionCode.ELIGIBLE
    )


def test_rights_unpermitted_purpose_is_denied() -> None:
    assert (
        evaluate_rights(make_rights_policy(), as_of=NOW, purpose="live", storage="memory")
        is RightsDecisionCode.PURPOSE_NOT_ALLOWED
    )


def test_rights_unpermitted_storage_is_denied() -> None:
    assert (
        evaluate_rights(make_rights_policy(), as_of=NOW, purpose="research", storage="db")
        is RightsDecisionCode.STORAGE_NOT_ALLOWED
    )


def test_rights_naive_as_of_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        evaluate_rights(
            make_rights_policy(),
            as_of=datetime(2026, 1, 2),
            purpose="research",
            storage="memory",
        )


def test_manifest_missing_required_provenance_rejected() -> None:
    values = manifest_values()
    values.pop("dependency_lock_sha256")
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(values)


def test_manifest_order_insensitive_fields_normalize_deterministically() -> None:
    left = make_manifest(
        markets=("KOSPI", "KOSDAQ", "KOSPI"),
        restrictions=("CFS_ONLY", "KRW_ONLY"),
        known_gaps=("gap-b", "gap-a", "gap-b"),
    )
    right = make_manifest(
        markets=("KOSDAQ", "KOSPI"),
        restrictions=("KRW_ONLY", "CFS_ONLY"),
        known_gaps=("gap-a", "gap-b"),
    )
    assert left == right
    assert canonical_json_bytes(left) == canonical_json_bytes(right)


def test_manifest_hash_is_deterministic_and_external() -> None:
    manifest = make_manifest()
    assert manifest_sha256(manifest) == manifest_sha256(manifest)
    assert "manifest_sha256" not in type(manifest).model_fields


def test_p2_01_manifest_canonical_hash_golden_is_preserved() -> None:
    manifest = make_manifest()
    expected_sha256 = "ccd9be4c5a9b3a01943e8e3fa50ada9c56b8effc821183accd64bd574f636d90"
    assert sha256_bytes(canonical_json_bytes(manifest)) == expected_sha256
    assert manifest_sha256(manifest) == expected_sha256


@pytest.mark.parametrize("tag", ["$uuid", "$datetime", "$future_tag"])
def test_canonical_reserved_tag_namespace_rejected(tag: str) -> None:
    with pytest.raises(ValueError, match="reserved"):
        canonical_json_bytes({tag: "TEST_ONLY_TAG_VALUE"})


def test_canonical_uuid_tag_cannot_be_reproduced_by_mapping() -> None:
    uuid_value = UUID("00000000-0000-0000-0000-000000000004")
    typed_bytes = canonical_json_bytes(uuid_value)
    assert typed_bytes == b'{"$uuid":"00000000-0000-0000-0000-000000000004"}'
    with pytest.raises(ValueError, match="reserved"):
        canonical_json_bytes({"$uuid": str(uuid_value)})


def test_manifest_backtest_grade_rejected() -> None:
    with pytest.raises(ValidationError, match="cannot approve BACKTEST_GRADE"):
        make_manifest(research_grade=DatasetGrade.BACKTEST_GRADE)


def test_manifest_is_frozen() -> None:
    manifest = make_manifest()
    with pytest.raises(ValidationError):
        manifest.observation_count = 11


def test_manifest_empty_validation_finding_ids_allowed() -> None:
    assert make_manifest(validation_finding_ids=()).validation_finding_ids == ()


def test_manifest_requires_explicit_calendar_and_pit_versions() -> None:
    for field_name in ("calendar_version", "pit_rule_version"):
        values = manifest_values()
        values.pop(field_name)
        with pytest.raises(ValidationError):
            DatasetManifest.model_validate(values)


def test_capture_source_must_match_run_policy() -> None:
    with pytest.raises(ValidationError, match="source_key"):
        make_capture(resource=SourceResource(source_key="dart", resource_key="filing"))


def test_quarantined_finding_retains_capture_and_artifact_lineage() -> None:
    capture = make_capture()
    finding = ValidationFinding(
        finding_id=FINDING_ID,
        capture_id=capture.capture_id,
        artifact=capture.artifact,
        rule_id="schema.required-columns",
        rule_version="v1",
        severity=ValidationSeverity.ERROR,
        disposition=ValidationDisposition.QUARANTINED,
        reason_code="MISSING_REQUIRED_COLUMN",
        evaluated_at=NOW,
    )
    assert finding.capture_id == capture.capture_id
    assert finding.artifact == capture.artifact


def test_pinned_dataset_exact_version_and_hash_accepted() -> None:
    pinned = PinnedDatasetRef(
        dataset=DatasetVersionRef(dataset_id="krx.daily", dataset_version="2026-01-v1"),
        manifest_sha256=SHA_A,
    )
    assert pinned.manifest_sha256 == SHA_A


@pytest.mark.parametrize("alias", ["latest", "LATEST", "Current", "HEAD", "default", "DeFaUlT"])
def test_mutable_dataset_aliases_rejected(alias: str) -> None:
    with pytest.raises(ValidationError, match="mutable"):
        DatasetVersionRef(dataset_id="krx.daily", dataset_version=alias)
