"""Pytest configuration and shared fixtures."""

import os
import sys
from pathlib import Path

import pytest

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Set test environment
os.environ["ANTHROPIC_API_KEY"] = "test-key-not-real"


@pytest.fixture(scope="session")
def project_root():
    """Get project root directory."""
    return Path(__file__).parent.parent


@pytest.fixture(scope="session")
def sample_splunk_event():
    """Sample Splunk event for testing."""
    return {
        "timestamp": "2025-01-28T14:23:45Z",
        "source": "splunk",
        "severity": "ERROR",
        "host": "app-server-03",
        "application": "trading-engine",
        "message": "Database connection pool exhausted: max_connections=100",
        "event_type": "application_error",
        "metadata": {
            "environment": "production",
            "datacenter": "us-east-1",
        },
    }


@pytest.fixture(scope="session")
def sample_dynatrace_event():
    """Sample Dynatrace event for testing."""
    return {
        "timestamp": "2025-01-28T14:23:47Z",
        "source": "dynatrace",
        "severity": "HIGH",
        "entity": "PostgreSQL-prod-01",
        "problem_title": "Response time degradation",
        "event_type": "performance_degradation",
        "metrics": {
            "response_time_p95": 2500,
            "baseline": 150,
            "affected_services": ["trading-engine", "order-management"],
        },
    }


@pytest.fixture(scope="session")
def sample_moogsoft_event():
    """Sample Moogsoft event for testing."""
    return {
        "timestamp": "2025-01-28T14:24:00Z",
        "source": "moogsoft",
        "severity": "CRITICAL",
        "alert_id": "MOO-2025-001234",
        "description": "Multiple alerts correlated: DB performance + App errors",
        "correlated_events": 15,
        "affected_services": ["trading-engine"],
    }


@pytest.fixture
def sample_events_batch(sample_splunk_event, sample_dynatrace_event, sample_moogsoft_event):
    """A batch of sample events from different sources."""
    return [sample_splunk_event, sample_dynatrace_event, sample_moogsoft_event]
