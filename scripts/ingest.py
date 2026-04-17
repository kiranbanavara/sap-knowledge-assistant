#!/usr/bin/env python3
"""
CLI for document ingestion.

Usage:
  # Ingest a single file
  python scripts/ingest.py file ./data/sample_docs/procurement_guide.pdf

  # Ingest a whole folder
  python scripts/ingest.py dir ./data/client_docs --area procure-to-pay

  # Check how many chunks are indexed
  python scripts/ingest.py status

  # Wipe and re-ingest
  python scripts/ingest.py reset
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import typer
from rich.console import Console
from rich.table import Table

from src.ingestion.pipeline import ingest_file, ingest_directory, sync_directory
from src.vectorstore import get_vector_store

app = typer.Typer(help="SAP Knowledge Assistant — document ingestion CLI")
console = Console()


@app.command()
def file(
    path: str = typer.Argument(..., help="Path to the document"),
    area: str = typer.Option(None, "--area", "-a", help="Process area override"),
):
    """Ingest a single document."""
    console.print(f"[bold]Ingesting:[/bold] {path}")
    result = ingest_file(path, process_area=area)
    _print_result(result)


@app.command()
def dir(
    path: str = typer.Argument(..., help="Directory to ingest"),
    area: str = typer.Option(None, "--area", "-a", help="Process area override"),
    recursive: bool = typer.Option(True, help="Search subdirectories"),
):
    """Ingest all documents in a directory."""
    console.print(f"[bold]Ingesting directory:[/bold] {path}")
    result = ingest_directory(path, process_area=area, recursive=recursive)
    _print_result(result)


@app.command()
def status():
    """Show how many chunks are currently indexed."""
    store = get_vector_store()
    count = store.count()
    console.print(f"\n[bold green]Chunks indexed:[/bold green] {count}")
    console.print(f"[dim]Vector store: {store.__class__.__name__}[/dim]\n")


@app.command()
def reset():
    """Delete the entire collection and start fresh."""
    confirm = typer.confirm("This will delete all indexed documents. Are you sure?")
    if not confirm:
        raise typer.Abort()
    store = get_vector_store()
    store.delete_collection()
    console.print("[bold red]Collection deleted.[/bold red] Re-ingest your documents.")


@app.command()
def sync(
    path: str = typer.Argument(..., help="Directory to sync against the manifest"),
    area: str = typer.Option(None, "--area", "-a", help="Process area override"),
    recursive: bool = typer.Option(True, help="Search subdirectories"),
    manifest: str = typer.Option(None, "--manifest", "-m", help="Manifest path override"),
):
    """
    Incremental sync — hash every file, compare against the manifest,
    and update the vector store precisely (ingest new, re-ingest changed,
    delete removed). No duplicates, no stale chunks.
    """
    console.print(f"[bold]Syncing:[/bold] {path}")
    result = sync_directory(
        path,
        process_area=area,
        manifest_path=manifest,
        recursive=recursive,
    )
    _print_sync_result(result)


def _print_sync_result(result: dict):
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_row("Files scanned", str(result["scanned"]))
    table.add_row("New", f"[green]{len(result['new'])}[/green]")
    table.add_row("Changed", f"[yellow]{len(result['changed'])}[/yellow]")
    table.add_row("Deleted", f"[red]{len(result['deleted'])}[/red]")
    table.add_row("Unchanged", f"[dim]{len(result['unchanged'])}[/dim]")
    table.add_row("Chunks added", f"[bold green]{result['chunks_added']}[/bold green]")
    table.add_row("Chunks deleted", f"[bold red]{result['chunks_deleted']}[/bold red]")
    table.add_row("Manifest", f"[dim]{result['manifest_path']}[/dim]")
    console.print(table)

    for label, color, sources in [
        ("New", "green", result["new"]),
        ("Changed", "yellow", result["changed"]),
        ("Deleted", "red", result["deleted"]),
    ]:
        if sources:
            console.print(f"\n[bold {color}]{label}:[/bold {color}]")
            for s in sources:
                console.print(f"  • {s}")


def _print_result(result: dict):
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_row("Files processed", str(result["files_processed"]))
    table.add_row("Chunks stored", f"[bold green]{result['chunks_stored']}[/bold green]")
    if result.get("skipped"):
        table.add_row("Skipped", str(result["skipped"]))
    console.print(table)


if __name__ == "__main__":
    app()
