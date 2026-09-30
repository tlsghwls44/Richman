"""Canonical authority, child integrity, and current-rights verification."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, RootModel, ValidationError
from sqlalchemy import case, func, select
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.orm import Session

from core.market_data.backtesting import BacktestDefinition, BacktestResult, RankingSnapshotRef
from core.market_data.canonical import (
    canonical_json_bytes,
    canonical_sha256,
    decode_canonical_json_bytes,
)
from core.market_data.persistence import backtest_fills, backtest_runs, backtest_steps
from core.read_models.backtest_contracts import (
    _SHA256,
    MAX_BACKTEST_STEPS,
    MAX_BACKTEST_TOTAL_FILLS,
    MAX_CANONICAL_RESULT_BYTES,
    BacktestHistoryItem,
    BacktestReadLimitError,
)
from core.read_models.research import get_ranking_detail
from core.read_models.research_common import (
    ResearchIntegrityError as _ResearchIntegrityError,
)
from core.read_models.research_common import ResearchNotFound as _ResearchNotFound
from core.read_models.research_common import (
    SignedExactRationalValue,
    _as_bytes,
    _now,
    _require_sha,
    _rows,
)
from core.read_models.rights import datasets_displayable

_MAX_READ_CHILD_BYTES = MAX_CANONICAL_RESULT_BYTES * 2
_MAX_RANKING_REFERENCES = MAX_BACKTEST_STEPS + 1


class _VerifiedPublication:
    def __init__(self, row: RowMapping, result: BacktestResult) -> None:
        self.row = row
        self.result = result


def _signed(value: object) -> SignedExactRationalValue:
    numerator = getattr(value, "numerator", None)
    denominator = getattr(value, "denominator", None)
    if type(numerator) is not int or type(denominator) is not int or denominator <= 0:
        raise _ResearchIntegrityError("Backtest rational is malformed")
    return SignedExactRationalValue(numerator=str(numerator), denominator=str(denominator))


def _same(actual: object, expected: object) -> bool:
    if isinstance(actual, memoryview):
        actual = actual.tobytes()
    if isinstance(expected, memoryview):
        expected = expected.tobytes()
    return actual == expected


def _canonical_model(payload: bytes, model_type: type[BaseModel]) -> BaseModel:
    try:
        decoded = decode_canonical_json_bytes(
            payload,
            max_bytes=MAX_CANONICAL_RESULT_BYTES,
            max_nodes=3_000_000,
        )
        model = model_type.model_validate(decoded, strict=False)
        if canonical_json_bytes(model) != payload:
            raise ValueError("canonical payload did not round-trip")
    except (ValidationError, TypeError, ValueError, RecursionError) as exc:
        raise _ResearchIntegrityError("persisted Backtest canonical authority is invalid") from exc
    return model


def _canonical_result(payload: bytes) -> BacktestResult:
    try:
        decoded = decode_canonical_json_bytes(
            payload,
            max_bytes=MAX_CANONICAL_RESULT_BYTES,
            max_nodes=3_000_000,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise _ResearchIntegrityError("persisted Backtest canonical result is invalid") from exc
    if not isinstance(decoded, dict):
        raise _ResearchIntegrityError("persisted Backtest canonical result is not an object")
    steps = decoded.get("steps")
    ranking_sequence = decoded.get("ranking_sequence")
    if not isinstance(steps, list) or not isinstance(ranking_sequence, list):
        raise _ResearchIntegrityError("persisted Backtest child collections are malformed")
    if len(steps) > MAX_BACKTEST_STEPS or len(ranking_sequence) > _MAX_RANKING_REFERENCES:
        raise BacktestReadLimitError("Backtest step or Ranking count exceeds the read bound")
    fill_count = 0
    for step in steps:
        if not isinstance(step, dict):
            raise _ResearchIntegrityError("persisted Backtest fill collection is malformed")
        fills = step.get("fills")
        if not isinstance(fills, list):
            raise _ResearchIntegrityError("persisted Backtest fill collection is malformed")
        fill_count += len(fills)
        if fill_count > MAX_BACKTEST_TOTAL_FILLS:
            raise BacktestReadLimitError("Backtest fill count exceeds the read bound")
    try:
        result = BacktestResult.model_validate(decoded, strict=False)
        if canonical_json_bytes(result) != payload:
            raise ValueError("Backtest result bytes are not canonical")
    except (ValidationError, TypeError, ValueError, RecursionError) as exc:
        raise _ResearchIntegrityError(
            "persisted Backtest canonical result failed validation"
        ) from exc
    return result


def _limited_bytes(column: Any, *, label: str) -> tuple[Any, Any]:
    size = func.length(column)
    payload = case((size <= MAX_CANONICAL_RESULT_BYTES, column), else_=None).label(label)
    return size.label(f"{label}_size"), payload


def _checked_blob(row: RowMapping, name: str) -> bytes:
    size = row[f"{name}_size"]
    if type(size) is not int or size < 1:
        raise _ResearchIntegrityError("persisted Backtest canonical byte length is invalid")
    if size > MAX_CANONICAL_RESULT_BYTES:
        raise BacktestReadLimitError("Backtest canonical authority exceeds the read bound")
    payload = _as_bytes(row[name])
    if len(payload) != size:
        raise _ResearchIntegrityError("persisted Backtest canonical byte length changed")
    return payload


def _select_published_row(session: Session, result_sha256: str) -> RowMapping:
    if not _SHA256.fullmatch(result_sha256):
        raise ValueError("Backtest SHA must be lowercase SHA-256 hex")
    result_size, result_bytes = _limited_bytes(
        backtest_runs.c.canonical_result,
        label="canonical_result",
    )
    definition_size, definition_bytes = _limited_bytes(
        backtest_runs.c.canonical_definition,
        label="canonical_definition",
    )
    sequence_size, sequence_bytes = _limited_bytes(
        backtest_runs.c.canonical_ranking_sequence,
        label="canonical_ranking_sequence",
    )
    statement = select(
        backtest_runs.c.backtest_result_sha256,
        backtest_runs.c.backtest_id,
        backtest_runs.c.backtest_version,
        backtest_runs.c.definition_sha256,
        definition_size,
        definition_bytes,
        backtest_runs.c.ranking_sequence_sha256,
        sequence_size,
        sequence_bytes,
        backtest_runs.c.result_grade,
        backtest_runs.c.step_count,
        result_size,
        result_bytes,
        backtest_runs.c.overall_metrics_sha256,
        backtest_runs.c.is_metrics_sha256,
        backtest_runs.c.oos_metrics_sha256,
        backtest_runs.c.publication_state,
        backtest_runs.c.published_at,
    ).where(
        backtest_runs.c.backtest_result_sha256 == result_sha256,
        backtest_runs.c.publication_state == "PUBLISHED",
    )
    row = session.execute(statement).mappings().one_or_none()
    if row is None:
        raise _ResearchNotFound
    return row


def _validate_publication_metadata(row: RowMapping, result: BacktestResult) -> None:
    if row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise _ResearchNotFound
    published_at = row["published_at"]
    if not isinstance(published_at, datetime) or published_at.tzinfo is None:
        raise _ResearchIntegrityError("Backtest publication timestamp is invalid")
    if (
        row["backtest_result_sha256"] != result.backtest_result_sha256
        or row["backtest_id"] != result.definition.backtest_id
        or row["backtest_version"] != result.definition.backtest_version
        or row["definition_sha256"] != result.definition_sha256
        or row["result_grade"] != result.result_grade
        or row["step_count"] != len(result.steps)
    ):
        raise _ResearchIntegrityError("Backtest publication metadata differs from canonical result")
    _require_sha(row["backtest_result_sha256"])
    _require_sha(row["definition_sha256"])
    _require_sha(row["ranking_sequence_sha256"])


def _dataset_keys_from_rankings(
    session: Session,
    ranking_sequence: tuple[RankingSnapshotRef, ...],
) -> list[tuple[str, str]]:
    ranking_keys: list[tuple[str, str]] = []
    for reference in ranking_sequence:
        try:
            ranking = get_ranking_detail(session, reference.ranking_snapshot_sha256)
        except _ResearchNotFound:
            raise
        if ranking.as_of_date != reference.as_of_date:
            raise _ResearchIntegrityError("Backtest Ranking date differs from exact lineage")
        ranking_keys.extend(
            (
                (ranking.dataset_id, ranking.dataset_version),
                (ranking.factor_dataset_id, ranking.factor_dataset_version),
                (ranking.universe_dataset_id, ranking.universe_dataset_version),
            )
        )
    return ranking_keys


def _execution_dataset_keys(
    session: Session,
    result_sha256: str,
    step_count: int,
) -> list[tuple[str, str]]:
    if type(step_count) is not int or step_count < 1:
        raise _ResearchIntegrityError("Backtest execution step count is invalid")
    if step_count > MAX_BACKTEST_STEPS:
        raise BacktestReadLimitError("Backtest step count exceeds the read bound")
    statement = (
        select(
            backtest_steps.c.execution_dataset_id,
            backtest_steps.c.execution_dataset_version,
        )
        .where(backtest_steps.c.backtest_result_sha256 == result_sha256)
        .distinct()
        .order_by(
            backtest_steps.c.execution_dataset_id,
            backtest_steps.c.execution_dataset_version,
        )
        .limit(step_count + 1)
    )
    rows = _rows(session, statement)
    if not rows:
        raise _ResearchIntegrityError("Backtest execution dataset identities are missing")
    if len(rows) > step_count:
        raise _ResearchIntegrityError("Backtest execution dataset count exceeds step count")
    keys = [
        (str(row["execution_dataset_id"]), str(row["execution_dataset_version"])) for row in rows
    ]
    if any(not dataset_id or not version for dataset_id, version in keys):
        raise _ResearchIntegrityError("Backtest execution dataset identity is malformed")
    return keys


def _require_current_rights(
    session: Session,
    result: BacktestResult,
    *,
    include_execution_sources: bool,
) -> None:
    ranking_keys = _dataset_keys_from_rankings(session, result.ranking_sequence)
    execution_keys: list[tuple[str, str]] = []
    if include_execution_sources:
        execution_keys = _execution_dataset_keys(
            session,
            result.backtest_result_sha256,
            len(result.steps),
        )
    if not datasets_displayable(
        session,
        (*ranking_keys, *execution_keys),
        at=datetime.now(UTC),
    ):
        raise _ResearchNotFound


def _verify_persisted_children(
    session: Session,
    result: BacktestResult,
) -> None:
    result_sha256 = result.backtest_result_sha256
    counts = (
        session.execute(
            select(
                func.count(backtest_steps.c.step_index).label("step_count"),
                func.coalesce(func.sum(func.length(backtest_steps.c.canonical_step)), 0).label(
                    "step_bytes"
                ),
            ).where(backtest_steps.c.backtest_result_sha256 == result_sha256)
        )
        .mappings()
        .one()
    )
    persisted_step_count = counts["step_count"]
    if type(persisted_step_count) is not int:
        raise _ResearchIntegrityError("Backtest persisted step count is invalid")
    if persisted_step_count > MAX_BACKTEST_STEPS:
        raise BacktestReadLimitError("Backtest step count exceeds the read bound")
    if persisted_step_count != len(result.steps) or persisted_step_count < 2:
        raise _ResearchIntegrityError("Backtest persisted step count differs from canonical result")

    fill_counts = (
        session.execute(
            select(
                func.count(backtest_fills.c.short_code).label("fill_count"),
                func.coalesce(func.sum(func.length(backtest_fills.c.canonical_fill)), 0).label(
                    "fill_bytes"
                ),
            ).where(backtest_fills.c.backtest_result_sha256 == result_sha256)
        )
        .mappings()
        .one()
    )
    persisted_fill_count = fill_counts["fill_count"]
    if type(persisted_fill_count) is not int:
        raise _ResearchIntegrityError("Backtest persisted fill count is invalid")
    if persisted_fill_count > MAX_BACKTEST_TOTAL_FILLS:
        raise BacktestReadLimitError("Backtest fill count exceeds the read bound")
    expected_fill_count = sum(len(step.fills) for step in result.steps)
    if persisted_fill_count != expected_fill_count or persisted_fill_count == 0:
        raise _ResearchIntegrityError("Backtest persisted fill count differs from canonical result")
    child_bytes = counts["step_bytes"] + fill_counts["fill_bytes"]
    if type(child_bytes) is not int or child_bytes > _MAX_READ_CHILD_BYTES:
        raise BacktestReadLimitError("Backtest persisted child bytes exceed the read bound")

    step_rows = _rows(
        session,
        select(backtest_steps)
        .where(backtest_steps.c.backtest_result_sha256 == result_sha256)
        .order_by(backtest_steps.c.step_index.asc()),
    )
    expected_steps = [_step_persistence_values(result, step) for step in result.steps]
    if len(step_rows) != len(expected_steps):
        raise _ResearchIntegrityError("Backtest ordered steps are incomplete")
    for row, expected in zip(step_rows, expected_steps, strict=True):
        if any(not _same(row[key], value) for key, value in expected.items()):
            raise _ResearchIntegrityError("Persisted Backtest step failed canonical verification")

    fill_rows = _rows(
        session,
        select(backtest_fills)
        .where(backtest_fills.c.backtest_result_sha256 == result_sha256)
        .order_by(
            backtest_fills.c.step_index.asc(),
            backtest_fills.c.market.asc(),
            backtest_fills.c.short_code.asc(),
        ),
    )
    expected_fills = [
        _fill_persistence_values(result, step, fill) for step in result.steps for fill in step.fills
    ]
    if len(fill_rows) != len(expected_fills):
        raise _ResearchIntegrityError("Backtest ordered fills are incomplete")
    for row, expected in zip(fill_rows, expected_fills, strict=True):
        if any(not _same(row[key], value) for key, value in expected.items()):
            raise _ResearchIntegrityError("Persisted Backtest fill failed canonical verification")


def _step_persistence_values(result: BacktestResult, step: Any) -> dict[str, object]:
    return {
        "backtest_result_sha256": result.backtest_result_sha256,
        "step_index": step.step_index,
        "signal_ranking_snapshot_sha256": step.signal_ranking_snapshot_sha256,
        "signal_date": step.signal_date,
        "execution_ranking_snapshot_sha256": step.execution_ranking_snapshot_sha256,
        "execution_date": step.execution_date,
        "split": step.split.value,
        "execution_research_run_id": step.execution_research_run_id,
        "execution_input_pin_sha256": step.execution_input_pin_sha256,
        "execution_dataset_id": step.execution_dataset.dataset.dataset_id,
        "execution_dataset_version": step.execution_dataset.dataset.dataset_version,
        "execution_manifest_sha256": step.execution_dataset.manifest_sha256,
        "execution_materialization_sha256": step.execution_materialization_sha256,
        "selected_count": len(step.targets),
        "fill_count": len(step.fills),
        "gross_numerator": str(step.gross_return.numerator),
        "gross_denominator": str(step.gross_return.denominator),
        "cost_numerator": str(step.cost.numerator),
        "cost_denominator": str(step.cost.denominator),
        "net_numerator": str(step.net_return.numerator),
        "net_denominator": str(step.net_return.denominator),
        "equity_before_numerator": str(step.equity_before.numerator),
        "equity_before_denominator": str(step.equity_before.denominator),
        "equity_after_numerator": str(step.equity_after.numerator),
        "equity_after_denominator": str(step.equity_after.denominator),
        "cumulative_numerator": str(step.cumulative_return.numerator),
        "cumulative_denominator": str(step.cumulative_return.denominator),
        "peak_numerator": str(step.peak_equity.numerator),
        "peak_denominator": str(step.peak_equity.denominator),
        "drawdown_numerator": str(step.drawdown.numerator),
        "drawdown_denominator": str(step.drawdown.denominator),
        "step_sha256": step.step_sha256,
        "canonical_step": canonical_json_bytes(step),
    }


def _fill_persistence_values(result: BacktestResult, step: Any, fill: Any) -> dict[str, object]:
    return {
        "backtest_result_sha256": result.backtest_result_sha256,
        "step_index": step.step_index,
        "signal_ranking_snapshot_sha256": step.signal_ranking_snapshot_sha256,
        "market": fill.market.value,
        "short_code": fill.short_code,
        "signal_rank": fill.order_intent.target.signal_rank,
        "target_weight_numerator": str(fill.order_intent.target.target_weight.numerator),
        "target_weight_denominator": str(fill.order_intent.target.target_weight.denominator),
        "entry_open": str(fill.entry_open),
        "exit_close": str(fill.exit_close),
        "entry_cost_bps": str(fill.entry_cost_bps),
        "exit_cost_bps": str(fill.exit_cost_bps),
        "price_evidence_sha256": fill.price_evidence_sha256,
        "gross_numerator": str(fill.gross_contribution.numerator),
        "gross_denominator": str(fill.gross_contribution.denominator),
        "cost_numerator": str(fill.cost_contribution.numerator),
        "cost_denominator": str(fill.cost_contribution.denominator),
        "net_numerator": str(fill.net_contribution.numerator),
        "net_denominator": str(fill.net_contribution.denominator),
        "fill_sha256": fill.fill_sha256,
        "canonical_fill": canonical_json_bytes(fill),
    }


def _verify_published_backtest(session: Session, result_sha256: str) -> _VerifiedPublication:
    row = _select_published_row(session, result_sha256)
    definition_bytes = _checked_blob(row, "canonical_definition")
    sequence_bytes = _checked_blob(row, "canonical_ranking_sequence")
    result_bytes = _checked_blob(row, "canonical_result")
    definition = _canonical_model(definition_bytes, BacktestDefinition)
    result = _canonical_result(result_bytes)
    if not isinstance(definition, BacktestDefinition) or not isinstance(result, BacktestResult):
        raise _ResearchIntegrityError("Backtest canonical contract type is invalid")
    ranking_sequence = result.ranking_sequence
    if canonical_json_bytes(ranking_sequence) != sequence_bytes:
        raise _ResearchIntegrityError("Backtest Ranking sequence is not exact canonical data")
    if (
        definition != result.definition
        or row["definition_sha256"] != definition.definition_sha256
        or row["ranking_sequence_sha256"] != canonical_sha256(ranking_sequence)
        or row["overall_metrics_sha256"] != canonical_sha256(result.overall_metrics)
        or row["is_metrics_sha256"] != canonical_sha256(result.is_metrics)
        or row["oos_metrics_sha256"] != canonical_sha256(result.oos_metrics)
    ):
        raise _ResearchIntegrityError("Backtest definition, lineage, or metrics hash changed")
    if len(result.steps) > MAX_BACKTEST_STEPS:
        raise BacktestReadLimitError("Backtest step count exceeds the read bound")
    fill_count = sum(len(step.fills) for step in result.steps)
    if fill_count > MAX_BACKTEST_TOTAL_FILLS:
        raise BacktestReadLimitError("Backtest fill count exceeds the read bound")
    if len(result.steps) < 2 or fill_count == 0 or any(not step.fills for step in result.steps):
        raise _ResearchIntegrityError("Published Backtest has an invalid empty child collection")
    _validate_publication_metadata(row, result)
    _verify_persisted_children(session, result)
    _require_current_rights(session, result, include_execution_sources=True)
    return _VerifiedPublication(row, result)


def _verify_history_authority(
    session: Session,
    row: RowMapping,
) -> BacktestHistoryItem | None:
    if row["publication_state"] != "PUBLISHED" or row["published_at"] is None:
        raise _ResearchIntegrityError("Backtest history row is not published")
    if row["result_grade"] != "BOUNDED_SYNTHETIC_BACKTEST":
        raise _ResearchIntegrityError("Backtest history grade is unsupported")
    step_count = row["step_count"]
    if type(step_count) is not int:
        raise _ResearchIntegrityError("Backtest history step count is malformed")
    if step_count > MAX_BACKTEST_STEPS:
        raise BacktestReadLimitError("Backtest step count exceeds the read bound")
    if step_count < 2:
        raise _ResearchIntegrityError("Published Backtest has an invalid step count")
    canonical_result_size = row["canonical_result_size"]
    if type(canonical_result_size) is not int or canonical_result_size < 1:
        raise _ResearchIntegrityError("Backtest history canonical result size is malformed")
    if canonical_result_size > MAX_CANONICAL_RESULT_BYTES:
        raise BacktestReadLimitError("Backtest canonical authority exceeds the read bound")
    persisted_step_count = row["persisted_step_count"]
    persisted_fill_count = row["persisted_fill_count"]
    if type(persisted_step_count) is not int or type(persisted_fill_count) is not int:
        raise _ResearchIntegrityError("Backtest history child counts are malformed")
    if persisted_step_count > MAX_BACKTEST_STEPS:
        raise BacktestReadLimitError("Backtest step count exceeds the read bound")
    if persisted_fill_count > MAX_BACKTEST_TOTAL_FILLS:
        raise BacktestReadLimitError("Backtest fill count exceeds the read bound")
    if persisted_step_count != step_count or persisted_fill_count < step_count:
        raise _ResearchIntegrityError("Backtest history child counts are incomplete")
    definition_bytes = _checked_blob(row, "canonical_definition")
    sequence_bytes = _checked_blob(row, "canonical_ranking_sequence")
    definition = _canonical_model(definition_bytes, BacktestDefinition)
    sequence_value = _canonical_model(sequence_bytes, _RankingSequenceContract)
    if not isinstance(definition, BacktestDefinition) or not isinstance(
        sequence_value, _RankingSequenceContract
    ):
        raise _ResearchIntegrityError("Backtest history canonical contract type is invalid")
    sha = row["backtest_result_sha256"]
    definition_sha = row["definition_sha256"]
    _require_sha(sha)
    _require_sha(definition_sha)
    if (
        definition.backtest_id != row["backtest_id"]
        or definition.backtest_version != row["backtest_version"]
        or definition.definition_sha256 != definition_sha
        or definition.ranking_sequence != sequence_value.root
        or len(sequence_value.root) != step_count + 1
        or len(sequence_value.root) > _MAX_RANKING_REFERENCES
        or row["ranking_sequence_sha256"] != canonical_sha256(sequence_value.root)
    ):
        raise _ResearchIntegrityError("Backtest history definition or Ranking lineage changed")
    try:
        _require_current_rights_for_sequence(
            session,
            sequence_value.root,
            execution_result_sha=sha,
            step_count=step_count,
        )
    except _ResearchNotFound:
        return None
    published_at = row["published_at"]
    if not isinstance(published_at, datetime) or published_at.tzinfo is None:
        raise _ResearchIntegrityError("Backtest history timestamp is malformed")
    return BacktestHistoryItem(
        result_sha256=sha,
        backtest_id=str(row["backtest_id"]),
        backtest_version=str(row["backtest_version"]),
        published_at=published_at,
        result_grade="BOUNDED_SYNTHETIC_BACKTEST",
        step_count=step_count,
        definition_sha256=definition_sha,
    )


class _RankingSequenceContract(RootModel[tuple[RankingSnapshotRef, ...]]):
    model_config = ConfigDict(frozen=True)


def _require_current_rights_for_sequence(
    session: Session,
    sequence: tuple[RankingSnapshotRef, ...],
    *,
    execution_result_sha: str,
    step_count: int,
) -> None:
    ranking_keys = _dataset_keys_from_rankings(session, sequence)
    execution_keys = _execution_dataset_keys(session, execution_result_sha, step_count)
    if not datasets_displayable(session, (*ranking_keys, *execution_keys), at=_now()):
        raise _ResearchNotFound


__all__ = [
    "_ResearchNotFound",
    "_SHA256",
    "_VerifiedPublication",
    "_canonical_model",
    "_checked_blob",
    "_limited_bytes",
    "_require_current_rights_for_sequence",
    "_signed",
    "_verify_history_authority",
    "_verify_published_backtest",
]
