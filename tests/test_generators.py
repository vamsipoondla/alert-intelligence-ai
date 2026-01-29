"""Tests for sample event generators."""

from datetime import datetime

import pytest

from src.ingestion.generators import EventGenerator, ScenarioGenerator


@pytest.fixture
def generator():
    """Create an event generator."""
    return EventGenerator()


@pytest.fixture
def scenario_generator():
    """Create a scenario generator."""
    return ScenarioGenerator()


class TestEventGenerator:
    """Tests for EventGenerator."""

    def test_splunk_event(self, generator):
        """Test generating a Splunk event."""
        event = generator.splunk_event(
            host="app-server-01",
            application="trading-engine",
            severity="ERROR",
            message="Test error message",
        )

        assert event["source"] == "splunk"
        assert event["host"] == "app-server-01"
        assert event["application"] == "trading-engine"
        assert event["severity"] == "ERROR"
        assert event["message"] == "Test error message"
        assert "timestamp" in event

    def test_dynatrace_event(self, generator):
        """Test generating a Dynatrace event."""
        event = generator.dynatrace_event(
            entity="PostgreSQL-prod-01",
            severity="HIGH",
            problem_title="Database issue",
            metrics={"response_time": 500},
        )

        assert event["source"] == "dynatrace"
        assert event["entity"] == "PostgreSQL-prod-01"
        assert event["severity"] == "HIGH"
        assert event["problem_title"] == "Database issue"
        assert event["metrics"]["response_time"] == 500

    def test_moogsoft_event(self, generator):
        """Test generating a Moogsoft event."""
        event = generator.moogsoft_event(
            severity="CRITICAL",
            description="Multiple correlated alerts",
            affected_services=["trading-engine", "order-management"],
            correlated_events=5,
        )

        assert event["source"] == "moogsoft"
        assert event["severity"] == "CRITICAL"
        assert event["correlated_events"] == 5
        assert "trading-engine" in event["affected_services"]

    def test_timestamp_offset(self, generator):
        """Test timestamp offset."""
        event1 = generator.splunk_event(
            host="test",
            application="test",
            severity="INFO",
            message="Test",
            offset_seconds=0,
        )

        event2 = generator.splunk_event(
            host="test",
            application="test",
            severity="INFO",
            message="Test",
            offset_seconds=60,
        )

        ts1 = datetime.fromisoformat(event1["timestamp"].replace("Z", "+00:00"))
        ts2 = datetime.fromisoformat(event2["timestamp"].replace("Z", "+00:00"))

        diff = (ts2 - ts1).total_seconds()
        assert diff == 60


class TestScenarioGenerator:
    """Tests for ScenarioGenerator."""

    def test_database_cascade_scenario(self, scenario_generator):
        """Test generating database cascade scenario."""
        events = scenario_generator.database_cascade_scenario()

        assert len(events) > 5  # Should have multiple events
        sources = set(e["source"] for e in events)
        assert "splunk" in sources
        assert "dynatrace" in sources
        assert "moogsoft" in sources

        # Should have progression of severities
        severities = [e["severity"] for e in events]
        assert "CRITICAL" in severities

    def test_network_latency_scenario(self, scenario_generator):
        """Test generating network latency scenario."""
        events = scenario_generator.network_latency_scenario()

        assert len(events) > 3
        # Should mention latency or network
        messages = " ".join(
            e.get("message", "") + e.get("problem_title", "") + e.get("description", "")
            for e in events
        )
        assert "latency" in messages.lower() or "network" in messages.lower()

    def test_memory_leak_scenario(self, scenario_generator):
        """Test generating memory leak scenario."""
        events = scenario_generator.memory_leak_scenario()

        assert len(events) > 3
        # Should mention memory or heap
        messages = " ".join(
            e.get("message", "") + e.get("problem_title", "") for e in events
        )
        assert "memory" in messages.lower() or "heap" in messages.lower()

    def test_kafka_broker_failure_scenario(self, scenario_generator):
        """Test generating Kafka broker failure scenario."""
        events = scenario_generator.kafka_broker_failure_scenario()

        assert len(events) > 3
        # Should mention kafka or broker
        messages = " ".join(
            e.get("message", "")
            + e.get("problem_title", "")
            + e.get("description", "")
            for e in events
        )
        assert "kafka" in messages.lower() or "broker" in messages.lower()

    def test_all_scenarios(self, scenario_generator):
        """Test generating all scenarios."""
        events = scenario_generator.generate_all_scenarios()

        assert len(events) > 20  # Should have many events across scenarios

        sources = set(e["source"] for e in events)
        assert len(sources) == 3  # All three sources

    def test_noise_events(self, scenario_generator):
        """Test generating noise events."""
        noise = scenario_generator.generate_noise_events(count=20)

        assert len(noise) == 20

        # Noise should be mostly INFO/DEBUG
        severities = [e["severity"] for e in noise]
        low_severity_count = sum(1 for s in severities if s in ["INFO", "DEBUG"])
        assert low_severity_count > len(noise) / 2

    def test_events_have_required_fields(self, scenario_generator):
        """Test that all events have required fields."""
        events = scenario_generator.generate_all_scenarios()

        required_fields = ["timestamp", "source", "severity"]

        for event in events:
            for field in required_fields:
                assert field in event, f"Missing {field} in event"
