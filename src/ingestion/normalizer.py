"""Event normalization - transforms raw events from various sources into normalized format."""

from datetime import datetime
from typing import Any

from src.config import get_settings
from src.ingestion.schemas import NormalizedEvent, RawEvent


class EventNormalizer:
    """Normalizes events from different sources into a common format."""

    def __init__(self):
        self.settings = get_settings()
        self._normalizers = {
            "splunk": self._normalize_splunk,
            "dynatrace": self._normalize_dynatrace,
            "moogsoft": self._normalize_moogsoft,
        }

    def normalize(self, raw_event: dict[str, Any] | RawEvent) -> NormalizedEvent:
        """Normalize a raw event into the standard format."""
        if isinstance(raw_event, RawEvent):
            event_dict = raw_event.model_dump()
        else:
            event_dict = raw_event

        source = event_dict.get("source", "unknown").lower()
        normalizer = self._normalizers.get(source, self._normalize_generic)
        return normalizer(event_dict)

    def normalize_batch(
        self, raw_events: list[dict[str, Any] | RawEvent]
    ) -> list[NormalizedEvent]:
        """Normalize a batch of raw events."""
        return [self.normalize(event) for event in raw_events]

    def _get_normalized_severity(self, source: str, severity: str) -> int:
        """Get normalized severity (1-5 scale) for a source/severity combination."""
        return self.settings.get_normalized_severity(source, severity)

    def _parse_timestamp(self, timestamp: str | datetime) -> datetime:
        """Parse timestamp from various formats."""
        if isinstance(timestamp, datetime):
            return timestamp

        # Try ISO format first
        try:
            return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            pass

        # Try common formats
        formats = [
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%d %H:%M:%S.%f",
            "%Y-%m-%dT%H:%M:%S%z",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(str(timestamp), fmt)
            except ValueError:
                continue

        # Fallback to current time
        return datetime.utcnow()

    def _normalize_splunk(self, event: dict[str, Any]) -> NormalizedEvent:
        """Normalize a Splunk event."""
        metadata = event.get("metadata", {}) or {}
        severity = event.get("severity", "INFO")

        # Extract affected services from application field
        affected_services = []
        if event.get("application"):
            affected_services.append(event["application"])

        return NormalizedEvent(
            source="splunk",
            source_event_id=event.get("event_id") or event.get("_cd"),
            timestamp=self._parse_timestamp(event["timestamp"]),
            event_type=event.get("event_type", "application_log"),
            severity=severity,
            normalized_severity=self._get_normalized_severity("splunk", severity),
            host=event.get("host"),
            application=event.get("application"),
            entity=event.get("host"),
            environment=metadata.get("environment"),
            datacenter=metadata.get("datacenter"),
            title=self._extract_title_from_message(event.get("message")),
            message=event.get("message"),
            description=event.get("message"),
            affected_services=affected_services,
            metrics=None,
            metadata=metadata if metadata else None,
            raw_event=event,
        )

    def _normalize_dynatrace(self, event: dict[str, Any]) -> NormalizedEvent:
        """Normalize a Dynatrace event."""
        metrics = event.get("metrics", {}) or {}
        severity = event.get("severity", "MEDIUM")

        # Extract affected services from metrics
        affected_services = metrics.get("affected_services", []) or []
        if event.get("entity") and event["entity"] not in affected_services:
            affected_services.append(event["entity"])

        # Build title from problem_title or event_type
        title = event.get("problem_title") or event.get("event_type", "Dynatrace Alert")

        # Build description with metrics context
        description_parts = []
        if event.get("problem_title"):
            description_parts.append(event["problem_title"])
        if metrics.get("response_time_p95"):
            baseline = metrics.get("baseline", "N/A")
            description_parts.append(
                f"Response time P95: {metrics['response_time_p95']}ms (baseline: {baseline}ms)"
            )

        return NormalizedEvent(
            source="dynatrace",
            source_event_id=event.get("problem_id") or event.get("event_id"),
            timestamp=self._parse_timestamp(event["timestamp"]),
            event_type=event.get("event_type", "performance_event"),
            severity=severity,
            normalized_severity=self._get_normalized_severity("dynatrace", severity),
            host=event.get("host"),
            application=affected_services[0] if affected_services else None,
            entity=event.get("entity"),
            environment=event.get("environment"),
            datacenter=event.get("datacenter"),
            title=title,
            message=event.get("problem_title"),
            description=" | ".join(description_parts) if description_parts else None,
            affected_services=affected_services,
            metrics=metrics if metrics else None,
            metadata=None,
            raw_event=event,
        )

    def _normalize_moogsoft(self, event: dict[str, Any]) -> NormalizedEvent:
        """Normalize a Moogsoft event."""
        severity = event.get("severity", "WARNING")
        affected_services = event.get("affected_services", []) or []

        # Build description with correlation info
        description = event.get("description", "")
        if event.get("correlated_events"):
            description = f"{description} (Correlated: {event['correlated_events']} events)"

        return NormalizedEvent(
            source="moogsoft",
            source_event_id=event.get("alert_id"),
            timestamp=self._parse_timestamp(event["timestamp"]),
            event_type=event.get("event_type", "aiops_alert"),
            severity=severity,
            normalized_severity=self._get_normalized_severity("moogsoft", severity),
            host=event.get("host"),
            application=affected_services[0] if affected_services else None,
            entity=event.get("entity"),
            environment=event.get("environment"),
            datacenter=event.get("datacenter"),
            title=event.get("description"),
            message=event.get("description"),
            description=description,
            affected_services=affected_services,
            metrics={
                "correlated_events": event.get("correlated_events"),
            }
            if event.get("correlated_events")
            else None,
            metadata=event.get("metadata"),
            raw_event=event,
        )

    def _normalize_generic(self, event: dict[str, Any]) -> NormalizedEvent:
        """Normalize a generic event from an unknown source."""
        source = event.get("source", "unknown")
        severity = event.get("severity", "INFO")

        return NormalizedEvent(
            source=source,
            source_event_id=event.get("event_id") or event.get("id"),
            timestamp=self._parse_timestamp(event.get("timestamp", datetime.utcnow())),
            event_type=event.get("event_type", "generic"),
            severity=severity,
            normalized_severity=3,  # Default to medium
            host=event.get("host"),
            application=event.get("application"),
            entity=event.get("entity"),
            environment=event.get("environment"),
            datacenter=event.get("datacenter"),
            title=event.get("title") or event.get("message", "")[:100],
            message=event.get("message"),
            description=event.get("description") or event.get("message"),
            affected_services=event.get("affected_services", []),
            metrics=event.get("metrics"),
            metadata=event.get("metadata"),
            raw_event=event,
        )

    def _extract_title_from_message(self, message: str | None) -> str | None:
        """Extract a title from a log message."""
        if not message:
            return None

        # Take first line or first 100 chars
        first_line = message.split("\n")[0]
        if len(first_line) > 100:
            return first_line[:97] + "..."
        return first_line
