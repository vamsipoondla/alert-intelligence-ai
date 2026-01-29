"""Event ingestion pipeline - handles event loading, normalization, and storage."""

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from src.config import get_settings
from src.ingestion.normalizer import EventNormalizer
from src.ingestion.schemas import EventBatch, NormalizedEvent
from src.storage.database import get_db
from src.storage.models import Event
from src.storage.repository import EventRepository

logger = logging.getLogger(__name__)


class IngestionPipeline:
    """Pipeline for ingesting events from various sources."""

    def __init__(self):
        self.settings = get_settings()
        self.normalizer = EventNormalizer()
        self._event_buffer: list[NormalizedEvent] = []
        self._last_flush: datetime = datetime.utcnow()

    def ingest_file(self, file_path: Path | str) -> list[Event]:
        """Ingest events from a JSON file."""
        file_path = Path(file_path)

        if not file_path.exists():
            raise FileNotFoundError(f"Event file not found: {file_path}")

        with open(file_path) as f:
            content = f.read()

        # Handle both single events and arrays
        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON from {file_path}: {e}")
            raise

        if isinstance(data, list):
            raw_events = data
        else:
            raw_events = [data]

        return self.ingest_events(raw_events)

    def ingest_directory(self, directory: Path | str) -> list[Event]:
        """Ingest all JSON files from a directory."""
        directory = Path(directory)

        if not directory.exists():
            raise FileNotFoundError(f"Directory not found: {directory}")

        all_events = []
        for json_file in sorted(directory.glob("*.json")):
            try:
                events = self.ingest_file(json_file)
                all_events.extend(events)
                logger.info(f"Ingested {len(events)} events from {json_file.name}")
            except Exception as e:
                logger.error(f"Failed to ingest {json_file}: {e}")

        return all_events

    def ingest_events(self, raw_events: list[dict[str, Any]]) -> list[Event]:
        """Ingest a list of raw events."""
        # Normalize events
        normalized = self.normalizer.normalize_batch(raw_events)

        # Store in database
        with get_db() as session:
            repo = EventRepository(session)
            db_events = repo.create_many([e.to_db_dict() for e in normalized])
            logger.info(f"Stored {len(db_events)} events in database")
            return db_events

    def ingest_single(self, raw_event: dict[str, Any]) -> Event:
        """Ingest a single raw event."""
        normalized = self.normalizer.normalize(raw_event)

        with get_db() as session:
            repo = EventRepository(session)
            db_event = repo.create(normalized.to_db_dict())
            return db_event

    def add_to_buffer(self, raw_event: dict[str, Any]) -> None:
        """Add an event to the buffer for batch processing."""
        normalized = self.normalizer.normalize(raw_event)
        self._event_buffer.append(normalized)

        # Auto-flush if buffer is full or time window exceeded
        if self._should_flush():
            self.flush_buffer()

    def _should_flush(self) -> bool:
        """Check if buffer should be flushed."""
        if len(self._event_buffer) >= self.settings.ingestion.max_batch_size:
            return True

        time_since_flush = datetime.utcnow() - self._last_flush
        if time_since_flush.total_seconds() >= self.settings.ingestion.batch_window_seconds:
            return True

        return False

    def flush_buffer(self) -> list[Event]:
        """Flush the event buffer to storage."""
        if not self._event_buffer:
            return []

        with get_db() as session:
            repo = EventRepository(session)
            db_events = repo.create_many([e.to_db_dict() for e in self._event_buffer])

        self._event_buffer = []
        self._last_flush = datetime.utcnow()

        logger.info(f"Flushed {len(db_events)} events to storage")
        return db_events

    def get_pending_batch(self) -> EventBatch:
        """Get a batch of pending events for analysis."""
        with get_db() as session:
            repo = EventRepository(session)
            events = repo.get_unprocessed_batch(
                batch_size=self.settings.ingestion.max_batch_size,
                older_than_minutes=1,
            )

        normalized_events = [
            NormalizedEvent(
                source=e.source,
                source_event_id=e.source_event_id,
                timestamp=e.timestamp,
                event_type=e.event_type,
                severity=e.severity,
                normalized_severity=e.normalized_severity,
                host=e.host,
                application=e.application,
                entity=e.entity,
                environment=e.environment,
                datacenter=e.datacenter,
                title=e.title,
                message=e.message,
                description=e.description,
                affected_services=e.affected_services or [],
                metrics=e.metrics,
                metadata=e.metadata,
            )
            for e in events
        ]

        return EventBatch.from_events(
            normalized_events,
            batch_id=f"batch-{uuid4().hex[:8]}",
        )

    def get_events_for_correlation(
        self,
        time_window_minutes: int | None = None,
    ) -> EventBatch:
        """Get uncorrelated events within a time window for correlation analysis."""
        window = time_window_minutes or self.settings.correlation.time_window_minutes

        with get_db() as session:
            repo = EventRepository(session)
            events = repo.get_uncorrelated_events(
                time_window_minutes=window,
                limit=self.settings.correlation.max_events_per_analysis,
            )

        normalized_events = [
            NormalizedEvent(
                source=e.source,
                source_event_id=e.source_event_id,
                timestamp=e.timestamp,
                event_type=e.event_type,
                severity=e.severity,
                normalized_severity=e.normalized_severity,
                host=e.host,
                application=e.application,
                entity=e.entity,
                environment=e.environment,
                datacenter=e.datacenter,
                title=e.title,
                message=e.message,
                description=e.description,
                affected_services=e.affected_services or [],
                metrics=e.metrics,
                metadata=e.metadata,
            )
            for e in events
        ]

        return EventBatch.from_events(normalized_events)

    def get_stats(self, since_hours: int = 24) -> dict[str, Any]:
        """Get ingestion statistics."""
        since = datetime.utcnow() - timedelta(hours=since_hours)

        with get_db() as session:
            repo = EventRepository(session)
            stats = repo.get_event_stats(since=since)

        return {
            "period_hours": since_hours,
            "buffer_size": len(self._event_buffer),
            **stats,
        }
