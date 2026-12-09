from __future__ import annotations

import hashlib
import json
import tempfile
import zipfile
from datetime import datetime, timezone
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
        if p.is_empty or p.geom_type != "Polygon":
            continue
        rings = [p.exterior, *p.interiors]
        out.append([[[round(float(x), digits), round(float(y), digits)] for x, y in r.coords] for r in rings])
    return out


def build(units, dimoi: pd.DataFrame, crs: int, dimos_m: float = 25.0, region_m: float = 120.0, digits: int = 5) -> dict:
    import geopandas as gpd

    units = units.copy()
    if "code" not in units.columns:
        units["code"] = units["lau_id"].astype(str).str[:4]
    units["code"] = units["code"].astype(str).str.strip().str.zfill(4)
    codes = dimoi["dimos_code"].astype(str)
    region = dict(zip(codes, dimoi["region"].astype(str)))
    units = units[units["code"].isin(set(codes))]
    if units.empty:
        raise ValueError("none of the boundaries match the municipalities of the results")
    units = units.to_crs(crs)
    units["geometry"] = units.geometry.make_valid()
    d = units.dissolve(by="code").reset_index()[["code", "geometry"]]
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


def elstat_units(path: Path, code_field: str, crs_fallback: int = 2100):
    import geopandas as gpd

    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith((".shp", ".shx", ".dbf", ".prj", ".cpg"))]
            stem = None
            for n in names:
                ext = Path(n).suffix.lower()
                base = Path(n).stem
                target = Path(tmp) / f"{base}{ext}"
                target.write_bytes(z.read(n))
                if ext == ".shp":
                    stem = base
        if stem is None:
            raise ValueError("the archive of the boundaries holds no shapefile")
        gdf = gpd.read_file(Path(tmp) / f"{stem}.shp")
    if gdf.crs is None:
        gdf = gdf.set_crs(crs_fallback)
    if code_field not in gdf.columns:
        raise ValueError(f"the boundaries have no field {code_field}; fields: {list(gdf.columns)}")
    return gpd.GeoDataFrame({"code": gdf[code_field].astype(str).str.strip().str.zfill(4).to_numpy()}, geometry=gdf.geometry.to_numpy(), crs=gdf.crs)


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(config_path: Path, results: Path, fetcher: Fetcher | None = None) -> Path:
    config_path = Path(config_path)
    cfg = load_config(config_path)
    crs = int(cfg.get("crs", 3035))
    dimoi = pd.read_excel(Path(results) / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    fetcher = fetcher or Fetcher()
    bc = cfg.get("boundaries")
    geo = None
    source = None
    with tempfile.TemporaryDirectory() as tmp:
        if bc:
            try:
                copy = config_path.resolve().parent.parent / bc["copy"]
                if copy.exists():
                    path = copy
                    how = f"copy in the repository {bc['copy']}"
                else:
                    path = Path(tmp) / "elstat.zip"
                    fetcher.to_file(bc["url"], path)
                    how = "downloaded"
                digest = _sha(path)
                if digest != bc["sha256"]:
                    raise ValueError(f"the file of the boundaries does not match its recorded SHA-256 ({digest})")
                geo = build(elstat_units(path, bc.get("code", "CODE")), dimoi, crs)
                if geo["missing"]:
                    raise ValueError(f"the official boundaries miss municipalities {geo['missing']}")
                source = {"name": bc["name"], "url": bc.get("page", bc["url"]), "file": bc["url"], "sha256": digest, "how": how}
            except Exception as exc:
                stale = Path(results) / FILE
                if stale.exists():
                    stale.unlink()
                raise RuntimeError(f"the official boundaries of ELSTAT could not be used ({exc}); no outlines are drawn rather than outlines that may be wrong") from exc
        else:
            mcfg = cfg["municipalities"]
            path = Path(tmp) / "lau.gpkg"
            fetcher.to_file(mcfg["url"], path)
            units = municipalities(path, mcfg, str(cfg.get("country", "EL")), crs)
            geo = build(units, dimoi, crs, 120.0, 400.0, 4)
            source = {"name": mcfg["name"], "url": mcfg["url"], "file": mcfg["url"], "sha256": _sha(path), "how": "downloaded"}
    source["retrieved_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    geo["source"] = source
    out = Path(results) / FILE
    out.write_text(json.dumps(geo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n = int(np.sum([f["properties"]["kind"] == "dimos" for f in geo["features"]]))
    print(f"boundaries: {n} municipalities and {len(geo['features']) - n} regions from {source['name']} ({source['how']}) written to {out}; missing {geo['missing']}", flush=True)
    return out
