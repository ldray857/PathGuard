"""Reproducible alternative paths and daily 10-second fixes from the archived street graph."""

import random
from itertools import pairwise

import shapely
from road_scenarios import METRIC, WALKS, latlng, load, network, route, shortest
from shapely.geometry import LineString, Point


def alternatives(graph, usual):
    # Penalize a different section on each search. Keep true edge lengths for sampling.
    vertices = list(usual.coords)
    paths = [usual]
    for section in range(10):
        lo = section * len(vertices) // 10
        edges = list(pairwise(vertices[lo : lo + len(vertices) // 6 + 2]))
        weights = [graph[a][b] for a, b in edges]
        for a, b in edges:
            graph[a][b] = graph[b][a] = graph[a][b] * 6
        prev = shortest(graph, vertices[0])
        for (a, b), weight in zip(edges, weights, strict=True):
            graph[a][b] = graph[b][a] = weight
        path = [vertices[-1]]
        while path[-1] != vertices[0]:
            path.append(prev[path[-1]])
        candidate = LineString(path[::-1])
        if candidate.length < usual.length * 1.45 and all(
            candidate.hausdorff_distance(p) > 20 for p in paths
        ):
            paths.append(candidate)
        if len(paths) == 4:
            break
    if len(paths) < 2:
        raise ValueError("缺少可用的替代步行路线")
    return paths


def histories(districts=None):
    for i, (district, rows) in enumerate((districts or load()).items(), 2):
        _, _, pace, *places = WALKS[district]
        usual, _ = route(rows, places)
        paths = alternatives(network(rows), usual)
        rng = random.Random(20261228 + i)
        trips = []
        for day in range(15, 0, -1):
            line = paths[(day - 1) % len(paths)]
            speed = pace * rng.uniform(0.85, 1.15)
            rest_at = line.length * rng.uniform(0.3, 0.8)
            distance = 0.0
            points = [latlng(line.coords[0])]
            while distance < line.length:
                distance = min(
                    line.length, distance + 10 * speed * rng.uniform(0.9, 1.1)
                )
                points.append(latlng(line.interpolate(distance).coords[0]))
                if distance >= rest_at:
                    points.extend([points[-1]] * rng.randint(0, 9))
                    rest_at = float("inf")
            trips.append(
                {"days": day, "minutes": rng.randint(-25, 19), "points": points}
            )
        roads = shapely.STRtree([g for layer, _, _, _, g in rows if layer == "road"])
        fixes = [
            Point(METRIC.transform(*p[::-1])) for trip in trips for p in trip["points"]
        ]
        _, errors = roads.query_nearest(fixes, return_distance=True)
        if max(errors) > 0.02:
            raise ValueError(f"{district} 历史采样偏离源道路")
        print(
            district,
            len(paths),
            "routes",
            len(fixes),
            "historical fixes",
            round(max(errors), 4),
            "m",
        )
        yield district, trips


if __name__ == "__main__":
    list(histories())
