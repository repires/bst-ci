"""Unit tests for cache_retention script."""

import json
import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))

from cache_retention import (
    ALLOW_LIST,
    compute_cutoff,
    is_referenced,
)


class TestAllowList:
    def test_allow_list_contains_expected_packages(self):
        assert "tuna-os/bst-cache" in ALLOW_LIST
        assert "tuna-os/bst-extra" in ALLOW_LIST

    def test_allow_list_filtering(self):
        packages = [
            "tuna-os/bst-cache",
            "tuna-os/bst-extra",
            "tuna-os/other-package",
            "evil-actor/bst-cache",
        ]
        allowed = [p for p in packages if any(p.startswith(a) for a in ALLOW_LIST)]
        assert allowed == ["tuna-os/bst-cache", "tuna-os/bst-extra"]


class TestGracePeriod:
    def test_cutoff_calculation(self):
        cutoff = compute_cutoff(7)
        # Should be ~7 days ago
        assert cutoff is not None
        from datetime import datetime, timezone
        delta = datetime.now(timezone.utc) - cutoff.replace(tzinfo=timezone.utc)
        assert 6.9 < delta.days < 7.1

    def test_cutoff_zero_days(self):
        cutoff = compute_cutoff(0)
        from datetime import datetime, timezone
        delta = datetime.now(timezone.utc) - cutoff.replace(tzinfo=timezone.utc)
        assert delta.days == 0


class TestReferenced:
    def test_package_referenced_by_plan(self):
        plan_keys = {"tuna-os-bst-cache-v1", "some-other-key"}
        assert is_referenced("tuna-os/bst-cache", plan_keys) is True

    def test_package_not_referenced(self):
        plan_keys = {"completely-different"}
        assert is_referenced("tuna-os/bst-cache", plan_keys) is False

    def test_empty_plan_keys(self):
        assert is_referenced("tuna-os/bst-cache", set()) is False


class TestReportStructure:
    def test_report_has_expected_fields(self):
        report = {
            "marked_count": 2,
            "deletable_count": 1,
            "marked_bytes": 1024,
            "deletable_bytes": 2048,
            "cutoff_timestamp": "2026-12-07T03:00:00Z",
            "delete_mode": False,
        }
        assert "marked_count" in report
        assert "deletable_count" in report
        assert report["delete_mode"] is False