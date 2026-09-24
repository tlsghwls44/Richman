"""P2-08A bounded XBRL parsing and direct normalization tests."""

from __future__ import annotations

import inspect
import io
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import cast
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from core.market_data.canonical import canonical_sha256, raw_artifact_identity
from core.market_data.capture import request_set_sha256
from core.market_data.contracts import (
    ArtifactCaptureRef,
    IngestionRunIdentity,
    RawArtifactIdentity,
    SanitizedRequestIdentity,
    SourcePolicyRef,
    ValidationDisposition,
)
from core.market_data.opendart import (
    OPENDART_SOURCE_KEY,
    OpenDartContentKind,
    OpenDartFinancialAuthority,
    OpenDartReceipt,
    opendart_content_request_identity,
    opendart_discovery_request_identity,
)
from core.market_data.opendart_financial import (
    IFRS_FULL_NAMESPACE,
    MAPPING_VERSION,
    NORMALIZATION_VERSION,
    CanonicalFinancialConcept,
    FinancialMarket,
    FinancialNormalizationError,
    FinancialReasonCode,
    FinancialReportType,
    SourceXbrlInstance,
    XbrlPeriodKind,
    extract_xbrl_instance,
    normalize_opendart_financial_capture,
)
from core.market_data.validation import ValidationReport, ValidationSubject

ISSUER = "00001234"
RECEIPT_NO = "20260924000042"
RECEIVED_AT = datetime(2026, 9, 24, 4, 0, tzinfo=UTC)
ENTITY_SCHEME = "https://example.invalid/entity"
ENTITY_IDENTIFIER = "SYNTHETIC-ENTITY-1"
DART_2023 = "http://dart.fss.or.kr/taxonomy/2022-12-01/ifrs/dart"
DART_2024 = "http://dart.fss.or.kr/taxonomy/2024-06-30/ifrs/dart"


def _zip_members(members: list[tuple[str, bytes]]) -> bytes:
    output = io.BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, body in members:
            archive.writestr(name, body)
    return output.getvalue()


def _context_xml(
    context_id: str,
    *,
    period_kind: str = "duration",
    start: str = "2025-01-01",
    end: str = "2025-12-31",
    instant: str = "2025-12-31",
    member_qname: str = "ifrs-full:ConsolidatedMember",
    dimension_qname: str = "ifrs-full:ConsolidatedAndSeparateFinancialStatementsAxis",
    dimension_location: str = "segment",
    entity_identifier: str = ENTITY_IDENTIFIER,
    entity_scheme: str = ENTITY_SCHEME,
    extra_segment_content: str = "",
    extra_scenario_content: str = "",
) -> str:
    if period_kind == "instant":
        period = f"<xbrli:instant>{instant}</xbrli:instant>"
    else:
        period = f"<xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate>"
    explicit_member = (
        "<xbrldi:explicitMember "
        f'dimension="{dimension_qname}">{member_qname}</xbrldi:explicitMember>'
    )
    segment = f"<xbrli:segment>{explicit_member}{extra_segment_content}</xbrli:segment>"
    scenario_member = explicit_member if dimension_location == "scenario" else ""
    scenario = f"<xbrli:scenario>{scenario_member}{extra_scenario_content}</xbrli:scenario>"
    entity_dimensions = segment if dimension_location == "segment" else ""
    scenario_dimension = (
        scenario if dimension_location == "scenario" or extra_scenario_content else ""
    )
    return (
        f'<xbrli:context id="{context_id}">'
        "<xbrli:entity>"
        f'<xbrli:identifier scheme="{entity_scheme}">{entity_identifier}</xbrli:identifier>'
        f"{entity_dimensions}</xbrli:entity>"
        f"{scenario_dimension}"
        f"<xbrli:period>{period}</xbrli:period>"
        "</xbrli:context>"
    )


def _fact(
    local_name: str,
    context_ref: str,
    value: str,
    *,
    namespace: str = "ifrs-full",
    unit_ref: str | None = "uKRW",
    decimals: str | None = "INF",
    nil: bool = False,
) -> str:
    attrs = f'contextRef="{context_ref}"'
    if unit_ref is not None:
        attrs += f' unitRef="{unit_ref}"'
    if decimals is not None:
        attrs += f' decimals="{decimals}"'
    nil_attr = ' xsi:nil="true"' if nil else ""
    return f"<{namespace}:{local_name} {attrs}{nil_attr}>{value}</{namespace}:{local_name}>"


def _xbrl_xml(
    facts: list[str] | None = None,
    *,
    contexts: list[str] | None = None,
    unit_measure: str = "iso4217:KRW",
    schema_ref: str = "entity00001234.xsd",
    extra_namespaces: str = "",
    unit_xml: str | None = None,
) -> bytes:
    context_nodes = contexts or [
        _context_xml("flow"),
        _context_xml("instant", period_kind="instant"),
    ]
    chosen_unit_xml = (
        f'<xbrli:unit id="uKRW"><xbrli:measure>{unit_measure}</xbrli:measure></xbrli:unit>'
        if unit_xml is None
        else unit_xml
    )
    fact_nodes = facts if facts is not None else _default_facts()
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
        'xmlns:link="http://www.xbrl.org/2003/linkbase" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" '
        'xmlns:xbrldi="http://xbrl.org/2006/xbrldi" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        f'xmlns:ifrs-full="{IFRS_FULL_NAMESPACE}" '
        f'xmlns:dart="{DART_2024}" '
        'xmlns:iso4217="http://www.xbrl.org/2003/iso4217" '
        f"{extra_namespaces}>"
        f'<link:schemaRef xlink:type="simple" xlink:href="{schema_ref}"/>'
        + "".join(context_nodes)
        + chosen_unit_xml
        + "".join(fact_nodes)
        + "</xbrli:xbrl>"
    ).encode("utf-8")


def _default_facts() -> list[str]:
    return [
        _fact("Revenue", "flow", "-12.50"),
        _fact("OperatingIncomeLoss", "flow", "+0", namespace="dart"),
        _fact("ProfitLoss", "flow", "2.125"),
        _fact("CashFlowsFromUsedInOperatingActivities", "flow", "0"),
        _fact("Assets", "instant", "100"),
        _fact("Liabilities", "instant", "25"),
        _fact("Equity", "instant", "75"),
    ]


def _zip_xbrl(
    facts: list[str] | None = None,
    *,
    contexts: list[str] | None = None,
    schema_ref: str = "entity00001234.xsd",
    unit_measure: str = "iso4217:KRW",
    unit_xml: str | None = None,
    extra_members: list[tuple[str, bytes]] | None = None,
) -> bytes:
    members = [
        (
            "instance/entity00001234.xbrl",
            _xbrl_xml(
                facts,
                contexts=contexts,
                schema_ref=schema_ref,
                unit_measure=unit_measure,
                unit_xml=unit_xml,
            ),
        )
    ]
    members.extend(extra_members or [])
    return _zip_members(members)


def _report(
    capture: ArtifactCaptureRef,
    *,
    token=None,
) -> ValidationReport:
    return ValidationReport(
        capture_id=capture.capture_id,
        artifact=capture.artifact,
        evaluated_at=RECEIVED_AT,
        findings=(),
        aggregate_disposition=ValidationDisposition.VALID,
        rule_set_fingerprint="a" * 64,
        evaluation_token=uuid4() if token is None else token,
    )


def _capture(
    *,
    request: SanitizedRequestIdentity,
    artifact: RawArtifactIdentity,
    capture_id=None,
    run_id=None,
) -> ArtifactCaptureRef:
    chosen_capture_id = uuid4() if capture_id is None else capture_id
    chosen_run_id = uuid4() if run_id is None else run_id
    run = IngestionRunIdentity(
        run_id=chosen_run_id,
        policy=SourcePolicyRef(source_key=OPENDART_SOURCE_KEY, policy_version="p2-07-v1"),
        started_at=RECEIVED_AT,
        request_set_sha256=request_set_sha256((request,)),
    )
    return ArtifactCaptureRef(
        capture_id=chosen_capture_id,
        run=run,
        resource=request.resource,
        request_sha256=canonical_sha256(request),
        artifact=artifact,
        fetched_at=RECEIVED_AT,
        source_revision=None,
        artifact_format="zip_or_xml",
    )


def _authority(
    payload: bytes,
    *,
    corp_cls: str | None = "Y",
    reprt_code: str = "11011",
    rcept_no: str = RECEIPT_NO,
    rcept_dt: str = "20260924",
    content_kind: OpenDartContentKind = OpenDartContentKind.FINANCIAL_XBRL,
    discovery_capture_id=None,
    content_capture_id=None,
    discovery_token=None,
    content_token=None,
    fetched_at: datetime = RECEIVED_AT,
) -> OpenDartFinancialAuthority:
    receipt = OpenDartReceipt(
        corp_code=ISSUER,
        corp_name="Synthetic issuer",
        stock_code="000001",
        corp_cls=corp_cls,
        report_nm="Synthetic annual report",
        rcept_no=rcept_no,
        rcept_dt=rcept_dt,
    )
    search_request = opendart_discovery_request_identity(
        corp_code=ISSUER,
        bgn_de=date(2026, 9, 1),
        end_de=date(2026, 9, 24),
        pblntf_detail_ty="A001",
    )
    discovery_payload = b"synthetic-discovery"
    discovery_capture = _capture(
        request=search_request,
        artifact=raw_artifact_identity(discovery_payload),
        capture_id=discovery_capture_id,
    )
    content_request = opendart_content_request_identity(
        rcept_no=rcept_no,
        content_kind=content_kind,
        reprt_code=reprt_code if content_kind is OpenDartContentKind.FINANCIAL_XBRL else None,
    )
    content_capture = _capture(
        request=content_request,
        artifact=raw_artifact_identity(payload),
        capture_id=content_capture_id,
    )
    if discovery_capture.run.run_id == content_capture.run.run_id:
        raise AssertionError("test authority requires separate runs")
    discovery_validation = _report(discovery_capture, token=discovery_token)
    content_validation = _report(content_capture, token=content_token)
    content_subject = ValidationSubject(content_capture, payload)
    # The content timestamp belongs to the P2-07 capture and is varied for hash checks.
    if fetched_at != RECEIVED_AT:
        object.__setattr__(content_capture, "fetched_at", fetched_at)
    return OpenDartFinancialAuthority(
        receipt=receipt,
        discovery_capture=discovery_capture,
        content_subject=content_subject,
        reprt_code=reprt_code,
        discovery_request=search_request,
        discovery_validation=discovery_validation,
        content_request=content_request,
        content_validation=content_validation,
    )


def _normalize_with_authority(
    monkeypatch: pytest.MonkeyPatch,
    authority: OpenDartFinancialAuthority,
):
    monkeypatch.setattr(
        "core.market_data.opendart_financial.read_opendart_financial_authority",
        lambda **_kwargs: authority,
    )
    return normalize_opendart_financial_capture(
        engine=cast(object, None),
        store=cast(object, None),
        discovery_capture_id=uuid4(),
        discovery_corp_code=ISSUER,
        discovery_bgn_de=date(2026, 9, 1),
        discovery_end_de=date(2026, 9, 24),
        discovery_pblntf_detail_ty="A001",
        discovery_evaluation_token=uuid4(),
        rcept_no=RECEIPT_NO,
        reprt_code=authority.reprt_code,
        content_capture_id=uuid4(),
        content_evaluation_token=uuid4(),
    )


def _reason(payload: bytes, expected: FinancialReasonCode) -> None:
    with pytest.raises(FinancialNormalizationError) as exc_info:
        extract_xbrl_instance(payload)
    assert exc_info.value.reason_code is expected
    assert str(exc_info.value) == expected.value


def test_xbrl_archive_requires_exactly_one_instance() -> None:
    instance = _xbrl_xml([], contexts=[])
    parsed = extract_xbrl_instance(_zip_members([("instance/main.xbrl", instance)]))
    assert isinstance(parsed, SourceXbrlInstance)
    _reason(_zip_members([("document.xml", b"<html />")]), FinancialReasonCode.NON_XBRL_CONTENT)
    _reason(_zip_members([("data.bin", b"not xml")]), FinancialReasonCode.NON_XBRL_CONTENT)
    _reason(
        _zip_members(
            [
                ("one.xbrl", instance),
                ("two.xml", instance),
            ]
        ),
        FinancialReasonCode.MULTIPLE_XBRL_INSTANCES,
    )


@pytest.mark.parametrize(
    "xml",
    [
        b'<!DOCTYPE xbrli:xbrl [<!ENTITY x "blocked">]><xbrli:xbrl/>',
        b'<!DOCTYPE xbrli:xbrl SYSTEM "file:///private/entity.dtd"><xbrli:xbrl/>',
        b'<!DOCTYPE xbrli:xbrl [<!ENTITY x SYSTEM "file:///private/entity">]><xbrli:xbrl>&x;</xbrli:xbrl>',
    ],
)
def test_expat_preflight_rejects_dtd_and_entities(xml: bytes) -> None:
    _reason(_zip_members([("danger.xbrl", xml)]), FinancialReasonCode.DTD_ENTITY_REJECTED)


def test_invalid_and_oversized_xml_are_rejected_before_tree_parse() -> None:
    _reason(
        _zip_members([("broken.xbrl", b"<xbrli:xbrl")]),
        FinancialReasonCode.INVALID_XBRL_XML,
    )
    _reason(
        _zip_members(
            [("large.xbrl", b"<xbrli:xbrl>" + b" " * (8 * 1024 * 1024) + b"</xbrli:xbrl>")]
        ),
        FinancialReasonCode.INVALID_XBRL_XML,
    )


def test_schema_ref_is_preserved_without_resolution() -> None:
    remote_ref = "https://example.invalid/taxonomy/remote.xsd"
    parsed = extract_xbrl_instance(_zip_xbrl(schema_ref=remote_ref))
    assert parsed.schema_refs == (remote_ref,)
    source = inspect.getsource(extract_xbrl_instance)
    assert "urlopen" not in source
    assert "resolve" not in source


def test_source_qname_context_unit_and_exact_decimal_are_preserved() -> None:
    parsed = extract_xbrl_instance(_zip_xbrl())
    revenue = next(fact for fact in parsed.facts if fact.local_name == "Revenue")
    assert revenue.source_expanded_qname == f"{{{IFRS_FULL_NAMESPACE}}}Revenue"
    assert revenue.namespace_uri == IFRS_FULL_NAMESPACE
    assert revenue.local_name == "Revenue"
    assert revenue.context_ref == "flow"
    assert revenue.currency == "KRW"
    assert revenue.canonical_unit_identity == "currency:KRW"
    assert revenue.raw_numeric_lexical == "-12.50"
    assert revenue.exact_decimal_value == Decimal("-12.50")
    assert not isinstance(revenue.exact_decimal_value, float)
    assert revenue.decimals == "INF"
    assert "-12.50" not in repr(revenue)


@pytest.mark.parametrize(
    "payload",
    [
        _zip_xbrl(
            [_fact("Revenue", "missing-context", "1")],
            contexts=[_context_xml("flow")],
        ),
        _zip_xbrl(
            [_fact("Revenue", "flow", "1")],
            contexts=[_context_xml("flow"), _context_xml("flow")],
        ),
    ],
)
def test_unresolved_or_ambiguous_contexts_fail_closed(payload: bytes) -> None:
    with pytest.raises(FinancialNormalizationError) as exc_info:
        extract_xbrl_instance(payload)
    assert exc_info.value.reason_code is FinancialReasonCode.AMBIGUOUS_CONTEXT


def test_context_signature_does_not_depend_on_context_id() -> None:
    parsed = extract_xbrl_instance(
        _zip_xbrl(
            facts=[_fact("Revenue", "flowA", "1"), _fact("Revenue", "flowB", "2")],
            contexts=[_context_xml("flowA"), _context_xml("flowB")],
        )
    )
    by_id = {context.context_id: context for context in parsed.contexts}
    assert by_id["flowA"].semantic_signature == by_id["flowB"].semantic_signature
    facts = {fact.context_ref: fact for fact in parsed.facts}
    assert facts["flowA"].context_semantic_signature == facts["flowB"].context_semantic_signature


def test_context_preserves_segment_or_scenario_location() -> None:
    parsed = extract_xbrl_instance(
        _zip_xbrl(
            [_fact("Revenue", "flow", "1")],
            contexts=[_context_xml("flow", dimension_location="scenario")],
        )
    )
    assert parsed.contexts[0].explicit_dimensions[0].location == "scenario"


@pytest.mark.parametrize(
    ("extra_segment_content", "extra_scenario_content"),
    [
        ("<xbrli:measure>segment-extra</xbrli:measure>", ""),
        ("", "<xbrli:measure>scenario-extra</xbrli:measure>"),
    ],
    ids=["segment", "scenario"],
)
def test_unmodelled_context_semantics_fail_closed(
    monkeypatch,
    extra_segment_content,
    extra_scenario_content,
) -> None:
    context = _context_xml(
        "flow",
        extra_segment_content=extra_segment_content,
        extra_scenario_content=extra_scenario_content,
    )
    payload = _zip_xbrl([_fact("Revenue", "flow", "1")], contexts=[context])
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(payload))
    assert exc_info.value.reason_code is FinancialReasonCode.AMBIGUOUS_CONTEXT


def test_typed_member_remains_unsupported() -> None:
    context = (
        _context_xml("flow")
        .replace("<xbrldi:explicitMember ", "<xbrldi:typedMember ", 1)
        .replace("</xbrldi:explicitMember>", "</xbrldi:typedMember>", 1)
    )
    with pytest.raises(FinancialNormalizationError) as exc_info:
        extract_xbrl_instance(_zip_xbrl([_fact("Revenue", "flow", "1")], contexts=[context]))
    assert exc_info.value.reason_code is FinancialReasonCode.UNSUPPORTED_FS_SCOPE


def test_no_schema_or_taxonomy_network_resolution_is_attempted() -> None:
    parsed = extract_xbrl_instance(
        _zip_xbrl(schema_ref="https://taxonomy.example.invalid/should-not-be-fetched.xsd")
    )
    assert parsed.schema_refs[0].startswith("https://")
    assert "requests" not in inspect.getsource(extract_xbrl_instance)
    assert "httpx" not in inspect.getsource(extract_xbrl_instance)


def test_direct_normalization_maps_seven_bounded_concepts_and_market(monkeypatch) -> None:
    result = _normalize_with_authority(monkeypatch, _authority(_zip_xbrl()))
    assert result.market is FinancialMarket.KOSPI
    assert result.corp_cls == "Y"
    assert result.fs_scope == "CFS"
    assert result.currency == "KRW"
    assert {fact.canonical_concept for fact in result.facts} == set(CanonicalFinancialConcept)
    assert result.reprt_code == "11011"
    assert result.report_type is FinancialReportType.ANNUAL
    assert all(fact.fact_kind == "DIRECT" for fact in result.facts)
    assert all(fact.mapping_version == "p2-08-mapping-v1" for fact in result.facts)
    assert all(fact.normalization_version == "p2-08-v1" for fact in result.facts)
    assert not hasattr(result.facts[0], "available_at")
    assert "available_at" not in type(result).model_fields
    assert "pit_eligible" not in type(result).model_fields
    assert "derived_from" not in type(result).model_fields
    assert result.facts[0].source_lineage.content_capture_id == result.content_capture_id


def test_supported_target_facts_preserve_one_reporting_entity(monkeypatch) -> None:
    result = _normalize_with_authority(monkeypatch, _authority(_zip_xbrl()))
    identities = {
        (fact.context.entity_scheme, fact.context.entity_identifier) for fact in result.facts
    }
    assert identities == {(ENTITY_SCHEME, ENTITY_IDENTIFIER)}


@pytest.mark.parametrize(
    ("corp_cls", "expected"),
    [("Y", FinancialMarket.KOSPI), ("K", FinancialMarket.KOSDAQ)],
)
def test_supported_receipt_market_class_is_authoritative(monkeypatch, corp_cls, expected) -> None:
    result = _normalize_with_authority(monkeypatch, _authority(_zip_xbrl(), corp_cls=corp_cls))
    assert result.market is expected
    assert result.corp_cls == corp_cls


@pytest.mark.parametrize("corp_cls", ["N", "E", None, "Z"])
def test_unsupported_market_class_fails_closed(monkeypatch, corp_cls) -> None:
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(_zip_xbrl(), corp_cls=corp_cls))
    assert exc_info.value.reason_code is FinancialReasonCode.UNSUPPORTED_MARKET


@pytest.mark.parametrize(
    ("reprt_code", "expected"),
    [
        ("11013", FinancialReportType.Q1),
        ("11012", FinancialReportType.H1),
        ("11014", FinancialReportType.Q3),
        ("11011", FinancialReportType.ANNUAL),
    ],
)
def test_report_type_uses_exact_report_code(monkeypatch, reprt_code, expected) -> None:
    result = _normalize_with_authority(
        monkeypatch,
        _authority(_zip_xbrl(), reprt_code=reprt_code),
    )
    assert result.reprt_code == reprt_code
    assert result.report_type is expected


def test_unknown_report_code_is_not_inferred_from_report_name(monkeypatch) -> None:
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(_zip_xbrl(), reprt_code="11010"))
    assert exc_info.value.reason_code is FinancialReasonCode.UNSUPPORTED_REPORT_CODE


@pytest.mark.parametrize("namespace", [DART_2023, DART_2024])
def test_operating_income_maps_only_two_evidenced_dart_namespaces(monkeypatch, namespace) -> None:
    xml = _xbrl_xml([_fact("OperatingIncomeLoss", "flow", "10", namespace="dart")])
    if namespace == DART_2023:
        xml = xml.replace(DART_2024.encode(), DART_2023.encode())
    result = _normalize_with_authority(
        monkeypatch, _authority(_zip_members([("instance.xbrl", xml)]))
    )
    assert result.facts[0].canonical_concept is CanonicalFinancialConcept.OPERATING_INCOME_LOSS


def test_same_local_name_in_unknown_namespace_is_not_mapped(monkeypatch) -> None:
    xml = _xbrl_xml(
        [_fact("Revenue", "flow", "10", namespace="unknown")],
        extra_namespaces='xmlns:unknown="https://example.invalid/not-ifrs"',
    )
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(_zip_members([("instance.xbrl", xml)])))
    assert exc_info.value.reason_code is FinancialReasonCode.TAXONOMY_DRIFT_UNRESOLVED


@pytest.mark.parametrize(
    "member",
    ["SeparateMember", "SeparateFinancialStatementsMember", "ConsolidatedMember"],
)
def test_only_exact_cfs_explicit_dimension_contract_is_accepted(monkeypatch, member) -> None:
    if member == "ConsolidatedMember":
        context = _context_xml("flow")
    else:
        context = _context_xml("flow", member_qname=f"ifrs-full:{member}")
    payload = _zip_xbrl([_fact("Revenue", "flow", "1")], contexts=[context])
    if member == "ConsolidatedMember":
        result = _normalize_with_authority(monkeypatch, _authority(payload))
        assert result.facts[0].fs_scope == "CFS"
    else:
        with pytest.raises(FinancialNormalizationError) as exc_info:
            _normalize_with_authority(monkeypatch, _authority(payload))
        assert exc_info.value.reason_code is FinancialReasonCode.UNSUPPORTED_FS_SCOPE


@pytest.mark.parametrize("location", ["scenario", "none"])
def test_unsupported_dimension_location_or_missing_dimension_is_not_cfs(
    monkeypatch, location
) -> None:
    context = _context_xml("flow", dimension_location=location)
    payload = _zip_xbrl([_fact("Revenue", "flow", "1")], contexts=[context])
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(payload))
    assert exc_info.value.reason_code is FinancialReasonCode.UNSUPPORTED_FS_SCOPE


def test_krw_is_accepted_and_non_krw_is_rejected(monkeypatch) -> None:
    result = _normalize_with_authority(
        monkeypatch, _authority(_zip_xbrl(unit_measure="iso4217:KRW"))
    )
    assert {fact.currency for fact in result.facts} == {"KRW"}
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(_zip_xbrl(unit_measure="iso4217:USD")))
    assert exc_info.value.reason_code is FinancialReasonCode.UNSUPPORTED_CURRENCY


def test_missing_or_incompatible_unit_is_rejected(monkeypatch) -> None:
    missing = _zip_xbrl([_fact("Revenue", "flow", "1", unit_ref=None)])
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(missing))
    assert exc_info.value.reason_code is FinancialReasonCode.UNIT_INCOMPATIBLE

    pure = _zip_xbrl(unit_measure="xbrli:pure")
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(pure))
    assert exc_info.value.reason_code is FinancialReasonCode.UNIT_INCOMPATIBLE


def test_balance_requires_instant_and_flow_requires_duration(monkeypatch) -> None:
    result = _normalize_with_authority(monkeypatch, _authority(_zip_xbrl()))
    assert all(
        fact.context.period_kind is XbrlPeriodKind.INSTANT
        for fact in result.facts
        if fact.canonical_concept
        in {
            CanonicalFinancialConcept.ASSETS,
            CanonicalFinancialConcept.LIABILITIES,
            CanonicalFinancialConcept.EQUITY,
        }
    )
    assert all(
        fact.context.period_kind is XbrlPeriodKind.DURATION
        for fact in result.facts
        if fact.canonical_concept
        not in {
            CanonicalFinancialConcept.ASSETS,
            CanonicalFinancialConcept.LIABILITIES,
            CanonicalFinancialConcept.EQUITY,
        }
    )
    bad = _zip_xbrl(
        [_fact("Revenue", "instant", "1")],
        contexts=[_context_xml("instant", period_kind="instant")],
    )
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(bad))
    assert exc_info.value.reason_code is FinancialReasonCode.PERIOD_INCOMPATIBLE


def test_non_december_period_is_preserved_exactly(monkeypatch) -> None:
    contexts = [
        _context_xml("fiscal", start="2024-10-01", end="2025-09-30"),
        _context_xml("prior-fiscal", start="2023-10-01", end="2024-09-30"),
        _context_xml("balance", period_kind="instant", instant="2025-09-30"),
    ]
    facts = [
        _fact("Revenue", "fiscal", "1"),
        _fact("Revenue", "prior-fiscal", "0.5"),
        _fact("Assets", "balance", "2"),
    ]
    result = _normalize_with_authority(
        monkeypatch,
        _authority(_zip_xbrl(facts, contexts=contexts)),
    )
    flow = next(
        fact for fact in result.facts if fact.canonical_concept is CanonicalFinancialConcept.REVENUE
    )
    assert flow.context.start_date == date(2024, 10, 1)
    assert flow.context.end_date == date(2025, 9, 30)
    assert [item.reason_code for item in result.excluded_facts] == [
        FinancialReasonCode.COMPARATIVE_FACT_EXCLUDED
    ]


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("(1)", FinancialReasonCode.NON_NUMERIC_FACT),
        ("1,000", FinancialReasonCode.NON_NUMERIC_FACT),
        ("NaN", FinancialReasonCode.NON_NUMERIC_FACT),
        ("INF", FinancialReasonCode.NON_NUMERIC_FACT),
    ],
)
def test_non_numeric_lexical_values_are_excluded_without_locale_conversion(
    monkeypatch,
    raw,
    reason,
) -> None:
    result = _normalize_with_authority(
        monkeypatch, _authority(_zip_xbrl([_fact("Revenue", "flow", raw)]))
    )
    assert result.facts == ()
    assert result.excluded_facts[0].reason_code is reason


def test_nil_fact_is_excluded() -> None:
    parsed = extract_xbrl_instance(_zip_xbrl([_fact("Revenue", "flow", "", nil=True)]))
    fact = parsed.facts[0]
    assert fact.is_nil is True
    assert fact.exact_decimal_value is None


def test_nil_target_fact_is_excluded_from_direct_output(monkeypatch) -> None:
    payload = _zip_xbrl([_fact("Revenue", "flow", "", nil=True)])
    result = _normalize_with_authority(monkeypatch, _authority(payload))
    assert result.facts == ()
    assert result.excluded_facts[0].reason_code is FinancialReasonCode.NIL_FACT


def test_comparatives_are_excluded_and_not_backdated(monkeypatch) -> None:
    contexts = [
        _context_xml("current", start="2025-01-01", end="2025-12-31"),
        _context_xml("prior", start="2024-01-01", end="2024-12-31"),
    ]
    payload = _zip_xbrl(
        [
            _fact("Revenue", "current", "20"),
            _fact("Revenue", "prior", "10"),
        ],
        contexts=contexts,
    )
    result = _normalize_with_authority(monkeypatch, _authority(payload))
    assert len(result.facts) == 1
    assert result.facts[0].value == Decimal("20")
    assert result.excluded_facts[0].reason_code is FinancialReasonCode.COMPARATIVE_FACT_EXCLUDED


def test_prior_only_concept_is_comparative_to_current_asset_period(monkeypatch) -> None:
    contexts = [
        _context_xml("prior-revenue", start="2024-01-01", end="2024-12-31"),
        _context_xml("current-assets", period_kind="instant", instant="2025-09-30"),
    ]
    payload = _zip_xbrl(
        [
            _fact("Revenue", "prior-revenue", "10"),
            _fact("Assets", "current-assets", "20"),
        ],
        contexts=contexts,
    )
    result = _normalize_with_authority(monkeypatch, _authority(payload))
    assert [fact.canonical_concept for fact in result.facts] == [CanonicalFinancialConcept.ASSETS]
    assert len(result.excluded_facts) == 1
    assert result.excluded_facts[0].canonical_concept is CanonicalFinancialConcept.REVENUE
    assert result.excluded_facts[0].reason_code is FinancialReasonCode.COMPARATIVE_FACT_EXCLUDED


def test_h1_ytd_and_direct_q2_with_same_end_are_both_retained(monkeypatch) -> None:
    contexts = [
        _context_xml("h1-ytd", start="2025-01-01", end="2025-06-30"),
        _context_xml("q2-direct", start="2025-04-01", end="2025-06-30"),
    ]
    payload = _zip_xbrl(
        [
            _fact("Revenue", "h1-ytd", "100"),
            _fact("Revenue", "q2-direct", "60"),
        ],
        contexts=contexts,
    )
    result = _normalize_with_authority(monkeypatch, _authority(payload))
    assert {fact.context.start_date for fact in result.facts} == {
        date(2025, 1, 1),
        date(2025, 4, 1),
    }
    assert {fact.value for fact in result.facts} == {Decimal("100"), Decimal("60")}
    assert result.excluded_facts == ()


@pytest.mark.parametrize(
    ("entity_identifier", "entity_scheme"),
    [
        ("SYNTHETIC-ENTITY-2", ENTITY_SCHEME),
        (ENTITY_IDENTIFIER, "https://example.invalid/alternate-entity"),
    ],
    ids=["identifier", "scheme"],
)
def test_multiple_reporting_entities_fail_closed(
    monkeypatch,
    entity_identifier,
    entity_scheme,
) -> None:
    contexts = [
        _context_xml("flow"),
        _context_xml(
            "instant",
            period_kind="instant",
            entity_identifier=entity_identifier,
            entity_scheme=entity_scheme,
        ),
    ]
    payload = _zip_xbrl(
        [_fact("Revenue", "flow", "10"), _fact("Assets", "instant", "20")],
        contexts=contexts,
    )
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(payload))
    assert exc_info.value.reason_code is FinancialReasonCode.AMBIGUOUS_CONTEXT


@pytest.mark.parametrize("duplicate_context_ids", [False, True])
def test_duplicate_semantic_facts_fail_even_when_values_match(
    monkeypatch,
    duplicate_context_ids,
) -> None:
    if duplicate_context_ids:
        contexts = [_context_xml("flowA"), _context_xml("flowB")]
        facts = [_fact("Revenue", "flowA", "1"), _fact("Revenue", "flowB", "1")]
    else:
        contexts = [_context_xml("flow")]
        facts = [_fact("Revenue", "flow", "1"), _fact("Revenue", "flow", "1")]
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(
            monkeypatch,
            _authority(_zip_xbrl(facts, contexts=contexts)),
        )
    assert exc_info.value.reason_code is FinancialReasonCode.DUPLICATE_SEMANTIC_FACT


def test_source_occurrence_ordinal_does_not_change_duplicate_key(monkeypatch) -> None:
    facts = [_fact("Revenue", "flow", "1"), _fact("Revenue", "flow", "1")]
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, _authority(_zip_xbrl(facts)))
    assert exc_info.value.reason_code is FinancialReasonCode.DUPLICATE_SEMANTIC_FACT


def test_two_hashes_are_deterministic_and_ignore_capture_evaluation_ids(monkeypatch) -> None:
    payload = _zip_xbrl()
    first = _normalize_with_authority(monkeypatch, _authority(payload))
    second = _normalize_with_authority(
        monkeypatch,
        _authority(
            payload,
            discovery_capture_id=uuid4(),
            content_capture_id=uuid4(),
            discovery_token=uuid4(),
            content_token=uuid4(),
            fetched_at=datetime(2026, 9, 25, tzinfo=UTC),
        ),
    )
    third = _normalize_with_authority(monkeypatch, _authority(payload))
    assert first.source_bound_normalization_sha256 == second.source_bound_normalization_sha256
    assert first.financial_semantic_sha256 == second.financial_semantic_sha256
    assert first.source_bound_normalization_sha256 == third.source_bound_normalization_sha256
    assert first.financial_semantic_sha256 == third.financial_semantic_sha256


def test_raw_artifact_change_changes_source_hash_but_can_keep_semantic_hash(monkeypatch) -> None:
    first_payload = _zip_xbrl(schema_ref="entity-A.xsd")
    second_payload = _zip_xbrl(schema_ref="entity-B.xsd")
    first = _normalize_with_authority(monkeypatch, _authority(first_payload))
    second = _normalize_with_authority(monkeypatch, _authority(second_payload))
    assert first.source_lineage.content_sha256 != second.source_lineage.content_sha256
    assert first.source_bound_normalization_sha256 != second.source_bound_normalization_sha256
    assert first.financial_semantic_sha256 == second.financial_semantic_sha256


def test_financial_semantic_hash_excludes_receipt_number(monkeypatch) -> None:
    first = _normalize_with_authority(monkeypatch, _authority(_zip_xbrl(), rcept_no=RECEIPT_NO))
    second = _normalize_with_authority(
        monkeypatch,
        _authority(_zip_xbrl(), rcept_no="20260924000043"),
    )
    assert first.source_bound_normalization_sha256 != second.source_bound_normalization_sha256
    assert first.financial_semantic_sha256 == second.financial_semantic_sha256


def test_source_filing_date_is_authoritative_and_not_financial_semantic(monkeypatch) -> None:
    first = _normalize_with_authority(monkeypatch, _authority(_zip_xbrl(), rcept_dt="20260924"))
    second = _normalize_with_authority(monkeypatch, _authority(_zip_xbrl(), rcept_dt="20260923"))
    assert first.source_filing_date == date(2026, 9, 24)
    assert second.source_filing_date == date(2026, 9, 23)
    assert first.source_bound_normalization_sha256 != second.source_bound_normalization_sha256
    assert first.financial_semantic_sha256 == second.financial_semantic_sha256


def test_disclosure_document_and_caller_bytes_are_not_financial_authority(monkeypatch) -> None:
    signature = inspect.signature(normalize_opendart_financial_capture)
    assert "payload" not in signature.parameters
    assert "provenance" not in signature.parameters
    assert "content_provenance" not in signature.parameters
    assert (
        "payload"
        not in inspect.signature(
            __import__(
                "core.market_data.opendart", fromlist=["read_opendart_financial_authority"]
            ).read_opendart_financial_authority
        ).parameters
    )

    document = _authority(
        _zip_members([("document.xml", b"<document />")]),
        content_kind=OpenDartContentKind.DISCLOSURE_DOCUMENT,
    )
    with pytest.raises(FinancialNormalizationError) as exc_info:
        _normalize_with_authority(monkeypatch, document)
    assert exc_info.value.reason_code is FinancialReasonCode.NON_XBRL_CONTENT


def test_version_constants_are_fixed() -> None:
    assert MAPPING_VERSION == "p2-08-mapping-v1"
    assert NORMALIZATION_VERSION == "p2-08-v1"
