"""San Francisco assessment roll ingestion.

Source: DataSF "Assessor Historical Secured Property Tax Rolls" (wv5m-vpq2).
The dataset already includes per-row Point geometry, so no separate parcel
polygon download is needed.
"""

import json
import logging
import time
from typing import Any, Iterator

import httpx
import psycopg

from ... import config

log = logging.getLogger(__name__)

DATASET_ID = "wv5m-vpq2"
BASE_URL = f"https://data.sfgov.org/resource/{DATASET_ID}.json"
PAGE_SIZE = 50_000
SLEEP_BETWEEN_PAGES = 0.25
USER_AGENT = "prop13-ingest/0.1"
COUNTY = "sf"


def _headers() -> dict[str, str]:
    h = {"User-Agent": USER_AGENT}
    if config.SOCRATA_APP_TOKEN:
        h["X-App-Token"] = config.SOCRATA_APP_TOKEN
    return h


def _get_with_backoff(client: httpx.Client, params: dict) -> httpx.Response:
    """GET with exponential backoff on HTTP 429."""
    for delay in (1, 2, 4, 8, 16):
        resp = client.get(BASE_URL, params=params, headers=_headers())
        if resp.status_code != 429:
            resp.raise_for_status()
            return resp
        retry_after = resp.headers.get("Retry-After")
        wait = int(retry_after) if retry_after and retry_after.isdigit() else delay
        log.warning("rate limited (429), sleeping %ss", wait)
        time.sleep(wait)
    resp = client.get(BASE_URL, params=params, headers=_headers())
    resp.raise_for_status()
    return resp


def fetch_rows(roll_year: int, max_rows: int | None = None) -> Iterator[dict[str, Any]]:
    """Paginated fetch of rows for a roll year."""
    yielded = 0
    with httpx.Client(timeout=120.0) as client:
        offset = 0
        while True:
            params = {
                "$where": f"closed_roll_year={roll_year}",
                "$limit": PAGE_SIZE,
                "$offset": offset,
                "$order": "row_id",
            }
            log.info("fetch offset=%d", offset)
            resp = _get_with_backoff(client, params)
            rows = resp.json()
            if not rows:
                return
            for row in rows:
                yield row
                yielded += 1
                if max_rows is not None and yielded >= max_rows:
                    return
            if len(rows) < PAGE_SIZE:
                return
            offset += PAGE_SIZE
            time.sleep(SLEEP_BETWEEN_PAGES)


def _to_decimal(s: Any) -> float | None:
    if s is None or s == "":
        return None
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _sum(*vals: float | None) -> float | None:
    nums = [v for v in vals if v is not None]
    return sum(nums) if nums else None


def _transfer_year(date_str: str | None) -> int | None:
    if not date_str:
        return None
    try:
        return int(date_str[:4])
    except (TypeError, ValueError):
        return None


def transform(row: dict[str, Any], roll_year: int) -> dict[str, Any] | None:
    """Map a Socrata row to a canonical parcel dict. Returns None to skip."""
    apn = row.get("parcel_number")
    geom = row.get("the_geom")
    if not apn or not geom or geom.get("type") != "Point":
        return None
    lon, lat = geom["coordinates"]

    land = _to_decimal(row.get("assessed_land_value"))
    impv = _to_decimal(row.get("assessed_improvement_value"))
    fixt = _to_decimal(row.get("assessed_fixtures_value"))
    pers = _to_decimal(row.get("assessed_personal_property_value"))

    return {
        "id": f"sf-{apn}",
        "county": COUNTY,
        "apn": apn,
        "roll_year": roll_year,
        "address": row.get("property_location"),
        "city": "San Francisco",
        "zip": None,
        "assessed_value_total": _sum(land, impv, fixt, pers),
        "assessed_value_land": land,
        "assessed_value_improvements": impv,
        "use_code": row.get("use_code"),
        "use_description": row.get("use_definition"),
        "owner_name": None,
        "last_transfer_year": _transfer_year(row.get("current_sales_date")),
        "lon": lon,
        "lat": lat,
        "raw": json.dumps(row),
    }


_UPSERT_SQL = """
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
    """Upsert rows in batches; returns total processed."""
    total = 0
    batch: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        for row in rows:
            batch.append(row)
            if len(batch) >= batch_size:
                cur.executemany(_UPSERT_SQL, batch)
                conn.commit()
                total += len(batch)
                log.info("upserted %d (running total)", total)
                batch.clear()
        if batch:
            cur.executemany(_UPSERT_SQL, batch)
            conn.commit()
            total += len(batch)
    return total


def run(
    conn: psycopg.Connection,
    roll_year: int = 2024,
    max_rows: int | None = None,
) -> int:
    log.info("SF ingest starting: roll_year=%d max_rows=%s", roll_year, max_rows)
    skipped = 0

    def transformed() -> Iterator[dict[str, Any]]:
        nonlocal skipped
        for r in fetch_rows(roll_year, max_rows=max_rows):
            t = transform(r, roll_year)
            if t is None:
                skipped += 1
                continue
            yield t

    n = load(conn, transformed())
    log.info("SF ingest done: %d loaded, %d skipped (no geom or apn)", n, skipped)
    return n
