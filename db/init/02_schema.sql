-- centroid is GEOMETRY(Point, 4326): X = longitude, Y = latitude
CREATE TABLE parcels (
  id TEXT PRIMARY KEY,
  county TEXT NOT NULL,
  apn TEXT NOT NULL,
  roll_year INT NOT NULL,

  address TEXT,
  city TEXT,
  zip TEXT,

  assessed_value_total NUMERIC,
  assessed_value_land NUMERIC,
  assessed_value_improvements NUMERIC,

  use_code TEXT,
  use_description TEXT,

  owner_name TEXT,
  last_transfer_year INT,

  centroid GEOMETRY(Point, 4326) NOT NULL,
  raw JSONB,

  UNIQUE (county, apn)
);

CREATE INDEX idx_parcels_centroid ON parcels USING GIST (centroid);
CREATE INDEX idx_parcels_county_apn ON parcels (county, apn);
