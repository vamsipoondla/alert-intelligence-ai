"""Anomaly detection using Isolation Forest and pattern analysis."""

import logging
import pickle
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from src.config import PROJECT_ROOT, get_settings
from src.storage.database import get_db
from src.storage.models import Event
from src.storage.repository import EventRepository

logger = logging.getLogger(__name__)

MODELS_DIR = PROJECT_ROOT / "models"


class AnomalyDetector:
    """Detects anomalous events using Isolation Forest."""

    def __init__(self):
        self.settings = get_settings()
        self.config = self.settings.anomaly_detection

        self.model: IsolationForest | None = None
        self.scaler: StandardScaler | None = None
        self._is_fitted = False

        # Try to load existing model
        self._load_model()

    def _get_model_path(self) -> Path:
        """Get path to saved model file."""
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        return MODELS_DIR / "anomaly_detector.pkl"

    def _load_model(self) -> bool:
        """Load saved model if exists."""
        model_path = self._get_model_path()
        if model_path.exists():
            try:
                with open(model_path, "rb") as f:
                    data = pickle.load(f)
                    self.model = data["model"]
                    self.scaler = data["scaler"]
                    self._is_fitted = True
                    logger.info("Loaded existing anomaly detection model")
                    return True
            except Exception as e:
                logger.warning(f"Failed to load model: {e}")
        return False

    def _save_model(self) -> None:
        """Save model to disk."""
        if self.model and self.scaler:
            model_path = self._get_model_path()
            with open(model_path, "wb") as f:
                pickle.dump({"model": self.model, "scaler": self.scaler}, f)
            logger.info(f"Saved anomaly detection model to {model_path}")

    def extract_features(self, events: list[Event | dict[str, Any]]) -> np.ndarray:
        """
        Extract features from events for anomaly detection.

        Features:
        - normalized_severity: Event severity on 1-5 scale
        - hour_of_day: Hour when event occurred (0-23)
        - day_of_week: Day of week (0-6)
        - affected_services_count: Number of services affected
        - is_critical_service: Whether a critical service is affected
        """
        features = []

        for event in events:
            if isinstance(event, Event):
                severity = event.normalized_severity
                timestamp = event.timestamp
                affected = event.affected_services or []
                application = event.application
            else:
                severity = event.get("normalized_severity", 3)
                timestamp = event.get("timestamp", datetime.utcnow())
                if isinstance(timestamp, str):
                    timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                affected = event.get("affected_services", [])
                application = event.get("application")

            # Calculate critical service indicator
            critical_services = ["trading-engine", "order-management", "risk-calculator"]
            is_critical = 0
            if application in critical_services:
                is_critical = 1
            for service in affected:
                if service in critical_services:
                    is_critical = 1
                    break

            feature_vector = [
                severity,
                timestamp.hour,
                timestamp.weekday(),
                len(affected),
                is_critical,
            ]
            features.append(feature_vector)

        return np.array(features)

    def fit(self, events: list[Event | dict[str, Any]] | None = None) -> None:
        """
        Train the anomaly detection model.

        If no events provided, fetches recent events from database.
        """
        if events is None:
            # Fetch training data from database
            with get_db() as session:
                repo = EventRepository(session)
                since = datetime.utcnow() - timedelta(days=7)
                events = repo.get_recent(limit=1000, since=since)

        if len(events) < 10:
            logger.warning("Not enough events to train anomaly detector (need >= 10)")
            return

        # Extract features
        X = self.extract_features(events)

        # Initialize and fit scaler
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X)

        # Initialize and fit model
        self.model = IsolationForest(
            contamination=self.config.contamination,
            n_estimators=self.config.n_estimators,
            random_state=self.config.random_state,
            n_jobs=-1,
        )
        self.model.fit(X_scaled)
        self._is_fitted = True

        # Save model
        self._save_model()
        logger.info(f"Trained anomaly detector on {len(events)} events")

    def predict(
        self, events: list[Event | dict[str, Any]]
    ) -> list[tuple[float, bool]]:
        """
        Predict anomaly scores for events.

        Returns:
            List of (anomaly_score, is_anomaly) tuples.
            Score is the decision function value (lower = more anomalous).
            is_anomaly is True if the event is classified as anomalous.
        """
        if not self._is_fitted:
            # Auto-train if not fitted
            self.fit()

        if not self._is_fitted:
            # Still not fitted (not enough data), return neutral scores
            return [(0.0, False) for _ in events]

        # Extract features and scale
        X = self.extract_features(events)
        X_scaled = self.scaler.transform(X)

        # Get predictions
        # predict returns: 1 for inliers, -1 for outliers
        predictions = self.model.predict(X_scaled)
        # decision_function returns: negative for outliers, positive for inliers
        scores = self.model.decision_function(X_scaled)

        results = []
        for score, pred in zip(scores, predictions):
            is_anomaly = pred == -1
            results.append((float(score), is_anomaly))

        return results

    def score_single(self, event: Event | dict[str, Any]) -> tuple[float, bool]:
        """Score a single event for anomaly."""
        results = self.predict([event])
        return results[0]

    def update_model(self, new_events: list[Event | dict[str, Any]]) -> None:
        """
        Update the model with new events.

        This retrains the model including the new events.
        For production, consider incremental learning approaches.
        """
        # Get existing training data
        with get_db() as session:
            repo = EventRepository(session)
            since = datetime.utcnow() - timedelta(days=7)
            existing_events = repo.get_recent(limit=1000, since=since)

        # Combine with new events
        all_events = list(existing_events) + list(new_events)

        # Retrain
        self.fit(all_events)

    def get_anomaly_report(
        self,
        since_hours: int = 24,
        limit: int = 50,
    ) -> dict[str, Any]:
        """
        Generate a report of anomalous events.

        Returns:
            Dictionary with anomaly statistics and top anomalies.
        """
        with get_db() as session:
            repo = EventRepository(session)
            since = datetime.utcnow() - timedelta(hours=since_hours)
            events = repo.get_recent(limit=limit * 2, since=since)

        if not events:
            return {
                "total_events": 0,
                "anomaly_count": 0,
                "anomaly_rate": 0.0,
                "top_anomalies": [],
            }

        # Score all events
        predictions = self.predict(events)

        # Collect anomalies
        anomalies = []
        for event, (score, is_anomaly) in zip(events, predictions):
            if is_anomaly:
                anomalies.append({
                    "event_id": event.id,
                    "source": event.source,
                    "severity": event.severity,
                    "application": event.application,
                    "message": (event.message or "")[:100],
                    "anomaly_score": score,
                    "timestamp": event.timestamp.isoformat(),
                })

        # Sort by score (most anomalous first)
        anomalies.sort(key=lambda x: x["anomaly_score"])

        return {
            "total_events": len(events),
            "anomaly_count": len(anomalies),
            "anomaly_rate": len(anomalies) / len(events) if events else 0,
            "top_anomalies": anomalies[:limit],
        }


class PatternAnalyzer:
    """Analyzes event patterns for time-based anomalies."""

    def __init__(self):
        self.settings = get_settings()

    def analyze_frequency(
        self,
        events: list[Event],
        window_minutes: int = 5,
    ) -> dict[str, Any]:
        """
        Analyze event frequency patterns.

        Returns statistics about event rates and unusual spikes.
        """
        if not events:
            return {"windows": [], "average_rate": 0, "max_rate": 0, "spikes": []}

        # Sort events by timestamp
        sorted_events = sorted(events, key=lambda e: e.timestamp)
        start_time = sorted_events[0].timestamp
        end_time = sorted_events[-1].timestamp

        # Create time windows
        windows = []
        current_window_start = start_time
        window_delta = timedelta(minutes=window_minutes)

        while current_window_start < end_time:
            window_end = current_window_start + window_delta
            window_events = [
                e
                for e in sorted_events
                if current_window_start <= e.timestamp < window_end
            ]
            windows.append({
                "start": current_window_start.isoformat(),
                "end": window_end.isoformat(),
                "count": len(window_events),
                "sources": list(set(e.source for e in window_events)),
            })
            current_window_start = window_end

        # Calculate statistics
        counts = [w["count"] for w in windows]
        avg_rate = np.mean(counts) if counts else 0
        std_rate = np.std(counts) if counts else 0
        max_rate = max(counts) if counts else 0

        # Identify spikes (> 2 std deviations above mean)
        spike_threshold = avg_rate + 2 * std_rate
        spikes = [w for w in windows if w["count"] > spike_threshold]

        return {
            "windows": windows,
            "average_rate": float(avg_rate),
            "std_rate": float(std_rate),
            "max_rate": int(max_rate),
            "spike_threshold": float(spike_threshold),
            "spikes": spikes,
        }

    def find_bursts(
        self,
        events: list[Event],
        min_events: int = 5,
        max_gap_seconds: int = 30,
    ) -> list[dict[str, Any]]:
        """
        Find bursts of events (many events in quick succession).

        Returns list of burst periods with their events.
        """
        if not events:
            return []

        sorted_events = sorted(events, key=lambda e: e.timestamp)
        bursts = []
        current_burst: list[Event] = []

        for event in sorted_events:
            if not current_burst:
                current_burst = [event]
            else:
                gap = (event.timestamp - current_burst[-1].timestamp).total_seconds()
                if gap <= max_gap_seconds:
                    current_burst.append(event)
                else:
                    # Check if current burst is significant
                    if len(current_burst) >= min_events:
                        bursts.append(self._summarize_burst(current_burst))
                    current_burst = [event]

        # Check final burst
        if len(current_burst) >= min_events:
            bursts.append(self._summarize_burst(current_burst))

        return bursts

    def _summarize_burst(self, events: list[Event]) -> dict[str, Any]:
        """Summarize a burst of events."""
        start = events[0].timestamp
        end = events[-1].timestamp
        duration = (end - start).total_seconds()

        sources = set(e.source for e in events)
        applications = set(e.application for e in events if e.application)
        severities = [e.severity for e in events]

        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "duration_seconds": duration,
            "event_count": len(events),
            "sources": list(sources),
            "applications": list(applications),
            "severity_distribution": {
                s: severities.count(s) for s in set(severities)
            },
            "event_ids": [e.id for e in events],
        }
