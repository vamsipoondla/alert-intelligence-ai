# Alert Intelligence POC

AI-Powered Alert Intelligence for Enterprise Operations - A proof-of-concept application that demonstrates intelligent alert correlation, anomaly detection, and root cause analysis using Claude AI.

## Overview

This POC addresses the challenge of alert fatigue in enterprise IT operations by:

1. **Event Ingestion & Normalization** - Consuming events from multiple monitoring sources (Splunk, Dynatrace, Moogsoft) and normalizing them to a common schema
2. **AI-Powered Event Correlation** - Using Claude API to identify related events across different sources
3. **Anomaly Detection** - Machine learning-based detection of unusual patterns using Isolation Forest
4. **Priority Scoring** - Intelligent classification of events by severity and business impact
5. **Root Cause Analysis** - LLM-based analysis with historical incident context
6. **Interactive Query Interface** - Natural language interface for L1 engineers

## Quick Start

### Prerequisites

- Python 3.11+
- Anthropic API key (for AI features)

### Installation

```bash
# Clone the repository
cd alert-intelligence-ai

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"

# Set up environment
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY
```

### Initialize and Run Demo

```bash
# Initialize database and generate sample data
python -m src.cli init

# Run the demo
python -m src.cli demo

# List recent events
python -m src.cli events

# Search for events
python -m src.cli search "connection pool"

# View event statistics
python -m src.cli stats
```

### Start the API Server

```bash
# Start FastAPI server
uvicorn src.api:app --reload

# API available at http://localhost:8000
# API docs at http://localhost:8000/docs
```

## Project Structure

```
alert-intelligence-poc/
├── src/
│   ├── ingestion/          # Event collectors and normalizers
│   │   ├── normalizer.py   # Event normalization
│   │   ├── pipeline.py     # Ingestion pipeline
│   │   ├── generators.py   # Sample data generators
│   │   └── schemas.py      # Pydantic schemas
│   ├── correlation/        # AI-powered event correlation
│   │   └── engine.py       # Correlation orchestration
│   ├── analysis/           # Anomaly detection and ML models
│   │   ├── anomaly.py      # Isolation Forest detector
│   │   └── priority.py     # Priority scoring
│   ├── llm/               # Claude API integration
│   │   ├── client.py       # API client
│   │   └── prompts.py      # Prompt templates
│   ├── storage/           # Database models and queries
│   │   ├── models.py       # SQLAlchemy models
│   │   ├── database.py     # DB connection
│   │   └── repository.py   # Repository pattern
│   ├── api/               # FastAPI endpoints
│   │   └── routes.py       # REST API
│   ├── cli.py             # CLI interface
│   └── config.py          # Configuration
├── data/
│   ├── sample_events/     # Generated sample events
│   └── historical/        # Historical incident data
├── models/                # Saved ML models
├── config/
│   └── settings.yaml      # Configuration file
├── tests/                 # Unit tests
└── notebooks/             # Jupyter notebooks
```

## CLI Commands

```bash
# Initialize database and sample data
python -m src.cli init [--reset]

# Ingest events from file or directory
python -m src.cli ingest path/to/events.json
python -m src.cli ingest -d data/sample_events/

# List recent events
python -m src.cli events [-n LIMIT] [-s SOURCE] [-p PRIORITY] [-h HOURS]

# View event details
python -m src.cli show EVENT_ID

# Search events
python -m src.cli search "query string" [-n LIMIT] [-h HOURS]

# View statistics
python -m src.cli stats [-h HOURS]

# List correlation groups
python -m src.cli correlations [-n LIMIT] [-s STATUS]

# Run demo
python -m src.cli demo
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Health check |
| `/api/events` | GET | List events |
| `/api/events/{id}` | GET | Get event details |
| `/api/events` | POST | Create event |
| `/api/events/search` | GET | Search events |
| `/api/stats` | GET | Get statistics |
| `/api/correlations` | GET | List correlation groups |
| `/api/correlations/{id}` | GET | Get correlation details |
| `/api/correlations/run` | POST | Run correlation analysis |
| `/api/query` | POST | Natural language query |
| `/api/summary` | GET | Situation summary |
| `/api/historical` | GET | List historical incidents |

## Configuration

Edit `config/settings.yaml` to customize:

- **Service criticality rankings** - Define business importance of services
- **Severity mappings** - Map source-specific severities to normalized scale
- **Priority thresholds** - Tune P0-P4 classification
- **Anomaly detection** - Adjust Isolation Forest parameters
- **Correlation settings** - Time windows and confidence thresholds
- **LLM settings** - Model, temperature, rate limits

### Environment Variables

Create a `.env` file with:

```
ANTHROPIC_API_KEY=your-api-key-here
```

## Sample Scenarios

The POC includes realistic cascading failure scenarios:

1. **Database Cascade** - Connection pool exhaustion causing trading platform failures
2. **Network Latency** - Cross-datacenter latency affecting market data distribution
3. **Memory Leak** - Risk calculator memory exhaustion causing trading disruption
4. **Kafka Failure** - Broker failure causing message queue delays

Each scenario demonstrates how issues propagate across systems and how the AI can identify the root cause.

## Phase 2 Features (Coming)

With Claude API integration enabled:

- Real-time event correlation analysis
- Natural language queries: "What caused the trading-engine errors?"
- Automated runbook suggestions
- Historical pattern matching
- Situation summaries for management

## Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src

# Run specific test file
pytest tests/test_normalizer.py
```

## Next Steps: Production Evolution

### Connect to Real Sources

Replace JSON file ingestion with real-time connectors:

```python
# Example: Splunk HEC integration
from src.ingestion import IngestionPipeline

pipeline = IngestionPipeline()

# Webhook endpoint for Splunk
@app.post("/webhook/splunk")
async def splunk_webhook(event: dict):
    pipeline.add_to_buffer(event)
```

### Scale with Kafka

For high-volume deployments:

```python
# Kafka consumer for event streaming
from kafka import KafkaConsumer

consumer = KafkaConsumer(
    'alerts-topic',
    bootstrap_servers=['kafka:9092'],
    value_deserializer=lambda m: json.loads(m.decode('utf-8'))
)

for message in consumer:
    pipeline.ingest_single(message.value)
```

### Deploy as Microservice

```yaml
# docker-compose.yml
services:
  alert-intelligence:
    build: .
    ports:
      - "8000:8000"
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - DATABASE_URL=postgresql://...
```

### Integration Points

- **ServiceNow/Jira** - Auto-create tickets for P0/P1 issues
- **PagerDuty/OpsGenie** - Route alerts based on AI classification
- **Slack/Teams** - Real-time notifications with AI summaries
- **Grafana** - Dashboard integration for metrics

## License

MIT License - See LICENSE file for details.
