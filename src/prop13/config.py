"""Configuration loaded from environment variables (and optional .env file)."""

import os

from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv(usecwd=True))


def database_url() -> str:
    if url := os.environ.get("DATABASE_URL"):
        return url
    user = os.environ.get("POSTGRES_USER", "prop13")
    password = os.environ.get("POSTGRES_PASSWORD", "changeme")
    host = os.environ.get("POSTGRES_HOST", "localhost")
    port = os.environ.get("POSTGRES_PORT", "5432")
    db = os.environ.get("POSTGRES_DB", "prop13")
    return f"postgresql://{user}:{password}@{host}:{port}/{db}"


SOCRATA_APP_TOKEN = os.environ.get("SOCRATA_APP_TOKEN")
