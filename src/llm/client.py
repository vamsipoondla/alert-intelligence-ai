"""Claude API client for event analysis and correlation."""

import json
import logging
import time
from typing import Any

from src.config import get_settings

logger = logging.getLogger(__name__)


class ClaudeClient:
    """Client for interacting with Claude API for event analysis."""

    def __init__(self):
        self.settings = get_settings()
        self.config = self.settings.llm
        self._client = None
        self._last_request_time = 0
        self._request_count = 0

    @property
    def client(self):
        """Lazy-load the Anthropic client."""
        if self._client is None:
            try:
                import anthropic

                api_key = self.settings.anthropic_api_key
                if not api_key:
                    raise ValueError(
                        "ANTHROPIC_API_KEY not set. Please set it in environment or .env file."
                    )
                self._client = anthropic.Anthropic(api_key=api_key)
            except ImportError:
                raise ImportError("anthropic package not installed. Run: pip install anthropic")
        return self._client

    def _rate_limit(self) -> None:
        """Implement simple rate limiting."""
        current_time = time.time()
        elapsed = current_time - self._last_request_time

        # Reset counter if more than a minute has passed
        if elapsed > 60:
            self._request_count = 0
            self._last_request_time = current_time
        elif self._request_count >= self.config.requests_per_minute:
            # Wait until the minute is up
            sleep_time = 60 - elapsed
            logger.info(f"Rate limiting: sleeping for {sleep_time:.1f}s")
            time.sleep(sleep_time)
            self._request_count = 0
            self._last_request_time = time.time()

        self._request_count += 1

    def _call_api(
        self,
        system_prompt: str,
        user_message: str,
        max_tokens: int | None = None,
    ) -> str:
        """Make a call to Claude API with retry logic."""
        self._rate_limit()

        for attempt in range(self.config.max_retries):
            try:
                response = self.client.messages.create(
                    model=self.config.model,
                    max_tokens=max_tokens or self.config.max_tokens,
                    temperature=self.config.temperature,
                    system=system_prompt,
                    messages=[{"role": "user", "content": user_message}],
                )
                return response.content[0].text
            except Exception as e:
                logger.warning(f"API call failed (attempt {attempt + 1}): {e}")
                if attempt < self.config.max_retries - 1:
                    time.sleep(self.config.retry_delay_seconds * (attempt + 1))
                else:
                    raise

        return ""  # Should not reach here

    def analyze_events(
        self,
        events: list[dict[str, Any]],
        historical_context: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Analyze a batch of events to identify correlations and root cause.

        Returns:
            Dictionary with correlation analysis results.
        """
        from src.llm.prompts import PromptTemplates

        system_prompt = PromptTemplates.CORRELATION_SYSTEM
        user_message = PromptTemplates.format_correlation_prompt(
            events, historical_context
        )

        response = self._call_api(system_prompt, user_message)

        # Parse the structured response
        return self._parse_correlation_response(response)

    def _parse_correlation_response(self, response: str) -> dict[str, Any]:
        """Parse the LLM response into structured data."""
        # Try to extract JSON from the response
        try:
            # Look for JSON block in response
            if "```json" in response:
                json_start = response.index("```json") + 7
                json_end = response.index("```", json_start)
                json_str = response[json_start:json_end].strip()
                return json.loads(json_str)
            elif "{" in response:
                # Try to find JSON object
                json_start = response.index("{")
                json_end = response.rindex("}") + 1
                json_str = response[json_start:json_end]
                return json.loads(json_str)
        except (ValueError, json.JSONDecodeError) as e:
            logger.warning(f"Failed to parse JSON from response: {e}")

        # Fallback: return raw response in structured format
        return {
            "correlated_groups": [],
            "root_cause": None,
            "confidence_score": 0,
            "recommended_action": None,
            "raw_analysis": response,
        }

    def answer_query(
        self,
        query: str,
        context: dict[str, Any],
    ) -> str:
        """
        Answer a natural language query about events.

        Args:
            query: User's question
            context: Relevant context (recent events, stats, etc.)

        Returns:
            Natural language response.
        """
        from src.llm.prompts import PromptTemplates

        system_prompt = PromptTemplates.QUERY_SYSTEM
        user_message = PromptTemplates.format_query_prompt(query, context)

        return self._call_api(system_prompt, user_message)

    def suggest_runbook(
        self,
        events: list[dict[str, Any]],
        similar_incidents: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Suggest runbook or remediation steps based on events.

        Returns:
            Dictionary with runbook suggestions.
        """
        from src.llm.prompts import PromptTemplates

        system_prompt = PromptTemplates.RUNBOOK_SYSTEM
        user_message = PromptTemplates.format_runbook_prompt(events, similar_incidents)

        response = self._call_api(system_prompt, user_message)

        # Parse response
        try:
            if "```json" in response:
                json_start = response.index("```json") + 7
                json_end = response.index("```", json_start)
                return json.loads(response[json_start:json_end].strip())
        except (ValueError, json.JSONDecodeError):
            pass

        return {
            "suggested_steps": [],
            "related_runbooks": [],
            "raw_suggestion": response,
        }

    def summarize_situation(
        self,
        events: list[dict[str, Any]],
        time_range: str = "last hour",
    ) -> str:
        """
        Generate a natural language summary of the current situation.

        Returns:
            Human-readable summary of events and their significance.
        """
        from src.llm.prompts import PromptTemplates

        system_prompt = PromptTemplates.SUMMARY_SYSTEM
        user_message = PromptTemplates.format_summary_prompt(events, time_range)

        return self._call_api(system_prompt, user_message, max_tokens=1024)
