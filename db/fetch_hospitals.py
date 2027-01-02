"""Fetch, merge, clean, and deduplicate Hangzhou hospital POIs from Overpass and features.csv.gz."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from pyproj import Transformer
from shapely import from_wkb, prepare
from shapely.geometry import Point
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "hangzhou"
FEATURES_PATH = DATA_DIR / "features.csv.gz"
OUT_JSON = DATA_DIR / "hospitals.json"
OUT_CSV = DATA_DIR / "hospitals.csv"

# Hangzhou urban + wider metro bounding box (WGS84)
BBOX = (29.95, 119.8, 30.5, 120.5)  # (south, west, north, east)
CORE_DISTRICTS = ("拱墅区", "上城区", "西湖区", "滨江区")
WIDER_DISTRICTS = ("余杭区", "萧山区", "临平区", "钱塘区", "富阳区", "临安区")
DISTRICT_ORDER = {name: idx for idx, name in enumerate((*CORE_DISTRICTS, *WIDER_DISTRICTS, "杭州市"))}

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
)
USER_AGENT = "PathGuard/1.0 (https://github.com/ldray857/PathGuard)"

CSV_FIELDS = (
    "id",
    "osm_type",
    "osm_id",
    "name",
    "district",
    "address",
    "category",
    "kind",
    "lon",
    "lat",
    "source",
)

TO_WGS84 = Transformer.from_crs(4549, 4326, always_xy=True)
TO_4549 = Transformer.from_crs(4326, 4549, always_xy=True)

# Non-hospital facilities commonly mistagged with amenity=hospital in OSM
EXCLUDE_NAME_KEYWORDS = (
    "宠物",
    "动物医院",
    "兽医",
    "犬猫",
    "爱宠",
    "猫科",
    "血液中心",
    "血站",
    "献血",
    "疾控中心",
    "疾病预防",
    "卫生监督",
    "防疫站",
    "停车场",
    "地铁",
    "公交",
    "站台",
    "出租车",
    "食堂",
    "宿舍",
    "药房",
    "大药房",
    "药店",
    "医学检验",
    "体检中心",
    "核酸",
    "隔离点",
    "红十字会备灾",
    "卫健委",
    "卫生健康委员会",
    "卫生健康局",
    "医学科学院",
    "公共卫生中心",
    "中药馆",
    "建设中",
    "筹建",
    "拟建",
    "在建",
    "行政楼",
    "后勤楼",
    "教学楼",
    "科研楼",
    "实验楼",
    "发热门诊入口",
    "急诊入口",
    "地下车库",
    "收费处",
)

EXCLUDE_EXACT_OR_SUFFIX = (
    "药房",
    "药店",
    "大药房",
    "卫生服务站",
    "社区卫生服务站",
    "医务室",
    "卫生所",
    "诊所",
    "门诊部",
    "门诊",
    "急诊",
    "急诊科",
    "急诊部",
    "住院部",
    "住院楼",
    "门诊楼",
    "医技楼",
    "外科楼",
    "内科楼",
    "综合楼",
    "病房楼",
    "一号楼",
    "二号楼",
    "三号楼",
    "1号楼",
    "2号楼",
    "3号楼",
    "东门",
    "西门",
    "南门",
    "北门",
    "大门",
    "出入口",
)

# Canonical alias substrings used only for deduplicating close POIs
ALIAS_REPLACEMENTS = (
    ("浙江大学医学院附属第一医院", "浙一医院"),
    ("浙医一院", "浙一医院"),
    ("浙江大学医学院附属第二医院", "浙二医院"),
    ("浙医二院", "浙二医院"),
    ("浙江大学医学院附属邵逸夫医院", "邵逸夫医院"),
    ("浙江大学医学院附属儿童医院", "浙大儿院"),
    ("浙江大学医学院附属妇产科医院", "浙大妇院"),
    ("浙江大学医学院附属口腔医院", "浙大口腔医院"),
    ("浙江省中医院", "省中医院"),
    ("浙江省人民医院", "省人民医院"),
    ("浙江省新华医院", "省新华医院"),
    ("浙江省立同德医院", "省立同德医院"),
    ("浙江省肿瘤医院", "省肿瘤医院"),
    ("浙江省眼科医院", "省眼科医院"),
    ("杭州市第一人民医院", "市一医院"),
    ("杭州市第二人民医院", "市二医院"),
    ("杭州市第三人民医院", "市三医院"),
    ("杭州市中医院", "市中医院"),
    ("杭州市红十字会医院", "市红十字医院"),
    ("杭州市红十字医院", "市红十字医院"),
    ("浙江医院", "浙江医院"),
)

# Known Hangzhou landmark approximate centers ONLY for district fallback when outside
# the 4 exact core polygons AND without addr:district tag (NOT used as POI coordinates).
WIDER_DISTRICT_TOKENS = {
    "余杭区": ("余杭", "良渚", "仓前", "瓶窑", "闲林", "五常", "未来科技城", "梦想小镇", "径山", "中泰", "百丈", "仁和"),
    "临平区": ("临平", "塘栖", "崇贤", "东湖", "星桥", "乔司", "南苑", "运河街道"),
    "萧山区": ("萧山", "湘湖", "蜀山", "闻堰", "宁围", "北干", "城厢", "新塘", "义桥", "所前", "瓜沥", "衙前", "戴村", "河上", "临浦"),
    "钱塘区": ("钱塘", "下沙", "白杨", "河庄", "义蓬", "新湾", "临江", "前进"),
    "富阳区": ("富阳", "银湖", "东洲", "富春", "鹿山", "春江", "场口", "受降"),
    "临安区": ("临安", "青山湖", "锦城", "锦北", "玲珑", "太湖源"),
}


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def in_bbox(lon: float, lat: float) -> bool:
    south, west, north, east = BBOX
    return west <= lon <= east and south <= lat <= north


def load_core_boundaries_and_features() -> tuple[dict[str, object], list[dict]]:
    """Read 4-district boundaries and existing hospital POIs from features.csv.gz."""
    boundaries: dict[str, list] = {d: [] for d in CORE_DISTRICTS}
    raw_hospitals: list[dict] = []

    with gzip.open(FEATURES_PATH, "rt", encoding="utf8", newline="") as stream:
        for row in csv.reader(stream):
            layer, district, osm_type, osm_id, name, category, tags_json, _snap, geom_hex = row
            if layer == "boundary" and district in boundaries:
                boundaries[district].append(from_wkb(geom_hex))
            elif layer == "poi":
                tags = json.loads(tags_json) if tags_json else {}
                if (
                    category == "hospital"
                    or tags.get("amenity") == "hospital"
                    or tags.get("healthcare") == "hospital"
                ):
                    pt = from_wkb(geom_hex)
                    lon, lat = TO_WGS84.transform(pt.x, pt.y)
                    clean_name = (name or tags.get("name:zh") or tags.get("name") or "").strip()
                    raw_hospitals.append(
                        {
                            "osm_type": osm_type,
                            "osm_id": int(osm_id),
                            "name": clean_name,
                            "district_hint": district,
                            "tags": tags,
                            "lon": round(lon, 6),
                            "lat": round(lat, 6),
                            "source": "osm_snapshot",
                        }
                    )

    merged_boundaries: dict[str, object] = {}
    for d, geoms in boundaries.items():
        if geoms:
            u = unary_union(geoms)
            prepare(u)
            merged_boundaries[d] = u
    return merged_boundaries, raw_hospitals


def fetch_overpass(query: str, timeout: int = 90) -> dict:
    """Fetch JSON from Overpass API with fallback endpoints."""
    payload = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_err: Exception | None = None
    for endpoint in OVERPASS_ENDPOINTS:
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if "elements" not in data:
                    raise ValueError(f"Missing elements from {endpoint}")
                print(f"Fetched {len(data['elements'])} elements from {endpoint}")
                return data
        except Exception as exc:  # noqa: BLE001
            print(f"Overpass endpoint failed ({endpoint}): {exc}", file=sys.stderr)
            last_err = exc
    raise RuntimeError(f"All Overpass endpoints failed: {last_err}")


def fetch_overpass_hospitals() -> list[dict]:
    s, w, n, e = BBOX
    query = (
        f"[out:json][timeout:60];\n"
        f"(\n"
        f'  nwr["amenity"="hospital"]({s},{w},{n},{e});\n'
        f'  nwr["healthcare"="hospital"]({s},{w},{n},{e});\n'
        f");\n"
        f"out center tags;"
    )
    data = fetch_overpass(query, timeout=90)
    results: list[dict] = []
    for el in data["elements"]:
        osm_type = el.get("type")
        osm_id = el.get("id")
        tags = el.get("tags") or {}
        if osm_type == "node":
            lon, lat = el.get("lon"), el.get("lat")
        else:
            center = el.get("center") or {}
            lon, lat = center.get("lon"), center.get("lat")
        if lon is None or lat is None or osm_type not in ("node", "way", "relation"):
            continue
        name = (tags.get("name:zh") or tags.get("name") or "").strip()
        results.append(
            {
                "osm_type": osm_type,
                "osm_id": int(osm_id),
                "name": name,
                "district_hint": "",
                "tags": tags,
                "lon": round(float(lon), 6),
                "lat": round(float(lat), 6),
                "source": "osm",
            }
        )
    return results


def fetch_wider_boundaries() -> dict[str, object]:
    """Fetch wider Hangzhou district boundaries (admin_level=6) from Overpass if possible."""
    from shapely.geometry import LineString, MultiPolygon, Polygon
    from shapely.ops import linemerge, polygonize_full
    from shapely import make_valid, transform

    s, w, n, e = BBOX
    query = (
        f"[out:json][timeout:60];\n"
        f'rel["boundary"="administrative"]["admin_level"="6"]["name"~"^(余杭区|萧山区|临平区|钱塘区|富阳区|临安区)$"]({s},{w},{n},{e});\n'
        f"out geom;"
    )
    try:
        data = fetch_overpass(query, timeout=75)
    except Exception as exc:  # noqa: BLE001
        print(f"Skipping wider boundaries Overpass fetch: {exc}", file=sys.stderr)
        return {}

    result: dict[str, object] = {}
    for el in data["elements"]:
        tags = el.get("tags") or {}
        name = (tags.get("name:zh") or tags.get("name") or "").strip()
        if name not in WIDER_DISTRICTS:
            continue
        rings = {}
        for role in ("outer", "inner"):
            parts = []
            for m in el.get("members", []):
                if m.get("type") == "way" and (m.get("role") or "outer") == role and m.get("geometry"):
                    coords = [(p["lon"], p["lat"]) for p in m["geometry"]]
                    if len(coords) >= 2:
                        parts.append(LineString(coords))
            if not parts:
                continue
            merged = linemerge(parts)
            if merged.geom_type == "LineString" and merged.is_closed and len(merged.coords) >= 4:
                poly = make_valid(Polygon(merged.coords))
                rings[role] = poly
            else:
                polys, _cuts, _dangles, _invalid = polygonize_full(parts)
                if not polys.is_empty:
                    rings[role] = unary_union(polys)
        if "outer" not in rings:
            continue
        geom = rings["outer"].difference(rings["inner"]) if "inner" in rings else rings["outer"]
        geom = make_valid(transform(geom, TO_4549.transform, interleaved=False))
        if not geom.is_empty:
            if geom.geom_type == "Polygon":
                geom = MultiPolygon([geom])
            prepare(geom)
            result[name] = geom
    print(f"Loaded wider boundaries: {sorted(result.keys())}")
    return result


def should_keep(rec: dict) -> bool:
    name = rec["name"].strip()
    tags = rec["tags"]
    if not name:
        return False
    # Exclude explicit veterinary / pharmacy tags
    if tags.get("amenity") in ("veterinary", "pharmacy") or tags.get("healthcare") in ("veterinary", "pharmacy"):
        return False
    if tags.get("shop"):
        return False
    # Exclude building=yes sub-objects named like gates or inpatient towers only
    for kw in EXCLUDE_NAME_KEYWORDS:
        if kw in name:
            return False
    # Check suffix / exact non-hospital clinic tags
    for sfx in EXCLUDE_EXACT_OR_SUFFIX:
        if name == sfx or (name.endswith(sfx) and "医院" not in name):
            return False
    # Exclude plain sub-building names attached to a hospital (e.g. "浙江省人民医院急诊楼")
    if re.search(r"(急诊|门诊|住院|医技|外科|内科|综合|行政|科研|病房|停车|食堂|宿舍)([0-9一二三四五六七八九十]+号)?(楼|部|大厅|入口|东门|西门|南门|北门)$", name):
        return False
    # Also exclude pure campus gate / parking suffixes after hospital name
    if re.search(r"医院(东门|西门|南门|北门|正门|大门|停车场|地下车库|急诊部|门诊部|住院部)$", name):
        return False
    # Filter unnamed/placeholder labels
    if name in ("医院", "Hospital", "hospital", "诊所", "卫生院"):
        return False
    # Filter tiny non-hospital health stations unless clearly a community health center
    if ("服务站" in name or "卫生站" in name) and "医院" not in name and "中心" not in name:
        return False
    # Filter purely English/generic stubs if they only say "Clinic"
    if name.lower().endswith("clinic") and "医院" not in name:
        return False
    # Filter obvious sub-campus outpatient clinics unless "医院" or "卫生服务中心"
    if "门诊" in name and "医院" not in name and "中心" not in name:
        return False
    if not in_bbox(rec["lon"], rec["lat"]):
        return False
    return True


def format_address(tags: dict) -> str:
    full = (tags.get("addr:full") or "").strip()
    if full:
        return re.sub(r"\s+", " ", full)
    parts: list[str] = []
    for k in ("addr:district", "addr:subdistrict", "addr:street", "addr:housenumber"):
        v = (tags.get(k) or "").strip()
        if not v:
            continue
        if parts and v in parts[-1]:
            continue
        parts.append(v)
    if not parts:
        return ""
    addr = "".join(parts) if all(any("\u4e00" <= ch <= "\u9fff" for ch in p) for p in parts[:1]) else " ".join(parts)
    # Insert space only when joining ASCII street number awkwardly
    addr = re.sub(r"\s+", " ", addr).strip()
    return addr


def resolve_district(
    lon: float,
    lat: float,
    name: str,
    address: str,
    tags: dict,
    district_hint: str,
    core_boundaries: dict[str, object],
    wider_boundaries: dict[str, object],
) -> str:
    x, y = TO_4549.transform(lon, lat)
    pt = Point(x, y)
    for d in CORE_DISTRICTS:
        poly = core_boundaries.get(d)
        if poly is not None and poly.covers(pt):
            return d
    for d in WIDER_DISTRICTS:
        poly = wider_boundaries.get(d)
        if poly is not None and poly.covers(pt):
            return d
    # Check OSM addr:district / is_in tags
    addr_d = (tags.get("addr:district") or tags.get("addr:suburb") or tags.get("is_in:district") or "").strip()
    for d in (*CORE_DISTRICTS, *WIDER_DISTRICTS):
        if addr_d == d or addr_d == d[:-1]:
            return d
    # Check text hints in name/address
    combined = f"{name} {address}"
    for d, tokens in WIDER_DISTRICT_TOKENS.items():
        if any(tok in combined for tok in tokens):
            return d
    if district_hint in CORE_DISTRICTS:
        return district_hint
    return "杭州市"


def classify_kind(name: str, tags: dict) -> str:
    if any(kw in name for kw in ("社区卫生服务中心", "街道卫生院", "乡镇卫生院", "卫生院")):
        return "社区卫生服务中心"
    if any(kw in name for kw in ("妇幼", "妇产", "妇女", "妇科", "妇保", "妇儿", "产科", "红房子")):
        return "妇幼保健"
    if any(kw in name for kw in ("中医院", "中医学院", "中医药", "中西医", "中医医院", "国医")):
        return "中医院"
    specialty_keywords = (
        "眼科",
        "口腔",
        "牙科",
        "齿科",
        "骨科",
        "骨伤",
        "骨病",
        "骨髓炎",
        "皮肤",
        "白癜风",
        "精神",
        "第七人民医院",
        "七院",
        "肿瘤",
        "癌症",
        "儿童",
        "儿科",
        "儿院",
        "心血管",
        "心脑血管",
        "脑科",
        "胸科",
        "耳鼻喉",
        "五官",
        "康复",
        "老年病",
        "老年医院",
        "肛肠",
        "传染",
        "肝病",
        "整形",
        "美容",
        "医疗美容",
        "不孕",
        "生殖",
        "男科",
        "泌尿",
        "肾病",
        "癫痫",
        "疼痛",
        "针灸",
        "护理院",
        "护理医院",
        "疗养院",
        "盲人",
        "残疾",
        "职业病",
        "结核",
        "烧伤",
        "风湿",
        "血管",
        "结石",
        "胃肠",
        "乳腺",
        "甲状腺",
        "心理",
        "戒毒",
        "植发",
        "医美",
    )
    if any(kw in name for kw in specialty_keywords):
        return "专科医院"
    general_keywords = (
        "人民医院",
        "综合",
        "中心医院",
        "附属",
        "浙医",
        "浙一",
        "浙二",
        "邵逸夫",
        "省立",
        "同德",
        "新华医院",
        "浙江医院",
        "西溪医院",
        "红十字",
        "红会",
        "武警",
        "九〇三",
        "903",
        "军队",
        "解放军",
        "联勤保障",
        "树兰",
        "明州",
        "绿城",
        "市一",
        "市二",
        "市三",
        "第一医院",
        "第二医院",
        "第三医院",
        "第四医院",
        "第五医院",
        "第六医院",
        "第九医院",
        "邦尔",
        "校医院",
    )
    if any(kw in name for kw in general_keywords):
        return "综合医院"
    spec = (tags.get("healthcare:speciality") or "").strip().lower()
    if spec and spec not in ("general", "internal", "emergency"):
        return "专科医院"
    return "医院"


def normalize_name(name: str) -> str:
    s = name.strip()
    s = s.replace("（", "(").replace("）", ")")
    # Normalize common hospital aliases first
    for src, dst in ALIAS_REPLACEMENTS:
        if src in s:
            s = s.replace(src, dst)
    # Normalize community health center variants so 卫生院 vs 社区卫生服务中心 match
    s = s.replace("社区卫生服务中心", "卫生中心")
    s = s.replace("街道卫生院", "街道卫生中心")
    s = s.replace("乡镇卫生院", "镇卫生中心")
    s = s.replace("卫生院", "卫生中心")
    # Remove punctuation, spaces, and generic suffixes for comparison
    s = re.sub(r"[\s·\-_—()（）\[\],，。]", "", s)
    s = s.replace("浙江大学医学院", "浙大")
    s = s.replace("院区", "")
    s = s.replace("分院", "")
    s = s.replace("总院", "")
    s = s.replace("本部", "")
    return s.lower()


def extract_campus_tag(name: str) -> str:
    m = re.search(r"([一-龥]{1,6})(院区|分院)", name)
    return m.group(1) if m else ""


def record_quality_score(rec: dict) -> tuple:
    """Higher tuple wins during deduplication."""
    name = rec["name"]
    has_zh = 1 if any("\u4e00" <= ch <= "\u9fff" for ch in name) else 0
    has_addr = 1 if rec["address"] else 0
    # Prefer way/relation polygon centers over individual nodes when official name matches
    geom_rank = {"relation": 3, "way": 2, "node": 1}.get(rec["osm_type"], 0)
    # Prefer official longer names (e.g. "浙江大学医学院附属第二医院滨江院区" over "浙二滨江")
    official_bonus = 1 if any(k in name for k in ("浙江大学", "浙江省", "杭州市")) else 0
    src_bonus = 1 if rec["source"] == "osm" else 0
    return (has_zh, src_bonus, has_addr, official_bonus, geom_rank, len(name))


def names_are_duplicates(a: dict, b: dict, dist_m: float) -> bool:
    if dist_m > 900:
        return False
    na = normalize_name(a["name"])
    nb = normalize_name(b["name"])
    if not na or not nb:
        return False
    # Different explicit campuses should not collapse
    ca = extract_campus_tag(a["name"])
    cb = extract_campus_tag(b["name"])
    if ca and cb and ca != cb:
        return False
    # Exact normalized match within 320m (same campus node + polygon)
    if dist_m <= 320 and na == nb:
        return True
    # Very close (<= 100m): substring or strong shared token match
    if dist_m <= 100:
        if na in nb or nb in na:
            return True
        sa = na.replace("医院", "")
        sb = nb.replace("医院", "")
        if len(sa) >= 3 and len(sb) >= 3 and (sa in sb or sb in sa):
            return True
    # Medium close (<= 220m): substring when both contain core official alias
    if dist_m <= 220:
        if len(na) >= 4 and len(nb) >= 4 and (na in nb or nb in na):
            return True
    # Large single hospital campus (<= 900m): bare hospital name duplicating "杭州市X医院"
    if dist_m <= 900 and not ca and not cb:
        if (na == f"杭州市{nb}" or nb == f"杭州市{na}") and min(len(na), len(nb)) >= 4:
            return True
    return False


def deduplicate(records: list[dict]) -> list[dict]:
    # 1. Deduplicate by (osm_type, osm_id)
    by_key: dict[tuple[str, int], dict] = {}
    for rec in records:
        key = (rec["osm_type"], rec["osm_id"])
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = rec
        else:
            # Prefer live Overpass record (better tags/address) while keeping core district if known
            winner, loser = (rec, existing) if record_quality_score(rec) >= record_quality_score(existing) else (existing, rec)
            if not winner["address"] and loser["address"]:
                winner["address"] = loser["address"]
            if winner["district"] == "杭州市" and loser["district"] != "杭州市":
                winner["district"] = loser["district"]
            by_key[key] = winner

    # 2. Deduplicate close spatial/name duplicates (greedy, highest quality kept)
    ordered = sorted(by_key.values(), key=record_quality_score, reverse=True)
    kept: list[dict] = []
    for cand in ordered:
        dup_of = None
        for existing in kept:
            dist = haversine_m(cand["lon"], cand["lat"], existing["lon"], existing["lat"])
            if names_are_duplicates(cand, existing, dist):
                dup_of = existing
                break
        if dup_of is not None:
            # Enrich kept record if candidate has missing address
            if not dup_of["address"] and cand["address"]:
                dup_of["address"] = cand["address"]
            continue
        kept.append(cand)

    # Sort cleanly for deterministic output
    kept.sort(key=lambda r: (DISTRICT_ORDER.get(r["district"], 99), r["name"], r["id"]))
    return kept


def build_records(offline: bool = False) -> list[dict]:
    core_boundaries, snapshot_raw = load_core_boundaries_and_features()
    print(f"Loaded {len(snapshot_raw)} hospital rows from features.csv.gz ({len(core_boundaries)} core district polygons)")

    overpass_raw: list[dict] = []
    wider_boundaries: dict[str, object] = {}
    if not offline:
        try:
            overpass_raw = fetch_overpass_hospitals()
            wider_boundaries = fetch_wider_boundaries()
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: Overpass unavailable ({exc}); falling back to offline features.csv.gz", file=sys.stderr)

    # Prefer Overpass raw first so richer tags/addresses are present
    combined_raw = [*overpass_raw, *snapshot_raw]
    candidates: list[dict] = []
    dropped_counts = Counter()

    for rec in combined_raw:
        if not should_keep(rec):
            dropped_counts["filtered"] += 1
            continue
        tags = rec["tags"]
        address = format_address(tags)
        district = resolve_district(
            rec["lon"],
            rec["lat"],
            rec["name"],
            address,
            tags,
            rec.get("district_hint", ""),
            core_boundaries,
            wider_boundaries,
        )
        # Only keep hospitals strictly inside the 4-district study area union
        if district not in CORE_DISTRICTS:
            dropped_counts["outside_study_area"] += 1
            continue
        x_m, y_m = TO_4549.transform(rec["lon"], rec["lat"])
        pt_m = Point(x_m, y_m)
        if not any(poly.covers(pt_m) for poly in core_boundaries.values()):  # type: ignore[attr-defined]
            dropped_counts["outside_study_area"] += 1
            continue
        kind = classify_kind(rec["name"], tags)
        candidates.append(
            {
                "id": f"{rec['osm_type']}/{rec['osm_id']}",
                "osm_type": rec["osm_type"],
                "osm_id": int(rec["osm_id"]),
                "name": rec["name"].strip(),
                "district": district,
                "address": address,
                "category": "hospital",
                "kind": kind,
                "lon": round(float(rec["lon"]), 6),
                "lat": round(float(rec["lat"]), 6),
                "source": rec["source"],
            }
        )

    print(
        f"Filtered out {dropped_counts['filtered']} non-hospital/unnamed/out-of-bbox rows "
        f"and {dropped_counts['outside_study_area']} outside-study-area rows; {len(candidates)} candidates remain"
    )
    final = deduplicate(candidates)
    print(f"After deduplication: {len(final)} hospitals")
    return final


def write_outputs(records: list[dict], out_json: Path = OUT_JSON, out_csv: Path = OUT_CSV) -> None:
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        for rec in records:
            writer.writerow({k: rec[k] for k in CSV_FIELDS})
    print(f"Wrote {len(records)} rows to {out_json} and {out_csv}")


def validate_outputs(out_json: Path = OUT_JSON, out_csv: Path = OUT_CSV) -> None:
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert isinstance(data, list) and len(data) > 0, "JSON must be a non-empty array"

    with out_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert tuple(reader.fieldnames or ()) == CSV_FIELDS, f"Bad CSV header: {reader.fieldnames}"
        csv_rows = list(reader)
    assert len(csv_rows) == len(data), f"Row count mismatch: JSON={len(data)} CSV={len(csv_rows)}"

    seen_ids = set()
    for i, rec in enumerate(data):
        assert tuple(rec.keys()) == CSV_FIELDS, f"Unexpected keys at {i}: {list(rec.keys())}"
        assert rec["id"] not in seen_ids, f"Duplicate id: {rec['id']}"
        seen_ids.add(rec["id"])
        assert rec["id"] == f"{rec['osm_type']}/{rec['osm_id']}"
        assert rec["osm_type"] in ("node", "way", "relation")
        assert isinstance(rec["osm_id"], int)
        assert isinstance(rec["name"], str) and rec["name"].strip() != ""
        assert isinstance(rec["district"], str) and rec["district"].strip() != ""
        assert rec["category"] == "hospital"
        assert isinstance(rec["kind"], str) and rec["kind"].strip() != ""
        assert rec["district"] in CORE_DISTRICTS, f"Outside 4-district study area: {rec}"
        lon, lat = rec["lon"], rec["lat"]
        assert isinstance(lon, (int, float)) and not math.isnan(lon) and math.isfinite(lon)
        assert isinstance(lat, (int, float)) and not math.isnan(lat) and math.isfinite(lat)
        assert in_bbox(lon, lat), f"Out of bbox: {rec}"

        # CSV agreement check
        crow = csv_rows[i]
        assert crow["id"] == rec["id"]
        assert crow["name"] == rec["name"]
        assert float(crow["lon"]) == lon and float(crow["lat"]) == lat

    # Check no duplicate exact names within 100m
    for i in range(len(data)):
        for j in range(i + 1, len(data)):
            a, b = data[i], data[j]
            if normalize_name(a["name"]) == normalize_name(b["name"]):
                dist = haversine_m(a["lon"], a["lat"], b["lon"], b["lat"])
                assert dist > 320, f"Near-duplicate name ({dist:.1f}m): {a} vs {b}"

    by_district = Counter(r["district"] for r in data)
    by_kind = Counter(r["kind"] for r in data)
    by_source = Counter(r["source"] for r in data)
    print("\nValidation PASSED!")
    print("Total hospitals:", len(data))
    print("By district:", dict(sorted(by_district.items(), key=lambda kv: DISTRICT_ORDER.get(kv[0], 99))))
    print("By kind:", dict(by_kind.most_common()))
    print("By source:", dict(by_source))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Use only bundled features.csv.gz without Overpass")
    parser.add_argument("--check", action="store_true", help="Only validate existing hospitals.json and hospitals.csv")
    args = parser.parse_args()

    if args.check:
        validate_outputs()
        return

    records = build_records(offline=args.offline)
    write_outputs(records)
    validate_outputs()


if __name__ == "__main__":
    main()
