"""CLI interface for Alert Intelligence POC."""

import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

import click
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn

from src.config import DATA_DIR, get_settings, reload_settings
from src.ingestion.generators import generate_historical_incidents, generate_sample_data
from src.ingestion.pipeline import IngestionPipeline
from src.storage.database import get_db, init_database, reset_database
from src.storage.repository import (
    CorrelationRepository,
    EventRepository,
    HistoricalRepository,
)

console = Console()


def setup_logging(verbose: bool = False) -> None:
    """Configure logging with Rich handler."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )


@click.group()
@click.option("-v", "--verbose", is_flag=True, help="Enable verbose output")
@click.pass_context
def main(ctx: click.Context, verbose: bool) -> None:
    """Alert Intelligence POC - AI-Powered Alert Analysis for Enterprise Operations."""
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    setup_logging(verbose)


@main.command()
@click.option("--reset", is_flag=True, help="Reset database (delete all data)")
def init(reset: bool) -> None:
    """Initialize the database and create sample data."""
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        if reset:
            task = progress.add_task("Resetting database...", total=None)
            reset_database()
            progress.update(task, description="Database reset complete")
        else:
            task = progress.add_task("Initializing database...", total=None)
            init_database()
            progress.update(task, description="Database initialized")

        # Generate sample data
        task = progress.add_task("Generating sample events...", total=None)
        files = generate_sample_data()
        progress.update(task, description=f"Generated {len(files)} sample files")

        task = progress.add_task("Generating historical incidents...", total=None)
        hist_file = generate_historical_incidents()
        progress.update(task, description="Historical incidents generated")

    console.print("\n[green]✓[/green] Initialization complete!")
    console.print(f"\nSample events: {DATA_DIR / 'sample_events'}")
    console.print(f"Historical data: {hist_file}")


@main.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--directory", "-d", is_flag=True, help="Ingest all JSON files in directory")
def ingest(path: str, directory: bool) -> None:
    """Ingest events from a JSON file or directory."""
    pipeline = IngestionPipeline()
    path_obj = Path(path)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task(f"Ingesting events from {path}...", total=None)

        if directory:
            events = pipeline.ingest_directory(path_obj)
        else:
            events = pipeline.ingest_file(path_obj)

        progress.update(task, description=f"Ingested {len(events)} events")

    console.print(f"\n[green]✓[/green] Successfully ingested {len(events)} events")

    # Show summary by source
    source_counts: dict[str, int] = {}
    for event in events:
        source_counts[event.source] = source_counts.get(event.source, 0) + 1

    if source_counts:
        table = Table(title="Events by Source")
        table.add_column("Source", style="cyan")
        table.add_column("Count", style="magenta", justify="right")

        for source, count in sorted(source_counts.items()):
            table.add_row(source, str(count))

        console.print(table)


@main.command()
@click.option("--limit", "-n", default=20, help="Number of events to show")
@click.option("--source", "-s", help="Filter by source (splunk, dynatrace, moogsoft)")
@click.option("--priority", "-p", help="Filter by priority (P0, P1, P2, P3, P4)")
@click.option("--hours", "-h", default=24, help="Show events from last N hours")
def events(limit: int, source: str | None, priority: str | None, hours: int) -> None:
    """List recent events."""
    since = datetime.utcnow() - timedelta(hours=hours)

    with get_db() as session:
        repo = EventRepository(session)
        events_list = repo.get_recent(
            limit=limit,
            source=source,
            priority_level=priority,
            since=since,
        )

    if not events_list:
        console.print("[yellow]No events found matching criteria[/yellow]")
        return

    table = Table(title=f"Recent Events (last {hours}h)")
    table.add_column("ID", style="dim")
    table.add_column("Time", style="cyan")
    table.add_column("Source", style="blue")
    table.add_column("Severity", style="yellow")
    table.add_column("Priority")
    table.add_column("Application", style="green")
    table.add_column("Message", max_width=50)

    priority_colors = {
        "P0": "bold red",
        "P1": "red",
        "P2": "yellow",
        "P3": "blue",
        "P4": "dim",
    }

    for event in events_list:
        priority_style = priority_colors.get(event.priority_level or "P4", "dim")
        message = (event.message or event.title or "")[:50]
        if len(event.message or event.title or "") > 50:
            message += "..."

        table.add_row(
            str(event.id),
            event.timestamp.strftime("%H:%M:%S"),
            event.source,
            event.severity,
            f"[{priority_style}]{event.priority_level or '-'}[/]",
            event.application or "-",
            message,
        )

    console.print(table)


@main.command()
@click.option("--hours", "-h", default=24, help="Stats for last N hours")
def stats(hours: int) -> None:
    """Show event statistics."""
    pipeline = IngestionPipeline()
    stats_data = pipeline.get_stats(since_hours=hours)

    console.print(Panel(f"[bold]Event Statistics (last {hours}h)[/bold]"))
    console.print(f"\nTotal events: [cyan]{stats_data['total']}[/cyan]")
    console.print(f"Buffer size: [cyan]{stats_data['buffer_size']}[/cyan]")

    # By source
    if stats_data.get("by_source"):
        table = Table(title="By Source")
        table.add_column("Source", style="cyan")
        table.add_column("Count", justify="right")

        for source, count in sorted(stats_data["by_source"].items()):
            table.add_row(source, str(count))

        console.print(table)

    # By severity
    if stats_data.get("by_severity"):
        table = Table(title="By Severity")
        table.add_column("Severity", style="yellow")
        table.add_column("Count", justify="right")

        for severity, count in sorted(stats_data["by_severity"].items()):
            table.add_row(severity, str(count))

        console.print(table)

    # By priority
    if stats_data.get("by_priority"):
        table = Table(title="By Priority")
        table.add_column("Priority")
        table.add_column("Count", justify="right")

        priority_order = ["P0", "P1", "P2", "P3", "P4", None]
        priority_colors = {
            "P0": "bold red",
            "P1": "red",
            "P2": "yellow",
            "P3": "blue",
            "P4": "dim",
            None: "dim",
        }

        for priority in priority_order:
            if priority in stats_data["by_priority"]:
                count = stats_data["by_priority"][priority]
                style = priority_colors.get(priority, "dim")
                label = priority or "Unscored"
                table.add_row(f"[{style}]{label}[/]", str(count))

        console.print(table)


@main.command()
@click.argument("event_id", type=int)
def show(event_id: int) -> None:
    """Show detailed information about a specific event."""
    with get_db() as session:
        repo = EventRepository(session)
        event = repo.get_by_id(event_id)

    if not event:
        console.print(f"[red]Event {event_id} not found[/red]")
        return

    # Create detailed view
    console.print(Panel(f"[bold]Event #{event.id}[/bold]", style="cyan"))

    # Basic info
    console.print(f"[bold]Source:[/bold] {event.source}")
    console.print(f"[bold]Timestamp:[/bold] {event.timestamp}")
    console.print(f"[bold]Severity:[/bold] {event.severity} (normalized: {event.normalized_severity})")

    if event.priority_level:
        console.print(f"[bold]Priority:[/bold] {event.priority_level} (score: {event.priority_score:.2f})")

    if event.anomaly_score is not None:
        anomaly_text = "[red]YES[/red]" if event.is_anomaly else "[green]NO[/green]"
        console.print(f"[bold]Anomaly:[/bold] {anomaly_text} (score: {event.anomaly_score:.3f})")

    console.print()

    # Location info
    if event.host or event.application or event.entity:
        console.print("[bold]Location:[/bold]")
        if event.host:
            console.print(f"  Host: {event.host}")
        if event.application:
            console.print(f"  Application: {event.application}")
        if event.entity:
            console.print(f"  Entity: {event.entity}")
        if event.environment:
            console.print(f"  Environment: {event.environment}")
        if event.datacenter:
            console.print(f"  Datacenter: {event.datacenter}")

    console.print()

    # Content
    if event.title:
        console.print(f"[bold]Title:[/bold] {event.title}")
    if event.message:
        console.print(f"[bold]Message:[/bold]\n{event.message}")

    # Affected services
    if event.affected_services:
        console.print(f"\n[bold]Affected Services:[/bold] {', '.join(event.affected_services)}")

    # Metrics
    if event.metrics:
        console.print("\n[bold]Metrics:[/bold]")
        console.print(json.dumps(event.metrics, indent=2))

    # Raw event
    if event.raw_event:
        console.print("\n[bold]Raw Event:[/bold]")
        console.print(json.dumps(event.raw_event, indent=2))


@main.command()
@click.argument("query")
@click.option("--limit", "-n", default=20, help="Maximum results")
@click.option("--hours", "-h", default=24, help="Search in last N hours")
def search(query: str, limit: int, hours: int) -> None:
    """Search events by message content."""
    since = datetime.utcnow() - timedelta(hours=hours)

    with get_db() as session:
        repo = EventRepository(session)
        events_list = repo.search(query, since=since, limit=limit)

    if not events_list:
        console.print(f"[yellow]No events found matching '{query}'[/yellow]")
        return

    console.print(f"Found [cyan]{len(events_list)}[/cyan] events matching '[bold]{query}[/bold]'\n")

    table = Table()
    table.add_column("ID", style="dim")
    table.add_column("Time", style="cyan")
    table.add_column("Source", style="blue")
    table.add_column("Application", style="green")
    table.add_column("Message", max_width=60)

    for event in events_list:
        message = (event.message or event.title or "")[:60]
        if len(event.message or event.title or "") > 60:
            message += "..."

        table.add_row(
            str(event.id),
            event.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            event.source,
            event.application or "-",
            message,
        )

    console.print(table)


@main.command()
@click.option("--limit", "-n", default=10, help="Number of groups to show")
@click.option("--status", "-s", default="open", help="Filter by status (open, acknowledged, resolved)")
def correlations(limit: int, status: str) -> None:
    """List correlation groups."""
    with get_db() as session:
        repo = CorrelationRepository(session)
        groups = repo.get_recent_groups(limit=limit, status=status)

    if not groups:
        console.print(f"[yellow]No correlation groups with status '{status}'[/yellow]")
        return

    table = Table(title="Correlation Groups")
    table.add_column("ID", style="dim")
    table.add_column("Created", style="cyan")
    table.add_column("Priority")
    table.add_column("Confidence", justify="right")
    table.add_column("Events", justify="right")
    table.add_column("Status")
    table.add_column("Summary", max_width=40)

    priority_colors = {
        "P0": "bold red",
        "P1": "red",
        "P2": "yellow",
        "P3": "blue",
        "P4": "dim",
    }

    for group in groups:
        priority_style = priority_colors.get(group.priority_level or "P4", "dim")
        summary = (group.summary or group.root_cause or "")[:40]
        if len(group.summary or group.root_cause or "") > 40:
            summary += "..."

        table.add_row(
            str(group.id),
            group.created_at.strftime("%Y-%m-%d %H:%M"),
            f"[{priority_style}]{group.priority_level or '-'}[/]",
            f"{group.confidence_score:.0f}%",
            str(group.event_count),
            group.status,
            summary,
        )

    console.print(table)


@main.command()
def demo() -> None:
    """Run a quick demo of the system capabilities."""
    console.print(Panel("[bold cyan]Alert Intelligence POC Demo[/bold cyan]", expand=False))

    # Step 1: Initialize
    console.print("\n[bold]Step 1:[/bold] Initializing database and sample data...")
    init_database()
    files = generate_sample_data()
    generate_historical_incidents()
    console.print(f"  [green]✓[/green] Created {len(files)} sample event files")

    # Step 2: Ingest events
    console.print("\n[bold]Step 2:[/bold] Ingesting sample events...")
    pipeline = IngestionPipeline()

    # Ingest the database cascade scenario
    cascade_file = DATA_DIR / "sample_events" / "database_cascade.json"
    events = pipeline.ingest_file(cascade_file)
    console.print(f"  [green]✓[/green] Ingested {len(events)} events from database cascade scenario")

    # Step 3: Show event summary
    console.print("\n[bold]Step 3:[/bold] Event summary by source:")
    stats_data = pipeline.get_stats(since_hours=1)

    for source, count in stats_data.get("by_source", {}).items():
        console.print(f"  • {source}: {count} events")

    # Step 4: Show sample events
    console.print("\n[bold]Step 4:[/bold] Sample of ingested events:")
    table = Table()
    table.add_column("Source", style="cyan")
    table.add_column("Severity", style="yellow")
    table.add_column("Application", style="green")
    table.add_column("Message", max_width=50)

    for event in events[:5]:
        message = (event.message or event.title or "")[:50]
        table.add_row(
            event.source,
            event.severity,
            event.application or event.entity or "-",
            message,
        )

    console.print(table)

    # Next steps
    console.print("\n" + "=" * 60)
    console.print("[bold]Next Steps:[/bold]")
    console.print("  1. Run [cyan]alert-intel events[/cyan] to see all events")
    console.print("  2. Run [cyan]alert-intel search 'connection'[/cyan] to search events")
    console.print("  3. Run [cyan]alert-intel show <id>[/cyan] to view event details")
    console.print("  4. Run [cyan]alert-intel ingest -d data/sample_events[/cyan] to ingest more data")


if __name__ == "__main__":
    main()
