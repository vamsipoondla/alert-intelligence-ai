"""Priority scoring for events based on multiple factors."""

from typing import Any

from src.config import get_settings
from src.storage.models import Event


class PriorityScorer:
    """Scores events and assigns priority levels based on configurable factors."""

    def __init__(self):
        self.settings = get_settings()
        self.weights = self.settings.priority_scoring
        self.thresholds = self.weights.thresholds

    def score_event(
        self,
        event: Event | dict[str, Any],
        anomaly_score: float | None = None,
        correlation_confidence: float | None = None,
        historical_impact: float | None = None,
    ) -> tuple[float, str]:
        """
        Calculate priority score for an event.

        Returns:
            Tuple of (score 0-100, priority level P0-P4)
        """
        # Extract event data
        if isinstance(event, Event):
            severity = event.normalized_severity
            application = event.application
            affected_services = event.affected_services or []
        else:
            severity = event.get("normalized_severity", 3)
            application = event.get("application")
            affected_services = event.get("affected_services", [])

        # Component scores (all normalized to 0-100)
        severity_score = self._normalize_severity(severity)
        criticality_score = self._calculate_criticality(application, affected_services)
        anomaly_component = self._normalize_anomaly(anomaly_score)
        correlation_component = correlation_confidence or 50  # Default to medium
        historical_component = historical_impact or 50  # Default to medium

        # Calculate weighted score
        score = (
            severity_score * self.weights.severity_weight
            + criticality_score * self.weights.service_criticality_weight
            + anomaly_component * self.weights.anomaly_score_weight
            + correlation_component * self.weights.correlation_confidence_weight
            + historical_component * self.weights.historical_impact_weight
        )

        # Determine priority level
        priority = self._score_to_priority(score)

        return score, priority

    def _normalize_severity(self, severity: int) -> float:
        """Normalize severity (1-5) to 0-100 scale."""
        # severity 1 -> 20, 2 -> 40, 3 -> 60, 4 -> 80, 5 -> 100
        return severity * 20

    def _calculate_criticality(
        self,
        application: str | None,
        affected_services: list[str],
    ) -> float:
        """Calculate service criticality score (0-100)."""
        max_criticality = 0

        # Check main application
        if application:
            max_criticality = self.settings.get_service_criticality(application)

        # Check affected services
        for service in affected_services:
            service_criticality = self.settings.get_service_criticality(service)
            max_criticality = max(max_criticality, service_criticality)

        # Normalize 1-10 scale to 0-100
        return max_criticality * 10

    def _normalize_anomaly(self, anomaly_score: float | None) -> float:
        """
        Normalize anomaly score to 0-100.

        Isolation Forest returns scores where:
        - Negative values = more anomalous
        - Positive values = more normal
        We invert and scale this.
        """
        if anomaly_score is None:
            return 50  # Default to medium

        # Isolation Forest score range is typically -0.5 to 0.5
        # More negative = more anomalous
        # Convert to 0-100 where 100 = most anomalous
        normalized = (1 - anomaly_score) * 50
        return max(0, min(100, normalized))

    def _score_to_priority(self, score: float) -> str:
        """Convert numeric score to priority level."""
        if score >= self.thresholds["P0"]:
            return "P0"
        elif score >= self.thresholds["P1"]:
            return "P1"
        elif score >= self.thresholds["P2"]:
            return "P2"
        elif score >= self.thresholds["P3"]:
            return "P3"
        else:
            return "P4"

    def score_batch(
        self,
        events: list[Event | dict[str, Any]],
        anomaly_scores: dict[int, float] | None = None,
    ) -> list[tuple[int | str, float, str]]:
        """
        Score a batch of events.

        Returns:
            List of (event_id, score, priority) tuples
        """
        results = []
        anomaly_scores = anomaly_scores or {}

        for event in events:
            if isinstance(event, Event):
                event_id = event.id
                anomaly_score = anomaly_scores.get(event.id)
            else:
                event_id = event.get("id", event.get("source_event_id", "unknown"))
                anomaly_score = anomaly_scores.get(event_id)

            score, priority = self.score_event(event, anomaly_score=anomaly_score)
            results.append((event_id, score, priority))

        return results

    def explain_score(
        self,
        event: Event | dict[str, Any],
        anomaly_score: float | None = None,
        correlation_confidence: float | None = None,
        historical_impact: float | None = None,
    ) -> dict[str, Any]:
        """
        Generate a detailed explanation of the priority score.

        Returns:
            Dictionary with score breakdown and explanation.
        """
        if isinstance(event, Event):
            severity = event.normalized_severity
            application = event.application
            affected_services = event.affected_services or []
        else:
            severity = event.get("normalized_severity", 3)
            application = event.get("application")
            affected_services = event.get("affected_services", [])

        severity_score = self._normalize_severity(severity)
        criticality_score = self._calculate_criticality(application, affected_services)
        anomaly_component = self._normalize_anomaly(anomaly_score)
        correlation_component = correlation_confidence or 50
        historical_component = historical_impact or 50

        final_score, priority = self.score_event(
            event,
            anomaly_score=anomaly_score,
            correlation_confidence=correlation_confidence,
            historical_impact=historical_impact,
        )

        return {
            "final_score": final_score,
            "priority": priority,
            "components": {
                "severity": {
                    "raw": severity,
                    "normalized": severity_score,
                    "weight": self.weights.severity_weight,
                    "contribution": severity_score * self.weights.severity_weight,
                },
                "service_criticality": {
                    "application": application,
                    "affected_services": affected_services,
                    "normalized": criticality_score,
                    "weight": self.weights.service_criticality_weight,
                    "contribution": criticality_score * self.weights.service_criticality_weight,
                },
                "anomaly": {
                    "raw": anomaly_score,
                    "normalized": anomaly_component,
                    "weight": self.weights.anomaly_score_weight,
                    "contribution": anomaly_component * self.weights.anomaly_score_weight,
                },
                "correlation": {
                    "confidence": correlation_confidence,
                    "normalized": correlation_component,
                    "weight": self.weights.correlation_confidence_weight,
                    "contribution": correlation_component
                    * self.weights.correlation_confidence_weight,
                },
                "historical": {
                    "impact": historical_impact,
                    "normalized": historical_component,
                    "weight": self.weights.historical_impact_weight,
                    "contribution": historical_component * self.weights.historical_impact_weight,
                },
            },
            "thresholds": self.thresholds,
        }
