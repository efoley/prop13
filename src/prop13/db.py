"""Database connection helpers."""

from contextlib import contextmanager
from typing import Iterator

import psycopg

from . import config


@contextmanager
def connect() -> Iterator[psycopg.Connection]:
    with psycopg.connect(config.database_url()) as conn:
        yield conn
