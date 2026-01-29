"""Repository pattern for database operations."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, desc, func, or_
from sqlalchemy.orm import Session

from src.storage.models import (
    CorrelationGroup,
    Event,
    EventCorrelation,
    HistoricalIncident,
)


class EventRepository:
    """Repository for Event CRUD operations."""

    def __init__(self, session: Session):
        self.session = session

    def create(self, event_data: dict[str, Any]) -> Event:
        """Create a new event from dictionary data."""
        event = Event(**event_data)
        self.session.add(event)
        self.session.flush()
        return event

    def create_many(self, events_data: list[dict[str, Any]]) -> list[Event]:
        """Create multiple events in a batch."""
        events = [Event(**data) for data in events_data]
        self.session.add_all(events)
        self.session.flush()
        return events

    def get_by_id(self, event_id: int) -> Event | None:
        """Get an event by its ID."""
        return self.session.query(Event).filter(Event.id == event_id).first()

    def get_by_source_id(self, source: str, source_event_id: str) -> Event | None:
        """Get an event by its source and source-specific ID."""
        return (
            self.session.query(Event)
            .filter(Event.source == source, Event.source_event_id == source_event_id)
            .first()
        )

    def get_recent(
        self,
        limit: int = 100,
        source: str | None = None,
        severity: str | None = None,
        priority_level: str | None = None,
        since: datetime | None = None,
    ) -> list[Event]:
        """Get recent events with optional filters."""
        query = self.session.query(Event)

        if source:
            query = query.filter(Event.source == source)
        if severity:
            query = query.filter(Event.severity == severity)
        if priority_level:
            query = query.filter(Event.priority_level == priority_level)
        if since:
            query = query.filter(Event.timestamp >= since)

        return query.order_by(desc(Event.timestamp)).limit(limit).all()

    def get_by_time_window(
        self,
        start_time: datetime,
        end_time: datetime,
        source: str | None = None,
        processed: bool | None = None,
    ) -> list[Event]:
        """Get events within a time window."""
        query = self.session.query(Event).filter(
            Event.timestamp >= start_time, Event.timestamp <= end_time
        )

        if source:
            query = query.filter(Event.source == source)
        if processed is not None:
            query = query.filter(Event.processed == processed)

        return query.order_by(Event.timestamp).all()

    def get_unprocessed_batch(
        self,
        batch_size: int = 10,
        older_than_minutes: int = 1,
    ) -> list[Event]:
        """Get a batch of unprocessed events for analysis."""
        cutoff = datetime.utcnow() - timedelta(minutes=older_than_minutes)
        return (
            self.session.query(Event)
            .filter(Event.processed == False, Event.ingested_at <= cutoff)
            .order_by(Event.timestamp)
            .limit(batch_size)
            .all()
        )

    def get_uncorrelated_events(
        self,
        time_window_minutes: int = 15,
        limit: int = 50,
    ) -> list[Event]:
        """Get events that haven't been correlated yet within a time window."""
        cutoff = datetime.utcnow() - timedelta(minutes=time_window_minutes)
        return (
            self.session.query(Event)
            .filter(
                Event.correlated == False,
                Event.timestamp >= cutoff,
            )
            .order_by(Event.timestamp)
            .limit(limit)
            .all()
        )

    def get_by_application(
        self,
        application: str,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[Event]:
        """Get events for a specific application."""
        query = self.session.query(Event).filter(
            or_(
                Event.application == application,
                Event.affected_services.contains([application]),
            )
        )

        if since:
            query = query.filter(Event.timestamp >= since)

        return query.order_by(desc(Event.timestamp)).limit(limit).all()

    def get_by_host(
        self,
        host: str,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[Event]:
        """Get events for a specific host."""
        query = self.session.query(Event).filter(Event.host == host)

        if since:
            query = query.filter(Event.timestamp >= since)

        return query.order_by(desc(Event.timestamp)).limit(limit).all()

    def search(
        self,
        query_text: str,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[Event]:
        """Search events by message/description content."""
        search_pattern = f"%{query_text}%"
        query = self.session.query(Event).filter(
            or_(
                Event.message.ilike(search_pattern),
                Event.description.ilike(search_pattern),
                Event.title.ilike(search_pattern),
            )
        )

        if since:
            query = query.filter(Event.timestamp >= since)

        return query.order_by(desc(Event.timestamp)).limit(limit).all()

    def update_priority(
        self,
        event_id: int,
        priority_score: float,
        priority_level: str,
    ) -> Event | None:
        """Update the priority score and level for an event."""
        event = self.get_by_id(event_id)
        if event:
            event.priority_score = priority_score
            event.priority_level = priority_level
            event.processed = True
            self.session.flush()
        return event

    def update_anomaly_score(
        self,
        event_id: int,
        anomaly_score: float,
        is_anomaly: bool,
    ) -> Event | None:
        """Update the anomaly score for an event."""
        event = self.get_by_id(event_id)
        if event:
            event.anomaly_score = anomaly_score
            event.is_anomaly = is_anomaly
            self.session.flush()
        return event

    def mark_as_correlated(self, event_ids: list[int]) -> None:
        """Mark events as having been correlated."""
        self.session.query(Event).filter(Event.id.in_(event_ids)).update(
            {Event.correlated: True}, synchronize_session=False
        )
        self.session.flush()

    def get_event_stats(
        self,
        since: datetime | None = None,
    ) -> dict[str, Any]:
        """Get aggregate statistics about events."""
        query = self.session.query(Event)
        if since:
            query = query.filter(Event.timestamp >= since)

        total = query.count()

        by_source = (
            query.with_entities(Event.source, func.count(Event.id))
            .group_by(Event.source)
            .all()
        )

        by_severity = (
            query.with_entities(Event.severity, func.count(Event.id))
            .group_by(Event.severity)
            .all()
        )

        by_priority = (
            query.with_entities(Event.priority_level, func.count(Event.id))
            .group_by(Event.priority_level)
            .all()
        )

        return {
            "total": total,
            "by_source": dict(by_source),
            "by_severity": dict(by_severity),
            "by_priority": dict(by_priority),
        }

    def delete_old_events(self, days: int = 30) -> int:
        """Delete events older than specified days. Returns count deleted."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        deleted = self.session.query(Event).filter(Event.timestamp < cutoff).delete()
        self.session.flush()
        return deleted


class CorrelationRepository:
    """Repository for correlation group operations."""

    def __init__(self, session: Session):
        self.session = session

    def create_group(
        self,
        events: list[Event],
        root_cause: str | None = None,
        confidence_score: float = 0.0,
        summary: str | None = None,
        recommended_action: str | None = None,
    ) -> CorrelationGroup:
        """Create a new correlation group with events."""
        # Collect affected services from all events
        all_services = set()
        max_priority_score = 0.0
        highest_priority = "P4"
        priority_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "P4": 4}

        for event in events:
            if event.affected_services:
                all_services.update(event.affected_services)
            if event.application:
                all_services.add(event.application)
            if event.priority_score and event.priority_score > max_priority_score:
                max_priority_score = event.priority_score
            if event.priority_level:
                if priority_order.get(event.priority_level, 5) < priority_order.get(
                    highest_priority, 5
                ):
                    highest_priority = event.priority_level

        group = CorrelationGroup(
            root_cause=root_cause,
            confidence_score=confidence_score,
            summary=summary,
            recommended_action=recommended_action,
            affected_services=list(all_services) if all_services else None,
            priority_level=highest_priority,
            priority_score=max_priority_score,
        )
        self.session.add(group)
        self.session.flush()

        # Create correlations
        for i, event in enumerate(events):
            role = "root_cause" if i == 0 else "symptom"
            correlation = EventCorrelation(
                event_id=event.id,
                group_id=group.id,
                role=role,
                confidence=confidence_score,
            )
            self.session.add(correlation)
            event.correlated = True

        self.session.flush()
        return group

    def get_by_id(self, group_id: int) -> CorrelationGroup | None:
        """Get a correlation group by ID."""
        return (
            self.session.query(CorrelationGroup)
            .filter(CorrelationGroup.id == group_id)
            .first()
        )

    def get_recent_groups(
        self,
        limit: int = 20,
        status: str | None = None,
        priority_level: str | None = None,
    ) -> list[CorrelationGroup]:
        """Get recent correlation groups."""
        query = self.session.query(CorrelationGroup)

        if status:
            query = query.filter(CorrelationGroup.status == status)
        if priority_level:
            query = query.filter(CorrelationGroup.priority_level == priority_level)

        return query.order_by(desc(CorrelationGroup.created_at)).limit(limit).all()

    def get_open_groups(self) -> list[CorrelationGroup]:
        """Get all open (unresolved) correlation groups."""
        return (
            self.session.query(CorrelationGroup)
            .filter(CorrelationGroup.status == "open")
            .order_by(desc(CorrelationGroup.priority_score))
            .all()
        )

    def update_status(self, group_id: int, status: str) -> CorrelationGroup | None:
        """Update the status of a correlation group."""
        group = self.get_by_id(group_id)
        if group:
            group.status = status
            self.session.flush()
        return group

    def get_events_for_group(self, group_id: int) -> list[Event]:
        """Get all events in a correlation group."""
        return (
            self.session.query(Event)
            .join(EventCorrelation)
            .filter(EventCorrelation.group_id == group_id)
            .order_by(Event.timestamp)
            .all()
        )


class HistoricalRepository:
    """Repository for historical incident operations."""

    def __init__(self, session: Session):
        self.session = session

    def create(self, incident_data: dict[str, Any]) -> HistoricalIncident:
        """Create a new historical incident."""
        incident = HistoricalIncident(**incident_data)
        self.session.add(incident)
        self.session.flush()
        return incident

    def get_by_id(self, incident_id: str) -> HistoricalIncident | None:
        """Get a historical incident by its ID."""
        return (
            self.session.query(HistoricalIncident)
            .filter(HistoricalIncident.incident_id == incident_id)
            .first()
        )

    def search_similar(
        self,
        services: list[str] | None = None,
        keywords: list[str] | None = None,
        limit: int = 5,
    ) -> list[HistoricalIncident]:
        """Search for similar historical incidents."""
        query = self.session.query(HistoricalIncident)

        conditions = []
        if services:
            for service in services:
                # SQLite JSON contains check
                conditions.append(
                    HistoricalIncident.affected_services.contains([service])
                )

        if keywords:
            for keyword in keywords:
                pattern = f"%{keyword}%"
                conditions.append(
                    or_(
                        HistoricalIncident.title.ilike(pattern),
                        HistoricalIncident.description.ilike(pattern),
                        HistoricalIncident.root_cause.ilike(pattern),
                    )
                )

        if conditions:
            query = query.filter(or_(*conditions))

        return query.order_by(desc(HistoricalIncident.started_at)).limit(limit).all()

    def get_recent(self, days: int = 30, limit: int = 20) -> list[HistoricalIncident]:
        """Get recent historical incidents."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        return (
            self.session.query(HistoricalIncident)
            .filter(HistoricalIncident.started_at >= cutoff)
            .order_by(desc(HistoricalIncident.started_at))
            .limit(limit)
            .all()
        )
