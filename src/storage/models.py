"""SQLAlchemy database models for Alert Intelligence."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.storage.database import Base


class Event(Base):
    """Normalized event from any source (Splunk, Dynatrace, Moogsoft)."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Original event identifiers
    source: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    source_event_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Timestamps
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )

    # Core event data
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(50), nullable=False)
    normalized_severity: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    # Location/Source information
    host: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    application: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    entity: Mapped[str | None] = mapped_column(String(255), nullable=True)
    environment: Mapped[str | None] = mapped_column(String(50), nullable=True)
    datacenter: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Event content
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Affected services (JSON array)
    affected_services: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    # Metrics and additional data (JSON)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    raw_event: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    # Analysis results
    priority_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    priority_level: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_anomaly: Mapped[bool | None] = mapped_column(Integer, nullable=True)

    # Processing flags
    processed: Mapped[bool] = mapped_column(Integer, default=False, nullable=False)
    correlated: Mapped[bool] = mapped_column(Integer, default=False, nullable=False)

    # Relationships
    correlations: Mapped[list["EventCorrelation"]] = relationship(
        "EventCorrelation",
        foreign_keys="EventCorrelation.event_id",
        back_populates="event",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_events_source_timestamp", "source", "timestamp"),
        Index("ix_events_app_timestamp", "application", "timestamp"),
        Index("ix_events_priority_timestamp", "priority_level", "timestamp"),
    )

    def __repr__(self) -> str:
        return (
            f"<Event(id={self.id}, source={self.source}, "
            f"severity={self.severity}, type={self.event_type})>"
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert event to dictionary for serialization."""
        return {
            "id": self.id,
            "source": self.source,
            "source_event_id": self.source_event_id,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "ingested_at": self.ingested_at.isoformat() if self.ingested_at else None,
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
            "affected_services": self.affected_services,
            "metrics": self.metrics,
            "metadata": self.metadata,
            "priority_score": self.priority_score,
            "priority_level": self.priority_level,
            "anomaly_score": self.anomaly_score,
            "is_anomaly": bool(self.is_anomaly) if self.is_anomaly is not None else None,
        }


class CorrelationGroup(Base):
    """A group of correlated events identified by AI analysis."""

    __tablename__ = "correlation_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Group metadata
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # AI Analysis results
    root_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommended_action: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Group priority (based on highest priority event in group)
    priority_level: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    priority_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Affected services (aggregated from all events)
    affected_services: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    # Status tracking
    status: Mapped[str] = mapped_column(
        String(50), default="open", nullable=False, index=True
    )  # open, acknowledged, resolved

    # Relationships
    correlations: Mapped[list["EventCorrelation"]] = relationship(
        "EventCorrelation", back_populates="group", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return (
            f"<CorrelationGroup(id={self.id}, confidence={self.confidence_score}, "
            f"status={self.status})>"
        )

    @property
    def event_count(self) -> int:
        """Get the number of events in this correlation group."""
        return len(self.correlations)


class EventCorrelation(Base):
    """Junction table linking events to correlation groups."""

    __tablename__ = "event_correlations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    event_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    group_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("correlation_groups.id", ondelete="CASCADE"), nullable=False
    )

    # Role in correlation (e.g., "root_cause", "symptom", "related")
    role: Mapped[str] = mapped_column(String(50), default="related", nullable=False)

    # Confidence that this event belongs to this group
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )

    # Relationships
    event: Mapped["Event"] = relationship("Event", back_populates="correlations")
    group: Mapped["CorrelationGroup"] = relationship(
        "CorrelationGroup", back_populates="correlations"
    )

    __table_args__ = (Index("ix_event_correlation_unique", "event_id", "group_id", unique=True),)


class HistoricalIncident(Base):
    """Historical incidents for pattern matching and learning."""

    __tablename__ = "historical_incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Incident identification
    incident_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    # Timestamps
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Incident details
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    root_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Severity and impact
    severity: Mapped[str] = mapped_column(String(50), nullable=False)
    business_impact: Mapped[str | None] = mapped_column(Text, nullable=True)
    affected_services: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    # Event patterns (JSON array of event signatures)
    event_patterns: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)

    # Runbook information
    runbook_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    runbook_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Searchable keywords (for similarity matching)
    keywords: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )

    __table_args__ = (Index("ix_historical_services", "affected_services"),)

    def __repr__(self) -> str:
        return f"<HistoricalIncident(id={self.incident_id}, title={self.title[:50]})>"
