"""Build fictional walks and offline map excerpts from the project's OSM snapshot."""

import csv
import gzip
import heapq
import json
import math
from pathlib import Path

import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[1]
WGS = Transformer.from_crs(4549, 4326, always_xy=True)
METRIC = Transformer.from_crs(4326, 4549, always_xy=True)
# Centre, walker, speed (m/s), landmarks at start, usual destination, alternate destination
WALKS = {
    "拱墅区": (
        (120.132773, 30.308495),
        "陈奶奶",
        0.9,
        "长征桥",
        "江墅铁路遗址公园",
        "大关路口街心公园",
    ),
    "上城区": (
        (120.173, 30.249),
        "李爷爷",
        1.1,
        "丰乐桥南",
        "杭州市第三人民医院",
        "清河坊历史文化街区",
    ),
    "西湖区": (
        (120.123, 30.261),
        "周奶奶",
        1.0,
        "东山弄社区",
        "浙大玉泉总站",
        "植物园南门",
    ),
    "滨江区": (
        (120.211, 30.208),
        "吴爷爷",
        0.8,
        "温馨社区",
        "杭州市图书馆科技分馆",
        "地铁星民站",
    ),
}
WALKABLE = {
    "footway",
    "path",
    "pedestrian",
    "living_street",
    "residential",
    "service",
    "unclassified",
    "tertiary",
    "secondary",
    "primary",
    "crossing",
}


def load():
    csv.field_size_limit(10000000)
    areas = {d: Point(METRIC.transform(*v[0])).buffer(1800) for d, v in WALKS.items()}
    rows = {d: [] for d in areas}
    with gzip.open(
        ROOT / "data/hangzhou/features.csv.gz", "rt", encoding="utf8"
    ) as src:
        for layer, d, _, _, name, kind, tags, _, hexgeom in csv.reader(src):
            geom = shapely.from_wkb(hexgeom)
            if layer != "boundary" and geom.intersects(areas[d]):
                rows[d].append((layer, name, kind, json.loads(tags), geom))
    return rows


def network(rows):
    # Only shared line vertices connect. Do not split grade-separated crossings.
    graph = {}
    for layer, _, kind, tags, geom in rows:
        if layer != "road" or kind not in WALKABLE:
            continue
        if tags.get("access") in ("private", "no", "customers") or tags.get("foot") in (
            "no",
            "private",
        ):
            continue
        for line in geom.geoms:
            for a, b in zip(line.coords, line.coords[1:]):
                if a != b:
                    graph.setdefault(a, {})[b] = graph.setdefault(b, {})[a] = math.dist(
                        a, b
                    )
    return graph


def shortest(graph, start):
    dist = {start: 0}
    prev = {}
    queue = [(0, start)]
    while queue:
        cost, a = heapq.heappop(queue)
        if cost > dist[a]:
            continue
        for b, w in graph[a].items():
            if cost + w < dist.get(b, math.inf):
                prev[b] = a
                dist[b] = cost + w
                heapq.heappush(queue, (cost + w, b))
    return prev


def route(rows, names):
    graph = network(rows)
    landmarks = [
        next(g.coords[0] for l, n, _, _, g in rows if l == "poi" and n == name)
        for name in names
    ]
    start = min(graph, key=lambda v: math.dist(v, landmarks[0]))
    assert math.dist(start, landmarks[0]) < 40
    prev = shortest(graph, start)
    paths = []
    print(names, len(prev), "start gap", round(math.dist(start, landmarks[0])))
    for point in landmarks[1:]:
        path = [min(prev, key=lambda v: math.dist(v, point))]
        assert math.dist(path[0], point) < 40
        print("end gap", round(math.dist(path[0], point)))
        while path[-1] != start:
            path.append(prev[path[-1]])
        paths.append(LineString(path[::-1]))
    print(
        [round(g.length) for g in paths],
        round(paths[0].distance(Point(paths[1].coords[-1]))),
    )
    return paths


def latlng(point):
    lon, lat = WGS.transform(*point)
    return [round(lat, 7), round(lon, 7)]


def sample(line, usual, speed):
    # Keep intermediate vertices for drawing bends between 10-second fixes.
    from bisect import bisect_right
    from itertools import accumulate, pairwise

    vertices = list(line.coords)
    chainage = list(
        accumulate((math.dist(a, b) for a, b in pairwise(vertices)), initial=0)
    )
    fixes = []
    outside = inside = level = 0
    for tick in range(math.ceil(line.length / (10 * speed)) + 1):
        distance = min(line.length, tick * 10 * speed)
        point = line.interpolate(distance)
        gap = usual.distance(point)
        outside = outside + 1 if gap > 15 else 0
        inside = inside + 1 if gap <= 15 else 0
        if outside >= 3:
            level = 1
        if inside >= 3:
            level = 0
        fixes.append(
            {
                "point": latlng(point.coords[0]),
                "count": bisect_right(chainage, distance),
                "gap": round(gap, 1),
                "metres": round(distance),
                "level": level,
            }
        )
    return {"line": list(map(latlng, vertices)), "fixes": fixes}


def excerpt(rows, paths):
    from shapely.geometry import mapping

    window = shapely.union_all(paths).envelope.buffer(420)
    features = []
    for layer, name, kind, _, geom in rows:
        if not window.intersects(geom):
            continue
        clipped = geom.intersection(window).simplify(1)
        if clipped.is_empty:
            continue

        def project(coords):
            if isinstance(coords[0], (int, float)):
                return latlng(coords)[::-1]
            return [project(v) for v in coords]

        shape = mapping(clipped)
        if "coordinates" not in shape:
            continue
        shape["coordinates"] = project(shape["coordinates"])
        features.append(
            {
                "type": "Feature",
                "properties": {"layer": layer, "name": name or kind},
                "geometry": shape,
            }
        )
    return {"type": "FeatureCollection", "features": features}


def build():
    out = ROOT / "frontend/public/walks"
    out.mkdir(parents=True, exist_ok=True)
    walkers = []
    for district, rows in load().items():
        _, name, speed, *places = WALKS[district]
        usual, other = route(rows, places)
        normal, detour = [sample(g, usual, speed) for g in (usual, other)]
        assert all(f["level"] == 0 for f in normal["fixes"])
        assert detour["fixes"][-1]["level"] == 1
        # Validate exported WGS84 samples against source road segments in metres.
        roads = shapely.STRtree(
            [geom for layer, _, _, _, geom in rows if layer == "road"]
        )
        for route_data in (normal, detour):
            points = [
                Point(METRIC.transform(*f["point"][::-1])) for f in route_data["fixes"]
            ]
            _, errors = roads.query_nearest(points, return_distance=True)
            assert max(errors) < 0.02, district
            print(
                district,
                len(points),
                "fixes, max road error (m)",
                round(max(errors), 4),
            )
        walkers.append(
            {
                "district": district,
                "name": name,
                "speed": speed,
                "places": places,
                "normal": normal,
                "detour": detour,
            }
        )
        (out / f"{district}.json").write_text(
            json.dumps(
                excerpt(rows, [usual, other]), ensure_ascii=False, separators=(",", ":")
            ),
            encoding="utf8",
        )
    (out / "index.json").write_text(
        json.dumps(walkers, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
    )


if __name__ == "__main__":
    build()
