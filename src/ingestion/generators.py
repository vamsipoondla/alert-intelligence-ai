"""Sample event generators for POC - creates realistic cascading failure scenarios."""

import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from src.config import DATA_DIR


class EventGenerator:
    """Generates realistic sample events for testing."""

    # Infrastructure components
    HOSTS = {
        "app": ["app-server-01", "app-server-02", "app-server-03", "app-server-04"],
        "db": ["postgres-prod-01", "postgres-prod-02", "postgres-replica-01"],
        "cache": ["redis-cluster-01", "redis-cluster-02"],
        "queue": ["kafka-broker-01", "kafka-broker-02", "kafka-broker-03"],
        "web": ["nginx-lb-01", "nginx-lb-02"],
    }

    APPLICATIONS = [
        "trading-engine",
        "order-management",
        "risk-calculator",
        "market-data-feed",
        "pricing-service",
        "settlement-service",
        "reporting-service",
        "notification-service",
    ]

    ENVIRONMENTS = ["production", "staging"]
    DATACENTERS = ["us-east-1", "us-west-2", "eu-west-1"]

    def __init__(self, base_time: datetime | None = None):
        self.base_time = base_time or datetime.utcnow()

    def _timestamp(self, offset_seconds: int = 0) -> str:
        """Generate ISO timestamp with offset."""
        ts = self.base_time + timedelta(seconds=offset_seconds)
        return ts.strftime("%Y-%m-%dT%H:%M:%SZ")

    def splunk_event(
        self,
        host: str,
        application: str,
        severity: str,
        message: str,
        event_type: str = "application_error",
        offset_seconds: int = 0,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Generate a Splunk event."""
        return {
            "timestamp": self._timestamp(offset_seconds),
            "source": "splunk",
            "severity": severity,
            "host": host,
            "application": application,
            "message": message,
            "event_type": event_type,
            "metadata": {
                "environment": kwargs.get("environment", "production"),
                "datacenter": kwargs.get("datacenter", "us-east-1"),
                **kwargs.get("extra_metadata", {}),
            },
        }

    def dynatrace_event(
        self,
        entity: str,
        severity: str,
        problem_title: str,
        event_type: str = "performance_degradation",
        offset_seconds: int = 0,
        metrics: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Generate a Dynatrace event."""
        return {
            "timestamp": self._timestamp(offset_seconds),
            "source": "dynatrace",
            "severity": severity,
            "entity": entity,
            "problem_title": problem_title,
            "event_type": event_type,
            "metrics": metrics or {},
            "problem_id": f"DT-{uuid4().hex[:8].upper()}",
        }

    def moogsoft_event(
        self,
        severity: str,
        description: str,
        affected_services: list[str],
        correlated_events: int = 1,
        offset_seconds: int = 0,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Generate a Moogsoft event."""
        return {
            "timestamp": self._timestamp(offset_seconds),
            "source": "moogsoft",
            "severity": severity,
            "alert_id": f"MOO-{datetime.now().year}-{random.randint(100000, 999999)}",
            "description": description,
            "correlated_events": correlated_events,
            "affected_services": affected_services,
            "event_type": "aiops_alert",
        }


class ScenarioGenerator:
    """Generates realistic cascading failure scenarios."""

    def __init__(self, base_time: datetime | None = None):
        self.base_time = base_time or datetime.utcnow()
        self.gen = EventGenerator(self.base_time)

    def database_cascade_scenario(self) -> list[dict[str, Any]]:
        """
        Scenario: Database connection pool exhaustion causing cascading failures.

        Timeline:
        1. Database starts showing slow queries (Dynatrace)
        2. Connection pool exhaustion errors in app servers (Splunk)
        3. Response time degradation detected (Dynatrace)
        4. Multiple services start failing (Splunk)
        5. Moogsoft correlates the alerts
        """
        events = []

        # T+0: Initial database slowdown detected by Dynatrace
        events.append(
            self.gen.dynatrace_event(
                entity="PostgreSQL-prod-01",
                severity="MEDIUM",
                problem_title="Increased query execution time",
                event_type="performance_degradation",
                offset_seconds=0,
                metrics={
                    "avg_query_time_ms": 850,
                    "baseline_ms": 50,
                    "active_connections": 95,
                    "max_connections": 100,
                },
            )
        )

        # T+15s: First app server notices connection issues
        events.append(
            self.gen.splunk_event(
                host="app-server-03",
                application="trading-engine",
                severity="WARN",
                message="Database connection pool running low: 5/100 available",
                event_type="resource_warning",
                offset_seconds=15,
            )
        )

        # T+30s: Connection pool exhausted
        events.append(
            self.gen.splunk_event(
                host="app-server-03",
                application="trading-engine",
                severity="ERROR",
                message="Database connection pool exhausted: max_connections=100, waiting=23",
                event_type="application_error",
                offset_seconds=30,
            )
        )

        # T+32s: Another app server affected
        events.append(
            self.gen.splunk_event(
                host="app-server-01",
                application="trading-engine",
                severity="ERROR",
                message="Database connection pool exhausted: max_connections=100, waiting=18",
                event_type="application_error",
                offset_seconds=32,
            )
        )

        # T+35s: Dynatrace detects severe response time degradation
        events.append(
            self.gen.dynatrace_event(
                entity="trading-engine",
                severity="HIGH",
                problem_title="Response time degradation",
                event_type="performance_degradation",
                offset_seconds=35,
                metrics={
                    "response_time_p95": 2500,
                    "baseline": 150,
                    "affected_services": ["trading-engine", "order-management"],
                    "error_rate_percent": 12.5,
                },
            )
        )

        # T+40s: Downstream service affected
        events.append(
            self.gen.splunk_event(
                host="app-server-02",
                application="order-management",
                severity="ERROR",
                message="Timeout waiting for trading-engine response: 30000ms exceeded",
                event_type="timeout_error",
                offset_seconds=40,
            )
        )

        # T+45s: Transaction failures start occurring
        events.append(
            self.gen.splunk_event(
                host="app-server-03",
                application="trading-engine",
                severity="CRITICAL",
                message="Trade execution failed: Unable to acquire database connection within timeout",
                event_type="transaction_error",
                offset_seconds=45,
                extra_metadata={"trade_id": "TRD-2025012812345", "symbol": "AAPL"},
            )
        )

        # T+50s: Risk calculator affected
        events.append(
            self.gen.splunk_event(
                host="app-server-04",
                application="risk-calculator",
                severity="ERROR",
                message="Position calculation failed: trading-engine unavailable",
                event_type="dependency_error",
                offset_seconds=50,
            )
        )

        # T+55s: Dynatrace problem escalation
        events.append(
            self.gen.dynatrace_event(
                entity="PostgreSQL-prod-01",
                severity="CRITICAL",
                problem_title="Database connection saturation",
                event_type="resource_exhaustion",
                offset_seconds=55,
                metrics={
                    "active_connections": 100,
                    "max_connections": 100,
                    "waiting_queries": 47,
                    "avg_wait_time_ms": 5200,
                },
            )
        )

        # T+60s: Moogsoft correlation
        events.append(
            self.gen.moogsoft_event(
                severity="CRITICAL",
                description="Multiple alerts correlated: Database connection saturation causing trading system degradation",
                affected_services=["trading-engine", "order-management", "risk-calculator"],
                correlated_events=8,
                offset_seconds=60,
            )
        )

        return events

    def network_latency_scenario(self) -> list[dict[str, Any]]:
        """
        Scenario: Network latency spike between datacenters causing service degradation.
        """
        events = []

        # T+0: Network latency spike detected
        events.append(
            self.gen.dynatrace_event(
                entity="network-us-east-1-to-eu-west-1",
                severity="MEDIUM",
                problem_title="Network latency spike between datacenters",
                event_type="network_issue",
                offset_seconds=0,
                metrics={
                    "latency_ms": 250,
                    "baseline_ms": 45,
                    "packet_loss_percent": 0.5,
                },
            )
        )

        # T+10s: Market data feed delays
        events.append(
            self.gen.splunk_event(
                host="app-server-01",
                application="market-data-feed",
                severity="WARN",
                message="Market data update delayed: 200ms above threshold",
                event_type="latency_warning",
                offset_seconds=10,
            )
        )

        # T+20s: Pricing service stale data warning
        events.append(
            self.gen.splunk_event(
                host="app-server-02",
                application="pricing-service",
                severity="WARN",
                message="Using stale pricing data: last update 500ms ago",
                event_type="data_staleness",
                offset_seconds=20,
            )
        )

        # T+30s: Trading engine quote rejection
        events.append(
            self.gen.splunk_event(
                host="app-server-03",
                application="trading-engine",
                severity="ERROR",
                message="Quote rejected: pricing data too stale for execution",
                event_type="business_error",
                offset_seconds=30,
                extra_metadata={"symbol": "MSFT", "staleness_ms": 750},
            )
        )

        # T+35s: Dynatrace service impact
        events.append(
            self.gen.dynatrace_event(
                entity="pricing-service",
                severity="HIGH",
                problem_title="Service response time degradation",
                event_type="performance_degradation",
                offset_seconds=35,
                metrics={
                    "response_time_p95": 890,
                    "baseline": 120,
                    "affected_services": ["pricing-service", "trading-engine"],
                },
            )
        )

        # T+45s: Moogsoft correlation
        events.append(
            self.gen.moogsoft_event(
                severity="MAJOR",
                description="Network latency causing pricing and trading degradation",
                affected_services=["market-data-feed", "pricing-service", "trading-engine"],
                correlated_events=5,
                offset_seconds=45,
            )
        )

        return events

    def memory_leak_scenario(self) -> list[dict[str, Any]]:
        """
        Scenario: Memory leak in risk calculator causing gradual degradation.
        """
        events = []

        # T+0: First memory warning
        events.append(
            self.gen.dynatrace_event(
                entity="app-server-04",
                severity="LOW",
                problem_title="JVM heap usage above 70%",
                event_type="resource_warning",
                offset_seconds=0,
                metrics={
                    "heap_used_mb": 5600,
                    "heap_max_mb": 8192,
                    "gc_pause_ms": 150,
                },
            )
        )

        # T+300s (5 min): Memory continuing to grow
        events.append(
            self.gen.splunk_event(
                host="app-server-04",
                application="risk-calculator",
                severity="WARN",
                message="GC overhead increasing: 15% CPU spent on garbage collection",
                event_type="performance_warning",
                offset_seconds=300,
            )
        )

        # T+600s (10 min): Critical memory level
        events.append(
            self.gen.dynatrace_event(
                entity="app-server-04",
                severity="HIGH",
                problem_title="JVM heap usage critical",
                event_type="resource_exhaustion",
                offset_seconds=600,
                metrics={
                    "heap_used_mb": 7500,
                    "heap_max_mb": 8192,
                    "gc_pause_ms": 800,
                    "gc_overhead_percent": 25,
                },
            )
        )

        # T+650s: Risk calculations slowing down
        events.append(
            self.gen.splunk_event(
                host="app-server-04",
                application="risk-calculator",
                severity="ERROR",
                message="Risk calculation timeout: position calculation took 45000ms",
                event_type="timeout_error",
                offset_seconds=650,
            )
        )

        # T+700s: Trading engine affected
        events.append(
            self.gen.splunk_event(
                host="app-server-03",
                application="trading-engine",
                severity="ERROR",
                message="Pre-trade risk check failed: risk-calculator timeout",
                event_type="dependency_error",
                offset_seconds=700,
            )
        )

        # T+720s: OOM imminent
        events.append(
            self.gen.dynatrace_event(
                entity="risk-calculator",
                severity="CRITICAL",
                problem_title="Out of memory imminent",
                event_type="resource_exhaustion",
                offset_seconds=720,
                metrics={
                    "heap_used_mb": 8000,
                    "heap_max_mb": 8192,
                    "gc_pause_ms": 2500,
                    "requests_queued": 156,
                },
            )
        )

        # T+750s: Moogsoft alert
        events.append(
            self.gen.moogsoft_event(
                severity="CRITICAL",
                description="Memory exhaustion in risk-calculator impacting trading operations",
                affected_services=["risk-calculator", "trading-engine"],
                correlated_events=6,
                offset_seconds=750,
            )
        )

        return events

    def kafka_broker_failure_scenario(self) -> list[dict[str, Any]]:
        """
        Scenario: Kafka broker failure causing message queue backup.
        """
        events = []

        # T+0: Broker health check failure
        events.append(
            self.gen.dynatrace_event(
                entity="kafka-broker-02",
                severity="HIGH",
                problem_title="Kafka broker health check failed",
                event_type="availability_issue",
                offset_seconds=0,
                metrics={
                    "under_replicated_partitions": 12,
                    "offline_partitions": 0,
                    "controller_active": False,
                },
            )
        )

        # T+5s: Leader election triggered
        events.append(
            self.gen.splunk_event(
                host="kafka-broker-01",
                application="kafka",
                severity="WARN",
                message="Leader election triggered for 12 partitions: broker-02 unreachable",
                event_type="cluster_event",
                offset_seconds=5,
            )
        )

        # T+15s: Consumer lag increasing
        events.append(
            self.gen.dynatrace_event(
                entity="kafka-consumer-group-trading",
                severity="MEDIUM",
                problem_title="Consumer lag increasing",
                event_type="performance_degradation",
                offset_seconds=15,
                metrics={
                    "consumer_lag": 15000,
                    "baseline_lag": 100,
                    "partitions_affected": 4,
                },
            )
        )

        # T+30s: Order management processing delays
        events.append(
            self.gen.splunk_event(
                host="app-server-02",
                application="order-management",
                severity="WARN",
                message="Order processing delayed: Kafka consumer lag 15000 messages",
                event_type="processing_delay",
                offset_seconds=30,
            )
        )

        # T+45s: Trade confirmations delayed
        events.append(
            self.gen.splunk_event(
                host="app-server-01",
                application="settlement-service",
                severity="ERROR",
                message="Trade confirmation timeout: message not received within SLA",
                event_type="sla_breach",
                offset_seconds=45,
                extra_metadata={"trade_id": "TRD-2025012898765", "sla_seconds": 30},
            )
        )

        # T+60s: Moogsoft correlation
        events.append(
            self.gen.moogsoft_event(
                severity="MAJOR",
                description="Kafka broker failure causing downstream processing delays",
                affected_services=["order-management", "settlement-service", "trading-engine"],
                correlated_events=5,
                offset_seconds=60,
            )
        )

        return events

    def generate_all_scenarios(self) -> list[dict[str, Any]]:
        """Generate all scenarios with time offsets to simulate real timeline."""
        all_events = []

        # Scenario 1: Database cascade (most critical)
        db_events = self.database_cascade_scenario()
        all_events.extend(db_events)

        # Scenario 2: Network latency (starts 5 minutes later)
        self.gen.base_time = self.base_time + timedelta(minutes=5)
        network_events = self.network_latency_scenario()
        all_events.extend(network_events)

        # Scenario 3: Memory leak (starts 10 minutes later)
        self.gen.base_time = self.base_time + timedelta(minutes=10)
        memory_events = self.memory_leak_scenario()
        all_events.extend(memory_events)

        # Scenario 4: Kafka failure (starts 20 minutes later)
        self.gen.base_time = self.base_time + timedelta(minutes=20)
        kafka_events = self.kafka_broker_failure_scenario()
        all_events.extend(kafka_events)

        return all_events

    def generate_noise_events(self, count: int = 50) -> list[dict[str, Any]]:
        """Generate background noise events (normal operations)."""
        events = []

        for i in range(count):
            event_type = random.choice(["info", "debug", "routine"])

            if event_type == "info":
                events.append(
                    self.gen.splunk_event(
                        host=random.choice(EventGenerator.HOSTS["app"]),
                        application=random.choice(EventGenerator.APPLICATIONS),
                        severity="INFO",
                        message=random.choice([
                            "Service health check passed",
                            "Configuration reload completed",
                            "Cache refresh completed successfully",
                            "Scheduled job completed: daily_report",
                            "Connection pool stats: 20/100 in use",
                        ]),
                        event_type="operational",
                        offset_seconds=random.randint(0, 3600),
                    )
                )
            elif event_type == "debug":
                events.append(
                    self.gen.splunk_event(
                        host=random.choice(EventGenerator.HOSTS["app"]),
                        application=random.choice(EventGenerator.APPLICATIONS),
                        severity="DEBUG",
                        message=random.choice([
                            "Request processed: /api/v1/health",
                            "Database query executed: 12ms",
                            "Cache hit for key: user_preferences",
                            "WebSocket connection established",
                        ]),
                        event_type="debug",
                        offset_seconds=random.randint(0, 3600),
                    )
                )
            else:
                events.append(
                    self.gen.dynatrace_event(
                        entity=random.choice(EventGenerator.APPLICATIONS),
                        severity="INFO",
                        problem_title="Synthetic monitor passed",
                        event_type="synthetic_check",
                        offset_seconds=random.randint(0, 3600),
                        metrics={
                            "response_time_ms": random.randint(50, 200),
                            "availability_percent": 100,
                        },
                    )
                )

        return events


def generate_sample_data(output_dir: Path | None = None) -> dict[str, Path]:
    """Generate all sample data files for the POC."""
    output_dir = output_dir or DATA_DIR / "sample_events"
    output_dir.mkdir(parents=True, exist_ok=True)

    generator = ScenarioGenerator()
    files_created = {}

    # Generate scenario events
    scenarios = {
        "database_cascade": generator.database_cascade_scenario(),
        "network_latency": generator.network_latency_scenario(),
        "memory_leak": generator.memory_leak_scenario(),
        "kafka_failure": generator.kafka_broker_failure_scenario(),
    }

    for name, events in scenarios.items():
        file_path = output_dir / f"{name}.json"
        with open(file_path, "w") as f:
            json.dump(events, f, indent=2)
        files_created[name] = file_path

    # Generate combined scenario
    all_scenarios = generator.generate_all_scenarios()
    combined_path = output_dir / "all_scenarios.json"
    with open(combined_path, "w") as f:
        json.dump(all_scenarios, f, indent=2)
    files_created["all_scenarios"] = combined_path

    # Generate noise events
    noise_events = generator.generate_noise_events(50)
    noise_path = output_dir / "noise_events.json"
    with open(noise_path, "w") as f:
        json.dump(noise_events, f, indent=2)
    files_created["noise_events"] = noise_path

    # Generate mixed realistic data (scenarios + noise)
    mixed_events = all_scenarios + noise_events
    random.shuffle(mixed_events)
    mixed_path = output_dir / "mixed_realistic.json"
    with open(mixed_path, "w") as f:
        json.dump(mixed_events, f, indent=2)
    files_created["mixed_realistic"] = mixed_path

    return files_created


def generate_historical_incidents(output_dir: Path | None = None) -> Path:
    """Generate historical incident data for pattern matching."""
    output_dir = output_dir or DATA_DIR / "historical"
    output_dir.mkdir(parents=True, exist_ok=True)

    incidents = [
        {
            "incident_id": "INC-2024-001234",
            "started_at": "2024-12-15T09:30:00Z",
            "resolved_at": "2024-12-15T10:45:00Z",
            "duration_minutes": 75,
            "title": "Database connection pool exhaustion - Trading platform",
            "description": "Production database reached maximum connections causing trading engine failures",
            "root_cause": "Slow running queries from reporting job held connections, combined with peak trading volume",
            "resolution": "Killed long-running queries, increased connection pool size, added query timeout",
            "severity": "CRITICAL",
            "business_impact": "Trading halted for 45 minutes, estimated $2.3M opportunity cost",
            "affected_services": ["trading-engine", "order-management", "risk-calculator"],
            "event_patterns": [
                {"source": "dynatrace", "pattern": "connection.*saturation"},
                {"source": "splunk", "pattern": "connection pool exhausted"},
                {"source": "splunk", "pattern": "Database connection.*timeout"},
            ],
            "runbook_id": "RB-DB-001",
            "runbook_url": "https://wiki.internal/runbooks/database-connection-exhaustion",
            "keywords": ["database", "connection", "pool", "exhaustion", "postgres", "timeout"],
        },
        {
            "incident_id": "INC-2024-001456",
            "started_at": "2024-11-28T14:15:00Z",
            "resolved_at": "2024-11-28T15:00:00Z",
            "duration_minutes": 45,
            "title": "Network latency spike between US-EAST and EU-WEST",
            "description": "Cross-datacenter latency increased from 45ms to 300ms affecting market data distribution",
            "root_cause": "ISP routing issue caused traffic to take suboptimal path",
            "resolution": "Switched to backup network provider, ISP resolved routing issue",
            "severity": "MAJOR",
            "business_impact": "Market data delays caused 15 rejected trades",
            "affected_services": ["market-data-feed", "pricing-service", "trading-engine"],
            "event_patterns": [
                {"source": "dynatrace", "pattern": "network.*latency.*spike"},
                {"source": "splunk", "pattern": "data.*stale"},
                {"source": "splunk", "pattern": "quote.*rejected"},
            ],
            "runbook_id": "RB-NET-003",
            "runbook_url": "https://wiki.internal/runbooks/network-latency-troubleshooting",
            "keywords": ["network", "latency", "datacenter", "routing", "market-data"],
        },
        {
            "incident_id": "INC-2024-001789",
            "started_at": "2024-10-05T03:00:00Z",
            "resolved_at": "2024-10-05T04:30:00Z",
            "duration_minutes": 90,
            "title": "Risk calculator memory leak causing OOM crashes",
            "description": "Memory leak in risk calculation module caused repeated OOM crashes and restarts",
            "root_cause": "Cache not properly evicting expired entries, memory grew unbounded over time",
            "resolution": "Deployed hotfix with proper cache eviction, increased heap size as temporary measure",
            "severity": "CRITICAL",
            "business_impact": "Pre-trade risk checks unavailable, manual override required for 2 hours",
            "affected_services": ["risk-calculator", "trading-engine"],
            "event_patterns": [
                {"source": "dynatrace", "pattern": "heap.*usage.*critical"},
                {"source": "splunk", "pattern": "GC.*overhead"},
                {"source": "splunk", "pattern": "OutOfMemory"},
            ],
            "runbook_id": "RB-MEM-002",
            "runbook_url": "https://wiki.internal/runbooks/jvm-memory-troubleshooting",
            "keywords": ["memory", "leak", "OOM", "heap", "garbage collection", "JVM"],
        },
        {
            "incident_id": "INC-2024-002001",
            "started_at": "2024-09-18T11:30:00Z",
            "resolved_at": "2024-09-18T12:15:00Z",
            "duration_minutes": 45,
            "title": "Kafka broker failure causing message processing delays",
            "description": "Kafka broker-02 went offline causing partition rebalancing and consumer lag",
            "root_cause": "Disk failure on broker-02, RAID controller did not failover properly",
            "resolution": "Removed failed broker from cluster, replaced disk, rejoined broker",
            "severity": "MAJOR",
            "business_impact": "Order confirmations delayed by up to 5 minutes during incident",
            "affected_services": ["order-management", "settlement-service", "notification-service"],
            "event_patterns": [
                {"source": "dynatrace", "pattern": "broker.*health.*failed"},
                {"source": "splunk", "pattern": "consumer.*lag"},
                {"source": "splunk", "pattern": "partition.*offline"},
            ],
            "runbook_id": "RB-KAFKA-001",
            "runbook_url": "https://wiki.internal/runbooks/kafka-broker-failure",
            "keywords": ["kafka", "broker", "partition", "consumer", "lag", "message queue"],
        },
    ]

    file_path = output_dir / "historical_incidents.json"
    with open(file_path, "w") as f:
        json.dump(incidents, f, indent=2)

    return file_path
