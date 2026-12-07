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
