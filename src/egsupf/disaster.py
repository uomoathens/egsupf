import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from egsupf import __version__
from egsupf.roads import drive_minutes, http_json


def fetch_flood(cfg: dict, work: Path, fetcher=None) -> Path:
    from egsupf.data import Sources
    from egsupf.download import Fetcher

    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    src = Sources(fetcher or Fetcher(), work)
    path = src.get("flood", cfg["name"], cfg["url"], ".gpkg")
    (work / "sources.json").write_text(json.dumps({"retrieved": src.items}, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def scenario_geometry(path: Path, scenario: dict, crs: int = 3035):
    import geopandas as gpd
    import shapely

    g = gpd.read_file(path, layer=scenario["layer"])
    classes = scenario.get("classes")
    if classes:
        g = g[g[scenario.get("class_column", "flood_class")].isin(classes)]
    if g.empty:
        raise ValueError(f"the flood layer {scenario['layer']} has no polygons for {classes}")
    geom = shapely.make_valid(shapely.union_all(g.to_crs(crs).geometry.to_numpy()))
    return geom


def to_lonlat(geom, crs: int = 3035):
    import geopandas as gpd

    return gpd.GeoSeries([geom], crs=crs).to_crs(4326).iloc[0]


DRIVABLE = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link", "living_street"}


def road_segments(pbf: Path, bounds) -> dict:
    import osmium

    x0, y0, x1, y1 = bounds
    a, b, lon1, lat1, lon2, lat2, main = [], [], [], [], [], [], []
    for o in osmium.FileProcessor(str(pbf)).with_locations().with_filter(osmium.filter.KeyFilter("highway")):
        if not o.is_way():
            continue
        if o.tags.get("bridge", "no") != "no" or o.tags.get("tunnel", "no") != "no":
            continue
        drivable = o.tags.get("highway", "") in DRIVABLE
        prev = None
        for n in o.nodes:
            loc = n.location
            if not loc.valid():
                prev = None
                continue
            x, y = loc.lon, loc.lat
            if prev is not None:
                px, py, pref = prev
                if (x0 <= x <= x1 and y0 <= y <= y1) or (x0 <= px <= x1 and y0 <= py <= y1):
                    a.append(pref)
                    b.append(n.ref)
                    lon1.append(px)
                    lat1.append(py)
                    lon2.append(x)
                    lat2.append(y)
                    main.append(drivable)
            prev = (x, y, n.ref)
    return {
        "a": np.asarray(a, dtype=np.int64),
        "b": np.asarray(b, dtype=np.int64),
        "lon1": np.asarray(lon1, dtype=float),
        "lat1": np.asarray(lat1, dtype=float),
        "lon2": np.asarray(lon2, dtype=float),
        "lat2": np.asarray(lat2, dtype=float),
        "drivable": np.asarray(main, dtype=bool),
    }


def closed_mask(seg: dict, geom_lonlat) -> np.ndarray:
    import shapely

    if len(seg["a"]) == 0:
        return np.zeros(0, dtype=bool)
    shapely.prepare(geom_lonlat)
    mx = (seg["lon1"] + seg["lon2"]) / 2.0
    my = (seg["lat1"] + seg["lat2"]) / 2.0
    return shapely.contains_xy(geom_lonlat, mx, my) | shapely.contains_xy(geom_lonlat, seg["lon1"], seg["lat1"]) | shapely.contains_xy(geom_lonlat, seg["lon2"], seg["lat2"])


def write_closures(seg: dict, mask: np.ndarray, path: Path) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pairs = set()
    for a, b in zip(seg["a"][mask].tolist(), seg["b"][mask].tolist()):
        pairs.add((a, b))
        pairs.add((b, a))
    with path.open("w", encoding="utf-8") as f:
        for a, b in sorted(pairs):
            f.write(f"{a},{b},0\n")
    return len(pairs)


def closures(cfg: dict, flood_path: Path, pbf: Path, work: Path) -> dict:
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    geoms = {s["key"]: scenario_geometry(flood_path, s) for s in cfg["scenarios"]}
    lonlat = {k: to_lonlat(g) for k, g in geoms.items()}
    xs = [g.bounds for g in lonlat.values()]
    pad = 0.02
    bounds = (min(b[0] for b in xs) - pad, min(b[1] for b in xs) - pad, max(b[2] for b in xs) + pad, max(b[3] for b in xs) + pad)
    seg = road_segments(pbf, bounds)
    b3 = [g.bounds for g in geoms.values()]
    out = {"bounds": bounds, "bounds_3035": [min(b[0] for b in b3), min(b[1] for b in b3), max(b[2] for b in b3), max(b[3] for b in b3)], "segments_near": int(len(seg["a"])), "scenarios": []}
    import geopandas as gpd

    for s in cfg["scenarios"]:
        (work / s["key"]).mkdir(parents=True, exist_ok=True)
        gpd.GeoDataFrame(geometry=[geoms[s["key"]]], crs=3035).to_file(work / s["key"] / "water.gpkg", driver="GPKG")
        mask = closed_mask(seg, lonlat[s["key"]])
        n = write_closures(seg, mask, work / s["key"] / "closed.csv")
        idx = np.flatnonzero(mask)
        length = np.hypot((seg["lon2"][idx] - seg["lon1"][idx]) * np.cos(np.radians(seg["lat1"][idx])), seg["lat2"][idx] - seg["lat1"][idx]) * 111.32
        good = seg["drivable"][idx] if "drivable" in seg else np.ones(len(idx), dtype=bool)
        rank = np.lexsort((-length, ~good))
        order = idx[rank][:40]
        probes = [[int(seg["a"][i]), int(seg["b"][i]), float(seg["lon1"][i]), float(seg["lat1"][i]), float(seg["lon2"][i]), float(seg["lat2"][i])] for i in order]
        (work / s["key"] / "probes.json").write_text(json.dumps(probes), encoding="utf-8")
        out["scenarios"].append({"key": s["key"], "closed_segments": int(mask.sum()), "closed_pairs": n, "closed_km": float(length.sum()), "area_km2": float(geoms[s["key"]].area / 1e6)})
        print(f"disaster {s['key']}: {int(mask.sum())} road segments under water, {length.sum():,.0f} km", flush=True)
    (work / "closures.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (work / "scenarios.txt").write_text("".join(s["key"] + "\n" for s in cfg["scenarios"]), encoding="utf-8")
    return out


def verify_closure(probes: list, base: str, service: str, get=http_json) -> dict:
    tested, avoided = 0, 0
    for a, b, lon1, lat1, lon2, lat2 in probes:
        q = f"/route/v1/driving/{lon1:.7f},{lat1:.7f};{lon2:.7f},{lat2:.7f}?overview=false&annotations=nodes&continue_straight=true"
        r0 = get(base.rstrip("/") + q)
        if r0.get("code") != "Ok":
            continue
        n0 = [n for leg in r0["routes"][0]["legs"] for n in leg["annotation"]["nodes"]]
        used0 = any((n0[i], n0[i + 1]) in {(a, b), (b, a)} for i in range(len(n0) - 1))
        if not used0:
            continue
        tested += 1
        r1 = get(service.rstrip("/") + q)
        if r1.get("code") != "Ok":
            avoided += 1
            continue
        n1 = [n for leg in r1["routes"][0]["legs"] for n in leg["annotation"]["nodes"]]
        if not any((n1[i], n1[i + 1]) in {(a, b), (b, a)} for i in range(len(n1) - 1)):
            avoided += 1
    if tested == 0:
        raise RuntimeError("the closure of flooded roads could not be checked: no probe road is used by the normal network")
    if avoided != tested:
        raise RuntimeError(f"the routing service still uses {tested - avoided} of {tested} roads that should be closed")
    return {"tested": tested, "avoided": avoided}


def study_cells(cells, bounds, study_km: float) -> np.ndarray:
    xy = cells[["x", "y"]].to_numpy()
    x0, y0, x1, y1 = bounds
    return (xy[:, 0] >= x0 - study_km * 1000) & (xy[:, 0] <= x1 + study_km * 1000) & (xy[:, 1] >= y0 - study_km * 1000) & (xy[:, 1] <= y1 + study_km * 1000)


def route_scenario(results: Path, cfg: dict, work: Path, key: str, service: str, exclude: str | None, batch: int = 100, get=http_json) -> Path:
    import geopandas as gpd
    import shapely

    results, work = Path(results), Path(work)
    info = json.loads((work / "closures.json").read_text(encoding="utf-8"))
    geom = gpd.read_file(work / key / "water.gpkg").geometry.iloc[0]
    cells = gpd.read_file(results / "cells.gpkg")
    keep = study_cells(cells, info["bounds_3035"], float(cfg.get("study_km", 40)))
    idx = np.flatnonzero(keep)
    ll = gpd.GeoSeries(gpd.points_from_xy(cells["x"].to_numpy()[idx], cells["y"].to_numpy()[idx]), crs=3035).to_crs(4326)
    hosp = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Hospitals used")
    hxy = gpd.GeoSeries(gpd.points_from_xy(hosp["lon"], hosp["lat"]), crs=4326).to_crs(3035)
    shapely.prepare(geom)
    dry = ~shapely.contains_xy(geom, hxy.x.to_numpy(), hxy.y.to_numpy())
    h_ll = np.column_stack([hosp["lon"].to_numpy()[dry], hosp["lat"].to_numpy()[dry]])
    minutes, _ = drive_minutes(np.column_stack([ll.x, ll.y]), h_ll, service, batch, get, exclude)
    water = cells.geometry.iloc[idx].intersection(geom).area.to_numpy() / cells.geometry.iloc[idx].area.to_numpy()
    path = work / f"{key}.npz"
    np.savez_compressed(path, cells=idx.astype(np.int32), minutes=minutes.astype(np.float32), water=water.astype(np.float32), hospitals_flooded=np.flatnonzero(~dry).astype(np.int32))
    print(f"disaster {key}: {len(idx)} squares routed, {int((~dry).sum())} hospitals under water", flush=True)
    return path


def _num(v, d=0):
    return None if v is None or not np.isfinite(v) else round(float(v), d)


def assemble(results: Path, out_dir: Path, cfg: dict, work: Path, base: str, minutes_limit: float, exclude: str | None, batch: int = 100, get=http_json) -> dict:
    import geopandas as gpd

    results, out_dir, work = Path(results), Path(out_dir), Path(work)
    out_dir.mkdir(parents=True, exist_ok=True)
    cells = gpd.read_file(results / "cells.gpkg", ignore_geometry=True)
    cells["lau_id"] = cells["lau_id"].astype(str)
    cells["dimos_code"] = cells["lau_id"].str[:4]
    dim = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    name = dict(zip(dim["dimos_code"], dim["municipality"] if "municipality" in dim else dim["largest_community"]))
    region = dict(zip(dim["dimos_code"], dim["region"] if "region" in dim else dim["region_name"]))
    comm = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Communities", dtype={"lau_id": str})
    cname = dict(zip(comm["lau_id"], comm["lau_name"]))
    closures_info = json.loads((work / "closures.json").read_text(encoding="utf-8"))
    vul = cells["vulnerable"].to_numpy(dtype=float)
    pop = cells["population"].to_numpy(dtype=float)
    scen_out, per_cell, mun_rows, comm_rows = [], {}, [], []
    base_cache = None
    for s in cfg["scenarios"]:
        z = np.load(work / f"{s['key']}.npz")
        idx = z["cells"]
        if base_cache is None:
            ll = gpd.GeoSeries(gpd.points_from_xy(cells["x"].to_numpy()[idx], cells["y"].to_numpy()[idx]), crs=3035).to_crs(4326)
            hosp = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Hospitals used")
            m0, _ = drive_minutes(np.column_stack([ll.x, ll.y]), np.column_stack([hosp["lon"], hosp["lat"]]), base, batch, get, exclude)
            base_cache = (idx, m0)
        idx0, m0 = base_cache
        if not np.array_equal(idx0, idx):
            raise RuntimeError("the scenarios were routed for different squares")
        m1 = z["minutes"].astype(float)
        water = z["water"].astype(float)
        ok0 = np.isfinite(m0)
        dry = water < 0.5
        cut = ok0 & ~np.isfinite(m1) & dry
        pushed = ok0 & (m0 <= minutes_limit) & np.isfinite(m1) & (m1 > minutes_limit) & dry
        delay = np.where(ok0 & np.isfinite(m1), m1 - m0, np.nan)
        slowed = np.isfinite(delay) & (delay >= float(cfg.get("delay_min", 10))) & dry
        v = vul[idx]
        p = pop[idx]
        info = next(x for x in closures_info["scenarios"] if x["key"] == s["key"])
        scen_out.append({
            "key": s["key"],
            "name": s["name"],
            "name_el": s["name_el"],
            "area_km2": info["area_km2"],
            "closed_km": info["closed_km"],
            "closed_segments": info["closed_segments"],
            "hospitals_flooded": int(len(z["hospitals_flooded"])),
            "squares": int(len(idx)),
            "vulnerable_in_water": float((v * water).sum()),
            "residents_in_water": float((p * water).sum()),
            "vulnerable_cut_off": float(v[cut].sum()),
            "residents_cut_off": float(p[cut].sum()),
            "vulnerable_pushed_beyond": float(v[pushed].sum()),
            "vulnerable_slowed": float(v[slowed].sum()),
            "median_delay_slowed": _num(float(np.median(delay[slowed])) if slowed.any() else None, 1),
            "verify": json.loads((work / s["key"] / "verify.json").read_text(encoding="utf-8")) if (work / s["key"] / "verify.json").exists() else None,
        })
        per_cell[s["key"]] = (m1, water)
        df = pd.DataFrame({"dimos_code": cells["dimos_code"].to_numpy()[idx], "lau_id": cells["lau_id"].to_numpy()[idx], "v": v, "w": v * water, "cut": np.where(cut, v, 0.0), "pushed": np.where(pushed, v, 0.0), "slowed": np.where(slowed, v, 0.0), "delay": np.where(slowed, delay * v, 0.0)})
        g = df.groupby("dimos_code").sum(numeric_only=True)
        for code, r in g.iterrows():
            if r["cut"] + r["pushed"] + r["slowed"] + r["w"] <= 0:
                continue
            mun_rows.append({"scenario": s["key"], "dimos_code": code, "municipality": name.get(code, code), "region": region.get(code, ""), "vulnerable_studied": round(r["v"]), "vulnerable_in_water": round(r["w"]), "vulnerable_cut_off": round(r["cut"]), "vulnerable_pushed_beyond": round(r["pushed"]), "vulnerable_slowed": round(r["slowed"]), "mean_delay_slowed_min": round(r["delay"] / r["slowed"], 1) if r["slowed"] > 0 else None})
        gc = df.groupby("lau_id").sum(numeric_only=True)
        for code, r in gc.iterrows():
            if r["cut"] + r["pushed"] + r["slowed"] + r["w"] <= 0:
                continue
            comm_rows.append({"scenario": s["key"], "lau_id": code, "community": cname.get(code, code), "dimos_code": code[:4], "municipality": name.get(code[:4], code[:4]), "vulnerable_in_water": round(r["w"]), "vulnerable_cut_off": round(r["cut"]), "vulnerable_pushed_beyond": round(r["pushed"]), "vulnerable_slowed": round(r["slowed"])})
    idx0, m0 = base_cache
    rows = []
    for k, i in enumerate(idx0.tolist()):
        row = [int(i), None if not np.isfinite(m0[k]) else int(round(m0[k]))]
        for s in cfg["scenarios"]:
            m1, water = per_cell[s["key"]]
            row.append(None if not np.isfinite(m1[k]) else int(round(m1[k])))
            row.append(int(round(water[k] * 100)))
        rows.append(row)
    summary = {
        "egsupf_version": __version__,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "event": cfg.get("event", "Storm Daniel, Thessaly, September 2023"),
        "minutes": minutes_limit,
        "delay_min": float(cfg.get("delay_min", 10)),
        "study_km": float(cfg.get("study_km", 40)),
        "scenarios": scen_out,
        "cells": rows,
        "municipalities": mun_rows,
    }
    if (work / "sources.json").exists():
        summary["sources"] = json.loads((work / "sources.json").read_text(encoding="utf-8")).get("retrieved", [])
        (out_dir / "sources.json").write_text((work / "sources.json").read_text(encoding="utf-8"), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    with pd.ExcelWriter(out_dir / "egsupf-disaster.xlsx") as xw:
        pd.DataFrame([{k: v for k, v in s.items() if k != "verify"} for s in scen_out]).to_excel(xw, sheet_name="Scenarios", index=False)
        pd.DataFrame(mun_rows).to_excel(xw, sheet_name="Municipalities", index=False)
        pd.DataFrame(comm_rows).to_excel(xw, sheet_name="Communities", index=False)
    (out_dir / "report.md").write_text(report(summary), encoding="utf-8")
    return summary


def _fmt(x, d=0):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n/a"
    return f"{x:,.{d}f}"


def report(summary: dict) -> str:
    m = summary["minutes"]
    lines = [
        f"# EGSUPF disaster mode: who loses the road to a hospital when the water of {summary['event']} returns",
        "",
        "Generated automatically by the workflow `data`, with the same road network as the rest of EGSUPF.",
        "",
        "## How it is made",
        "",
        f"The flood comes from [THRIVE](https://github.com/uomoathens/thrive), which reads the Copernicus EMS activation EMSR692. Every road segment of OpenStreetMap whose middle or ends lie under water is closed in the routing service (speed 0), except bridges and tunnels, and the closure is checked by routing across closed roads before any result is kept. Hospitals under water are taken out. For every inhabited square within {summary['study_km']:.0f} km of the water, the time by road to the nearest open public general hospital is computed with and without the flood, never by ferry.",
        "",
        "## Results",
        "",
        f"| Flood definition | Water (km²) | Roads closed (km) | Hospitals under water | Older people and children in the water | Cut off from every hospital by road, outside the water | Pushed beyond {m:.0f} minutes | Delayed by {summary['delay_min']:.0f}+ minutes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in summary["scenarios"]:
        lines.append(f"| {s['name']} | {_fmt(s['area_km2'])} | {_fmt(s['closed_km'])} | {s['hospitals_flooded']} | {_fmt(s['vulnerable_in_water'])} | {_fmt(s['vulnerable_cut_off'])} | {_fmt(s['vulnerable_pushed_beyond'])} | {_fmt(s['vulnerable_slowed'])} |")
    lines += [
        "",
        "## Limits",
        "",
        "The flood is the one mapped by satellite in September 2023; a new flood will not follow the same line. Roads are closed where the map shows water, not where they were damaged, and bridges and tunnels stay open. Times assume free-flowing traffic on the roads that stay open.",
        "",
    ]
    return "\n".join(lines)
