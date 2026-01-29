"""Configuration management for Alert Intelligence POC."""

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings


# Get project root directory
PROJECT_ROOT = Path(__file__).parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "settings.yaml"
DATA_DIR = PROJECT_ROOT / "data"


class DatabaseConfig(BaseModel):
    """Database configuration."""

    url: str = "sqlite:///data/alerts.db"
    echo: bool = False


class IngestionConfig(BaseModel):
    """Event ingestion configuration."""

    batch_window_seconds: int = 300
    max_batch_size: int = 10
    min_batch_size: int = 2


class PriorityScoringConfig(BaseModel):
    """Priority scoring weights and thresholds."""

    severity_weight: float = 0.25
    service_criticality_weight: float = 0.25
    anomaly_score_weight: float = 0.20
    correlation_confidence_weight: float = 0.15
    historical_impact_weight: float = 0.15
    thresholds: dict[str, int] = Field(
        default_factory=lambda: {"P0": 90, "P1": 75, "P2": 50, "P3": 25, "P4": 0}
    )


class AnomalyDetectionConfig(BaseModel):
    """Anomaly detection model configuration."""

    contamination: float = 0.1
    n_estimators: int = 100
    random_state: int = 42
    features: list[str] = Field(
        default_factory=lambda: [
            "event_frequency",
            "severity_score",
            "hour_of_day",
            "day_of_week",
            "affected_services_count",
        ]
    )


class LLMConfig(BaseModel):
    """LLM (Claude) configuration."""

    model: str = "claude-sonnet-4-5-20250514"
    max_tokens: int = 2048
    temperature: float = 0.3
    requests_per_minute: int = 50
    max_retries: int = 3
    retry_delay_seconds: int = 2


class CorrelationConfig(BaseModel):
    """Event correlation configuration."""

    time_window_minutes: int = 15
    min_confidence: int = 60
    max_events_per_analysis: int = 10


class HistoricalConfig(BaseModel):
    """Historical analysis configuration."""

    lookback_days: int = 30
    similarity_threshold: float = 0.7
    max_similar_incidents: int = 5


class APIConfig(BaseModel):
    """API server configuration."""

    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:8080"]
    )


class AppConfig(BaseModel):
    """Main application configuration."""

    name: str = "Alert Intelligence POC"
    version: str = "0.1.0"
    debug: bool = True
    log_level: str = "INFO"


class Settings(BaseSettings):
    """Main settings class that loads from YAML and environment."""

    app: AppConfig = Field(default_factory=AppConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    ingestion: IngestionConfig = Field(default_factory=IngestionConfig)
    service_criticality: dict[str, int] = Field(default_factory=dict)
    severity_mappings: dict[str, dict[str, int]] = Field(default_factory=dict)
    priority_scoring: PriorityScoringConfig = Field(default_factory=PriorityScoringConfig)
    anomaly_detection: AnomalyDetectionConfig = Field(default_factory=AnomalyDetectionConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    correlation: CorrelationConfig = Field(default_factory=CorrelationConfig)
    historical: HistoricalConfig = Field(default_factory=HistoricalConfig)
    api: APIConfig = Field(default_factory=APIConfig)

    # API Keys from environment
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    @classmethod
    def load_from_yaml(cls, config_path: Path | None = None) -> "Settings":
        """Load settings from YAML file and merge with environment variables."""
        path = config_path or CONFIG_PATH

        config_data: dict[str, Any] = {}
        if path.exists():
            with open(path) as f:
                config_data = yaml.safe_load(f) or {}

        # Environment variables will override YAML settings
        return cls(**config_data)

    def get_service_criticality(self, service_name: str) -> int:
        """Get criticality score for a service, with fallback to default."""
        return self.service_criticality.get(
            service_name, self.service_criticality.get("default", 5)
        )

    def get_normalized_severity(self, source: str, severity: str) -> int:
        """Get normalized severity (1-5) for a given source and severity level."""
        source_lower = source.lower()
        severity_upper = severity.upper()

        if source_lower in self.severity_mappings:
            return self.severity_mappings[source_lower].get(severity_upper, 3)
        return 3  # Default to medium severity


# Global settings instance
_settings: Settings | None = None


def get_settings() -> Settings:
    """Get or create the global settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings.load_from_yaml()
    return _settings


def reload_settings() -> Settings:
    """Reload settings from disk."""
    global _settings
    _settings = Settings.load_from_yaml()
    return _settings
