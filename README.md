# prop13

CA property tax map — ingest county assessment rolls, plot properties on an OSM-based map.

## Local development

### Postgres + PostGIS

Commands below use `docker compose`. If you're on Podman, substitute `podman-compose` (apt: `podman-compose`). The compose file is portable; the CLI differs.

The `.env` file is required — `podman-compose` does not perform default-value substitution (`${VAR:-default}`), so without it init will fail with "invalid character in extension owner."

```bash
cp .env.example .env       # required; optionally edit POSTGRES_PASSWORD
docker compose up -d --wait postgres
```

Verify the schema and PostGIS extension are loaded:

```bash
docker compose exec postgres psql -U prop13 -d prop13 -c "\dt"
docker compose exec postgres psql -U prop13 -d prop13 -c "SELECT PostGIS_Version();"
```

Expected: `parcels` table exists and PostGIS reports a 3.x version.

The schema in `db/init/` is applied automatically on first container start (Postgres only runs `/docker-entrypoint-initdb.d` against an empty data directory). To reset and re-run init:

```bash
docker compose down -v && docker compose up -d --wait postgres
```
