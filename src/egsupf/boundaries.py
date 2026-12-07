from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from egsupf.data import load_config, municipalities
from egsupf.download import Fetcher

FILE = "boundaries.geojson"


def _rings(geom, digits):
    polys = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
    out = []
    for p in polys:
        if p.is_empty:
            continue
        rings = [p.exterior, *p.interiors]
        out.append([[[round(float(x), digits), round(float(y), digits)] for x, y in r.coords] for r in rings])
    return out


def build(units, dimoi: pd.DataFrame, crs: int, dimos_m: float = 120.0, region_m: float = 400.0, digits: int = 4) -> dict:
    import geopandas as gpd

    units = units.copy()
    units["code"] = units["lau_id"].astype(str).str[:4]
    codes = dimoi["dimos_code"].astype(str)
    region = dict(zip(codes, dimoi["region"].astype(str)))
    units = units[units["code"].isin(set(codes))]
    units["geometry"] = units.geometry.make_valid()
    if units.empty:
        raise ValueError("none of the local administrative units match the municipalities of the results")
    d = units.dissolve(by="code").reset_index()[["code", "geometry"]]
    d["geometry"] = d.geometry.buffer(0)
    d["region"] = d["code"].map(region)
    r = d.dissolve(by="region").reset_index()[["region", "geometry"]]
    d["geometry"] = d.geometry.simplify(dimos_m, preserve_topology=True)
    r["geometry"] = r.geometry.simplify(region_m, preserve_topology=True)
    d = gpd.GeoDataFrame(d, geometry="geometry", crs=crs).to_crs(4326)
    r = gpd.GeoDataFrame(r, geometry="geometry", crs=crs).to_crs(4326)
    feats = []
    for _, row in d.iterrows():
        feats.append({"type": "Feature", "properties": {"kind": "dimos", "code": row["code"]}, "geometry": {"type": "MultiPolygon", "coordinates": _rings(row.geometry, digits)}})
    for _, row in r.iterrows():
        feats.append({"type": "Feature", "properties": {"kind": "region", "name": row["region"]}, "geometry": {"type": "MultiPolygon", "coordinates": _rings(row.geometry, digits)}})
    missing = sorted(set(codes) - set(d["code"]))
    return {"type": "FeatureCollection", "features": feats, "missing": missing}


def run(config_path: Path, results: Path, fetcher: Fetcher | None = None) -> Path:
    cfg = load_config(Path(config_path))
    crs = int(cfg.get("crs", 3035))
    mcfg = cfg["municipalities"]
    dimoi = pd.read_excel(Path(results) / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    fetcher = fetcher or Fetcher()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "lau.gpkg"
        fetcher.to_file(mcfg["url"], path)
        units = municipalities(path, mcfg, str(cfg.get("country", "EL")), crs)
        geo = build(units, dimoi, crs)
    out = Path(results) / FILE
    out.write_text(json.dumps(geo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n = int(np.sum([f["properties"]["kind"] == "dimos" for f in geo["features"]]))
    print(f"boundaries: {n} municipalities and {len(geo['features']) - n} regions written to {out}; missing {geo['missing']}", flush=True)
    return out
