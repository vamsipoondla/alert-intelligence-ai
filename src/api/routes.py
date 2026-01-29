"""FastAPI routes for Alert Intelligence API."""

from datetime import datetime, timedelta
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.config import get_settings
from src.correlation.engine import CorrelationEngine
from src.ingestion.pipeline import IngestionPipeline
from src.storage.database import get_db, init_database
from src.storage.repository import (
    CorrelationRepository,
    EventRepository,
    HistoricalRepository,
)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="Alert Intelligence API",
        description="AI-Powered Alert Analysis for Enterprise Operations",
        version="0.1.0",
    )

    # Configure CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Initialize database on startup
    @app.on_event("startup")
    async def startup():
        init_database()

    return app


app = create_app()


# Request/Response Models
class EventCreate(BaseModel):
    """Event creation request."""

    timestamp: str
    source: str
    severity: str
    host: str | None = None
    application: str | None = None
    entity: str | None = None
    message: str | None = None
    description: str | None = None
    event_type: str | None = None
    metadata: dict[str, Any] | None = None
    metrics: dict[str, Any] | None = None


class EventResponse(BaseModel):
    """Event response."""

    id: int
    source: str
    timestamp: str
    severity: str
    normalized_severity: int
    host: str | None
    application: str | None
    message: str | None
    priority_level: str | None
    priority_score: float | None


class QueryRequest(BaseModel):
    """Natural language query request."""

    query: str


class QueryResponse(BaseModel):
    """Query response."""

    query: str
    response: str
    timestamp: str


class CorrelationGroupResponse(BaseModel):
    """Correlation group response."""

    id: int
    created_at: str
    priority_level: str | None
    confidence_score: float
    root_cause: str | None
    summary: str | None
    recommended_action: str | None
    event_count: int
    status: str


# Health Check
@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


# Events Endpoints
@app.get("/api/events", response_model=list[EventResponse])
async def list_events(
    limit: int = Query(20, ge=1, le=100),
    source: str | None = None,
    priority: str | None = None,
    hours: int = Query(24, ge=1, le=168),
):
    """List recent events with optional filters."""
    since = datetime.utcnow() - timedelta(hours=hours)

    with get_db() as session:
        repo = EventRepository(session)
        events = repo.get_recent(
            limit=limit,
            source=source,
            priority_level=priority,
            since=since,
        )

        return [
            EventResponse(
                id=e.id,
                source=e.source,
                timestamp=e.timestamp.isoformat(),
                severity=e.severity,
                normalized_severity=e.normalized_severity,
                host=e.host,
                application=e.application,
                message=e.message,
                priority_level=e.priority_level,
                priority_score=e.priority_score,
            )
            for e in events
        ]


@app.get("/api/events/{event_id}")
async def get_event(event_id: int):
    """Get a specific event by ID."""
    with get_db() as session:
        repo = EventRepository(session)
        event = repo.get_by_id(event_id)

        if not event:
            raise HTTPException(status_code=404, detail="Event not found")

        return event.to_dict()


@app.post("/api/events", response_model=EventResponse)
async def create_event(event: EventCreate):
    """Ingest a single event."""
    pipeline = IngestionPipeline()

    db_event = pipeline.ingest_single(event.model_dump())

    return EventResponse(
        id=db_event.id,
        source=db_event.source,
        timestamp=db_event.timestamp.isoformat(),
        severity=db_event.severity,
        normalized_severity=db_event.normalized_severity,
        host=db_event.host,
        application=db_event.application,
        message=db_event.message,
        priority_level=db_event.priority_level,
        priority_score=db_event.priority_score,
    )


@app.get("/api/events/search")
async def search_events(
    q: str = Query(..., min_length=2),
    limit: int = Query(20, ge=1, le=100),
    hours: int = Query(24, ge=1, le=168),
):
    """Search events by message content."""
    since = datetime.utcnow() - timedelta(hours=hours)

    with get_db() as session:
        repo = EventRepository(session)
        events = repo.search(q, since=since, limit=limit)

        return [e.to_dict() for e in events]


# Statistics Endpoints
@app.get("/api/stats")
async def get_stats(hours: int = Query(24, ge=1, le=168)):
    """Get event statistics."""
    pipeline = IngestionPipeline()
    return pipeline.get_stats(since_hours=hours)


# Correlation Endpoints
@app.get("/api/correlations", response_model=list[CorrelationGroupResponse])
async def list_correlations(
    limit: int = Query(20, ge=1, le=100),
    status: str | None = None,
):
    """List correlation groups."""
    with get_db() as session:
        repo = CorrelationRepository(session)
        groups = repo.get_recent_groups(limit=limit, status=status)

        return [
            CorrelationGroupResponse(
                id=g.id,
                created_at=g.created_at.isoformat(),
                priority_level=g.priority_level,
                confidence_score=g.confidence_score,
                root_cause=g.root_cause,
                summary=g.summary,
                recommended_action=g.recommended_action,
                event_count=g.event_count,
                status=g.status,
            )
            for g in groups
        ]


@app.get("/api/correlations/{group_id}")
async def get_correlation(group_id: int):
    """Get a specific correlation group with its events."""
    with get_db() as session:
        repo = CorrelationRepository(session)
        group = repo.get_by_id(group_id)

        if not group:
            raise HTTPException(status_code=404, detail="Correlation group not found")

        events = repo.get_events_for_group(group_id)

        return {
            "id": group.id,
            "created_at": group.created_at.isoformat(),
            "priority_level": group.priority_level,
            "confidence_score": group.confidence_score,
            "root_cause": group.root_cause,
            "summary": group.summary,
            "recommended_action": group.recommended_action,
            "status": group.status,
            "events": [e.to_dict() for e in events],
        }


@app.post("/api/correlations/{group_id}/status")
async def update_correlation_status(group_id: int, status: str):
    """Update the status of a correlation group."""
    valid_statuses = ["open", "acknowledged", "resolved"]
    if status not in valid_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Must be one of: {valid_statuses}",
        )

    with get_db() as session:
        repo = CorrelationRepository(session)
        group = repo.update_status(group_id, status)

        if not group:
            raise HTTPException(status_code=404, detail="Correlation group not found")

        return {"id": group.id, "status": group.status}


@app.post("/api/correlations/run")
async def run_correlation():
    """Trigger correlation analysis on uncorrelated events."""
    engine = CorrelationEngine()
    groups = engine.correlate_uncorrelated_events()

    return {
        "message": f"Created {len(groups)} correlation groups",
        "groups": [g.id for g in groups],
    }


# Query Endpoints
@app.post("/api/query", response_model=QueryResponse)
async def query(request: QueryRequest):
    """Answer a natural language query about events."""
    engine = CorrelationEngine()
    response = engine.answer_query(request.query)

    return QueryResponse(
        query=request.query,
        response=response,
        timestamp=datetime.utcnow().isoformat(),
    )


@app.get("/api/summary")
async def get_summary(hours: int = Query(1, ge=1, le=24)):
    """Get a natural language summary of the current situation."""
    engine = CorrelationEngine()
    summary = engine.get_situation_summary(hours=hours)

    return {
        "summary": summary,
        "period_hours": hours,
        "generated_at": datetime.utcnow().isoformat(),
    }


# Historical Incidents Endpoints
@app.get("/api/historical")
async def list_historical_incidents(
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(20, ge=1, le=100),
):
    """List historical incidents."""
    with get_db() as session:
        repo = HistoricalRepository(session)
        incidents = repo.get_recent(days=days, limit=limit)

        return [
            {
                "incident_id": inc.incident_id,
                "started_at": inc.started_at.isoformat(),
                "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
                "duration_minutes": inc.duration_minutes,
                "title": inc.title,
                "severity": inc.severity,
                "affected_services": inc.affected_services,
            }
            for inc in incidents
        ]


@app.get("/api/historical/{incident_id}")
async def get_historical_incident(incident_id: str):
    """Get a specific historical incident."""
    with get_db() as session:
        repo = HistoricalRepository(session)
        incident = repo.get_by_id(incident_id)

        if not incident:
            raise HTTPException(status_code=404, detail="Incident not found")

        return {
            "incident_id": incident.incident_id,
            "started_at": incident.started_at.isoformat(),
            "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
            "duration_minutes": incident.duration_minutes,
            "title": incident.title,
            "description": incident.description,
            "root_cause": incident.root_cause,
            "resolution": incident.resolution,
            "severity": incident.severity,
            "business_impact": incident.business_impact,
            "affected_services": incident.affected_services,
            "runbook_id": incident.runbook_id,
            "runbook_url": incident.runbook_url,
        }
