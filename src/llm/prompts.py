"""Prompt templates for Claude API interactions."""

import json
from typing import Any


class PromptTemplates:
    """Templates for various LLM prompts."""

    CORRELATION_SYSTEM = """You are an expert IT operations analyst specializing in enterprise systems.
Your task is to analyze events from multiple monitoring sources (Splunk, Dynatrace, Moogsoft) and identify:
1. Which events are likely related to the same root cause
2. The probable root cause of the issues
3. Your confidence level in the analysis
4. Recommended immediate actions

You work in a financial services environment where trading systems, order management, and risk calculation are critical.

Always respond with a structured JSON analysis."""

    QUERY_SYSTEM = """You are an AI assistant helping L1 support engineers understand and respond to system alerts.
You have access to event data from Splunk (logs), Dynatrace (APM/infrastructure), and Moogsoft (AIOps).

Provide clear, actionable responses. When discussing events:
- Reference specific event IDs when available
- Explain technical concepts in accessible terms
- Suggest next steps or escalation paths when appropriate
- Highlight critical vs. informational alerts

Be concise but thorough. L1 engineers need quick answers during incidents."""

    RUNBOOK_SYSTEM = """You are an expert incident responder helping identify appropriate runbooks and remediation steps.
Based on the events and historical incidents provided, suggest:
1. Most likely applicable runbooks
2. Immediate remediation steps
3. Escalation criteria

Focus on actionable, step-by-step guidance. Reference historical incidents when patterns match."""

    SUMMARY_SYSTEM = """You are an IT operations analyst providing situational awareness summaries.
Analyze the provided events and create a concise summary that highlights:
1. Most critical issues requiring immediate attention
2. Patterns or trends in the events
3. Affected systems and services
4. Overall system health assessment

Use clear, non-technical language suitable for management briefings when appropriate."""

    @staticmethod
    def format_correlation_prompt(
        events: list[dict[str, Any]],
        historical_context: list[dict[str, Any]] | None = None,
    ) -> str:
        """Format prompt for event correlation analysis."""
        events_json = json.dumps(events, indent=2, default=str)

        prompt = f"""Analyze these events and identify correlations:

## Events to Analyze
```json
{events_json}
```

"""
        if historical_context:
            context_json = json.dumps(historical_context, indent=2, default=str)
            prompt += f"""## Historical Context (Similar Past Incidents)
```json
{context_json}
```

"""

        prompt += """## Required Analysis

Please provide your analysis in the following JSON format:
```json
{
  "correlated_groups": [
    {
      "group_id": 1,
      "event_ids": ["list of related event IDs/indices"],
      "relationship": "description of how events are related",
      "root_cause_event": "ID of the event most likely to be the root cause"
    }
  ],
  "root_cause": "Your assessment of the root cause",
  "confidence_score": 85,
  "severity_assessment": "CRITICAL/HIGH/MEDIUM/LOW",
  "affected_services": ["list of impacted services"],
  "recommended_action": "Immediate recommended action",
  "additional_investigation": "What else should be checked"
}
```

Focus on identifying cascading failures and distinguishing root causes from symptoms."""

        return prompt

    @staticmethod
    def format_query_prompt(
        query: str,
        context: dict[str, Any],
    ) -> str:
        """Format prompt for answering user queries."""
        context_json = json.dumps(context, indent=2, default=str)

        return f"""## User Question
{query}

## Available Context
```json
{context_json}
```

Please provide a helpful, accurate answer based on the context provided.
If the context doesn't contain enough information to fully answer the question, say so and suggest what additional information would be helpful."""

    @staticmethod
    def format_runbook_prompt(
        events: list[dict[str, Any]],
        similar_incidents: list[dict[str, Any]] | None = None,
    ) -> str:
        """Format prompt for runbook suggestions."""
        events_json = json.dumps(events, indent=2, default=str)

        prompt = f"""Based on these events, suggest appropriate runbooks and remediation steps:

## Current Events
```json
{events_json}
```

"""
        if similar_incidents:
            incidents_json = json.dumps(similar_incidents, indent=2, default=str)
            prompt += f"""## Similar Historical Incidents
```json
{incidents_json}
```

"""

        prompt += """Please respond in JSON format:
```json
{
  "suggested_steps": [
    {
      "step": 1,
      "action": "Description of action",
      "rationale": "Why this step is needed",
      "command": "Optional: specific command to run"
    }
  ],
  "related_runbooks": [
    {
      "runbook_id": "RB-XXX-001",
      "title": "Runbook title",
      "relevance": "Why this runbook applies"
    }
  ],
  "escalation_criteria": "When to escalate to L2/L3",
  "estimated_resolution_time": "Expected time to resolve"
}
```"""

        return prompt

    @staticmethod
    def format_summary_prompt(
        events: list[dict[str, Any]],
        time_range: str = "last hour",
    ) -> str:
        """Format prompt for situation summary."""
        events_json = json.dumps(events, indent=2, default=str)

        return f"""Provide a situational summary of these events from the {time_range}:

## Events
```json
{events_json}
```

Create a summary that includes:
1. **Current Status**: Overall system health (Healthy/Degraded/Critical)
2. **Key Issues**: List the most important issues requiring attention
3. **Affected Systems**: Which services/systems are impacted
4. **Trend Analysis**: Is the situation improving, stable, or deteriorating?
5. **Recommended Focus**: What should the on-call engineer prioritize?

Keep the summary concise (3-5 paragraphs) and actionable."""
