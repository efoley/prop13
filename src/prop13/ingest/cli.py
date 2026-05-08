"""prop13 ingestion CLI."""

import logging

import typer

from .. import db
from .counties import sf

app = typer.Typer(help="prop13 county data ingestion")


@app.callback()
def _main() -> None:
    """Force subcommand mode even with a single command (so `prop13-ingest sf` is the path)."""


@app.command("sf")
def ingest_sf(
    roll_year: int = typer.Option(2024, help="closed_roll_year to ingest"),
    limit: int | None = typer.Option(None, help="cap total rows (for testing)"),
    log_level: str = typer.Option("INFO", "--log-level"),
) -> None:
    """Ingest San Francisco assessment roll for the given year."""
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    with db.connect() as conn:
        n = sf.run(conn, roll_year=roll_year, max_rows=limit)
    typer.echo(f"ingested {n} rows for sf roll_year={roll_year}")


if __name__ == "__main__":
    app()
