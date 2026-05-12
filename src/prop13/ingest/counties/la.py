"""Los Angeles assessment roll ingestion.

Source: LA County GIS Hub, FeatureServer hosted on services.arcgis.com.
The table is named `Parcel_Data_2021_Table` but in fact contains rolls 2021–latest
(~2.4M rows per year, ~12M total across years).

Includes per-row CENTER_LAT/CENTER_LON, so no separate parcel polygon download needed.
LA uses "AIN" (Assessor Identification Number) instead of APN; we store it in the
canonical `apn` column.
"""

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Iterator

import httpx
import psycopg

from ..loader import load

log = logging.getLogger(__name__)

BASE_URL = (
    "https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/"
    "Parcel_Data_2021_Table/FeatureServer/0/query"
)
PAGE_SIZE = 2000  # ArcGIS server enforces this as max
SLEEP_BETWEEN_PAGES = 0.25
USER_AGENT = "prop13-ingest/0.1"
COUNTY = "la"

FIELDS = [
    "AIN", "RollYear",
    "PropertyLocation", "SitusCity", "SitusZIP5",
    "UseType", "UseCode",
    "UseCodeDescChar1", "UseCodeDescChar2", "UseCodeDescChar3", "UseCodeDescChar4",
    "Roll_LandValue", "Roll_ImpValue", "Roll_TotalValue",
    "RecordingDate",
    "CENTER_LAT", "CENTER_LON",
]


def _get_with_backoff(client: httpx.Client, params: dict) -> httpx.Response:
    """GET with exponential backoff on HTTP 429 and transient network errors."""
    headers = {"User-Agent": USER_AGENT}
    last_exc: Exception | None = None
    for delay in (1, 2, 4, 8, 16, 32):
        try:
            resp = client.get(BASE_URL, params=params, headers=headers)
        except (httpx.TimeoutException, httpx.NetworkError) as e:
            log.warning("transient error %s, sleeping %ss", type(e).__name__, delay)
            last_exc = e
            time.sleep(delay)
            continue
        if resp.status_code != 429:
            resp.raise_for_status()
            return resp
        retry_after = resp.headers.get("Retry-After")
        wait = int(retry_after) if retry_after and retry_after.isdigit() else delay
        log.warning("rate limited (429), sleeping %ss", wait)
        time.sleep(wait)
    if last_exc:
        raise last_exc
    raise RuntimeError("retry exhausted without a successful response")


def fetch_rows(
    roll_year: int,
    max_rows: int | None = None,
    start_offset: int = 0,
) -> Iterator[dict[str, Any]]:
    """Paginated fetch of LA roll rows for a year."""
    yielded = 0
    with httpx.Client(timeout=300.0) as client:
        offset = start_offset
        while True:
            params = {
                "where": f"RollYear='{roll_year}'",
                "outFields": ",".join(FIELDS),
                "resultOffset": offset,
                "resultRecordCount": PAGE_SIZE,
                "orderByFields": "AIN",
                "f": "json",
            }
            log.info("fetch offset=%d", offset)
            resp = _get_with_backoff(client, params)
            data = resp.json()
            features = data.get("features", [])
            if not features:
                return
            for feat in features:
                yield feat["attributes"]
                yielded += 1
                if max_rows is not None and yielded >= max_rows:
                    return
            if len(features) < PAGE_SIZE:
                return
            offset += PAGE_SIZE
            time.sleep(SLEEP_BETWEEN_PAGES)


def _to_decimal(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _transfer_year_from_epoch_ms(ms: Any) -> int | None:
    """ArcGIS Date fields come as epoch milliseconds (or null)."""
    if ms is None:
        return None
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).year
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _use_description(row: dict[str, Any]) -> str | None:
    """LA splits the use-code description across 4 single-char fields. Concat & trim."""
    parts = [row.get(f"UseCodeDescChar{i}") or "" for i in (1, 2, 3, 4)]
    desc = "".join(parts).strip()
    return desc or None


def transform(row: dict[str, Any]) -> dict[str, Any] | None:
    ain = row.get("AIN")
    lat = row.get("CENTER_LAT")
    lon = row.get("CENTER_LON")
    if not ain or lat is None or lon is None:
        return None

    try:
        roll_year = int(row.get("RollYear") or 0)
    except (TypeError, ValueError):
        return None

    return {
        "id": f"la-{ain}",
        "county": COUNTY,
        "apn": ain,
        "roll_year": roll_year,
        "address": row.get("PropertyLocation"),
        "city": row.get("SitusCity"),
        "zip": row.get("SitusZIP5"),
        "assessed_value_total": _to_decimal(row.get("Roll_TotalValue")),
        "assessed_value_land": _to_decimal(row.get("Roll_LandValue")),
        "assessed_value_improvements": _to_decimal(row.get("Roll_ImpValue")),
        "use_code": row.get("UseType") or row.get("UseCode"),
        "use_description": _use_description(row),
        "owner_name": None,
        "last_transfer_year": _transfer_year_from_epoch_ms(row.get("RecordingDate")),
        "lon": lon,
        "lat": lat,
        "raw": json.dumps(row),
    }


def run(
    conn: psycopg.Connection,
    roll_year: int = 2024,
    max_rows: int | None = None,
    start_offset: int = 0,
) -> int:
    log.info(
        "LA ingest starting: roll_year=%d max_rows=%s start_offset=%d",
        roll_year, max_rows, start_offset,
    )
    skipped = 0

    def transformed() -> Iterator[dict[str, Any]]:
        nonlocal skipped
        for r in fetch_rows(roll_year, max_rows=max_rows, start_offset=start_offset):
            t = transform(r)
            if t is None:
                skipped += 1
                continue
            yield t

    n = load(conn, transformed())
    log.info("LA ingest done: %d loaded, %d skipped (no AIN or geometry)", n, skipped)
    return n
