"""Shared parcel UPSERT logic used by county adapters."""

import logging
from typing import Any, Iterator

import psycopg

log = logging.getLogger(__name__)

UPSERT_SQL = """
INSERT INTO parcels (
    id, county, apn, roll_year,
    address, city, zip,
    assessed_value_total, assessed_value_land, assessed_value_improvements,
    use_code, use_description,
    owner_name, last_transfer_year,
    centroid, raw
) VALUES (
    %(id)s, %(county)s, %(apn)s, %(roll_year)s,
    %(address)s, %(city)s, %(zip)s,
    %(assessed_value_total)s, %(assessed_value_land)s, %(assessed_value_improvements)s,
    %(use_code)s, %(use_description)s,
    %(owner_name)s, %(last_transfer_year)s,
    ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326), %(raw)s
)
ON CONFLICT (id) DO UPDATE SET
    roll_year = EXCLUDED.roll_year,
    address = EXCLUDED.address,
    city = EXCLUDED.city,
    zip = EXCLUDED.zip,
    assessed_value_total = EXCLUDED.assessed_value_total,
    assessed_value_land = EXCLUDED.assessed_value_land,
    assessed_value_improvements = EXCLUDED.assessed_value_improvements,
    use_code = EXCLUDED.use_code,
    use_description = EXCLUDED.use_description,
    owner_name = EXCLUDED.owner_name,
    last_transfer_year = EXCLUDED.last_transfer_year,
    centroid = EXCLUDED.centroid,
    raw = EXCLUDED.raw
"""


def load(
    conn: psycopg.Connection,
    rows: Iterator[dict[str, Any]],
    batch_size: int = 1000,
) -> int:
    """Upsert canonical parcel dicts in batches; return total processed."""
    total = 0
    batch: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        for row in rows:
            batch.append(row)
            if len(batch) >= batch_size:
                cur.executemany(UPSERT_SQL, batch)
                conn.commit()
                total += len(batch)
                log.info("upserted %d (running total)", total)
                batch.clear()
        if batch:
            cur.executemany(UPSERT_SQL, batch)
            conn.commit()
            total += len(batch)
    return total
