"""Load the bundled OSM snapshot into a dedicated PostGIS schema, atomically."""

import argparse
import csv
import gzip
import json
from collections import Counter
from pathlib import Path

import psycopg
import shapely
from psycopg import sql
from pyproj import Transformer
from shapely import make_valid
from shapely.geometry import (
    LineString,
    MultiLineString,
    MultiPolygon,
    Point,
    Polygon,
)
from shapely.ops import linemerge, polygonize_full, unary_union

DATA = Path(__file__).resolve().parents[1] / "data" / "hangzhou"
DISTRICTS = {"滨江区", "上城区", "西湖区", "拱墅区"}
PROJECT = Transformer.from_crs(4326, 4549, always_xy=True)
LAYERS = {
    "boundary": "MultiPolygon",
    "road": "MultiLineString",
    "water": "MultiPolygon",
    "waterway": "MultiLineString",
    "poi": "Point",
}
POI_KEYS = ("healthcare", "amenity", "shop", "tourism", "leisure", "public_transport")
KEYS = (
    *POI_KEYS,
    "highway",
    "name",
    "name:zh",
    "name:en",
    "waterway",
    "water",
    "natural",
    "access",
    "foot",
    "sidewalk",
    "surface",
    "bridge",
    "tunnel",
    "layer",
    "oneway",
    "service",
)


def line(obj):
    return LineString([(p["lon"], p["lat"]) for p in obj["geometry"]])


def relation_polygon(obj):
    rings = {}
    for role in ("outer", "inner"):
        parts = [
            line(m)
            for m in obj["members"]
            if (m["role"] or "outer") == role and m["type"] == "way"
        ]
        if not parts:
            continue
        # Closed self-touching OSM rings may include a retraced connector.
        merged = linemerge(parts)
        if (
            merged.geom_type == "LineString"
            and merged.is_closed
            and not merged.is_simple
        ):
            rings[role] = unary_union(
                [
                    g
                    for g in shapely.get_parts(make_valid(Polygon(merged.coords)))
                    if g.geom_type in ("Polygon", "MultiPolygon")
                ]
            )
            continue
        polygons, cuts, dangles, invalid = polygonize_full(parts)
        if not all(v.is_empty for v in (cuts, dangles, invalid)):
            raise ValueError(f"Incomplete water relation {obj['id']}")
        rings[role] = unary_union(polygons)
    if "outer" not in rings:
        raise ValueError(f"Water relation {obj['id']} missing outer ring")
    return (
        rings["outer"].difference(rings["inner"])
        if "inner" in rings
        else rings["outer"]
    )


def parts(geom, kind):
    if geom.is_empty:
        return
    if geom.geom_type == kind:
        yield geom
    elif hasattr(geom, "geoms"):
        for child in geom.geoms:
            yield from parts(child, kind)


def classify(group, obj):
    tags = obj["tags"]
    if group == "boundary":
        return "boundary", "district"
    if group == "road" and tags["highway"] not in {
        "construction",
        "proposed",
        "elevator",
        "services",
        "platform",
    }:
        return "road", tags["highway"]
    if group == "water":
        if tags.get("natural") == "water" or tags.get("waterway") == "riverbank":
            return "water", tags.get("water", "water")
        if tags.get("waterway"):
            return "waterway", tags["waterway"]
        return None
    if group == "poi":
        key = next((k for k in POI_KEYS if k in tags), "highway")
        return "poi", tags[key]


def geometry(layer, obj):
    if obj["type"] == "node":
        g = Point(obj["lon"], obj["lat"])
    elif obj["type"] == "relation":
        g = relation_polygon(obj)
    else:
        g = line(obj)
        if layer == "water" and not g.is_closed:
            raise ValueError(f"Open water ring: {obj['id']}")
        if layer in {"water", "poi"} and g.is_closed and len(g.coords) >= 4:
            g = Polygon(g.coords)
    g = shapely.transform(g, PROJECT.transform, interleaved=False)
    if not g.is_valid:
        g = make_valid(g)
    if layer == "poi":
        return g.representative_point()
    return g


def prepare(folder):
    """Read four Overpass responses and prepare an offline, projected COPY file."""
    out = DATA / "features.csv.gz"
    temp = out.with_suffix(".tmp")
    districts = {}
    counts = Counter()
    try:
        with gzip.open(temp, "wt", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream)
            for group in ("boundary", "water", "road", "poi"):
                src = json.loads((folder / f"pg_hz_{group}.json").read_text(encoding="utf-8"))
                if src.get("remark"):
                    raise ValueError(src["remark"])
                date = src["osm3s"]["timestamp_osm_base"]
                for obj in src["elements"]:
                    info = classify(group, obj)
                    if not info:
                        continue
                    layer, category = info
                    tags = obj["tags"]
                    name = tags.get("name:zh") or tags.get("name")
                    shape = geometry(layer, obj)
                    if group == "boundary":
                        if name not in DISTRICTS or name in districts or shape.is_empty:
                            raise ValueError(f"Unexpected boundary {name}")
                        districts[name] = shape
                        shapely.prepare(shape)
                    for district, mask in districts.items():
                        if layer == "boundary" and name != district:
                            continue
                        if not mask.intersects(shape):
                            continue
                        result = shape if mask.covers(shape) else mask.intersection(shape)
                        if layer in ("boundary", "water"):
                            result = MultiPolygon(list(parts(result, "Polygon")))
                        elif layer != "poi":
                            result = MultiLineString(list(parts(result, "LineString")))
                        if result.is_empty:
                            continue
                        if not result.is_valid:
                            raise ValueError(f"Invalid {layer} {obj['id']}")
                        tags_json = json.dumps(
                            {k: tags[k] for k in KEYS if k in tags}, ensure_ascii=False
                        )
                        writer.writerow(
                            [
                                layer,
                                district,
                                obj["type"],
                                obj["id"],
                                name,
                                category,
                                tags_json,
                                date,
                                shapely.to_wkb(
                                    shapely.set_srid(result, 4549),
                                    hex=True,
                                    include_srid=True,
                                ),
                            ]
                        )
                        counts[district, layer] += 1
                        if layer == "poi":
                            break
        if any(counts[d, k] == 0 for d in DISTRICTS for k in LAYERS):
            raise ValueError("Missing district or layer")
        temp.replace(out)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    print(counts)


def load_hospitals(conn, demo):
    """Load data/hangzhou/hospitals.json (or fall back to hangzhou_osm.poi) into hangzhou_osm.hospital."""
    conn.execute("""CREATE TABLE IF NOT EXISTS hangzhou_osm.hospital (
        id text PRIMARY KEY,
        osm_type text,
        osm_id bigint,
        name text NOT NULL,
        district text,
        address text,
        category text NOT NULL DEFAULT 'hospital',
        kind text NOT NULL DEFAULT '医院',
        source text NOT NULL DEFAULT 'osm',
        geom geometry(Point,4549) NOT NULL
    )""")
    conn.execute("TRUNCATE hangzhou_osm.hospital")
    hospitals_file = DATA / "hospitals.json"
    count = 0
    if hospitals_file.is_file():
        rows = json.loads(hospitals_file.read_text(encoding="utf-8"))
        with conn.cursor() as cur:
            for item in rows:
                lon = float(item["lon"])
                lat = float(item["lat"])
                x, y = PROJECT.transform(lon, lat)
                cur.execute(
                    """INSERT INTO hangzhou_osm.hospital(id,osm_type,osm_id,name,district,address,category,kind,source,geom)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4549))
                       ON CONFLICT (id) DO NOTHING""",
                    (
                        str(item["id"]),
                        item.get("osm_type"),
                        int(item["osm_id"]) if item.get("osm_id") is not None else None,
                        str(item["name"]),
                        item.get("district") or "",
                        item.get("address") or "",
                        item.get("category") or "hospital",
                        item.get("kind") or "医院",
                        item.get("source") or "osm",
                        x,
                        y,
                    ),
                )
                count += 1
    else:
        conn.execute("""INSERT INTO hangzhou_osm.hospital(id,osm_type,osm_id,name,district,address,category,kind,source,geom)
            SELECT district||'/'||osm_type||'/'||osm_id, osm_type, osm_id, name, district, '',
                   'hospital', '医院', 'osm_poi', geom
            FROM hangzhou_osm.poi
            WHERE category='hospital' AND name IS NOT NULL AND btrim(name)<>''
            ON CONFLICT (id) DO NOTHING""")
        row = conn.execute("SELECT count(*) FROM hangzhou_osm.hospital").fetchone()
        count = int(row[0]) if row else 0
    # Ensure only hospitals strictly covered by the 4-district study area union remain
    conn.execute("""
        DELETE FROM hangzhou_osm.hospital h
        WHERE NOT EXISTS (
            SELECT 1 FROM (SELECT ST_Union(geom) AS geom FROM hangzhou_osm.boundary) b
            WHERE ST_Covers(b.geom, h.geom)
        )
    """)
    kept_row = conn.execute("SELECT count(*) FROM hangzhou_osm.hospital").fetchone()
    count = int(kept_row[0]) if kept_row else 0
    conn.execute("CREATE INDEX IF NOT EXISTS hospital_geom_gist ON hangzhou_osm.hospital USING gist(geom)")
    conn.execute("ANALYZE hangzhou_osm.hospital")
    print("hospital", count)
    if demo:
        conn.execute("GRANT SELECT ON hangzhou_osm.hospital TO sw_elder,sw_family,sw_worker,sw_admin")


def load(dsn, demo):
    with psycopg.connect(dsn) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        conn.execute("CREATE SCHEMA IF NOT EXISTS hangzhou_osm")
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('pathguard.hangzhou_osm'))")
        conn.execute("""CREATE TEMP TABLE incoming(
            layer text, district text, osm_type text, osm_id bigint, name text, category text,
            tags jsonb, snapshot_at timestamptz, geom geometry
        ) ON COMMIT DROP""")
        with (
            gzip.open(DATA / "features.csv.gz", "rb") as data,
            conn.cursor().copy("COPY incoming FROM STDIN WITH (FORMAT CSV)") as copy,
        ):
            while chunk := data.read(1024 * 1024):
                copy.write(chunk)
        for layer, kind in LAYERS.items():
            table = sql.Identifier("hangzhou_osm", layer)
            conn.execute(
                sql.SQL("""CREATE TABLE IF NOT EXISTS {} (
                district text NOT NULL, osm_type text NOT NULL, osm_id bigint NOT NULL, name text, category text NOT NULL,
                tags jsonb NOT NULL, snapshot_at timestamptz NOT NULL,
                geom geometry({},4549) NOT NULL CHECK(ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
                PRIMARY KEY(district,osm_type,osm_id))""").format(table, sql.SQL(kind))
            )
            conn.execute(sql.SQL("TRUNCATE {}").format(table))
            conn.execute(
                sql.SQL("""INSERT INTO {}
                SELECT district,osm_type,osm_id,name,category,tags,snapshot_at,geom
                FROM incoming WHERE layer=%s""").format(table),
                (layer,),
            )
            conn.execute(
                sql.SQL("CREATE INDEX IF NOT EXISTS {} ON {} USING gist(geom)").format(
                    sql.Identifier(layer + "_geom_gist"), table
                )
            )
            conn.execute(sql.SQL("ANALYZE {}").format(table))
            counts = dict(
                conn.execute(
                    sql.SQL(
                        "SELECT district,count(*) FROM {} GROUP BY district"
                    ).format(table)
                )
            )
            if counts.keys() != DISTRICTS:
                raise ValueError(f"Incomplete {layer}: {counts}")
            print(layer, counts)
            if demo:
                conn.execute(sql.SQL("GRANT SELECT ON {} TO sw_elder,sw_family,sw_worker,sw_admin").format(table))
        load_hospitals(conn, demo)
        if demo:
            conn.execute("GRANT USAGE ON SCHEMA hangzhou_osm TO sw_elder,sw_family,sw_worker,sw_admin")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepare",
        type=Path,
        help="Directory with pg_hz_{boundary,road,water,poi}.json",
    )
    parser.add_argument("--dsn", help="libpq DSN e.g. dbname=pathguard_geo")
    parser.add_argument(
        "--demo", action="store_true", help="Allow demo backend to read layers"
    )
    args = parser.parse_args()
    if not args.prepare and not args.dsn:
        parser.error("supply --prepare or --dsn")
    if args.prepare:
        prepare(args.prepare)
    if args.dsn:
        load(args.dsn, args.demo)
