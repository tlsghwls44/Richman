"""Installed artifact plus disposable PostgreSQL acceptance, never remote runtime."""

import os
import sys
from typing import Any

import pytest

from tests.test_release_delivery import release_candidate  # noqa: F401
from tools.drill_release import drill

pytestmark = pytest.mark.integration


def test_disposable_installed_release_preserves_financial_and_unknown_authority(
    release_candidate: Any,  # noqa: F811
) -> None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL unavailable: disposable PostgreSQL release drill")
    if sys.platform != "linux":
        pytest.skip("Supported installed release runtime is Linux CPython 3.12")
    bundle, evidence = release_candidate
    result = drill(bundle, evidence["source_git_sha"], evidence["bundle_digest"], dsn)
    assert result["classification"] == "DISPOSABLE_LOCAL_RELEASE_DRILL"
    assert result["verification"] == "PASS"
    assert result["financial_authority_preserved"] is True
    assert result["unknown_auto_resubmit_attempts"] == result["broker_calls"] == 0
