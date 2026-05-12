"""FastAPI service: bbox parcel query + parcel detail."""

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row

from .. import db

app = FastAPI(title="prop13 api", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _parse_bbox(bbox: str) -> tuple[float, float, float, float]:
    try:
        parts = [float(x) for x in bbox.split(",")]
    except ValueError:
        raise HTTPException(422, "bbox must be 4 comma-separated floats")
    if len(parts) != 4:
        raise HTTPException(422, "bbox must be 4 comma-separated floats")
    min_lon, min_lat, max_lon, max_lat = parts
    if not (-180 <= min_lon < max_lon <= 180):
        raise HTTPException(422, "invalid longitude range")
    if not (-90 <= min_lat < max_lat <= 90):
        raise HTTPException(422, "invalid latitude range")
    return min_lon, min_lat, max_lon, max_lat


_BBOX_SQL = """
SELECT id, county, apn, address, use_description,
       assessed_value_total::float AS assessed_value_total,
       ST_X(centroid)::float AS lon,
       ST_Y(centroid)::float AS lat
  FROM parcels
 WHERE centroid && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
 LIMIT %s
"""


@app.get("/api/parcels")
def parcels_in_bbox(
    bbox: str = Query(..., description="minLon,minLat,maxLon,maxLat (WGS84)"),
    limit: int = Query(10000, ge=1, le=50000),
) -> dict:
    min_lon, min_lat, max_lon, max_lat = _parse_bbox(bbox)
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_BBOX_SQL, (min_lon, min_lat, max_lon, max_lat, limit + 1))
        rows = cur.fetchall()
    truncated = len(rows) > limit
    rows = rows[:limit]
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
            "properties": {
                "id": r["id"],
                "county": r["county"],
                "apn": r["apn"],
                "address": r["address"],
                "assessed_value_total": r["assessed_value_total"],
                "use_description": r["use_description"],
            },
        }
        for r in rows
    ]
    return {
        "type": "FeatureCollection",
        "features": features,
        "truncated": truncated,
        "count": len(features),
    }


_DETAIL_SQL = """
SELECT id, county, apn, roll_year,
       address, city, zip,
       assessed_value_total::float AS assessed_value_total,
       assessed_value_land::float AS assessed_value_land,
       assessed_value_improvements::float AS assessed_value_improvements,
       use_code, use_description,
       owner_name, last_transfer_year,
       ST_X(centroid)::float AS lon,
       ST_Y(centroid)::float AS lat
  FROM parcels
 WHERE county = %s AND apn = %s
"""


@app.get("/api/parcels/{county}/{apn}")
def parcel_detail(county: str, apn: str) -> dict:
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_DETAIL_SQL, (county, apn))
        row = cur.fetchone()
    if not row:
        raise HTTPException(404, "parcel not found")
    return row


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


def run() -> None:
    import uvicorn

    uvicorn.run("prop13.api.main:app", host="127.0.0.1", port=8000)
