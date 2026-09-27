"""Phase 10 KIS PAPER contracts; order execution remains fake-only."""

from core.brokers.kis_paper.contracts import (
    BOUNDED_KIS_PAPER_ADAPTER_RESULT_GRADE,
    BrokerOrderReference,
    KISExecutionContext,
    KISPaperSubmissionAttempt,
    KISSubmissionDisposition,
)

__all__ = [
    "BOUNDED_KIS_PAPER_ADAPTER_RESULT_GRADE",
    "BrokerOrderReference",
    "KISExecutionContext",
    "KISPaperSubmissionAttempt",
    "KISSubmissionDisposition",
]
