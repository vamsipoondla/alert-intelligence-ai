"""Pydantic schemas for event ingestion."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class RawEvent(BaseModel):
    """Raw event as received from source systems."""

    timestamp: str | datetime
    source: str
    severity: str

    # Optional common fields
    host: str | None = None
    application: str | None = None
    entity: str | None = None
    message: str | None = None
    description: str | None = None
    event_type: str | None = None

    # Source-specific fields (captured in extras)
    model_config = {"extra": "allow"}

    @field_validator("timestamp", mode="before")
    @classmethod
    def parse_timestamp(cls, v: Any) -> datetime:
        """Parse timestamp from various formats."""
        if isinstance(v, datetime):
            return v
        if isinstance(v, str):
            # Try ISO format first
            try:
                return datetime.fromisoformat(v.replace("Z", "+00:00"))
            except ValueError:
                pass
            # Try common formats
            for fmt in [
                "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%dT%H:%M:%S.%f",
                "%Y-%m-%d %H:%M:%S.%f",
            ]:
                try:
                    return datetime.strptime(v, fmt)
                except ValueError:
                    continue
            raise ValueError(f"Unable to parse timestamp: {v}")
        raise ValueError(f"Invalid timestamp type: {type(v)}")


class SplunkEvent(RawEvent):
    """Event schema specific to Splunk."""

    source: str = "splunk"
    host: str
    application: str | None = None
    message: str
    event_type: str = "application_log"
    metadata: dict[str, Any] | None = None


class DynatraceEvent(RawEvent):
    """Event schema specific to Dynatrace."""

    source: str = "dynatrace"
    entity: str
    problem_title: str | None = None
    event_type: str = "performance_event"
    metrics: dict[str, Any] | None = None


class MoogsoftEvent(RawEvent):
    """Event schema specific to Moogsoft."""

    source: str = "moogsoft"
    alert_id: str
    description: str
    correlated_events: int | None = None
    affected_services: list[str] | None = None
    event_type: str = "aiops_alert"


class NormalizedEvent(BaseModel):
    """Normalized event format for internal processing."""

    # Source identification
    source: str
    source_event_id: str | None = None

    # Timestamps
    timestamp: datetime
    ingested_at: datetime = Field(default_factory=datetime.utcnow)

    # Core event classification
    event_type: str
    severity: str
    normalized_severity: int = Field(ge=1, le=5)

    # Location/source information
    host: str | None = None
    application: str | None = None
    entity: str | None = None
    environment: str | None = None
    datacenter: str | None = None

    # Event content
    title: str | None = None
    message: str | None = None
    description: str | None = None

    # Affected services
    affected_services: list[str] = Field(default_factory=list)

    # Additional data
    metrics: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    raw_event: dict[str, Any] | None = None

    def to_db_dict(self) -> dict[str, Any]:
        """Convert to dictionary suitable for database insertion."""
        return {
            "source": self.source,
            "source_event_id": self.source_event_id,
            "timestamp": self.timestamp,
            "ingested_at": self.ingested_at,
            "event_type": self.event_type,
            "severity": self.severity,
            "normalized_severity": self.normalized_severity,
            "host": self.host,
            "application": self.application,
            "entity": self.entity,
            "environment": self.environment,
            "datacenter": self.datacenter,
            "title": self.title,
            "message": self.message,
            "description": self.description,
            "affected_services": self.affected_services if self.affected_services else None,
            "metrics": self.metrics,
            "metadata": self.metadata,
            "raw_event": self.raw_event,
        }

    @property
    def summary(self) -> str:
        """Get a brief summary of the event."""
        parts = []
        if self.title:
            parts.append(self.title)
        elif self.message:
            parts.append(self.message[:100])
        elif self.description:
            parts.append(self.description[:100])

        if self.application:
            parts.append(f"[{self.application}]")
        elif self.host:
            parts.append(f"[{self.host}]")

        return " ".join(parts) if parts else f"{self.source} event"


class EventBatch(BaseModel):
    """A batch of events for processing."""

    events: list[NormalizedEvent]
    batch_id: str
    start_time: datetime
    end_time: datetime
    source_breakdown: dict[str, int] = Field(default_factory=dict)

    @property
    def size(self) -> int:
        return len(self.events)

    @classmethod
    def from_events(
        cls,
        events: list[NormalizedEvent],
        batch_id: str | None = None,
    ) -> "EventBatch":
        """Create a batch from a list of events."""
        if not events:
            now = datetime.utcnow()
            return cls(
                events=[],
                batch_id=batch_id or f"batch-{now.timestamp()}",
                start_time=now,
                end_time=now,
            )

        sorted_events = sorted(events, key=lambda e: e.timestamp)
        source_breakdown: dict[str, int] = {}
        for event in events:
            source_breakdown[event.source] = source_breakdown.get(event.source, 0) + 1

        return cls(
            events=sorted_events,
            batch_id=batch_id or f"batch-{sorted_events[0].timestamp.timestamp()}",
            start_time=sorted_events[0].timestamp,
            end_time=sorted_events[-1].timestamp,
            source_breakdown=source_breakdown,
        )
