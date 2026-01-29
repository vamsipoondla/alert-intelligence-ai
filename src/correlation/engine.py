"""Correlation engine - orchestrates event correlation using LLM and analysis."""

import logging
from datetime import datetime, timedelta
from typing import Any

from src.analysis.anomaly import AnomalyDetector, PatternAnalyzer
from src.analysis.priority import PriorityScorer
from src.config import get_settings
from src.ingestion.schemas import EventBatch
from src.llm.client import ClaudeClient
from src.storage.database import get_db
from src.storage.models import CorrelationGroup, Event
from src.storage.repository import (
    CorrelationRepository,
    EventRepository,
    HistoricalRepository,
)

logger = logging.getLogger(__name__)


class CorrelationEngine:
    """Orchestrates AI-powered event correlation."""

    def __init__(self):
        self.settings = get_settings()
        self.llm_client = ClaudeClient()
        self.anomaly_detector = AnomalyDetector()
        self.pattern_analyzer = PatternAnalyzer()
        self.priority_scorer = PriorityScorer()

    def process_batch(self, batch: EventBatch) -> list[CorrelationGroup]:
        """
        Process a batch of events through the correlation pipeline.

        Steps:
        1. Run anomaly detection
        2. Calculate priority scores
        3. Find historical similar incidents
        4. Use LLM for correlation analysis
        5. Create correlation groups
        """
        if batch.size < self.settings.ingestion.min_batch_size:
            logger.info(f"Batch too small ({batch.size} events), skipping correlation")
            return []

        logger.info(f"Processing batch {batch.batch_id} with {batch.size} events")

        # Step 1: Anomaly detection
        events_data = [e.model_dump() for e in batch.events]
        anomaly_results = self.anomaly_detector.predict(events_data)
        anomaly_scores = {
            i: score for i, (score, _) in enumerate(anomaly_results)
        }

        # Step 2: Priority scoring
        priority_results = []
        for i, event in enumerate(batch.events):
            score, priority = self.priority_scorer.score_event(
                event.model_dump(),
                anomaly_score=anomaly_scores.get(i),
            )
            priority_results.append((i, score, priority))

        # Step 3: Get historical context
        affected_services = set()
        for event in batch.events:
            affected_services.update(event.affected_services)
            if event.application:
                affected_services.add(event.application)

        historical_context = self._get_historical_context(list(affected_services))

        # Step 4: LLM correlation analysis
        try:
            analysis = self.llm_client.analyze_events(
                events_data,
                historical_context=historical_context,
            )
        except Exception as e:
            logger.error(f"LLM analysis failed: {e}")
            analysis = self._fallback_analysis(batch)

        # Step 5: Create correlation groups
        groups = self._create_correlation_groups(batch, analysis, priority_results)

        return groups

    def _get_historical_context(
        self,
        services: list[str],
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Retrieve historical incidents for context."""
        with get_db() as session:
            repo = HistoricalRepository(session)
            incidents = repo.search_similar(services=services, limit=limit)

            return [
                {
                    "incident_id": inc.incident_id,
                    "title": inc.title,
                    "root_cause": inc.root_cause,
                    "resolution": inc.resolution,
                    "affected_services": inc.affected_services,
                    "duration_minutes": inc.duration_minutes,
                }
                for inc in incidents
            ]

    def _fallback_analysis(self, batch: EventBatch) -> dict[str, Any]:
        """Fallback analysis when LLM is unavailable."""
        # Group events by application/service
        groups: dict[str, list[int]] = {}
        for i, event in enumerate(batch.events):
            key = event.application or event.entity or "unknown"
            if key not in groups:
                groups[key] = []
            groups[key].append(i)

        correlated_groups = [
            {
                "group_id": i + 1,
                "event_ids": indices,
                "relationship": f"Same application: {app}",
            }
            for i, (app, indices) in enumerate(groups.items())
            if len(indices) > 1
        ]

        return {
            "correlated_groups": correlated_groups,
            "root_cause": "Unable to determine (LLM unavailable)",
            "confidence_score": 30,
            "recommended_action": "Manual investigation required",
        }

    def _create_correlation_groups(
        self,
        batch: EventBatch,
        analysis: dict[str, Any],
        priority_results: list[tuple[int, float, str]],
    ) -> list[CorrelationGroup]:
        """Create correlation group records from analysis results."""
        created_groups = []
        correlated_groups = analysis.get("correlated_groups", [])

        if not correlated_groups:
            return []

        # First, we need to store events in DB and get their IDs
        with get_db() as session:
            event_repo = EventRepository(session)
            correlation_repo = CorrelationRepository(session)

            # Store events with priority scores
            db_events = []
            for i, event in enumerate(batch.events):
                event_data = event.to_db_dict()
                # Add priority from results
                _, score, priority = priority_results[i]
                event_data["priority_score"] = score
                event_data["priority_level"] = priority
                event_data["processed"] = True

                db_event = event_repo.create(event_data)
                db_events.append(db_event)

            # Create correlation groups
            for group_data in correlated_groups:
                event_indices = group_data.get("event_ids", [])
                if not event_indices:
                    continue

                # Get the actual Event objects for this group
                group_events = []
                for idx in event_indices:
                    if isinstance(idx, int) and 0 <= idx < len(db_events):
                        group_events.append(db_events[idx])

                if len(group_events) < 2:
                    continue

                # Create the correlation group
                group = correlation_repo.create_group(
                    events=group_events,
                    root_cause=analysis.get("root_cause"),
                    confidence_score=analysis.get("confidence_score", 0),
                    summary=group_data.get("relationship"),
                    recommended_action=analysis.get("recommended_action"),
                )
                created_groups.append(group)

        logger.info(f"Created {len(created_groups)} correlation groups")
        return created_groups

    def correlate_uncorrelated_events(self) -> list[CorrelationGroup]:
        """Find and correlate events that haven't been correlated yet."""
        with get_db() as session:
            repo = EventRepository(session)
            events = repo.get_uncorrelated_events(
                time_window_minutes=self.settings.correlation.time_window_minutes,
                limit=self.settings.correlation.max_events_per_analysis,
            )

        if len(events) < self.settings.ingestion.min_batch_size:
            return []

        # Convert to EventBatch format
        from src.ingestion.schemas import NormalizedEvent

        normalized = [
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

        batch = EventBatch.from_events(normalized)
        return self.process_batch(batch)

    def get_situation_summary(self, hours: int = 1) -> str:
        """Get a natural language summary of the current situation."""
        with get_db() as session:
            repo = EventRepository(session)
            since = datetime.utcnow() - timedelta(hours=hours)
            events = repo.get_recent(limit=50, since=since)

        if not events:
            return "No significant events in the specified time range."

        events_data = [e.to_dict() for e in events]

        try:
            return self.llm_client.summarize_situation(
                events_data,
                time_range=f"last {hours} hour(s)",
            )
        except Exception as e:
            logger.error(f"Failed to generate summary: {e}")
            # Fallback summary
            by_severity: dict[str, int] = {}
            for event in events:
                by_severity[event.severity] = by_severity.get(event.severity, 0) + 1

            summary_parts = [
                f"Found {len(events)} events in the last {hours} hour(s).",
                "Severity breakdown: " + ", ".join(
                    f"{sev}: {count}" for sev, count in sorted(by_severity.items())
                ),
            ]
            return " ".join(summary_parts)

    def answer_query(self, query: str) -> str:
        """Answer a natural language query about events."""
        # Build context from recent events and correlations
        with get_db() as session:
            event_repo = EventRepository(session)
            correlation_repo = CorrelationRepository(session)

            since = datetime.utcnow() - timedelta(hours=24)
            recent_events = event_repo.get_recent(limit=20, since=since)
            open_groups = correlation_repo.get_open_groups()
            stats = event_repo.get_event_stats(since=since)

        context = {
            "recent_events": [e.to_dict() for e in recent_events[:10]],
            "open_correlation_groups": len(open_groups),
            "event_stats": stats,
            "query_time": datetime.utcnow().isoformat(),
        }

        try:
            return self.llm_client.answer_query(query, context)
        except Exception as e:
            logger.error(f"Failed to answer query: {e}")
            return f"Unable to process query: {e}. Please check ANTHROPIC_API_KEY is set."
