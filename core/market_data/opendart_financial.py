"""Direct P2-08A normalization of authoritative OpenDART XBRL captures."""

from __future__ import annotations

import io
import re
import zipfile
from collections import defaultdict
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Literal, Self, cast
from uuid import UUID
from xml.etree import ElementTree
from xml.parsers import expat
from xml.parsers.expat import ExpatError

from pydantic import Field, model_validator
from sqlalchemy.engine import Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_sha256, sha256_bytes
from core.market_data.contracts import ContractModel
from core.market_data.opendart import (
    CONTENT_MAX_RESPONSE_BYTES,
    OPENDART_SOURCE_KEY,
    ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES,
    ZIP_MAX_MEMBERS,
    ZIP_MAX_TOTAL_UNCOMPRESSED_BYTES,
    OpenDartContentKind,
    OpenDartFinancialAuthority,
    OpenDartReceipt,
    OpenDartResourceKey,
    _archive_safety_reason,
    opendart_content_request_identity,
    read_opendart_financial_authority,
)

MAPPING_VERSION = "p2-08-mapping-v1"
NORMALIZATION_VERSION = "p2-08-v1"

XBRLI_NAMESPACE = "http://www.xbrl.org/2003/instance"
XBRLDI_NAMESPACE = "http://xbrl.org/2006/xbrldi"
XSI_NAMESPACE = "http://www.w3.org/2001/XMLSchema-instance"
XLINK_NAMESPACE = "http://www.w3.org/1999/xlink"
ISO4217_NAMESPACE = "http://www.xbrl.org/2003/iso4217"
IFRS_FULL_NAMESPACE = "http://xbrl.ifrs.org/taxonomy/2021-03-24/ifrs-full"
CONSOLIDATED_AXIS = "ConsolidatedAndSeparateFinancialStatementsAxis"
CONSOLIDATED_MEMBER = "ConsolidatedMember"

_DART_OPERATING_INCOME_NAMESPACES = frozenset(
    {
        "http://dart.fss.or.kr/taxonomy/2022-12-01/ifrs/dart",
        "http://dart.fss.or.kr/taxonomy/2024-06-30/ifrs/dart",
    }
)
_IFRS_CONCEPTS: Mapping[str, str] = {
    "Revenue": "revenue",
    "ProfitLoss": "profit_loss",
    "Assets": "assets",
    "Liabilities": "liabilities",
    "Equity": "equity",
    "CashFlowsFromUsedInOperatingActivities": "operating_cash_flow",
}
_TARGET_LOCAL_NAMES = frozenset((*_IFRS_CONCEPTS, "OperatingIncomeLoss"))
_BALANCE_CONCEPTS = frozenset({"assets", "liabilities", "equity"})
_DECIMAL_LEXICAL_RE = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$")
_DATE_LEXICAL_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_CURRENCY_CODE_RE = re.compile(r"^[A-Z]{3}$")
_DECIMALS_RE = re.compile(r"^(?:INF|-?[0-9]+)$")
_MAX_XML_DEPTH = 256
_MAX_XML_ELEMENTS = 250_000


class FinancialReasonCode(StrEnum):
    NON_XBRL_CONTENT = "NON_XBRL_CONTENT"
    MULTIPLE_XBRL_INSTANCES = "MULTIPLE_XBRL_INSTANCES"
    INVALID_XBRL_XML = "INVALID_XBRL_XML"
    DTD_ENTITY_REJECTED = "DTD_ENTITY_REJECTED"
    UNSUPPORTED_FS_SCOPE = "UNSUPPORTED_FS_SCOPE"
    UNSUPPORTED_MARKET = "UNSUPPORTED_MARKET"
    UNSUPPORTED_CURRENCY = "UNSUPPORTED_CURRENCY"
    UNIT_INCOMPATIBLE = "UNIT_INCOMPATIBLE"
    TAXONOMY_DRIFT_UNRESOLVED = "TAXONOMY_DRIFT_UNRESOLVED"
    AMBIGUOUS_CONTEXT = "AMBIGUOUS_CONTEXT"
    PERIOD_INCOMPATIBLE = "PERIOD_INCOMPATIBLE"
    NON_NUMERIC_FACT = "NON_NUMERIC_FACT"
    NIL_FACT = "NIL_FACT"
    DUPLICATE_SEMANTIC_FACT = "DUPLICATE_SEMANTIC_FACT"
    COMPARATIVE_FACT_EXCLUDED = "COMPARATIVE_FACT_EXCLUDED"
    UNSUPPORTED_REPORT_CODE = "UNSUPPORTED_REPORT_CODE"


class FinancialNormalizationError(ValueError):
    """Symbolic, value-free financial normalization failure."""

    def __init__(self, reason_code: FinancialReasonCode) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code.value)


class XbrlPeriodKind(StrEnum):
    INSTANT = "INSTANT"
    DURATION = "DURATION"


class FinancialMarket(StrEnum):
    KOSPI = "KOSPI"
    KOSDAQ = "KOSDAQ"


class FinancialReportType(StrEnum):
    Q1 = "Q1"
    H1 = "H1"
    Q3 = "Q3"
    ANNUAL = "ANNUAL"


class CanonicalFinancialConcept(StrEnum):
    REVENUE = "revenue"
    OPERATING_INCOME_LOSS = "operating_income_loss"
    PROFIT_LOSS = "profit_loss"
    ASSETS = "assets"
    LIABILITIES = "liabilities"
    EQUITY = "equity"
    OPERATING_CASH_FLOW = "operating_cash_flow"


class XbrlExplicitDimension(ContractModel):
    """One source explicit dimension, member, and XBRL context location."""

    dimension_namespace_uri: str
    dimension_local_name: str
    member_namespace_uri: str
    member_local_name: str
    location: Literal["segment", "scenario"]

    @property
    def dimension_expanded_qname(self) -> str:
        return _expanded_qname(self.dimension_namespace_uri, self.dimension_local_name)

    @property
    def member_expanded_qname(self) -> str:
        return _expanded_qname(self.member_namespace_uri, self.member_local_name)


class SourceXbrlContext(ContractModel):
    """Source context with its ID separate from context semantics."""

    context_id: str
    entity_identifier: str
    entity_scheme: str
    period_kind: XbrlPeriodKind
    start_date: date | None = None
    end_date: date | None = None
    instant_date: date | None = None
    explicit_dimensions: tuple[XbrlExplicitDimension, ...] = ()

    @model_validator(mode="after")
    def validate_period_shape(self) -> Self:
        if not self.context_id or not self.entity_identifier or not self.entity_scheme:
            raise ValueError("source context identifiers must not be empty")
        if self.period_kind is XbrlPeriodKind.INSTANT:
            if (
                self.instant_date is None
                or self.start_date is not None
                or self.end_date is not None
            ):
                raise ValueError("instant context period shape is invalid")
        elif (
            self.instant_date is not None
            or self.start_date is None
            or self.end_date is None
            or self.start_date > self.end_date
        ):
            raise ValueError("duration context period shape is invalid")
        return self

    @property
    def semantic_content(self) -> dict[str, object]:
        dimensions = sorted(
            (
                {
                    "dimension": item.dimension_expanded_qname,
                    "member": item.member_expanded_qname,
                    "location": item.location,
                }
                for item in self.explicit_dimensions
            ),
            key=lambda item: (str(item["dimension"]), str(item["member"]), str(item["location"])),
        )
        return {
            "entity_identifier": self.entity_identifier,
            "entity_scheme": self.entity_scheme,
            "period_kind": self.period_kind,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "instant_date": self.instant_date,
            "explicit_dimensions": dimensions,
        }

    @property
    def semantic_signature(self) -> str:
        return canonical_sha256(self.semantic_content)


class SourceXbrlUnit(ContractModel):
    """Source unit measures and their deterministic canonical identity."""

    unit_ref: str
    numerator_measures: tuple[str, ...]
    denominator_measures: tuple[str, ...] = ()
    canonical_unit_identity: str
    currency: str | None = None


class SourceXbrlFact(ContractModel):
    """One source XBRL item fact, preserving lexical and semantic evidence."""

    source_expanded_qname: str
    namespace_uri: str
    local_name: str
    context_ref: str
    context_semantic_signature: str
    unit_ref: str | None = None
    canonical_unit_identity: str | None = None
    currency: str | None = None
    decimals: str | None = None
    raw_numeric_lexical: str | None = Field(default=None, repr=False)
    exact_decimal_value: Decimal | None = Field(default=None, repr=False)
    is_nil: bool = False
    source_occurrence_ordinal: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_decimal_evidence(self) -> Self:
        if self.is_nil and self.exact_decimal_value is not None:
            raise ValueError("nil facts cannot carry an exact decimal value")
        if self.exact_decimal_value is not None:
            if not self.exact_decimal_value.is_finite() or self.raw_numeric_lexical is None:
                raise ValueError("exact numeric evidence is incomplete")
            if (
                not _DECIMAL_LEXICAL_RE.fullmatch(self.raw_numeric_lexical)
                or Decimal(self.raw_numeric_lexical) != self.exact_decimal_value
            ):
                raise ValueError("exact numeric evidence does not match its source lexical value")
        return self


class SourceXbrlInstance(ContractModel):
    """Bounded parsed XBRL source models without caller-visible raw bytes."""

    member_name: str
    instance_sha256: str
    schema_refs: tuple[str, ...]
    contexts: tuple[SourceXbrlContext, ...]
    units: tuple[SourceXbrlUnit, ...]
    facts: tuple[SourceXbrlFact, ...]


class FinancialContextSemantics(ContractModel):
    """Context semantics carried by a normalized fact, independent of contextRef."""

    entity_identifier: str
    entity_scheme: str
    period_kind: XbrlPeriodKind
    start_date: date | None = None
    end_date: date | None = None
    instant_date: date | None = None
    explicit_dimensions: tuple[XbrlExplicitDimension, ...] = ()


class FinancialSourceLineage(ContractModel):
    """P2-07 capture and validation lineage preserved with direct facts."""

    discovery_capture_id: UUID
    discovery_run_id: UUID
    discovery_request_sha256: str
    discovery_validation_token: UUID
    discovery_validation_rule_set_fingerprint: str
    content_capture_id: UUID
    content_run_id: UUID
    content_request_sha256: str
    content_sha256: str
    content_length: int = Field(ge=0)
    content_fetched_at: datetime
    content_validation_token: UUID
    content_validation_rule_set_fingerprint: str
    xbrl_instance_member: str
    xbrl_instance_sha256: str


class DirectFinancialFact(ContractModel):
    """One directly reported, mapped CFS/KRW financial fact."""

    fact_kind: Literal["DIRECT"] = "DIRECT"
    corp_code: str
    corp_cls: str | None
    market: FinancialMarket
    rcept_no: str
    content_capture_id: UUID
    reprt_code: str
    report_type: FinancialReportType
    fs_scope: Literal["CFS"] = "CFS"
    canonical_concept: CanonicalFinancialConcept
    source_expanded_qname: str
    source_namespace_uri: str
    source_local_name: str
    schema_refs: tuple[str, ...]
    context_ref: str
    context_semantic_signature: str
    context: FinancialContextSemantics
    unit_ref: str
    canonical_unit_identity: str
    currency: Literal["KRW"] = "KRW"
    raw_numeric_lexical: str = Field(repr=False)
    value: Decimal = Field(repr=False)
    decimals: str | None
    source_occurrence_ordinal: int = Field(ge=1)
    mapping_version: Literal["p2-08-mapping-v1"] = "p2-08-mapping-v1"
    normalization_version: Literal["p2-08-v1"] = "p2-08-v1"
    source_lineage: FinancialSourceLineage

    @model_validator(mode="after")
    def validate_direct_fact(self) -> Self:
        if self.fact_kind != "DIRECT" or self.fs_scope != "CFS" or self.currency != "KRW":
            raise ValueError("direct fact scope invariant failed")
        if not self.value.is_finite():
            raise ValueError("direct fact value must be finite")
        return self


class ExcludedFinancialFact(ContractModel):
    """A bounded source-fact exclusion reason without source numeric values."""

    source_expanded_qname: str
    canonical_concept: CanonicalFinancialConcept
    context_semantic_signature: str
    source_occurrence_ordinal: int = Field(ge=1)
    reason_code: FinancialReasonCode


class FinancialNormalizationResult(ContractModel):
    """Direct normalized financial facts plus source and semantic identities."""

    corp_code: str
    corp_cls: str | None
    market: FinancialMarket
    rcept_no: str
    content_capture_id: UUID
    reprt_code: str
    report_type: FinancialReportType
    fs_scope: Literal["CFS"] = "CFS"
    currency: Literal["KRW"] = "KRW"
    mapping_version: Literal["p2-08-mapping-v1"] = "p2-08-mapping-v1"
    normalization_version: Literal["p2-08-v1"] = "p2-08-v1"
    source_lineage: FinancialSourceLineage
    facts: tuple[DirectFinancialFact, ...]
    excluded_facts: tuple[ExcludedFinancialFact, ...] = ()

    @property
    def source_bound_normalization_sha256(self) -> str:
        return canonical_sha256(self.source_bound_content)

    @property
    def financial_semantic_sha256(self) -> str:
        return canonical_sha256(self.financial_semantic_content)

    @property
    def source_bound_content(self) -> dict[str, object]:
        return {
            "authoritative_content_artifact": {
                "content_sha256": self.source_lineage.content_sha256,
                "content_length": self.source_lineage.content_length,
                "xbrl_instance_sha256": self.source_lineage.xbrl_instance_sha256,
                "xbrl_instance_member": self.source_lineage.xbrl_instance_member,
            },
            "rcept_no": self.rcept_no,
            "normalization_version": self.normalization_version,
            "mapping_version": self.mapping_version,
            "facts": [_source_bound_fact_content(fact) for fact in self.facts],
            "excluded_facts": self.excluded_facts,
        }

    @property
    def financial_semantic_content(self) -> dict[str, object]:
        facts = [_financial_semantic_fact_content(fact) for fact in self.facts]
        facts.sort(key=canonical_sha256)
        return {
            "corp_code": self.corp_code,
            "reprt_code": self.reprt_code,
            "report_type": self.report_type,
            "fs_scope": self.fs_scope,
            "currency": self.currency,
            "normalization_version": self.normalization_version,
            "mapping_version": self.mapping_version,
            "facts": facts,
        }


class _DtdRejected(Exception):
    pass


class _XmlLimitExceeded(Exception):
    pass


class _MappedOccurrence(ContractModel):
    fact: SourceXbrlFact
    concept: CanonicalFinancialConcept
    context: SourceXbrlContext
    unit: SourceXbrlUnit | None


def _expanded_qname(namespace_uri: str, local_name: str) -> str:
    return f"{{{namespace_uri}}}{local_name}"


def _split_expanded_qname(value: str) -> tuple[str, str]:
    if not value.startswith("{") or "}" not in value:
        return "", value
    namespace_uri, local_name = value[1:].split("}", maxsplit=1)
    return namespace_uri, local_name


def _parse_date_lexical(value: str) -> date:
    if not _DATE_LEXICAL_RE.fullmatch(value):
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML) from None


def _reject_dtd(*_args: object) -> None:
    raise _DtdRejected


def _reject_external_entity(*_args: object) -> int:
    raise _DtdRejected


def _preflight_xml(payload: bytes) -> None:
    if not payload or len(payload) > ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = _reject_dtd
    parser.EntityDeclHandler = _reject_dtd
    parser.UnparsedEntityDeclHandler = _reject_dtd
    parser.ExternalEntityRefHandler = _reject_external_entity
    depth = 0
    elements = 0

    def start_element(_name: str, _attrs: Mapping[str, str]) -> None:
        nonlocal depth, elements
        depth += 1
        elements += 1
        if depth > _MAX_XML_DEPTH or elements > _MAX_XML_ELEMENTS:
            raise _XmlLimitExceeded

    def end_element(_name: str) -> None:
        nonlocal depth
        depth -= 1

    parser.StartElementHandler = start_element
    parser.EndElementHandler = end_element
    try:
        parser.Parse(payload, True)
    except _DtdRejected:
        raise FinancialNormalizationError(FinancialReasonCode.DTD_ENTITY_REJECTED) from None
    except _XmlLimitExceeded:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML) from None
    except (ExpatError, ValueError):
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML) from None


def _parse_xml_tree(
    payload: bytes,
) -> tuple[ElementTree.Element, dict[int, dict[str, str]]]:
    _preflight_xml(payload)
    namespace_stack: list[dict[str, str]] = [{}]
    pending_namespaces: list[tuple[str, str]] = []
    namespaces_by_element: dict[int, dict[str, str]] = {}
    root: ElementTree.Element | None = None
    try:
        for event, item in ElementTree.iterparse(
            io.BytesIO(payload), events=("start", "end", "start-ns")
        ):
            if event == "start-ns":
                prefix, namespace_uri = cast(tuple[str | None, str], item)
                pending_namespaces.append((prefix or "", namespace_uri))
            elif event == "start":
                element = item
                scope = dict(namespace_stack[-1])
                scope.update(pending_namespaces)
                pending_namespaces.clear()
                namespace_stack.append(scope)
                namespaces_by_element[id(element)] = scope
                if root is None:
                    root = element
            else:
                namespace_stack.pop()
    except (ElementTree.ParseError, ValueError, LookupError):
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML) from None
    if root is None:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    return root, namespaces_by_element


def _resolve_qname(value: str | None, namespaces: Mapping[str, str]) -> str:
    if value is None:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    lexical = value.strip()
    if not lexical or any(char.isspace() for char in lexical):
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    if lexical.count(":") > 1:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    if ":" in lexical:
        prefix, local_name = lexical.split(":", maxsplit=1)
        namespace_uri = namespaces.get(prefix)
        if namespace_uri is None:
            raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    else:
        local_name = lexical
        namespace_uri = namespaces.get("", "")
    if not local_name or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", local_name):
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    return _expanded_qname(namespace_uri, local_name)


def _parse_context(
    node: ElementTree.Element,
    namespaces_by_element: Mapping[int, dict[str, str]],
) -> SourceXbrlContext:
    context_id = node.attrib.get("id")
    entity = node.find(f"{{{XBRLI_NAMESPACE}}}entity")
    period = node.find(f"{{{XBRLI_NAMESPACE}}}period")
    if context_id is None or entity is None or period is None:
        raise FinancialNormalizationError(FinancialReasonCode.AMBIGUOUS_CONTEXT)
    identifiers = entity.findall(f"{{{XBRLI_NAMESPACE}}}identifier")
    if len(identifiers) != 1 or identifiers[0].text is None:
        raise FinancialNormalizationError(FinancialReasonCode.AMBIGUOUS_CONTEXT)
    entity_identifier = identifiers[0].text
    entity_scheme = identifiers[0].attrib.get("scheme")
    if not entity_identifier or not entity_scheme:
        raise FinancialNormalizationError(FinancialReasonCode.AMBIGUOUS_CONTEXT)

    instant_node = period.find(f"{{{XBRLI_NAMESPACE}}}instant")
    start_node = period.find(f"{{{XBRLI_NAMESPACE}}}startDate")
    end_node = period.find(f"{{{XBRLI_NAMESPACE}}}endDate")
    forever_node = period.find(f"{{{XBRLI_NAMESPACE}}}forever")
    if forever_node is not None:
        raise FinancialNormalizationError(FinancialReasonCode.PERIOD_INCOMPATIBLE)
    if instant_node is not None and start_node is None and end_node is None:
        if instant_node.text is None:
            raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
        period_kind = XbrlPeriodKind.INSTANT
        instant_date = _parse_date_lexical(instant_node.text)
        start_date = None
        end_date = None
    elif instant_node is None and start_node is not None and end_node is not None:
        if start_node.text is None or end_node.text is None:
            raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
        period_kind = XbrlPeriodKind.DURATION
        start_date = _parse_date_lexical(start_node.text)
        end_date = _parse_date_lexical(end_node.text)
        instant_date = None
        if start_date > end_date:
            raise FinancialNormalizationError(FinancialReasonCode.PERIOD_INCOMPATIBLE)
    else:
        raise FinancialNormalizationError(FinancialReasonCode.PERIOD_INCOMPATIBLE)

    dimensions: list[XbrlExplicitDimension] = []
    for location, parent in (
        ("segment", entity.find(f"{{{XBRLI_NAMESPACE}}}segment")),
        ("scenario", node.find(f"{{{XBRLI_NAMESPACE}}}scenario")),
    ):
        if parent is None:
            continue
        for dimension_node in parent.iter(f"{{{XBRLDI_NAMESPACE}}}explicitMember"):
            namespace_map = namespaces_by_element.get(id(dimension_node))
            if namespace_map is None:
                raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
            dimension_qname = _resolve_qname(dimension_node.attrib.get("dimension"), namespace_map)
            member_qname = _resolve_qname(dimension_node.text, namespace_map)
            dimension_namespace, dimension_local = _split_expanded_qname(dimension_qname)
            member_namespace, member_local = _split_expanded_qname(member_qname)
            dimensions.append(
                XbrlExplicitDimension(
                    dimension_namespace_uri=dimension_namespace,
                    dimension_local_name=dimension_local,
                    member_namespace_uri=member_namespace,
                    member_local_name=member_local,
                    location=cast(Literal["segment", "scenario"], location),
                )
            )
        if any(parent.iter(f"{{{XBRLDI_NAMESPACE}}}typedMember")):
            raise FinancialNormalizationError(FinancialReasonCode.UNSUPPORTED_FS_SCOPE)

    return SourceXbrlContext(
        context_id=context_id,
        entity_identifier=entity_identifier,
        entity_scheme=entity_scheme,
        period_kind=period_kind,
        start_date=start_date,
        end_date=end_date,
        instant_date=instant_date,
        explicit_dimensions=tuple(dimensions),
    )


def _parse_unit(
    node: ElementTree.Element,
    namespaces_by_element: Mapping[int, dict[str, str]],
) -> SourceXbrlUnit:
    unit_ref = node.attrib.get("id")
    if unit_ref is None:
        raise FinancialNormalizationError(FinancialReasonCode.UNIT_INCOMPATIBLE)
    divide = node.find(f"{{{XBRLI_NAMESPACE}}}divide")
    numerator_parent: ElementTree.Element | None
    denominator_parent: ElementTree.Element | None
    if divide is None:
        numerator_parent = node
        denominator_parent = None
    else:
        numerator_parent = divide.find(f"{{{XBRLI_NAMESPACE}}}unitNumerator")
        denominator_parent = divide.find(f"{{{XBRLI_NAMESPACE}}}unitDenominator")
        if numerator_parent is None or denominator_parent is None:
            raise FinancialNormalizationError(FinancialReasonCode.UNIT_INCOMPATIBLE)
    if numerator_parent is None:
        raise FinancialNormalizationError(FinancialReasonCode.UNIT_INCOMPATIBLE)
    numerator_nodes = numerator_parent.findall(f"{{{XBRLI_NAMESPACE}}}measure")
    denominator_nodes = (
        []
        if denominator_parent is None
        else denominator_parent.findall(f"{{{XBRLI_NAMESPACE}}}measure")
    )
    if not numerator_nodes or (denominator_parent is not None and not denominator_nodes):
        raise FinancialNormalizationError(FinancialReasonCode.UNIT_INCOMPATIBLE)

    def parse_measures(nodes: list[ElementTree.Element]) -> tuple[str, ...]:
        result: list[str] = []
        for measure in nodes:
            namespace_map = namespaces_by_element.get(id(measure))
            if namespace_map is None:
                raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
            result.append(_resolve_qname(measure.text, namespace_map))
        return tuple(result)

    numerator = parse_measures(numerator_nodes)
    denominator = parse_measures(denominator_nodes)
    currency: str | None = None
    if len(numerator) == 1 and not denominator:
        namespace_uri, local_name = _split_expanded_qname(numerator[0])
        if namespace_uri == ISO4217_NAMESPACE and _CURRENCY_CODE_RE.fullmatch(local_name):
            currency = local_name
    if currency is not None:
        unit_identity = f"currency:{currency}"
    else:
        unit_identity = "unit:" + canonical_sha256(
            {"numerator": sorted(numerator), "denominator": sorted(denominator)}
        )
    return SourceXbrlUnit(
        unit_ref=unit_ref,
        numerator_measures=numerator,
        denominator_measures=denominator,
        canonical_unit_identity=unit_identity,
        currency=currency,
    )


def _fact_nil_state(node: ElementTree.Element) -> bool:
    lexical = node.attrib.get(f"{{{XSI_NAMESPACE}}}nil", "false")
    if lexical in {"true", "1"}:
        return True
    if lexical in {"false", "0"}:
        return False
    raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)


def _decimal_value(lexical: str | None) -> Decimal | None:
    if lexical is None:
        return None
    if not _DECIMAL_LEXICAL_RE.fullmatch(lexical):
        return None
    try:
        result = Decimal(lexical)
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def _parse_fact(
    node: ElementTree.Element,
    *,
    ordinal: int,
    contexts: Mapping[str, SourceXbrlContext],
    units: Mapping[str, SourceXbrlUnit],
) -> SourceXbrlFact:
    context_ref = node.attrib.get("contextRef")
    if context_ref is None or context_ref not in contexts:
        raise FinancialNormalizationError(FinancialReasonCode.AMBIGUOUS_CONTEXT)
    source_expanded_qname = node.tag
    namespace_uri, local_name = _split_expanded_qname(source_expanded_qname)
    unit_ref = node.attrib.get("unitRef")
    unit = units.get(unit_ref) if unit_ref is not None else None
    raw_value = "".join(node.itertext()) if node is not None else ""
    is_nil = _fact_nil_state(node)
    exact_decimal_value = None if is_nil else _decimal_value(raw_value)
    decimals = node.attrib.get("decimals")
    if decimals is not None and not _DECIMALS_RE.fullmatch(decimals):
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    return SourceXbrlFact(
        source_expanded_qname=source_expanded_qname,
        namespace_uri=namespace_uri,
        local_name=local_name,
        context_ref=context_ref,
        context_semantic_signature=contexts[context_ref].semantic_signature,
        unit_ref=unit_ref,
        canonical_unit_identity=None if unit is None else unit.canonical_unit_identity,
        currency=None if unit is None else unit.currency,
        decimals=decimals,
        raw_numeric_lexical=None if is_nil else raw_value,
        exact_decimal_value=exact_decimal_value,
        is_nil=is_nil,
        source_occurrence_ordinal=ordinal,
    )


def _parse_instance_member(member_name: str, payload: bytes) -> SourceXbrlInstance | None:
    if len(payload) > ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    root, namespaces_by_element = _parse_xml_tree(payload)
    if root.tag != f"{{{XBRLI_NAMESPACE}}}xbrl":
        return None

    contexts_list = [
        _parse_context(node, namespaces_by_element)
        for node in root.findall(f"{{{XBRLI_NAMESPACE}}}context")
    ]
    contexts: dict[str, SourceXbrlContext] = {}
    for context in contexts_list:
        if context.context_id in contexts:
            raise FinancialNormalizationError(FinancialReasonCode.AMBIGUOUS_CONTEXT)
        contexts[context.context_id] = context

    units_list = [
        _parse_unit(node, namespaces_by_element)
        for node in root.findall(f"{{{XBRLI_NAMESPACE}}}unit")
    ]
    units: dict[str, SourceXbrlUnit] = {}
    for unit in units_list:
        if unit.unit_ref in units:
            raise FinancialNormalizationError(FinancialReasonCode.UNIT_INCOMPATIBLE)
        units[unit.unit_ref] = unit

    schema_refs: list[str] = []
    for schema_node in root.findall("{http://www.xbrl.org/2003/linkbase}schemaRef"):
        schema_ref = schema_node.attrib.get(f"{{{XLINK_NAMESPACE}}}href")
        if schema_ref is None:
            schema_ref = schema_node.text
        if schema_ref is None:
            raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
        schema_refs.append(schema_ref)

    facts: list[SourceXbrlFact] = []
    ordinal = 0
    for node in root.iter():
        if node is root or node.tag in {
            f"{{{XBRLI_NAMESPACE}}}context",
            f"{{{XBRLI_NAMESPACE}}}unit",
        }:
            continue
        if "contextRef" not in node.attrib or any(isinstance(child.tag, str) for child in node):
            continue
        ordinal += 1
        facts.append(_parse_fact(node, ordinal=ordinal, contexts=contexts, units=units))

    return SourceXbrlInstance(
        member_name=member_name,
        instance_sha256=sha256_bytes(payload),
        schema_refs=tuple(schema_refs),
        contexts=tuple(contexts_list),
        units=tuple(units_list),
        facts=tuple(facts),
    )


def extract_xbrl_instance(payload: bytes) -> SourceXbrlInstance:
    """Extract exactly one safe xbrli:xbrl instance from bounded P2-07 ZIP bytes."""

    if not isinstance(payload, bytes):
        raise TypeError("payload must be bytes")
    if len(payload) > CONTENT_MAX_RESPONSE_BYTES:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    archive_reason = _archive_safety_reason(payload)
    if archive_reason in {"ZIP_MEMBER_SIZE_LIMIT", "ZIP_TOTAL_SIZE_LIMIT"}:
        raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
    if archive_reason is not None:
        raise FinancialNormalizationError(FinancialReasonCode.NON_XBRL_CONTENT)
    instances: list[SourceXbrlInstance] = []
    try:
        with zipfile.ZipFile(io.BytesIO(payload), mode="r") as archive:
            members = archive.infolist()
            if len(members) > ZIP_MAX_MEMBERS:
                raise FinancialNormalizationError(FinancialReasonCode.NON_XBRL_CONTENT)
            total_read = 0
            for member in members:
                if member.is_dir():
                    continue
                if member.file_size > ZIP_MAX_MEMBER_UNCOMPRESSED_BYTES:
                    raise FinancialNormalizationError(FinancialReasonCode.INVALID_XBRL_XML)
                data = archive.read(member)
                total_read += len(data)
                if total_read > ZIP_MAX_TOTAL_UNCOMPRESSED_BYTES:
                    raise FinancialNormalizationError(FinancialReasonCode.NON_XBRL_CONTENT)
                xml_candidate = (
                    member.filename.casefold().endswith((".xml", ".xbrl", ".xsd"))
                    or data.lstrip().startswith(b"<")
                    or data.startswith(b"\xef\xbb\xbf")
                )
                if not xml_candidate:
                    continue
                instance = _parse_instance_member(member.filename, data)
                if instance is not None:
                    instances.append(instance)
                    if len(instances) > 1:
                        raise FinancialNormalizationError(
                            FinancialReasonCode.MULTIPLE_XBRL_INSTANCES
                        )
    except FinancialNormalizationError:
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, ValueError):
        raise FinancialNormalizationError(FinancialReasonCode.NON_XBRL_CONTENT) from None
    if len(instances) == 1:
        return instances[0]
    # Well-formed non-instance XML and archives with no XML both fail closed.
    raise FinancialNormalizationError(FinancialReasonCode.NON_XBRL_CONTENT)


def _map_fact(fact: SourceXbrlFact) -> CanonicalFinancialConcept | None:
    if fact.namespace_uri == IFRS_FULL_NAMESPACE:
        mapped = _IFRS_CONCEPTS.get(fact.local_name)
        if mapped is not None:
            return CanonicalFinancialConcept(mapped)
    if (
        fact.namespace_uri in _DART_OPERATING_INCOME_NAMESPACES
        and fact.local_name == "OperatingIncomeLoss"
    ):
        return CanonicalFinancialConcept.OPERATING_INCOME_LOSS
    if fact.local_name in _TARGET_LOCAL_NAMES:
        raise FinancialNormalizationError(FinancialReasonCode.TAXONOMY_DRIFT_UNRESOLVED)
    return None


def _is_cfs_context(context: SourceXbrlContext) -> bool:
    if len(context.explicit_dimensions) != 1:
        return False
    dimension = context.explicit_dimensions[0]
    return (
        dimension.dimension_namespace_uri == IFRS_FULL_NAMESPACE
        and dimension.dimension_local_name == CONSOLIDATED_AXIS
        and dimension.member_namespace_uri == IFRS_FULL_NAMESPACE
        and dimension.member_local_name == CONSOLIDATED_MEMBER
        and dimension.location == "segment"
    )


def _period_content(context: SourceXbrlContext) -> tuple[object, ...]:
    dimensions = tuple(
        sorted(
            (
                item.dimension_expanded_qname,
                item.member_expanded_qname,
                item.location,
            )
            for item in context.explicit_dimensions
        )
    )
    semantic_prefix: tuple[object, ...] = (
        context.entity_identifier,
        context.entity_scheme,
        dimensions,
    )
    if context.period_kind is XbrlPeriodKind.INSTANT:
        instant = context.instant_date
        assert instant is not None
        return (*semantic_prefix, "INSTANT", instant.month, instant.day)
    start = context.start_date
    end = context.end_date
    assert start is not None and end is not None
    return (*semantic_prefix, "DURATION", start.month, start.day, end.month, end.day)


def _period_end(context: SourceXbrlContext) -> date:
    end = (
        context.instant_date if context.period_kind is XbrlPeriodKind.INSTANT else context.end_date
    )
    assert end is not None
    return end


def _comparative_ordinals(occurrences: tuple[_MappedOccurrence, ...]) -> frozenset[int]:
    groups: dict[CanonicalFinancialConcept, list[_MappedOccurrence]] = defaultdict(list)
    for occurrence in occurrences:
        groups[occurrence.concept].append(occurrence)
    comparative: set[int] = set()
    for facts in groups.values():
        for candidate in facts:
            candidate_end = _period_end(candidate.context)
            if any(
                _period_content(other.context) == _period_content(candidate.context)
                and other.fact.canonical_unit_identity == candidate.fact.canonical_unit_identity
                and other.fact.currency == candidate.fact.currency
                and _period_end(other.context) > candidate_end
                for other in facts
            ):
                comparative.add(candidate.fact.source_occurrence_ordinal)
    return frozenset(comparative)


def _report_type(reprt_code: str) -> FinancialReportType:
    report_types = {
        "11013": FinancialReportType.Q1,
        "11012": FinancialReportType.H1,
        "11014": FinancialReportType.Q3,
        "11011": FinancialReportType.ANNUAL,
    }
    try:
        return report_types[reprt_code]
    except KeyError:
        raise FinancialNormalizationError(FinancialReasonCode.UNSUPPORTED_REPORT_CODE) from None


def _market_for_receipt(receipt: OpenDartReceipt) -> FinancialMarket:
    if receipt.corp_cls == "Y":
        return FinancialMarket.KOSPI
    if receipt.corp_cls == "K":
        return FinancialMarket.KOSDAQ
    raise FinancialNormalizationError(FinancialReasonCode.UNSUPPORTED_MARKET)


def _context_semantics(context: SourceXbrlContext) -> FinancialContextSemantics:
    return FinancialContextSemantics(
        entity_identifier=context.entity_identifier,
        entity_scheme=context.entity_scheme,
        period_kind=context.period_kind,
        start_date=context.start_date,
        end_date=context.end_date,
        instant_date=context.instant_date,
        explicit_dimensions=context.explicit_dimensions,
    )


def _source_lineage(
    authority: OpenDartFinancialAuthority, instance: SourceXbrlInstance
) -> FinancialSourceLineage:
    discovery_capture = authority.discovery_capture
    content_capture = authority.content_subject.capture
    return FinancialSourceLineage(
        discovery_capture_id=discovery_capture.capture_id,
        discovery_run_id=discovery_capture.run.run_id,
        discovery_request_sha256=discovery_capture.request_sha256,
        discovery_validation_token=authority.discovery_validation.evaluation_token,
        discovery_validation_rule_set_fingerprint=authority.discovery_validation.rule_set_fingerprint,
        content_capture_id=content_capture.capture_id,
        content_run_id=content_capture.run.run_id,
        content_request_sha256=content_capture.request_sha256,
        content_sha256=content_capture.artifact.content_sha256,
        content_length=content_capture.artifact.content_length,
        content_fetched_at=content_capture.fetched_at,
        content_validation_token=authority.content_validation.evaluation_token,
        content_validation_rule_set_fingerprint=authority.content_validation.rule_set_fingerprint,
        xbrl_instance_member=instance.member_name,
        xbrl_instance_sha256=instance.instance_sha256,
    )


def _semantic_key(fact: DirectFinancialFact) -> tuple[object, ...]:
    return (
        fact.corp_code,
        fact.reprt_code,
        fact.fs_scope,
        fact.canonical_concept.value,
        fact.context_semantic_signature,
        fact.canonical_unit_identity,
        fact.currency,
    )


def _source_bound_fact_content(fact: DirectFinancialFact) -> dict[str, object]:
    return {
        "corp_code": fact.corp_code,
        "corp_cls": fact.corp_cls,
        "market": fact.market,
        "rcept_no": fact.rcept_no,
        "reprt_code": fact.reprt_code,
        "report_type": fact.report_type,
        "fs_scope": fact.fs_scope,
        "canonical_concept": fact.canonical_concept,
        "source_expanded_qname": fact.source_expanded_qname,
        "source_namespace_uri": fact.source_namespace_uri,
        "source_local_name": fact.source_local_name,
        "schema_refs": fact.schema_refs,
        "context_ref": fact.context_ref,
        "context_semantic_signature": fact.context_semantic_signature,
        "context": fact.context,
        "unit_ref": fact.unit_ref,
        "canonical_unit_identity": fact.canonical_unit_identity,
        "currency": fact.currency,
        "raw_numeric_lexical": fact.raw_numeric_lexical,
        "value": fact.value,
        "decimals": fact.decimals,
        "source_occurrence_ordinal": fact.source_occurrence_ordinal,
        "mapping_version": fact.mapping_version,
        "normalization_version": fact.normalization_version,
    }


def _financial_semantic_fact_content(fact: DirectFinancialFact) -> dict[str, object]:
    return {
        "corp_code": fact.corp_code,
        "reprt_code": fact.reprt_code,
        "report_type": fact.report_type,
        "fs_scope": fact.fs_scope,
        "canonical_concept": fact.canonical_concept,
        "context": fact.context,
        "canonical_unit_identity": fact.canonical_unit_identity,
        "currency": fact.currency,
        "value": fact.value,
        "mapping_version": fact.mapping_version,
        "normalization_version": fact.normalization_version,
    }


def _normalize_authority(
    authority: OpenDartFinancialAuthority,
) -> FinancialNormalizationResult:
    if not isinstance(authority, OpenDartFinancialAuthority):
        raise TypeError("authority must be reloaded from P2-07 identifiers")
    receipt = authority.receipt
    discovery_capture = authority.discovery_capture
    content_capture = authority.content_subject.capture
    discovery_parameters = {
        item.name: item.value for item in authority.discovery_request.parameters
    }
    if (
        discovery_capture.resource.source_key != OPENDART_SOURCE_KEY
        or discovery_capture.resource.resource_key
        != OpenDartResourceKey.DISCLOSURE_RECEIPT_SEARCH.value
        or discovery_capture.request_sha256 != canonical_sha256(authority.discovery_request)
        or discovery_parameters.get("corp_code") != receipt.corp_code
    ):
        raise FinancialNormalizationError(FinancialReasonCode.NON_XBRL_CONTENT)
    if content_capture.resource.source_key != OPENDART_SOURCE_KEY:
        raise FinancialNormalizationError(FinancialReasonCode.NON_XBRL_CONTENT)
    expected_content_request = opendart_content_request_identity(
        rcept_no=receipt.rcept_no,
        content_kind=OpenDartContentKind.FINANCIAL_XBRL,
        reprt_code=authority.reprt_code,
    )
    if (
        authority.content_request != expected_content_request
        or content_capture.resource.resource_key != OpenDartResourceKey.RECEIPT_FINANCIAL_XBRL.value
        or content_capture.request_sha256 != canonical_sha256(expected_content_request)
        or authority.content_validation.capture_id != content_capture.capture_id
        or authority.content_validation.artifact != content_capture.artifact
        or authority.content_validation.aggregate_disposition.value != "VALID"
        or authority.discovery_validation.capture_id != discovery_capture.capture_id
        or authority.discovery_validation.artifact != discovery_capture.artifact
        or authority.discovery_validation.aggregate_disposition.value != "VALID"
        or discovery_capture.run.run_id == content_capture.run.run_id
    ):
        raise FinancialNormalizationError(FinancialReasonCode.NON_XBRL_CONTENT)

    instance = extract_xbrl_instance(authority.content_subject.payload)
    report_type = _report_type(authority.reprt_code)
    market = _market_for_receipt(receipt)
    contexts = {item.context_id: item for item in instance.contexts}
    units = {item.unit_ref: item for item in instance.units}
    occurrences: list[_MappedOccurrence] = []
    exclusions: list[ExcludedFinancialFact] = []
    saw_mapped_fact = False
    saw_supported_cfs = False

    for fact in instance.facts:
        concept = _map_fact(fact)
        if concept is None:
            continue
        saw_mapped_fact = True
        context = contexts.get(fact.context_ref)
        if context is None:
            raise FinancialNormalizationError(FinancialReasonCode.AMBIGUOUS_CONTEXT)
        if not _is_cfs_context(context):
            exclusions.append(
                ExcludedFinancialFact(
                    source_expanded_qname=fact.source_expanded_qname,
                    canonical_concept=concept,
                    context_semantic_signature=fact.context_semantic_signature,
                    source_occurrence_ordinal=fact.source_occurrence_ordinal,
                    reason_code=FinancialReasonCode.UNSUPPORTED_FS_SCOPE,
                )
            )
            continue
        saw_supported_cfs = True
        required_period = (
            XbrlPeriodKind.INSTANT
            if concept.value in _BALANCE_CONCEPTS
            else XbrlPeriodKind.DURATION
        )
        if context.period_kind is not required_period:
            raise FinancialNormalizationError(FinancialReasonCode.PERIOD_INCOMPATIBLE)
        unit = units.get(fact.unit_ref) if fact.unit_ref is not None else None
        occurrences.append(
            _MappedOccurrence(fact=fact, concept=concept, context=context, unit=unit)
        )

    comparative_ordinals = _comparative_ordinals(tuple(occurrences))
    normalized: list[DirectFinancialFact] = []
    seen_semantic_keys: set[tuple[object, ...]] = set()
    source_lineage: FinancialSourceLineage | None = None

    for occurrence in occurrences:
        source_fact = occurrence.fact
        if source_fact.source_occurrence_ordinal in comparative_ordinals:
            reason = FinancialReasonCode.COMPARATIVE_FACT_EXCLUDED
        elif source_fact.is_nil:
            reason = FinancialReasonCode.NIL_FACT
        elif source_fact.exact_decimal_value is None:
            reason = FinancialReasonCode.NON_NUMERIC_FACT
        else:
            reason = None
        if reason is not None:
            exclusions.append(
                ExcludedFinancialFact(
                    source_expanded_qname=source_fact.source_expanded_qname,
                    canonical_concept=occurrence.concept,
                    context_semantic_signature=source_fact.context_semantic_signature,
                    source_occurrence_ordinal=source_fact.source_occurrence_ordinal,
                    reason_code=reason,
                )
            )
            continue
        unit = occurrence.unit
        if unit is None or source_fact.unit_ref is None:
            raise FinancialNormalizationError(FinancialReasonCode.UNIT_INCOMPATIBLE)
        if unit.currency is None:
            raise FinancialNormalizationError(FinancialReasonCode.UNIT_INCOMPATIBLE)
        if unit.currency != "KRW":
            raise FinancialNormalizationError(FinancialReasonCode.UNSUPPORTED_CURRENCY)
        exact_value = source_fact.exact_decimal_value
        assert exact_value is not None
        if source_lineage is None:
            source_lineage = _source_lineage(authority, instance)
        direct_fact = DirectFinancialFact(
            corp_code=receipt.corp_code,
            corp_cls=receipt.corp_cls,
            market=market,
            rcept_no=receipt.rcept_no,
            content_capture_id=authority.content_subject.capture.capture_id,
            reprt_code=authority.reprt_code,
            report_type=report_type,
            canonical_concept=occurrence.concept,
            source_expanded_qname=source_fact.source_expanded_qname,
            source_namespace_uri=source_fact.namespace_uri,
            source_local_name=source_fact.local_name,
            schema_refs=instance.schema_refs,
            context_ref=source_fact.context_ref,
            context_semantic_signature=source_fact.context_semantic_signature,
            context=_context_semantics(occurrence.context),
            unit_ref=source_fact.unit_ref,
            canonical_unit_identity=unit.canonical_unit_identity,
            currency="KRW",
            raw_numeric_lexical=source_fact.raw_numeric_lexical or "",
            value=exact_value,
            decimals=source_fact.decimals,
            source_occurrence_ordinal=source_fact.source_occurrence_ordinal,
            source_lineage=source_lineage,
        )
        semantic_key = _semantic_key(direct_fact)
        if semantic_key in seen_semantic_keys:
            raise FinancialNormalizationError(FinancialReasonCode.DUPLICATE_SEMANTIC_FACT)
        seen_semantic_keys.add(semantic_key)
        normalized.append(direct_fact)

    if saw_mapped_fact and not saw_supported_cfs:
        raise FinancialNormalizationError(FinancialReasonCode.UNSUPPORTED_FS_SCOPE)
    if source_lineage is None:
        source_lineage = _source_lineage(authority, instance)
    normalized.sort(
        key=lambda fact: (
            fact.canonical_concept.value,
            fact.context_semantic_signature,
            fact.source_expanded_qname,
            fact.source_occurrence_ordinal,
        )
    )
    exclusions.sort(key=lambda fact: fact.source_occurrence_ordinal)
    return FinancialNormalizationResult(
        corp_code=receipt.corp_code,
        corp_cls=receipt.corp_cls,
        market=market,
        rcept_no=receipt.rcept_no,
        content_capture_id=authority.content_subject.capture.capture_id,
        reprt_code=authority.reprt_code,
        report_type=report_type,
        source_lineage=source_lineage,
        facts=tuple(normalized),
        excluded_facts=tuple(exclusions),
    )


def normalize_opendart_financial_capture(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    discovery_capture_id: UUID,
    discovery_corp_code: str,
    discovery_bgn_de: date,
    discovery_end_de: date,
    discovery_pblntf_detail_ty: str,
    discovery_evaluation_token: UUID,
    rcept_no: str,
    reprt_code: str,
    content_capture_id: UUID,
    content_evaluation_token: UUID,
) -> FinancialNormalizationResult:
    """Normalize only a receipt/content pair reloaded through P2-07 authority."""

    authority = read_opendart_financial_authority(
        engine=engine,
        store=store,
        discovery_capture_id=discovery_capture_id,
        discovery_corp_code=discovery_corp_code,
        discovery_bgn_de=discovery_bgn_de,
        discovery_end_de=discovery_end_de,
        discovery_pblntf_detail_ty=discovery_pblntf_detail_ty,
        discovery_evaluation_token=discovery_evaluation_token,
        rcept_no=rcept_no,
        reprt_code=reprt_code,
        content_capture_id=content_capture_id,
        content_evaluation_token=content_evaluation_token,
    )
    return _normalize_authority(authority)


__all__ = [
    "CanonicalFinancialConcept",
    "DirectFinancialFact",
    "ExcludedFinancialFact",
    "FinancialContextSemantics",
    "FinancialMarket",
    "FinancialNormalizationError",
    "FinancialNormalizationResult",
    "FinancialReasonCode",
    "FinancialReportType",
    "FinancialSourceLineage",
    "IFRS_FULL_NAMESPACE",
    "MAPPING_VERSION",
    "NORMALIZATION_VERSION",
    "SourceXbrlContext",
    "SourceXbrlFact",
    "SourceXbrlInstance",
    "SourceXbrlUnit",
    "XbrlExplicitDimension",
    "XbrlPeriodKind",
    "extract_xbrl_instance",
    "normalize_opendart_financial_capture",
]
