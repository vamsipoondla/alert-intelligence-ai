"""Tests for priority scoring."""

import pytest

from src.analysis.priority import PriorityScorer


@pytest.fixture
def scorer():
    """Create a priority scorer instance."""
    return PriorityScorer()


class TestPriorityScorer:
    """Tests for PriorityScorer."""

    def test_score_critical_event(self, scorer):
        """Test scoring a critical event on a critical service."""
        event = {
            "normalized_severity": 5,  # Critical
            "application": "trading-engine",  # Critical service
            "affected_services": ["trading-engine", "order-management"],
        }

        score, priority = scorer.score_event(event)

        # Should be high priority (P0 or P1)
        assert score > 75
        assert priority in ["P0", "P1"]

    def test_score_low_severity_event(self, scorer):
        """Test scoring a low severity event."""
        event = {
            "normalized_severity": 1,  # Debug/Info
            "application": "notification-service",  # Low criticality
            "affected_services": [],
        }

        score, priority = scorer.score_event(event)

        # Should be low priority (P3 or P4)
        assert score < 50
        assert priority in ["P3", "P4"]

    def test_anomaly_score_affects_priority(self, scorer):
        """Test that anomaly score affects priority."""
        event = {
            "normalized_severity": 3,  # Medium
            "application": "reporting-service",
            "affected_services": [],
        }

        # Score without anomaly
        score_normal, priority_normal = scorer.score_event(event)

        # Score with high anomaly (negative = more anomalous)
        score_anomaly, priority_anomaly = scorer.score_event(
            event, anomaly_score=-0.5
        )

        # Anomalous event should have higher score
        assert score_anomaly > score_normal

    def test_service_criticality(self, scorer):
        """Test that service criticality affects priority."""
        base_event = {
            "normalized_severity": 3,
            "affected_services": [],
        }

        # Critical service
        critical_event = {**base_event, "application": "trading-engine"}
        score_critical, _ = scorer.score_event(critical_event)

        # Non-critical service
        noncritical_event = {**base_event, "application": "audit-logger"}
        score_noncritical, _ = scorer.score_event(noncritical_event)

        assert score_critical > score_noncritical

    def test_priority_thresholds(self, scorer):
        """Test priority level assignment based on thresholds."""
        # P0: score >= 90
        event_p0 = {
            "normalized_severity": 5,
            "application": "trading-engine",
            "affected_services": ["order-management", "risk-calculator"],
        }
        _, priority = scorer.score_event(
            event_p0,
            anomaly_score=-0.5,
            correlation_confidence=95,
            historical_impact=95,
        )
        # Very high score should be P0 or P1
        assert priority in ["P0", "P1"]

    def test_score_batch(self, scorer):
        """Test batch scoring."""
        events = [
            {"normalized_severity": 5, "application": "trading-engine"},
            {"normalized_severity": 3, "application": "reporting-service"},
            {"normalized_severity": 1, "application": "audit-logger"},
        ]

        results = scorer.score_batch(events)

        assert len(results) == 3
        # Results should be ordered by event order
        # First event (critical) should have highest score
        assert results[0][1] > results[1][1]
        assert results[1][1] > results[2][1]

    def test_explain_score(self, scorer):
        """Test score explanation."""
        event = {
            "normalized_severity": 4,
            "application": "order-management",
            "affected_services": ["trading-engine"],
        }

        explanation = scorer.explain_score(
            event,
            anomaly_score=-0.2,
            correlation_confidence=80,
            historical_impact=60,
        )

        assert "final_score" in explanation
        assert "priority" in explanation
        assert "components" in explanation
        assert "severity" in explanation["components"]
        assert "service_criticality" in explanation["components"]
        assert "anomaly" in explanation["components"]
        assert "correlation" in explanation["components"]
        assert "historical" in explanation["components"]

    def test_affected_services_criticality(self, scorer):
        """Test that affected_services contribute to criticality."""
        event_no_services = {
            "normalized_severity": 3,
            "application": None,
            "affected_services": [],
        }

        event_with_critical = {
            "normalized_severity": 3,
            "application": None,
            "affected_services": ["trading-engine"],
        }

        score_no_services, _ = scorer.score_event(event_no_services)
        score_with_critical, _ = scorer.score_event(event_with_critical)

        assert score_with_critical > score_no_services
