"""prop13 ingestion CLI."""

import logging

import typer

from .. import db
from .counties import la, sf

app = typer.Typer(help="prop13 county data ingestion")


@app.callback()
def _main() -> None:
    """Force subcommand mode even with a single command."""


def _setup_logging(level: str) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


@app.command("sf")
def ingest_sf(
    roll_year: int = typer.Option(2024, help="closed_roll_year to ingest"),
    limit: int | None = typer.Option(None, help="cap total rows (for testing)"),
    log_level: str = typer.Option("INFO", "--log-level"),
) -> None:
    """Ingest San Francisco assessment roll for the given year."""
    _setup_logging(log_level)
    with db.connect() as conn:
        n = sf.run(conn, roll_year=roll_year, max_rows=limit)
    typer.echo(f"ingested {n} rows for sf roll_year={roll_year}")


@app.command("la")
def ingest_la(
    roll_year: int = typer.Option(2024, help="RollYear to ingest (2021–latest)"),
    limit: int | None = typer.Option(None, help="cap total rows (for testing)"),
    start_offset: int = typer.Option(0, help="resume from this server-side offset"),
    log_level: str = typer.Option("INFO", "--log-level"),
) -> None:
    """Ingest Los Angeles County assessment roll for the given year."""
    _setup_logging(log_level)
    with db.connect() as conn:
        n = la.run(conn, roll_year=roll_year, max_rows=limit, start_offset=start_offset)
    typer.echo(f"ingested {n} rows for la roll_year={roll_year}")


if __name__ == "__main__":
    app()
