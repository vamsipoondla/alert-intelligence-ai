"""Tests for event normalization."""

from datetime import datetime

import pytest

from src.ingestion.normalizer import EventNormalizer
from src.ingestion.schemas import NormalizedEvent


@pytest.fixture
def normalizer():
    """Create a normalizer instance."""
    return EventNormalizer()


class TestEventNormalizer:
    """Tests for EventNormalizer."""

    def test_normalize_splunk_event(self, normalizer):
        """Test normalization of a Splunk event."""
        raw_event = {
            "timestamp": "2025-01-28T14:23:45Z",
            "source": "splunk",
            "severity": "ERROR",
            "host": "app-server-03",
            "application": "trading-engine",
            "message": "Database connection pool exhausted: max_connections=100",
            "event_type": "application_error",
            "metadata": {
                "environment": "production",
                "datacenter": "us-east-1",
            },
        }

        result = normalizer.normalize(raw_event)

        assert isinstance(result, NormalizedEvent)
        assert result.source == "splunk"
        assert result.severity == "ERROR"
        assert result.normalized_severity == 4  # ERROR maps to 4
        assert result.host == "app-server-03"
        assert result.application == "trading-engine"
        assert "connection pool exhausted" in result.message
        assert result.environment == "production"
        assert result.datacenter == "us-east-1"

    def test_normalize_dynatrace_event(self, normalizer):
        """Test normalization of a Dynatrace event."""
        raw_event = {
            "timestamp": "2025-01-28T14:23:47Z",
            "source": "dynatrace",
            "severity": "HIGH",
            "entity": "PostgreSQL-prod-01",
            "problem_title": "Response time degradation",
            "event_type": "performance_degradation",
            "metrics": {
                "response_time_p95": 2500,
                "baseline": 150,
                "affected_services": ["trading-engine", "order-management"],
            },
        }

        result = normalizer.normalize(raw_event)

        assert result.source == "dynatrace"
        assert result.severity == "HIGH"
        assert result.normalized_severity == 4  # HIGH maps to 4
        assert result.entity == "PostgreSQL-prod-01"
        assert result.title == "Response time degradation"
        assert "trading-engine" in result.affected_services
        assert "order-management" in result.affected_services
        assert result.metrics["response_time_p95"] == 2500

    def test_normalize_moogsoft_event(self, normalizer):
        """Test normalization of a Moogsoft event."""
        raw_event = {
            "timestamp": "2025-01-28T14:24:00Z",
            "source": "moogsoft",
            "severity": "CRITICAL",
            "alert_id": "MOO-2025-001234",
            "description": "Multiple alerts correlated: DB performance + App errors",
            "correlated_events": 15,
            "affected_services": ["trading-engine"],
        }

        result = normalizer.normalize(raw_event)

        assert result.source == "moogsoft"
        assert result.severity == "CRITICAL"
        assert result.normalized_severity == 5  # CRITICAL maps to 5
        assert result.source_event_id == "MOO-2025-001234"
        assert "trading-engine" in result.affected_services
        assert result.metrics["correlated_events"] == 15

    def test_normalize_batch(self, normalizer):
        """Test batch normalization."""
        raw_events = [
            {
                "timestamp": "2025-01-28T14:00:00Z",
                "source": "splunk",
                "severity": "WARN",
                "host": "app-01",
                "message": "Warning message",
            },
            {
                "timestamp": "2025-01-28T14:01:00Z",
                "source": "dynatrace",
                "severity": "MEDIUM",
                "entity": "service-01",
                "problem_title": "Some issue",
            },
        ]

        results = normalizer.normalize_batch(raw_events)

        assert len(results) == 2
        assert results[0].source == "splunk"
        assert results[1].source == "dynatrace"

    def test_timestamp_parsing(self, normalizer):
        """Test various timestamp formats."""
        formats = [
            "2025-01-28T14:23:45Z",
            "2025-01-28T14:23:45",
            "2025-01-28 14:23:45",
        ]

        for ts_format in formats:
            raw_event = {
                "timestamp": ts_format,
                "source": "splunk",
                "severity": "INFO",
                "host": "test",
                "message": "Test",
            }

            result = normalizer.normalize(raw_event)
            assert isinstance(result.timestamp, datetime)

    def test_severity_normalization(self, normalizer):
        """Test severity normalization for different sources."""
        test_cases = [
            ("splunk", "CRITICAL", 5),
            ("splunk", "ERROR", 4),
            ("splunk", "WARN", 3),
            ("splunk", "INFO", 2),
            ("dynatrace", "CRITICAL", 5),
            ("dynatrace", "HIGH", 4),
            ("dynatrace", "MEDIUM", 3),
            ("dynatrace", "LOW", 2),
            ("moogsoft", "CRITICAL", 5),
            ("moogsoft", "MAJOR", 4),
            ("moogsoft", "MINOR", 3),
        ]

        for source, severity, expected in test_cases:
            raw_event = {
                "timestamp": "2025-01-28T14:00:00Z",
                "source": source,
                "severity": severity,
                "host": "test",
                "message": "Test",
            }

            if source == "dynatrace":
                raw_event["entity"] = "test-entity"
            elif source == "moogsoft":
                raw_event["alert_id"] = "TEST-001"
                raw_event["description"] = "Test"

            result = normalizer.normalize(raw_event)
            assert result.normalized_severity == expected, (
                f"Failed for {source}/{severity}: "
                f"expected {expected}, got {result.normalized_severity}"
            )

    def test_unknown_source(self, normalizer):
        """Test normalization of unknown source."""
        raw_event = {
            "timestamp": "2025-01-28T14:00:00Z",
            "source": "unknown_system",
            "severity": "HIGH",
            "message": "Some alert",
        }

        result = normalizer.normalize(raw_event)

        assert result.source == "unknown_system"
        assert result.normalized_severity == 3  # Default to medium
