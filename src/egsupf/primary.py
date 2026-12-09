import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

HEALTH_TAGS = {
    "amenity": {"clinic", "doctors", "hospital"},
    "healthcare": {"centre", "clinic", "hospital", "doctor"},
}
NAME_KEYS = ("name", "name:el", "official_name", "alt_name", "old_name", "name:en")
INCLUDE = [re.compile(r"\bΚΕΝΤΡΟ ΥΓΕΙΑΣ\b"), re.compile(r"^Κ\s?Υ\b"), re.compile(r"\bΓΝ\s?Κ\s?Υ\b"), re.compile(r"\bHEALTH CENT(ER|RE)\b")]
EXCLUDE = [re.compile(r"ΨΥΧΙΚΗΣ"), re.compile(r"ΨΥΧΙΑΤΡ"), re.compile(r"ΚΤΗΝΙΑΤΡ"), re.compile(r"MENTAL"), re.compile(r"ΑΠΕΞΑΡΤΗΣ"), re.compile(r"ΙΔΙΩΤΙΚ"), re.compile(r"ΔΙΑΓΝΩΣΤΙΚ"), re.compile(r"ΑΙΜΟΔΟΣ")]


def normal(text: str) -> str:
    t = unicodedata.normalize("NFD", str(text))
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn").upper()
    t = re.sub(r"[.\-_/,()«»\"']", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def is_health_centre(tags: dict) -> str | None:
    if not any(tags.get(k) in v for k, v in HEALTH_TAGS.items()):
        return None
    for key in NAME_KEYS:
        name = tags.get(key)
        if not name:
            continue
        n = normal(name)
        if any(p.search(n) for p in EXCLUDE):
            return None
        if any(p.search(n) for p in INCLUDE):
            return name
    return None


def extract_centres(pbf: Path) -> pd.DataFrame:
    import osmium

    rows = []
    fp = osmium.FileProcessor(str(pbf)).with_locations().with_areas().with_filter(osmium.filter.KeyFilter("amenity", "healthcare"))
    for o in fp:
        tags = {t.k: t.v for t in o.tags}
        name = is_health_centre(tags)
        if not name:
            continue
        if o.is_node():
            if not o.location.valid():
                continue
            rows.append({"osm": f"n{o.id}", "name": name, "lon": o.location.lon, "lat": o.location.lat})
        elif o.is_area():
            xs, ys = [], []
            for ring in o.outer_rings():
                for n in ring:
                    if n.location.valid():
                        xs.append(n.location.lon)
                        ys.append(n.location.lat)
            if xs:
                kind = "w" if o.from_way() else "r"
                rows.append({"osm": f"{kind}{o.orig_id()}", "name": name, "lon": float(np.mean(xs)), "lat": float(np.mean(ys))})
    return pd.DataFrame(rows, columns=["osm", "name", "lon", "lat"])


def deduplicate(centres: pd.DataFrame, crs: int = 3035, metres: float = 300.0) -> pd.DataFrame:
    import geopandas as gpd

    if centres.empty:
        return centres.assign(x=[], y=[])
    pts = gpd.GeoSeries(gpd.points_from_xy(centres["lon"], centres["lat"]), crs=4326).to_crs(crs)
    df = centres.assign(x=pts.x.to_numpy(), y=pts.y.to_numpy()).reset_index(drop=True)
    order = sorted(range(len(df)), key=lambda i: (0 if df.at[i, "osm"].startswith("w") or df.at[i, "osm"].startswith("r") else 1, df.at[i, "osm"]))
    kept = []
    for i in order:
        if all(np.hypot(df.at[i, "x"] - df.at[j, "x"], df.at[i, "y"] - df.at[j, "y"]) > metres for j in kept):
            kept.append(i)
    return df.loc[sorted(kept)].reset_index(drop=True)


def check_regions(centres: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, set]:
    counts = centres.groupby("nuts2").size() if len(centres) else pd.Series(dtype=int)
    rows, accepted = [], set()
    rel = float(cfg.get("tolerance_share", 0.15))
    floor = int(cfg.get("tolerance_min", 2))
    for code, item in cfg["elstat"].items():
        official = int(item["count"])
        found = int(counts.get(code, 0))
        allowed = max(floor, int(round(official * rel)))
        ok = abs(found - official) <= allowed
        if ok:
            accepted.add(code)
        rows.append({"nuts2": code, "region": item["name"], "region_el": item["name_el"], "elstat_2024": official, "found_on_map": found, "difference": found - official, "allowed": allowed, "accepted": ok})
    return pd.DataFrame(rows), accepted


OFFICIAL_COLUMNS = ["ype", "name", "address", "lon", "lat", "placed_by", "source_url", "retrieved"]


def load_official(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name="centres")
    missing = [c for c in OFFICIAL_COLUMNS if c not in df.columns]
    if missing:
        raise RuntimeError(f"the official list of health centres lacks the columns {missing}")
    df = df[OFFICIAL_COLUMNS].copy()
    df = df[~df["name"].astype(str).str.upper().str.contains("ΚΡΑΤΟ[ΥΎ]ΜΕΝ", regex=True)]
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    bad = df[df["lon"].isna() | df["lat"].isna() | ~df["lon"].between(19.0, 30.0) | ~df["lat"].between(34.5, 42.0)]
    if len(bad):
        raise RuntimeError(f"{len(bad)} health centres of the official list have no valid place, first: {bad['name'].iloc[0]}")
    return df.reset_index(drop=True)


def refine(official: pd.DataFrame, osm: pd.DataFrame, crs: int = 3035, metres: float = 1000.0) -> pd.DataFrame:
    import geopandas as gpd

    out = official.copy()
    out["osm"] = ""
    if osm.empty or out.empty:
        return out
    p = gpd.GeoSeries(gpd.points_from_xy(out["lon"], out["lat"]), crs=4326).to_crs(crs)
    q = gpd.GeoSeries(gpd.points_from_xy(osm["lon"], osm["lat"]), crs=4326).to_crs(crs)
    px, py, qx, qy = p.x.to_numpy(), p.y.to_numpy(), q.x.to_numpy(), q.y.to_numpy()
    fixed = np.array([out.at[i, "placed_by"] not in ("address", "town") for i in range(len(out))])
    taken = set()
    if fixed.any():
        for j in range(len(qx)):
            if (np.hypot(px[fixed] - qx[j], py[fixed] - qy[j]) <= 100.0).any():
                taken.add(j)
    pairs = []
    for i in range(len(out)):
        if out.at[i, "placed_by"] not in ("address", "town"):
            continue
        d = np.hypot(qx - px[i], qy - py[i])
        for j in np.flatnonzero(d <= metres):
            pairs.append((float(d[j]), i, int(j)))
    used_i, used_j = set(), set(taken)
    for d, i, j in sorted(pairs):
        if i in used_i or j in used_j:
            continue
        used_i.add(i)
        used_j.add(j)
        out.at[i, "lon"] = float(osm.iloc[j]["lon"])
        out.at[i, "lat"] = float(osm.iloc[j]["lat"])
        out.at[i, "placed_by"] = "openstreetmap"
        out.at[i, "osm"] = str(osm.iloc[j]["osm"])
    return out


def combine(official: pd.DataFrame, osm: pd.DataFrame, covered: set) -> pd.DataFrame:
    a = official.assign(source="official list")[["name", "lon", "lat", "nuts2", "source", "placed_by", "address", "ype", "osm"]]
    b = osm[~osm["nuts2"].isin(covered)].assign(source="openstreetmap", placed_by="openstreetmap", address="", ype="")
    b = b[["name", "lon", "lat", "nuts2", "source", "placed_by", "address", "ype", "osm"]]
    return pd.concat([a, b], ignore_index=True)
