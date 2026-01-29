"""Tests for storage and repository."""

from datetime import datetime, timedelta

import pytest

from src.storage.database import Base, get_db, get_engine, init_database
from src.storage.models import Event
from src.storage.repository import EventRepository


@pytest.fixture(scope="function")
def db_session():
    """Create a fresh database session for each test."""
    # Use in-memory SQLite for tests
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(bind=engine)

    Session = sessionmaker(bind=engine)
    session = Session()

    yield session

    session.close()


@pytest.fixture
def event_repo(db_session):
    """Create an event repository."""
    return EventRepository(db_session)


@pytest.fixture
def sample_events():
    """Create sample event data."""
    base_time = datetime.utcnow()
    return [
        {
            "source": "splunk",
            "source_event_id": "SPL-001",
            "timestamp": base_time - timedelta(minutes=10),
            "event_type": "application_error",
            "severity": "ERROR",
            "normalized_severity": 4,
            "host": "app-server-01",
            "application": "trading-engine",
            "message": "Database connection pool exhausted",
            "affected_services": ["trading-engine"],
        },
        {
            "source": "dynatrace",
            "source_event_id": "DT-001",
            "timestamp": base_time - timedelta(minutes=5),
            "event_type": "performance_degradation",
            "severity": "HIGH",
            "normalized_severity": 4,
            "entity": "PostgreSQL-prod-01",
            "application": "trading-engine",
            "message": "Response time degradation",
            "affected_services": ["trading-engine", "order-management"],
        },
        {
            "source": "moogsoft",
            "source_event_id": "MOO-001",
            "timestamp": base_time,
            "event_type": "aiops_alert",
            "severity": "CRITICAL",
            "normalized_severity": 5,
            "application": "trading-engine",
            "message": "Multiple alerts correlated",
            "affected_services": ["trading-engine", "order-management", "risk-calculator"],
        },
    ]


class TestEventRepository:
    """Tests for EventRepository."""

    def test_create_event(self, event_repo, sample_events):
        """Test creating a single event."""
        event_data = sample_events[0]
        event = event_repo.create(event_data)

        assert event.id is not None
        assert event.source == "splunk"
        assert event.application == "trading-engine"

    def test_create_many(self, event_repo, sample_events):
        """Test creating multiple events."""
        events = event_repo.create_many(sample_events)

        assert len(events) == 3
        assert all(e.id is not None for e in events)

    def test_get_by_id(self, event_repo, sample_events):
        """Test retrieving an event by ID."""
        event = event_repo.create(sample_events[0])
        retrieved = event_repo.get_by_id(event.id)

        assert retrieved is not None
        assert retrieved.id == event.id
        assert retrieved.source == event.source

    def test_get_by_source_id(self, event_repo, sample_events):
        """Test retrieving an event by source and source_event_id."""
        event_repo.create(sample_events[0])
        retrieved = event_repo.get_by_source_id("splunk", "SPL-001")

        assert retrieved is not None
        assert retrieved.source_event_id == "SPL-001"

    def test_get_recent(self, event_repo, sample_events):
        """Test getting recent events."""
        event_repo.create_many(sample_events)
        events = event_repo.get_recent(limit=10)

        assert len(events) == 3
        # Should be ordered by timestamp descending
        assert events[0].source == "moogsoft"  # Most recent

    def test_get_recent_with_filter(self, event_repo, sample_events):
        """Test getting recent events with source filter."""
        event_repo.create_many(sample_events)
        events = event_repo.get_recent(source="splunk")

        assert len(events) == 1
        assert events[0].source == "splunk"

    def test_get_by_time_window(self, event_repo, sample_events):
        """Test getting events within a time window."""
        event_repo.create_many(sample_events)

        start = datetime.utcnow() - timedelta(minutes=15)
        end = datetime.utcnow() + timedelta(minutes=1)

        events = event_repo.get_by_time_window(start, end)
        assert len(events) == 3

    def test_get_by_application(self, event_repo, sample_events):
        """Test getting events by application."""
        event_repo.create_many(sample_events)
        events = event_repo.get_by_application("trading-engine")

        assert len(events) == 3
        assert all(e.application == "trading-engine" for e in events)

    def test_search(self, event_repo, sample_events):
        """Test searching events by message."""
        event_repo.create_many(sample_events)
        events = event_repo.search("connection pool")

        assert len(events) == 1
        assert "connection pool" in events[0].message.lower()

    def test_update_priority(self, event_repo, sample_events):
        """Test updating event priority."""
        event = event_repo.create(sample_events[0])
        updated = event_repo.update_priority(event.id, 85.5, "P1")

        assert updated.priority_score == 85.5
        assert updated.priority_level == "P1"
        assert updated.processed is True

    def test_get_event_stats(self, event_repo, sample_events):
        """Test getting event statistics."""
        event_repo.create_many(sample_events)
        stats = event_repo.get_event_stats()

        assert stats["total"] == 3
        assert "splunk" in stats["by_source"]
        assert "dynatrace" in stats["by_source"]
        assert "moogsoft" in stats["by_source"]

    def test_mark_as_correlated(self, event_repo, sample_events):
        """Test marking events as correlated."""
        events = event_repo.create_many(sample_events)
        event_ids = [e.id for e in events[:2]]

        event_repo.mark_as_correlated(event_ids)

        # Refresh from database
        for event_id in event_ids:
            event = event_repo.get_by_id(event_id)
            assert event.correlated is True
