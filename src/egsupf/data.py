import hashlib
import json
import os
import shutil
import tempfile
import time
import tomllib
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from egsupf import __version__
from egsupf.access import grouped_lattice_sum, nearest_km, robust_top, top_set, underserved
from egsupf.download import Fetcher


def load_config(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def _find(columns, names):
    lower = {str(c).lower(): c for c in columns}
    return next((lower[n.lower()] for n in names if n.lower() in lower), None)


def _need(columns, names, what):
    col = _find(columns, names)
    if col is None:
        raise KeyError(f"no {what} column among {names}; columns are: {sorted(map(str, columns))}")
    return col


def _count(series) -> pd.Series:
    v = pd.to_numeric(series, errors="coerce")
    return v.where(v >= 0)


class Sources:
    def __init__(self, fetcher: Fetcher, work: Path):
        self.fetcher = fetcher
        self.work = work
        self.items = []

    def get(self, key: str, name: str, url: str, suffix: str) -> Path:
        path = self.work / f"{key}{suffix}"
        started = time.time()
        digest = self.fetcher.to_file(url, path)
        self.items.append({
            "key": key,
            "name": name,
            "url": url,
            "sha256": digest,
            "bytes": path.stat().st_size,
            "retrieved_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "seconds": round(time.time() - started, 1),
        })
        print(f"downloaded {key}: {path.stat().st_size:,} bytes from {url}", flush=True)
        return path

    def local(self, key: str, name: str, path: Path, sha256: str, url: str, pages: list) -> Path:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != sha256:
            raise ValueError(f"{name} in the repository does not match its recorded SHA-256")
        self.items.append({
            "key": key,
            "name": name,
            "url": url,
            "pages": list(pages),
            "sha256": digest,
            "bytes": len(data),
            "retrieved_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "seconds": 0.0,
            "copy_in_repository": path.as_posix(),
        })
        return path

    def get_or_copy(self, key: str, name: str, url: str, suffix: str, copy: Path | None, sha256: str | None) -> Path:
        try:
            return self.get(key, name, url, suffix)
        except Exception as exc:
            if copy is None or not copy.exists():
                raise
            data = copy.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if sha256 and digest != sha256:
                raise ValueError(f"the copy of {name} in the repository does not match its recorded SHA-256") from exc
            path = self.work / f"{key}{suffix}"
            path.write_bytes(data)
            self.items.append({
                "key": key,
                "name": name,
                "url": url,
                "sha256": digest,
                "bytes": len(data),
                "retrieved_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                "seconds": 0.0,
                "copy_in_repository": copy.as_posix(),
                "note": f"the official server refused the download ({exc}); the identical official file kept in the repository was used",
            })
            print(f"{key}: download refused, using the official copy in the repository {copy}", flush=True)
            return path



def regions(path: Path, crs: int):
    import geopandas as gpd

    gdf = gpd.read_file(path)
    col = "NUTS_ID" if "NUTS_ID" in gdf.columns else "id"
    name = next((c for c in ("NAME_LATN", "NUTS_NAME", "NAME") if c in gdf.columns), col)
    gdf = gdf.rename(columns={col: "region_id", name: "region_name"})[["region_id", "region_name", "geometry"]].to_crs(crs)
    gdf["region_id"] = gdf["region_id"].astype(str)
    gdf["country"] = gdf["region_id"].str[:2]
    return gdf


def municipalities(path: Path, cfg: dict, country: str, crs: int):
    import geopandas as gpd
    import pyogrio

    fields = list(pyogrio.read_info(path)["fields"])
    cntr = _need(fields, cfg["country"], "country")
    gdf = gpd.read_file(path, where=f"{cntr} = '{country}'")
    if gdf.empty:
        raise ValueError(f"no local administrative units with {cntr} = {country}")
    lid = _need(gdf.columns, cfg["id"], "unit id")
    lname = _need(gdf.columns, cfg["label"], "unit name")
    lpop = _find(gdf.columns, cfg["population"])
    out = gpd.GeoDataFrame({
        "lau_id": gdf[lid].astype(str).to_numpy(),
        "lau_name": gdf[lname].astype(str).to_numpy(),
        "lau_population": _count(gdf[lpop]).to_numpy() if lpop else np.nan,
    }, geometry=gdf.geometry.to_numpy(), crs=gdf.crs).to_crs(crs)
    return out


def landmasses(units, join_m: float = 0.0):
    import geopandas as gpd
    from shapely.ops import unary_union

    merged = units.geometry.union_all() if hasattr(units.geometry, "union_all") else units.geometry.unary_union
    parts = gpd.GeoDataFrame(geometry=[merged], crs=units.crs).explode(index_parts=False).reset_index(drop=True)
    if join_m > 0 and len(parts) > 1:
        parent = list(range(len(parts)))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        left, right = parts.sindex.query(parts.geometry.buffer(join_m / 2.0), predicate="intersects")
        for a, b in zip(left, right):
            if a != b and parts.geometry.iloc[a].distance(parts.geometry.iloc[b]) <= join_m:
                parent[find(a)] = find(b)
        roots = [find(k) for k in range(len(parts))]
        parts = gpd.GeoDataFrame({"root": roots}, geometry=parts.geometry, crs=parts.crs)
        parts = gpd.GeoDataFrame(geometry=[unary_union(list(g.geometry)) for _, g in parts.groupby("root")], crs=parts.crs)
    parts["landmass_id"] = np.arange(len(parts))
    parts["landmass_km2"] = parts.geometry.area / 1e6
    return parts[["landmass_id", "landmass_km2", "geometry"]]


def _attach(points, polygons, columns, max_m: float):
    import geopandas as gpd

    left = gpd.GeoDataFrame({"_row": np.arange(len(points))}, geometry=points.geometry.to_numpy(), crs=points.crs)
    hit = gpd.sjoin(left, polygons[columns + ["geometry"]], how="left", predicate="within")
    hit = hit.drop_duplicates("_row").set_index("_row")
    out = pd.DataFrame(index=np.arange(len(points)))
    for c in columns:
        out[c] = hit[c].reindex(out.index)
    missing = out[columns[0]].isna().to_numpy()
    out["matched"] = np.where(missing, "nearest", "inside")
    if missing.any():
        near = gpd.sjoin_nearest(left[missing], polygons[columns + ["geometry"]], how="left", max_distance=max_m, distance_col="_d")
        near = near.drop_duplicates("_row").set_index("_row")
        for c in columns:
            out.loc[near.index, c] = near[c]
        still = out[columns[0]].isna().to_numpy()
        out.loc[still, "matched"] = "none"
    return out


def grid_member(path: Path, cfg: dict, work: Path) -> tuple[Path, str, dict]:
    import pyogrio

    info = {}
    with zipfile.ZipFile(path) as zf:
        info["zip_members"] = zf.namelist()
        members = [m for m in zf.namelist() if m.lower().endswith(".gpkg")]
        if not members:
            raise ValueError(f"no GeoPackage inside {path.name}; it holds: {zf.namelist()}")
        for m in members:
            target = work / Path(m).name
            with zf.open(m) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            for lname, _ in pyogrio.list_layers(target):
                cols = list(pyogrio.read_info(target, layer=lname)["fields"])
                if _find(cols, cfg["population"]) is not None:
                    info.update({"member": m, "layer": lname, "columns": cols})
                    return target, lname, info
            target.unlink()
    raise KeyError(f"no layer with a population column among {cfg['population']} in {members}")


def grid_cells(gpkg: Path, layer: str, area, cfg: dict, crs: int):
    import geopandas as gpd
    from shapely.geometry import box

    pad = float(cfg["cell_size_m"])
    minx, miny, maxx, maxy = area.total_bounds
    raw = gpd.read_file(gpkg, layer=layer, bbox=(minx - pad, miny - pad, maxx + pad, maxy + pad))
    if raw.crs is None or raw.crs.to_epsg() != crs:
        raw = raw.to_crs(crs)
    g = cfg["grid"]
    cols = {
        "population": _need(raw.columns, g["population"], "population"),
        "over65": _need(raw.columns, g["over65"], "age 65 and over"),
        "under15": _need(raw.columns, g["under15"], "age under 15"),
        "age15to64": _need(raw.columns, g["age15to64"], "age 15 to 64"),
        "employed": _find(raw.columns, g["employed"]),
    }
    frame = pd.DataFrame({k: (_count(raw[v]) if v else pd.Series(np.nan, index=raw.index)) for k, v in cols.items()})
    frame = frame[frame["population"].fillna(0) > 0]
    raw = raw.loc[frame.index]
    centroids = raw.geometry.centroid
    half = pad / 2
    cells = gpd.GeoDataFrame(frame.reset_index(drop=True), geometry=[box(p.x - half, p.y - half, p.x + half, p.y + half) for p in centroids], crs=crs)
    cells["x"] = centroids.x.to_numpy()
    cells["y"] = centroids.y.to_numpy()
    return cells, {k: v for k, v in cols.items()}, sorted(map(str, raw.columns))


def facilities(path: Path, crs: int):
    import geopandas as gpd

    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    lat = pd.to_numeric(df.get("lat"), errors="coerce")
    lon = pd.to_numeric(df.get("lon"), errors="coerce")
    ok = lat.notna() & lon.notna()
    gdf = gpd.GeoDataFrame(df[ok].reset_index(drop=True), geometry=gpd.points_from_xy(lon[ok], lat[ok]), crs=4326).to_crs(crs)
    return gdf, int((~ok).sum())


def hospital_filter(h, cfg: dict):
    keep = pd.Series(True, index=h.index)
    if cfg.get("public_private"):
        keep &= h["public_private"].str.strip().str.upper().isin([v.upper() for v in cfg["public_private"]])
    if cfg.get("facility_type"):
        keep &= h["facility_type"].str.strip().isin(cfg["facility_type"])
    return h[keep].reset_index(drop=True)


def school_filter(s, level: str):
    levels = s["levels"].fillna("").astype(str).str.replace(r"[^0-9]+", " ", regex=True).str.split()
    keep = levels.apply(lambda xs: level in xs)
    return s[keep].reset_index(drop=True), int((s["levels"].fillna("").astype(str).str.strip() == "").sum())


def wildfire_by_region(path: Path, sheet: str) -> tuple[pd.DataFrame, list]:
    df = pd.read_excel(path, sheet_name=sheet)
    need = {"region_id", "year", "burnt_ha", "area_ha"}
    if not need <= set(df.columns):
        raise KeyError(f"sheet {sheet} lacks {sorted(need - set(df.columns))}")
    years = sorted(int(y) for y in df["year"].dropna().unique())
    agg = df.groupby("region_id").agg(burnt_ha=("burnt_ha", "sum"), area_ha=("area_ha", "first")).reset_index()
    agg["burnt_share_pct"] = agg["burnt_ha"] / agg["area_ha"] * 100.0
    agg["region_id"] = agg["region_id"].astype(str)
    return agg[["region_id", "burnt_share_pct"]], years


def flood_by_cell(path: Path, column: str, crs: int) -> pd.DataFrame:
    import geopandas as gpd

    gdf = gpd.read_file(path)
    if column not in gdf.columns:
        raise KeyError(f"no column {column} in THRIVE cells; columns are {sorted(gdf.columns)}")
    if gdf.crs is None or gdf.crs.to_epsg() != crs:
        gdf = gdf.to_crs(crs)
    c = gdf.geometry.centroid
    return pd.DataFrame({"key": _keys(c.x.to_numpy(), c.y.to_numpy()), "flood_share": pd.to_numeric(gdf[column], errors="coerce").to_numpy()}).dropna().drop_duplicates("key")


def _keys(x, y):
    return [f"{int(round(a))}_{int(round(b))}" for a, b in zip(x, y)]


UNRANKED = ("99",)
ISLAND_SHARE = 0.5


def aggregate(cells: pd.DataFrame, key: str, families: dict, top_share: float) -> pd.DataFrame:
    g = cells.groupby(key)
    hosp_ok = np.isfinite(cells["dist_hospital_km"])
    reach_ok = np.isfinite(cells["drive_min_hospital"]) if "drive_min_hospital" in cells else hosp_ok
    t = pd.DataFrame({
        "grid_population": g["population"].sum(),
        "over65": g["over65"].sum(),
        "under15": g["under15"].sum(),
        "vulnerable": g["vulnerable"].sum(),
        "cells": g.size(),
        "population_no_hospital_on_landmass": cells[~reach_ok].groupby(key)["population"].sum(),
        "mean_km_to_hospital": (cells.loc[hosp_ok, "population"] * cells.loc[hosp_ok, "dist_hospital_km"]).groupby(cells.loc[hosp_ok, key]).sum() / cells[hosp_ok].groupby(key)["population"].sum(),
        "burnt_share_pct": (cells["population"] * cells["burnt_share_pct"]).groupby(cells[key]).sum() / g["population"].sum(),
        "flood_exposed_population": (cells["population"] * cells["flood_share"].fillna(0)).groupby(cells[key]).sum(),
    }).fillna({"population_no_hospital_on_landmass": 0.0, "flood_exposed_population": 0.0})
    if "drive_min_hospital" in cells:
        ok = reach_ok
        reached = cells[ok].groupby(key)["population"].sum()
        t["mean_minutes_to_hospital"] = ((cells.loc[ok, "population"] * cells.loc[ok, "drive_min_hospital"]).groupby(cells.loc[ok, key]).sum() / reached).where(reached / g["population"].sum() >= MEAN_SHARE)
        t["population_without_road_route"] = cells[~np.isfinite(cells["drive_min_hospital"])].groupby(key)["population"].sum()
        t["population_without_road_route"] = t["population_without_road_route"].fillna(0.0)
    keys = list(t.index)
    island = ((t["population_no_hospital_on_landmass"] >= ISLAND_SHARE * t["grid_population"]) & (t["grid_population"] > 0)).to_numpy()
    t["island_no_road"] = island
    for family, suffixes in families.items():
        shares = {}
        for s in suffixes:
            col = f"underserved_{s}"
            t[col] = g[col].sum()
            t[f"share_underserved_{s}"] = np.where(t["vulnerable"] > 0, t[col] / t["vulnerable"], 0.0)
            if f"catchment_need_{s}" in cells:
                t[f"max_catchment_need_{s}"] = g[f"catchment_need_{s}"].max()
            shares[s] = t[f"share_underserved_{s}"].to_numpy()
        ranked = [i for i, k in enumerate(keys) if not str(k).startswith(UNRANKED) and not island[i]]
        rkeys = [keys[i] for i in ranked]
        rshares = {s: v[ranked] for s, v in shares.items()}
        robust = robust_top(rkeys, rshares, top_share)
        counts = {k: 0 for k in keys}
        for v in rshares.values():
            for k in top_set(rkeys, v, top_share):
                counts[k] += 1
        t[f"top_count_{family}"] = [counts[k] for k in keys]
        t[f"robust_priority_{family}"] = [k in robust for k in keys]
    t.index.name = key
    return t


def lead(families: dict) -> tuple[str, str]:
    family = "minutes" if "minutes" in families else "km"
    s = families[family]
    return family, s[len(s) // 2]


def dimos_of_cells(cells) -> pd.Series:
    prefix = cells["lau_id"].astype(str).str[:4]
    if "dimos_code" not in cells.columns:
        return prefix
    code = cells["dimos_code"].astype(object).where(cells["dimos_code"].notna() & (cells["dimos_code"].astype(str) != "nan") & (cells["dimos_code"].astype(str) != ""))
    return code.fillna(prefix).astype(str).str.zfill(4)


SPLIT = ("population", "over65", "under15", "age15to64", "employed", "vulnerable")
MEAN_SHARE = 0.5


def split_by_boundary(cells, units, smallest: float = 0.01) -> pd.DataFrame:
    import geopandas as gpd

    g = gpd.GeoDataFrame({"cid": np.arange(len(cells))}, geometry=list(cells.geometry), crs=cells.crs)
    ov = gpd.overlay(g, units[["code", "geometry"]].to_crs(cells.crs), how="intersection", keep_geom_type=True)
    ov["a"] = ov.geometry.area
    ov = ov.groupby(["cid", "code"], as_index=False)["a"].sum()
    ov["w"] = ov["a"] / ov.groupby("cid")["a"].transform("sum")
    ov = ov[ov["w"] >= smallest].copy()
    ov["w"] = ov["w"] / ov.groupby("cid")["w"].transform("sum")
    rest = np.setdiff1d(np.arange(len(cells)), ov["cid"].to_numpy())
    own = pd.DataFrame({"cid": rest, "code": dimos_of_cells(cells).to_numpy()[rest], "w": 1.0})
    out = pd.concat([ov[["cid", "code", "w"]], own], ignore_index=True)
    out["code"] = out["code"].astype(str).str.zfill(4)
    return out.sort_values(["cid", "w"], ascending=[True, False]).reset_index(drop=True)


def weighted_cells(cells, pieces: pd.DataFrame) -> pd.DataFrame:
    base = pd.DataFrame(cells.drop(columns="geometry") if "geometry" in cells.columns else cells)
    df = base.iloc[pieces["cid"].to_numpy()].reset_index(drop=True)
    w = pieces["w"].to_numpy()
    df["dimos_code"] = pieces["code"].to_numpy()
    df["share_of_square"] = w
    for c in [c for c in df.columns if c in SPLIT or c.startswith("underserved_")]:
        df[c] = df[c].astype(float) * w
    return df


def offshore_snaps(cells, where, parts, crs: int, snap=None, beyond_m: float = 1000.0) -> np.ndarray:
    import geopandas as gpd

    where = np.asarray(where, dtype=float).reshape(-1, 2)
    known = np.isfinite(where).all(axis=1) & (cells["landmass_id"].to_numpy() >= 0)
    if snap is not None:
        known &= np.nan_to_num(np.asarray(snap, dtype=float), nan=0.0) > beyond_m
    out = np.zeros(len(cells), dtype=bool)
    if not known.any():
        return out
    idx = np.flatnonzero(known)
    g = gpd.GeoSeries(gpd.points_from_xy(where[idx, 0], where[idx, 1]), crs=4326).to_crs(crs)
    pts = gpd.GeoDataFrame({"i": idx}, geometry=g.to_numpy(), crs=crs)
    land = _attach(pts, parts, ["landmass_id"], 3000)["landmass_id"].to_numpy()
    own = cells["landmass_id"].to_numpy()[idx]
    out[idx] = pd.notna(land) & (land != own)
    return out


def road_joined_land(cells, minutes, share: float = 0.5) -> list:
    m = np.asarray(minutes, dtype=float)
    no_hosp = ~np.isfinite(cells["dist_hospital_km"].astype(float).to_numpy())
    f = pd.DataFrame({"land": cells["landmass_id"].to_numpy(), "routed": np.isfinite(m), "cut": no_hosp})
    f = f[(f["land"] >= 0) & f["cut"]]
    if f.empty:
        return []
    r = f.groupby("land")["routed"].mean()
    return sorted(int(k) for k, v in r.items() if v >= share)


def land_of(lonlat, parts, crs: int) -> np.ndarray:
    import geopandas as gpd

    ll = np.asarray(lonlat, dtype=float).reshape(-1, 2)
    if not len(ll):
        return np.array([], dtype=float)
    g = gpd.GeoSeries(gpd.points_from_xy(ll[:, 0], ll[:, 1]), crs=4326).to_crs(crs)
    pts = gpd.GeoDataFrame({"i": np.arange(len(ll))}, geometry=g.to_numpy(), crs=crs)
    return _attach(pts, parts, ["landmass_id"], 3000)["landmass_id"].to_numpy(dtype=float)


def same_land_minutes(cells, mask, dest_lonlat, dest_land, crs: int, kmh: float = 30.0):
    import geopandas as gpd

    out = np.full(len(cells), np.inf)
    best = np.full(len(cells), -1, dtype=np.int64)
    dl = np.asarray(dest_lonlat, dtype=float).reshape(-1, 2)
    if not mask.any() or not len(dl):
        return out, best
    g = gpd.GeoSeries(gpd.points_from_xy(dl[:, 0], dl[:, 1]), crs=4326).to_crs(crs)
    dx, dy = g.x.to_numpy(), g.y.to_numpy()
    land = cells["landmass_id"].to_numpy()
    x, y = cells["x"].to_numpy(), cells["y"].to_numpy()
    for i in np.flatnonzero(mask):
        on = np.flatnonzero(dest_land == land[i])
        if not len(on):
            continue
        d = np.hypot(dx[on] - x[i], dy[on] - y[i])
        j = int(np.argmin(d))
        out[i] = d[j] / 1000.0 / kmh * 60.0
        best[i] = on[j]
    return out, best


def dimos_of_communities(cells) -> dict:
    w = cells["population"] if "population" in cells.columns else pd.Series(1.0, index=cells.index)
    f = pd.DataFrame({"lau_id": cells["lau_id"].astype(str).to_numpy(), "dimos_code": dimos_of_cells(cells).to_numpy(), "w": w.fillna(0).to_numpy()})
    g = f.groupby(["lau_id", "dimos_code"])["w"].sum().reset_index().sort_values(["lau_id", "w"], ascending=[True, False])
    return dict(zip(g.drop_duplicates("lau_id")["lau_id"], g.drop_duplicates("lau_id")["dimos_code"]))


def official_boundaries(src, bc: dict, config_path: Path) -> Path:
    copy = Path(config_path).resolve().parent.parent / bc["copy"]
    if copy.exists():
        return src.local("boundaries", bc["name"], copy, bc["sha256"], bc["url"], [bc.get("page", bc["url"])])
    path = src.get("boundaries", bc["name"], bc["url"], ".zip")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != bc["sha256"]:
        raise ValueError(f"{bc['name']} does not match its recorded SHA-256 ({digest})")
    return path


def community_table(cells, units, families, top_share):
    t = aggregate(cells, "lau_id", families, top_share)
    meta = pd.DataFrame(units.drop(columns="geometry")).set_index("lau_id")
    own = dimos_of_communities(cells)
    meta["dimos_code"] = [own.get(i, str(i)[:4]) for i in meta.index]
    t = meta.join(t, how="left")
    t["grid_population"] = t["grid_population"].fillna(0.0)
    t["difference_vs_lau"] = t["grid_population"] - t["lau_population"]
    family, mid = lead(families)
    t = t.reset_index().rename(columns={"index": "lau_id"})
    t[f"robust_priority_{family}"] = t[f"robust_priority_{family}"].fillna(False).astype(bool)
    return t.sort_values([f"robust_priority_{family}", f"share_underserved_{mid}"], ascending=[False, False]).reset_index(drop=True)


def dimos_table(cells, communities, families, top_share):
    t = aggregate(cells, "dimos_code", families, top_share)
    c = communities.dropna(subset=["grid_population"]).sort_values("grid_population", ascending=False)
    info = c.groupby("dimos_code").agg(
        region_name=("region_name", "first"),
        communities=("lau_id", "size"),
        largest_community=("lau_name", "first"),
        lau_population=("lau_population", "sum"),
    )
    t = info.join(t, how="right")
    family, mid = lead(families)
    t = t.reset_index()
    return t.sort_values([f"robust_priority_{family}", f"share_underserved_{mid}"], ascending=[False, False]).reset_index(drop=True)


def admin_table(path: Path) -> pd.DataFrame:
    x = pd.read_excel(path, dtype=str, header=0)
    x = x.iloc[:, :7]
    x.columns = ["row", "level", "nuts1", "nuts2", "code", "name", "population"]
    x["level"] = pd.to_numeric(x["level"], errors="coerce")
    x["code"] = x["code"].fillna("").str.strip()
    x["nuts2"] = x["nuts2"].fillna("").str.strip()
    x["name"] = x["name"].fillna("").str.strip()
    regions = x[x["level"] == 3].set_index("nuts2")["name"].to_dict()
    units = x[x["level"] == 4].set_index("code")["name"].to_dict()
    d = x[x["level"] == 5].copy()
    if d.empty:
        raise ValueError("no municipalities (level 5) in the ELSTAT file")
    return pd.DataFrame({
        "dimos_code": d["code"].to_numpy(),
        "municipality": d["name"].to_numpy(),
        "regional_unit": d["code"].str[:2].map(units).to_numpy(),
        "region": d["nuts2"].map(regions).to_numpy(),
        "region_code": d["nuts2"].to_numpy(),
        "elstat_population": pd.to_numeric(d["population"], errors="coerce").to_numpy(),
    }).drop_duplicates("dimos_code")


def region_table(cells, dimoi, families, top_share):
    t = aggregate(cells, "region", families, top_share).reset_index()
    family, mid = lead(families)
    d = dimoi.groupby("region").agg(
        municipalities=("dimos_code", "size"),
        priority_municipalities=(f"robust_priority_{family}", "sum"),
        island_municipalities=("island_no_road", "sum"),
        elstat_population=("elstat_population", "sum"),
    ).reset_index()
    t = d.merge(t, on="region", how="right")
    t["difference_vs_elstat"] = t["grid_population"] - t["elstat_population"]
    keep = [c for c in t.columns if not c.startswith("top_count_") and not c.startswith("robust_priority_")]
    return t[keep].sort_values(f"share_underserved_{mid}", ascending=False).reset_index(drop=True)


def checks(cells: pd.DataFrame, cfg: dict) -> list[dict]:
    out = []
    totals = {"population": cells["population"].sum(), "over65": cells["over65"].sum()}
    for c in cfg.get("check", []):
        got = float(totals.get(c["key"], float("nan")))
        rel = (got - c["official"]) / c["official"]
        out.append({"check": c["name"], "egsupf": round(got), "official": c["official"], "relative_difference": rel, "tolerance": c["tolerance"], "within_tolerance": bool(abs(rel) <= c["tolerance"]), "source": c["source"]})
    return out


def _fmt(x, digits=0):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n/a"
    return f"{x:,.{digits}f}"


def _label(s: str) -> str:
    return s.replace("km", " km").replace("min", " minutes")


def report(summary: dict, dimoi: pd.DataFrame, communities: pd.DataFrame, check: list[dict], sources: list[dict], regions: pd.DataFrame) -> str:
    families = summary["families"]
    family, mid = lead(families)
    ok = all(c["within_tolerance"] for c in check)
    lines = [
        "# EGSUPF data step: who lives far from a hospital, across all of Greece",
        "",
        "Generated automatically by `egsupf data`. `sources.json` records every file that was downloaded, when, and its SHA-256 fingerprint.",
        "",
        "## Verdict on the data",
        "",
        "The grid matches the official census totals within tolerance, so the tables below can be used." if ok else "The grid does NOT match the official census totals. Nothing is built on these tables until the difference is explained.",
        "",
        "| Check | EGSUPF | Official | Difference | Within tolerance | Source |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for c in check:
        lines.append(f"| {c['check']} | {_fmt(c['egsupf'])} | {_fmt(c['official'])} | {c['relative_difference'] * 100:+.2f} % | {'yes' if c['within_tolerance'] else 'no'} | {c['source']} |")
    road = summary.get("roads", {})
    lines += [
        "",
        "## What was used",
        "",
        f"- Census grid: {summary['grid_label']}, {summary['cells']:,} populated cells of 1 km in Greece.",
        f"- Municipalities: {summary['dimoi']:,} (by the first four digits of the ELSTAT code), made of {summary['communities']:,} local communities, on {summary['landmasses']:,} separate pieces of land.",
        f"- Hospitals: {summary['hospitals_used']:,} of {summary['hospitals_all']:,} in the file (filter: {summary['hospital_filter']}); reference date in the file: {', '.join(summary['hospital_reference_dates']) or 'not stated'}.",
        f"- Roads: {road.get('name')}, file {road.get('file')}, downloaded {road.get('retrieved_at')}. Cells routed: {_fmt(road.get('cells_routed'))}; cells with no road route to any hospital: {_fmt(road.get('cells_without_route'))}." if road.get("used") else f"- Roads: not available in this run ({road.get('error', 'no routing service')}), so only straight-line distances are reported.",
        f"- Wildfires: burnt share of each regional unit, {summary['wildfire_years'][0]} to {summary['wildfire_years'][-1]}, from [THRIVE Phase 3](https://github.com/uomoathens/thrive/tree/main/results/phase-c)." if summary.get("wildfire_years") else "- Wildfires: not available in this run.",
        f"- Floods: share of each cell under water in Storm Daniel, from [THRIVE Phase 1](https://github.com/uomoathens/thrive/tree/main/results/phase-b), for {summary['flood_cells']:,} cells in Thessaly." if summary.get("flood_cells") else "- Floods: not available in this run.",
        f"- Schools: the file lists {summary['schools_all'] + summary['schools_without_coordinates']:,} schools, of which {summary['schools_without_coordinates']:,} have no coordinates and {summary['schools_sharing_coordinates_share'] * 100:.0f} % of the rest share their point with another school. Schools are therefore not used in any ranking until a more complete official source is found.",
        "",
        "## Older people and children beyond reach of a public general hospital",
        "",
        f"By road, time is the fastest car route on the OpenStreetMap network, over roads and bridges but never by ferry. In a straight line, distance runs from the centre of each 1 km cell to the nearest hospital on the same piece of land, so an island without a hospital counts as having none. Pieces of land less than {summary.get('join_land_m', 0):.0f} m apart, such as Kassandra across the Potidea canal or Lefkada across its channel, count as one piece, since bridges join them.",
        "",
        "| Measure | Residents aged 65+ or under 15 beyond it | Share of all aged 65+ or under 15 |",
        "| --- | --- | --- |",
    ]
    for fam in ("minutes", "km"):
        for s in families.get(fam, []):
            lines.append(f"| beyond {_label(s)} | {_fmt(summary['underserved'][s])} | {summary['underserved_share'][s] * 100:.1f} % |")
    lines += [
        "",
        f"Residents who cannot reach a public general hospital without a sea crossing: {_fmt(summary['no_hospital_on_landmass'])}.",
        "",
        "## By region",
        "",
        f"| Region | Municipalities | Residents (grid) | Residents (ELSTAT) | Aged 65+ or under 15 | Share beyond {_label(mid)} | Priority municipalities |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *[f"| {r['region']} | {_fmt(r['municipalities'])} | {_fmt(r['grid_population'])} | {_fmt(r['elstat_population'])} | {_fmt(r['vulnerable'])} | {r[f'share_underserved_{mid}'] * 100:.1f} % | {_fmt(r['priority_municipalities'])} |" for _, r in regions.iterrows()],
        "",
        f"## Municipalities with a road to a hospital in the top {int(summary['top_share'] * 100)} % under every {'travel time' if family == 'minutes' else 'distance'}",
        "",
        f"Municipalities where at least {ISLAND_SHARE * 100:.0f} % of the residents have no road to a hospital are islands that need a ship or an aircraft; they all count as beyond reach and form a list of their own, the column island_no_road of the workbook. The ranking below covers the other municipalities. A municipality is kept here only if its share of older people and children beyond reach is in the top group under each threshold, together with those tied at the cut. One that enters under a single threshold is not kept. A threshold beyond which more municipalities than the top group have all of their older people and children cannot tell them apart, so it is not used for the list. Mount Athos is not a municipality and is left out.",
        "",
        f"| Municipality | Region | Residents (grid) | Aged 65+ or under 15 | Share beyond {_label(mid)} | No hospital on its land | Burnt share |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    rob = dimoi[dimoi[f"robust_priority_{family}"] == True]
    for _, r in rob.head(40).iterrows():
        lines.append(f"| {r['municipality']} ({r['dimos_code']}) | {r['region']} | {_fmt(r['grid_population'])} | {_fmt(r['vulnerable'])} | {r[f'share_underserved_{mid}'] * 100:.0f} % | {_fmt(r['population_no_hospital_on_landmass'])} | {_fmt(r['burnt_share_pct'], 1)} % |")
    if len(rob) > 40:
        lines.append(f"| and {len(rob) - 40} more in the workbook | | | | | | | |")
    crob = communities[communities[f"robust_priority_{family}"] == True]
    lines += [
        "",
        f"The same test on the {summary['communities']:,} local communities keeps {len(crob):,} of them; they are listed in the sheet Communities of the workbook.",
        "",
        "## Limits",
        "",
        "Road times assume a car, free-flowing traffic and the road map as mapped in OpenStreetMap, and a cell whose centre is far from any road is placed on the nearest road. Routes never use a ferry, whose duration the map often does not hold; bridges count as road. Where no road leads to a hospital, as on most islands, the cells count as beyond every threshold and are left out of the mean travel times. Straight-line distances, used when no routing service is available, treat each island or peninsula as its own piece of land instead. Straight-line distances understate the road, above all in the mountains. The hospital file lists hospitals only, not health centres, so it says nothing about primary care. Municipalities and regions carry their official names and codes from the ELSTAT table of the 2021 census by settlement; the grid sums for a municipality can differ from the ELSTAT count where a 1 km square straddles a boundary, above all in dense cities. Statistical offices may adjust small counts on the grid to protect confidentiality, so single cells are approximate even where the totals match the census. The ranking says where the gap is largest; it does not say what to build. That is the next step, where the network of the book learns the need and explains every recommendation.",
        "",
        "## Sources",
        "",
    ]
    for s in sources:
        lines.append(f"- {s['name']}: {s['url']} (retrieved {s['retrieved_at']}, SHA-256 {str(s.get('sha256', ''))[:16]}...)")
    lines.append("")
    return "\n".join(lines)


def run(config_path: Path, out_dir: Path, fetcher: Fetcher | None = None, osrm: str | None = None, http=None) -> dict:
    import geopandas as gpd

    from egsupf.roads import available, drive_minutes, http_json

    cfg = load_config(config_path)
    fetcher = fetcher or Fetcher()
    http = http or http_json
    osrm = osrm if osrm is not None else os.environ.get("EGSUPF_OSRM")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    a = cfg["analysis"]
    crs, country, cell_m = int(a["crs"]), a["country"], float(a["cell_size_m"])
    acc = cfg["access"]
    thresholds = [int(t) for t in acc["thresholds_km"]]
    work = Path(tempfile.mkdtemp(prefix="egsupf-"))
    src = Sources(fetcher, work)
    preflight = []
    try:
        lau_path = src.get("municipalities", cfg["municipalities"]["name"], cfg["municipalities"]["url"], ".gpkg")
        units = municipalities(lau_path, cfg["municipalities"], country, crs)
        print(f"local communities: {len(units)}", flush=True)
        nuts = regions(src.get("regions", cfg["regions"]["name"], cfg["regions"]["url"], ".geojson"), crs)
        parts = landmasses(units, float(cfg["access"].get("join_land_m", 0)))
        print(f"pieces of land: {len(parts)}", flush=True)

        grid_errors = []
        for url, label in zip(cfg["grid"]["urls"], cfg["grid"]["labels"]):
            try:
                grid_zip = src.get("grid", f"{cfg['grid']['name']}, {label}", url, ".zip")
                gpkg, layer, ginfo = grid_member(grid_zip, cfg["grid"], work)
                grid_label = label
                break
            except Exception as exc:
                grid_errors.append({"check": f"census grid, {label}", "url": url, "ok": False, "error": str(exc)})
                src.items = [i for i in src.items if i["url"] != url]
        else:
            raise RuntimeError("no version of the census grid could be used: " + json.dumps(grid_errors, ensure_ascii=False))
        preflight.extend(grid_errors)
        preflight.append({"check": f"census grid, {grid_label}", "ok": True, "error": None})
        cells, used_cols, all_cols = grid_cells(gpkg, layer, units, {"cell_size_m": cell_m, "grid": cfg["grid"]}, crs)
        gpkg.unlink(missing_ok=True)
        grid_zip.unlink(missing_ok=True)
        pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(cells["x"], cells["y"]), crs=crs)
        b = units.total_bounds
        near = nuts.cx[b[0] - 50000:b[2] + 50000, b[1] - 50000:b[3] + 50000]
        reg = _attach(pts, near, ["region_id", "region_name", "country"], 2000)
        keep = (reg["country"] == country).to_numpy()
        dropped_foreign = int((reg["country"].notna() & (reg["country"] != country)).sum())
        dropped_none = int(reg["country"].isna().sum())
        cells = cells[keep].reset_index(drop=True)
        reg = reg[keep].reset_index(drop=True)
        pts = pts[keep].reset_index(drop=True)
        cells["region_id"] = reg["region_id"].to_numpy()
        cells["region_name"] = reg["region_name"].to_numpy()
        cells["lau_id"] = _attach(pts, units, ["lau_id"], 3000)["lau_id"].to_numpy()
        cells["dimos_code"] = cells["lau_id"].astype(str).str[:4]
        bc = cfg.get("boundaries")
        eu_split = None
        if bc:
            from egsupf.boundaries import elstat_units

            eu = elstat_units(official_boundaries(src, bc, config_path), bc.get("code", "CODE")).to_crs(crs)
            hit = _attach(pts, eu, ["code"], 3000)
            got = hit["code"].notna().to_numpy()
            cells.loc[got, "dimos_code"] = hit.loc[got, "code"].astype(str).to_numpy()
            moved = int((cells["dimos_code"] != cells["lau_id"].astype(str).str[:4]).sum())
            preflight.append({"check": "municipality of every square from the official boundaries of ELSTAT", "ok": bool(got.all()), "error": None if got.all() else f"{int((~got).sum())} squares outside every boundary kept the code of their community"})
            print(f"municipalities: {int(got.sum())} squares placed in the official boundaries of ELSTAT, {int((~got).sum())} not, {moved} differ from the code of their community", flush=True)
            eu_split = eu
        cells["landmass_id"] = _attach(pts, parts, ["landmass_id"], 3000)["landmass_id"].fillna(-1).astype(int).to_numpy()
        print(f"Greek populated cells: {len(cells)} (foreign cells dropped {dropped_foreign}, unplaced {dropped_none})", flush=True)

        cells["ages_known"] = cells["over65"].notna() & cells["under15"].notna()
        for c in ("over65", "under15", "age15to64", "employed"):
            cells[c] = cells[c].fillna(0.0)
        cells["vulnerable"] = np.where(cells["ages_known"], cells["over65"] + cells["under15"], 0.0)
        cells["employment_rate"] = np.where(cells["age15to64"] > 0, cells["employed"] / cells["age15to64"], np.nan)

        hosp_all, hosp_bad = facilities(src.get("hospitals", cfg["hospitals"]["name"], cfg["hospitals"]["url"], ".csv"), crs)
        hosp = hospital_filter(hosp_all, cfg["hospitals"])
        hosp_land = _attach(hosp, parts, ["landmass_id"], 3000)["landmass_id"].fillna(-2).astype(int).to_numpy()
        school_all, school_bad = facilities(src.get("schools", cfg["schools"]["name"], cfg["schools"]["url"], ".csv"), crs)
        _, no_level = school_filter(school_all, str(cfg["schools"]["level"]))
        print(f"hospitals used {len(hosp)} of {len(hosp_all)}; schools with coordinates {len(school_all)}, without {school_bad}", flush=True)

        xy = cells[["x", "y"]].to_numpy()
        hxy = np.column_stack([hosp.geometry.x, hosp.geometry.y]) if len(hosp) else np.zeros((0, 2))
        cells["dist_hospital_km"] = nearest_km(xy, hxy, cells["landmass_id"].to_numpy(), hosp_land)
        cells["dist_hospital_line_km"] = nearest_km(xy, hxy)

        families = {"km": [f"{t}km" for t in thresholds]}
        road = {"name": cfg["roads"]["name"], "used": False}
        if osrm:
            lonlat = gpd.GeoSeries(gpd.points_from_xy(cells["x"], cells["y"]), crs=crs).to_crs(4326)
            cell_ll = np.column_stack([lonlat.x, lonlat.y])
            hosp_ll = np.column_stack([hosp.to_crs(4326).geometry.x, hosp.to_crs(4326).geometry.y])
            ok, err = available(osrm, hosp_ll[0] if len(hosp_ll) else (23.7275, 37.9838), http)
            if ok:
                try:
                    minutes, snap, where = drive_minutes(cell_ll, hosp_ll, osrm, int(cfg["roads"]["batch"]), http, cfg["roads"].get("exclude"), where=True)
                    offshore = offshore_snaps(cells, where, parts, crs, snap, float(cfg["roads"].get("offshore_snap_m", 1000)))
                    est, _ = same_land_minutes(cells, offshore, hosp_ll, land_of(hosp_ll, parts, crs), crs)
                    minutes = np.where(offshore, est, minutes)
                    print(f"road times: {int(offshore.sum())} squares whose nearest road lies on another piece of land are timed on their own island at 30 km/h in a straight line, or left without a road route if their island has no unit ({int(cells.loc[offshore, 'population'].sum())} residents)", flush=True)
                    cells["drive_min_hospital"] = minutes
                    cells["road_snap_m"] = snap
                    joined = road_joined_land(cells, minutes)
                    if joined:
                        fix = cells["landmass_id"].isin(joined).to_numpy()
                        cells.loc[fix, "dist_hospital_km"] = cells.loc[fix, "dist_hospital_line_km"]
                        print(f"pieces of land joined to a hospital by road although apart on the map: {len(joined)} ({int(fix.sum())} squares)", flush=True)
                    mins = [int(m) for m in cfg["roads"]["thresholds_min"]]
                    families = {"minutes": [f"{m}min" for m in mins], **families}
                    meta = {}
                    meta_path = os.environ.get("EGSUPF_OSM_META")
                    if meta_path and Path(meta_path).exists():
                        meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
                        src.items.append({"key": "roads", "name": cfg["roads"]["name"], **meta})
                    road.update({"used": True, "file": meta.get("file"), "retrieved_at": meta.get("retrieved_at"), "cells_routed": int(np.isfinite(minutes).sum()), "cells_without_route": int((~np.isfinite(minutes)).sum()), "median_snap_m": float(np.nanmedian(snap)) if np.isfinite(snap).any() else None})
                    preflight.append({"check": "road network and routing", "ok": True, "error": None})
                    print(f"road times: {road['cells_routed']} cells routed, {road['cells_without_route']} without a route", flush=True)
                except Exception as exc:
                    road["error"] = str(exc)
                    preflight.append({"check": "road network and routing", "ok": False, "error": str(exc)})
            else:
                road["error"] = err
                preflight.append({"check": "road network and routing", "ok": False, "error": err})
        else:
            road["error"] = "no routing service in this run"
            preflight.append({"check": "road network and routing", "ok": False, "error": road["error"]})
        if osrm and not road["used"]:
            raise RuntimeError(f"the routing service was given but failed: {road.get('error')}; no results are written without road times")
        primary = {"used": False}
        centres_out = None
        pbf_env = os.environ.get("EGSUPF_OSM_PBF")
        if road["used"] and cfg.get("primary"):
            from egsupf.primary import check_regions, combine, deduplicate, extract_centres, load_official, refine

            pc = cfg["primary"]

            def nuts2_of(frame):
                if frame.empty:
                    return np.array([], dtype=object)
                g = gpd.GeoSeries(gpd.points_from_xy(frame["lon"], frame["lat"]), crs=4326).to_crs(crs)
                pts = gpd.GeoDataFrame(frame.assign(x=g.x.to_numpy(), y=g.y.to_numpy()), geometry=g.to_numpy(), crs=crs)
                return _attach(pts, nuts, ["region_id"], 2000)["region_id"].astype(str).str[:4].to_numpy()

            osm = extract_centres(Path(pbf_env)) if pbf_env and Path(pbf_env).exists() else pd.DataFrame(columns=["osm", "name", "lon", "lat"])
            osm = deduplicate(osm, crs).drop(columns=["x", "y"]) if len(osm) else osm
            osm["nuts2"] = nuts2_of(osm)
            oc = pc.get("official")
            if oc:
                off_path = src.local("health_centres", oc["name"], config_path.resolve().parent.parent / oc["copy"], oc["sha256"], oc.get("url", oc["copy"]), list(oc["sources"]))
                off = load_official(off_path)
                off["nuts2"] = nuts2_of(off)
                off = refine(off, osm, crs, float(oc.get("snap_m", 1000)))
                covered = set(oc["regions"])
                stray = off[~off["nuts2"].isin(covered)]
                outside_names = [f"{r['name']} ({r['nuts2']})" for _, r in stray.iterrows()]
                if outside_names:
                    print(f"health centres: {len(outside_names)} of the official list fall outside the regions it covers and are left out: {outside_names}", flush=True)
                cen = combine(off[off["nuts2"].isin(covered)], osm.assign(ype=""), covered)
            else:
                covered = set()
                outside_names = []
                cen = osm.assign(source="openstreetmap", placed_by="openstreetmap", address="", ype="")
            table, accepted = check_regions(cen, pc)
            cen["accepted"] = cen["nuts2"].isin(accepted)
            use = cen[cen["accepted"]]
            dest = np.vstack([hosp_ll, use[["lon", "lat"]].to_numpy()]) if len(use) else hosp_ll
            mp, nearest, _ = drive_minutes(cell_ll, dest, osrm, int(cfg["roads"]["batch"]), http, cfg["roads"].get("exclude"), nearest=True)
            est, near_est = same_land_minutes(cells, offshore, dest, land_of(dest, parts, crs), crs)
            mp = np.where(offshore, est, mp)
            nearest = np.where(offshore, near_est, nearest)
            hname = hosp["hospital_name"].astype(str).tolist() if "hospital_name" in hosp.columns else [""] * len(hosp_ll)
            dnames = np.array(hname + use["name"].astype(str).tolist(), dtype=object)
            dkind = np.array(["hospital"] * len(hosp_ll) + ["health centre"] * len(use), dtype=object)
            checked = cells["region_id"].astype(str).str[:4].isin(accepted).to_numpy()
            pt = int(pc.get("minutes", 30))
            cells["drive_min_primary"] = np.where(checked, mp, np.nan)
            cells["primary_checked"] = checked
            ok_near = checked & (nearest >= 0)
            cells["primary_nearest"] = np.where(ok_near, dnames[np.clip(nearest, 0, None)], "")
            cells["primary_nearest_kind"] = np.where(ok_near, dkind[np.clip(nearest, 0, None)], "")
            cells[f"underserved_primary_{pt}min"] = np.where(checked, np.where(~np.isfinite(mp) | (mp > pt), cells["vulnerable"], 0.0), np.nan)
            centres_out = (cen.drop(columns=[c for c in ("x", "y") if c in cen.columns]), table)
            primary = {
                "used": True,
                "minutes": pt,
                "centres_found": int(len(cen)),
                "centres_used": int(len(use)),
                "regions_accepted": sorted(accepted),
                "regions_checked": int(len(table)),
                "check": table.to_dict(orient="records"),
                "vulnerable_checked": float(cells.loc[checked, "vulnerable"].sum()),
                "underserved": float(np.nansum(cells[f"underserved_primary_{pt}min"].to_numpy())),
                "source": pc["source"],
                "elstat_source": pc["elstat_source"],
                "official_source": oc["name"] if oc else None,
                "official_regions": sorted(covered),
                "official_left_out": outside_names,
                "centres_official": int((cen["source"] == "official list").sum()),
                "centres_openstreetmap": int((cen["source"] == "openstreetmap").sum()),
                "placed_by": {str(k): int(v) for k, v in cen["placed_by"].value_counts().items()},
            }
            print(f"health centres: {len(cen)} in all ({int((cen['source'] == 'official list').sum())} from the official lists), {len(use)} used in {len(accepted)} of {len(table)} regions", flush=True)

        care = {"used": False}
        surgeries_out = None
        if road["used"] and cfg.get("surgeries"):
            from egsupf.surgeries import coverage, extract_places, load as load_surgeries, place as place_surgeries, refine as refine_surgeries, settle as settle_surgeries

            sc = cfg["surgeries"]
            spath = src.local("surgeries", sc["name"], config_path.resolve().parent.parent / sc["copy"], sc["sha256"], sc["url"], list(sc.get("pages", [sc["url"]])))
            listed = load_surgeries(spath)
            names = dict(zip(units["lau_id"].astype(str), units["lau_name"].astype(str)))
            placed = place_surgeries(listed, cells.assign(dimos_code=dimos_of_cells(cells)), names)
            got = placed["placed"].to_numpy()
            pos = placed.loc[got, "cell"].astype(int).to_numpy()
            placed["lon"] = np.nan
            placed["lat"] = np.nan
            placed.loc[got, "lon"] = cell_ll[pos, 0]
            placed.loc[got, "lat"] = cell_ll[pos, 1]
            if pbf_env and Path(pbf_env).exists():
                placed = refine_surgeries(placed, extract_places(Path(pbf_env)), crs, float(sc.get("snap_m", 10000)), cells.assign(dimos_code=dimos_of_cells(cells))[["x", "y", "dimos_code"]])
                print(f"regional surgeries moved to their settlement on OpenStreetMap: {int((placed['placed_by'] == 'settlement on OpenStreetMap').sum())}", flush=True)
            else:
                placed["osm"] = ""
            placed = settle_surgeries(placed)
            got = placed["placed"].to_numpy()
            s_ll = placed.loc[got, ["lon", "lat"]].to_numpy(dtype=float)
            single = (placed["kind"] == "Π.Ι.").to_numpy()
            share = float(got[single].mean()) if single.any() else 0.0
            cov = coverage(placed)
            need = float(sc.get("share", 0.85))
            surgeries_out = (placed.drop(columns=["cell", "x", "y"]), cov)
            print(f"regional surgeries: {int(got[single].sum())} of {int(single.sum())} placed ({share * 100:.1f} %), needed {need * 100:.0f} %; multi-purpose {int(got[~single].sum())} of {int((~single).sum())}", flush=True)
            if share >= need:
                cen_use = use if primary["used"] else pd.DataFrame(columns=["name", "lon", "lat"])
                dest = np.vstack([hosp_ll, cen_use[["lon", "lat"]].to_numpy(dtype=float).reshape(-1, 2), s_ll])
                hname = hosp["hospital_name"].astype(str).tolist() if "hospital_name" in hosp.columns else [""] * len(hosp_ll)
                cnames = np.array(hname + cen_use["name"].astype(str).tolist() + placed.loc[got, "name"].astype(str).tolist(), dtype=object)
                ckind = np.array(["hospital"] * len(hosp_ll) + ["health centre"] * len(cen_use) + ["multi-purpose regional surgery" if k == "Π.Π.Ι." else "regional surgery" for k in placed.loc[got, "kind"]], dtype=object)
                mc_, nc_, _ = drive_minutes(cell_ll, dest, osrm, int(cfg["roads"]["batch"]), http, cfg["roads"].get("exclude"), nearest=True)
                est, near_est = same_land_minutes(cells, offshore, dest, land_of(dest, parts, crs), crs)
                mc_ = np.where(offshore, est, mc_)
                nc_ = np.where(offshore, near_est, nc_)
                ct = int(sc.get("minutes", 20))
                cells["drive_min_care"] = mc_
                okn = nc_ >= 0
                cells["care_nearest"] = np.where(okn, cnames[np.clip(nc_, 0, None)], "")
                cells["care_nearest_kind"] = np.where(okn, ckind[np.clip(nc_, 0, None)], "")
                cells[f"underserved_care_{ct}min"] = np.where(~np.isfinite(mc_) | (mc_ > ct), cells["vulnerable"], 0.0)
                care = {
                    "used": True,
                    "minutes": ct,
                    "listed": int(single.sum()),
                    "placed": int(got[single].sum()),
                    "multi_listed": int((~single).sum()),
                    "multi_placed": int(got[~single].sum()),
                    "multi_elstat": sc.get("elstat_multi"),
                    "share_placed": share,
                    "share_needed": need,
                    "health_centres": int(len(cen_use)),
                    "hospitals": int(len(hosp_ll)),
                    "coverage": cov.to_dict(orient="records"),
                    "underserved": float(cells[f"underserved_care_{ct}min"].sum()),
                    "source": sc["name"],
                    "url": sc["url"],
                    "elstat_count": sc.get("elstat_count"),
                    "elstat_source": sc.get("elstat_source"),
                }
            else:
                care = {"used": False, "listed": int(single.sum()), "placed": int(got[single].sum()), "share_placed": share, "share_needed": need}

        wildfire_years = []
        try:
            wf, wildfire_years = wildfire_by_region(src.get("thrive_wildfire", cfg["thrive"]["name"] + ", Phase 3 wildfires", cfg["thrive"]["wildfire_url"], ".xlsx"), cfg["thrive"]["wildfire_sheet"])
            cells = cells.merge(wf, on="region_id", how="left")
            preflight.append({"check": "THRIVE wildfire results", "ok": True, "error": None})
        except Exception as exc:
            cells["burnt_share_pct"] = np.nan
            preflight.append({"check": "THRIVE wildfire results", "ok": False, "error": str(exc)})
        flood_cells = 0
        try:
            fl = flood_by_cell(src.get("thrive_flood", cfg["thrive"]["name"] + ", Phase 1 Storm Daniel cells", cfg["thrive"]["flood_url"], ".gpkg"), cfg["thrive"]["flood_column"], crs)
            cells["key"] = _keys(cells["x"], cells["y"])
            cells = cells.merge(fl, on="key", how="left").drop(columns="key")
            flood_cells = int(cells["flood_share"].notna().sum())
            preflight.append({"check": "THRIVE flood results", "ok": True, "error": None})
        except Exception as exc:
            cells["flood_share"] = np.nan
            preflight.append({"check": "THRIVE flood results", "ok": False, "error": str(exc)})
        cells["flood_known"] = cells["flood_share"].notna()

        for t in thresholds:
            cells[f"underserved_{t}km"] = underserved(cells["vulnerable"], cells["dist_hospital_km"], t)
            cells[f"catchment_need_{t}km"] = grouped_lattice_sum(xy, cells[f"underserved_{t}km"].to_numpy(), cells["landmass_id"].to_numpy(), float(acc["catchment_km"]) * 1000.0, cell_m)
        for s in families.get("minutes", []):
            cells[f"underserved_{s}"] = underserved(cells["vulnerable"], cells["drive_min_hospital"], int(s[:-3]))
            cells[f"catchment_need_{s}"] = grouped_lattice_sum(xy, cells[f"underserved_{s}"].to_numpy(), cells["landmass_id"].to_numpy(), float(acc["catchment_km"]) * 1000.0, cell_m)

        region_names = cells.groupby("lau_id")["region_name"].agg(lambda s: s.mode().iat[0] if len(s.mode()) else None)
        units["region_name"] = units["lau_id"].map(region_names)
        admin = None
        admin_info = {"used": False}
        try:
            ad = cfg["admin"]
            copy = (config_path.resolve().parent.parent / ad["copy"]) if ad.get("copy") else None
            admin = admin_table(src.get_or_copy("admin", ad["name"], ad["url"], ".xlsx", copy, ad.get("sha256")))
            codes = set(cells["dimos_code"])
            matched = codes & set(admin["dimos_code"])
            admin_info = {"used": True, "municipalities_in_file": int(len(admin)), "codes_in_grid": int(len(codes)), "codes_matched": int(len(matched)), "codes_unmatched": sorted(codes - matched)}
            cells["region"] = cells["dimos_code"].map(admin.set_index("dimos_code")["region"]).fillna("UNMATCHED")
            preflight.append({"check": "ELSTAT names of municipalities and regions", "ok": len(matched) == len(codes), "error": None if len(matched) == len(codes) else f"{len(codes) - len(matched)} municipal codes not found"})
        except Exception as exc:
            admin_info = {"used": False, "error": str(exc)}
            cells["region"] = cells["region_id"].str[:4]
            preflight.append({"check": "ELSTAT names of municipalities and regions", "ok": False, "error": str(exc)})
        top_share = float(acc["top_share"])
        communities = community_table(cells, units, families, top_share)
        dcells = cells
        if eu_split is not None:
            pieces = split_by_boundary(cells, eu_split)
            dcells = weighted_cells(cells, pieces)
            shared = int((pieces.groupby("cid").size() > 1).sum())
            print(f"municipalities: {shared} squares shared between municipalities by the area that lies in each", flush=True)
        dimoi = dimos_table(dcells, communities, families, top_share)
        if admin is not None:
            dimoi = admin.merge(dimoi, on="dimos_code", how="right")
            dimoi["municipality"] = dimoi["municipality"].fillna(dimoi["largest_community"])
            cols = ["dimos_code", "municipality", "regional_unit", "region"] + [c for c in dimoi.columns if c not in ("dimos_code", "municipality", "regional_unit", "region", "region_code")]
            dimoi = dimoi[cols]
            communities = communities.merge(admin[["dimos_code", "municipality", "region"]], on="dimos_code", how="left")
        else:
            dimoi["municipality"] = dimoi["largest_community"]
            dimoi["region"] = dimoi["dimos_code"].map(cells.groupby("dimos_code")["region"].first())
            dimoi["elstat_population"] = np.nan
        regions_t = region_table(cells, dimoi, families, top_share)
        if primary["used"]:
            pt = primary["minutes"]
            col = f"underserved_primary_{pt}min"
            for frame, key, src_cells in ((dimoi, "dimos_code", dcells), (regions_t, "region", cells)):
                g = src_cells.groupby(key)
                ok = src_cells["primary_checked"] & np.isfinite(src_cells["drive_min_primary"].fillna(np.inf))
                reached = src_cells[ok].groupby(key)["population"].sum()
                mean = ((src_cells.loc[ok, "population"] * src_cells.loc[ok, "drive_min_primary"]).groupby(src_cells.loc[ok, key]).sum() / reached).where(reached / g["population"].sum() >= MEAN_SHARE)
                allc = g["primary_checked"].all()
                frame["primary_checked"] = frame[key].map(allc).fillna(False).astype(bool)
                frame["mean_minutes_to_primary_care"] = frame[key].map(mean).where(frame["primary_checked"])
                frame[col] = frame[key].map(g[col].sum(min_count=1)).where(frame["primary_checked"])
                frame[f"share_{col}"] = (frame[col] / frame["vulnerable"]).where(frame["primary_checked"] & (frame["vulnerable"] > 0))
        if care["used"]:
            ct = care["minutes"]
            col = f"underserved_care_{ct}min"
            for frame, key, src_cells in ((dimoi, "dimos_code", dcells), (regions_t, "region", cells)):
                g = src_cells.groupby(key)
                ok = np.isfinite(src_cells["drive_min_care"].astype(float))
                reached = src_cells[ok].groupby(key)["population"].sum()
                mean = ((src_cells.loc[ok, "population"] * src_cells.loc[ok, "drive_min_care"]).groupby(src_cells.loc[ok, key]).sum() / reached).where(reached / g["population"].sum() >= MEAN_SHARE)
                frame["mean_minutes_to_care"] = frame[key].map(mean)
                frame[col] = frame[key].map(g[col].sum())
                frame[f"share_{col}"] = (frame[col] / frame["vulnerable"]).where(frame["vulnerable"] > 0)
        check = checks(cells, cfg)
        mc = cfg.get("municipality_check")
        if mc and admin is not None and "elstat_population" in dimoi.columns:
            e = pd.to_numeric(dimoi["elstat_population"], errors="coerce")
            g = pd.to_numeric(dimoi["grid_population"], errors="coerce").fillna(0.0)
            known = e > 0
            ok = known & ((g - e).abs() / e.where(known) <= float(mc["each"]))
            share = float(ok.sum() / known.sum()) if known.any() else 0.0
            check.append({"check": mc["name"], "egsupf": int(ok.sum()), "official": int(known.sum()), "relative_difference": share - 1.0, "tolerance": 1.0 - float(mc["share"]), "within_tolerance": bool(share >= float(mc["share"])), "source": mc["source"]})
            far = dimoi.loc[known & ~ok, ["dimos_code", "municipality", "grid_population", "elstat_population"]]
            print(f"municipalities within {float(mc['each']) * 100:.0f} % of the census: {int(ok.sum())} of {int(known.sum())}; outside: {far.to_dict(orient='records')}", flush=True)
        family, mid = lead(families)

        vul_total = float(cells["vulnerable"].sum())
        all_s = [s for f in families.values() for s in f]
        summary = {
            "egsupf_version": __version__,
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "grid_label": grid_label,
            "grid_layer": layer,
            "grid_columns_used": used_cols,
            "cells": int(len(cells)),
            "cells_with_suppressed_ages": int((~cells["ages_known"]).sum()),
            "population_in_cells_with_suppressed_ages": float(cells.loc[~cells["ages_known"], "population"].sum()),
            "foreign_cells_dropped": dropped_foreign,
            "unplaced_cells_dropped": dropped_none,
            "communities": int(len(units)),
            "communities_without_cells": int((communities["cells"].fillna(0) == 0).sum()),
            "dimoi": int(len(dimoi)),
            "regions": int(len(regions_t)),
            "admin": admin_info,
            "landmasses": int(len(parts)),
            "join_land_m": float(acc.get("join_land_m", 0)),
            "cells_without_landmass": int((cells["landmass_id"] < 0).sum()),
            "hospitals_all": int(len(hosp_all)),
            "hospitals_used": int(len(hosp)),
            "hospitals_without_coordinates": hosp_bad,
            "hospital_filter": ", ".join(f"{k} in {cfg['hospitals'][k]}" for k in ("public_private", "facility_type") if cfg["hospitals"].get(k)),
            "hospital_types": hosp_all["facility_type"].value_counts().to_dict() if "facility_type" in hosp_all else {},
            "hospital_reference_dates": sorted(hosp_all["ref_date"].unique().tolist()) if "ref_date" in hosp_all else [],
            "schools_all": int(len(school_all)),
            "schools_without_coordinates": school_bad,
            "schools_without_level": no_level,
            "school_reference_dates": sorted(school_all["ref_date"].unique().tolist()) if "ref_date" in school_all else [],
            "schools_sharing_coordinates_share": float(school_all.geometry.apply(lambda p: (round(p.x), round(p.y))).duplicated(keep=False).mean()) if len(school_all) else 0.0,
            "schools_used_in_ranking": False,
            "roads": road,
            "wildfire_years": wildfire_years,
            "flood_cells": flood_cells,
            "families": families,
            "lead_measure": mid,
            "thresholds_km": thresholds,
            "catchment_km": acc["catchment_km"],
            "top_share": top_share,
            "vulnerable_total": vul_total,
            "underserved": {s: float(cells[f"underserved_{s}"].sum()) for s in all_s},
            "underserved_share": {s: float(cells[f"underserved_{s}"].sum() / vul_total) if vul_total else 0.0 for s in all_s},
            "no_hospital_on_landmass": float(cells.loc[~(np.isfinite(cells["drive_min_hospital"]) if "drive_min_hospital" in cells else np.isfinite(cells["dist_hospital_km"])), "population"].sum()),
            "robust_priority_dimoi": int(dimoi[f"robust_priority_{family}"].sum()),
            "robust_priority_communities": int(communities[f"robust_priority_{family}"].sum()),
            "checks_passed": all(c["within_tolerance"] for c in check),
            "primary": primary,
            "care": care,
            "preflight": preflight,
        }

        geo = cells.copy()
        for c in ("dist_hospital_km", "drive_min_hospital", "drive_min_primary", "drive_min_care"):
            if c in geo:
                geo[c] = geo[c].where(np.isfinite(geo[c]))
        gpd.GeoDataFrame(geo, geometry="geometry", crs=crs).to_file(out_dir / "cells.gpkg", layer="cells", driver="GPKG")
        hosp_out = pd.DataFrame(hosp.drop(columns="geometry"))
        hosp_out["landmass_id"] = hosp_land
        with pd.ExcelWriter(out_dir / "egsupf-data.xlsx") as xw:
            regions_t.to_excel(xw, sheet_name="Regions", index=False)
            dimoi.to_excel(xw, sheet_name="Municipalities", index=False)
            communities.to_excel(xw, sheet_name="Communities", index=False)
            pd.DataFrame(check).to_excel(xw, sheet_name="Checks", index=False)
            hosp_out.to_excel(xw, sheet_name="Hospitals used", index=False)
            if centres_out is not None:
                centres_out[0].to_excel(xw, sheet_name="Health centres", index=False)
                centres_out[1].to_excel(xw, sheet_name="Health centres check", index=False)
            if surgeries_out is not None:
                surgeries_out[0].to_excel(xw, sheet_name="Regional surgeries", index=False)
                surgeries_out[1].to_excel(xw, sheet_name="Regional surgeries check", index=False)
            pd.DataFrame(src.items).to_excel(xw, sheet_name="Sources", index=False)
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
        (out_dir / "sources.json").write_text(json.dumps({"retrieved": src.items, "grid": ginfo, "grid_columns": all_cols}, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "preflight.json").write_text(json.dumps(preflight, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "report.md").write_text(report(summary, dimoi, communities, check, src.items, regions_t), encoding="utf-8")
        print(f"done: {len(cells)} cells, {len(dimoi)} municipalities, {len(units)} communities, checks passed: {summary['checks_passed']}", flush=True)
        return summary
    finally:
        shutil.rmtree(work, ignore_errors=True)
