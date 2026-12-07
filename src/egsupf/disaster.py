import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from egsupf import __version__
from egsupf.roads import drive_minutes, http_json, osrm_json

DRIVABLE = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link", "living_street"}


def kinds(cfg: dict) -> set:
    return {s.get("kind", "flood") for s in cfg["scenarios"]}


def fetch_sources(cfg: dict, work: Path, nuts: dict | None = None, fetcher=None) -> dict:
    from egsupf.data import Sources
    from egsupf.download import Fetcher

    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    src = Sources(fetcher or Fetcher(), work)
    paths = {}
    k = kinds(cfg)
    if "flood" in k:
        paths["flood"] = str(src.get("flood", cfg["flood"]["name"], cfg["flood"]["url"], ".gpkg"))
    if "fire" in k:
        archive = src.get("effis", cfg["effis"]["name"], cfg["effis"]["url"], ".zip")
        paths["effis"] = str(effis_layer(archive, work / "effis"))
        paths["nuts"] = str(src.get("nuts", nuts["name"], nuts["url"], ".geojson"))
    (work / "sources.json").write_text(json.dumps({"retrieved": src.items}, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "paths.json").write_text(json.dumps(paths), encoding="utf-8")
    return paths


def effis_layer(archive: Path, folder: Path) -> Path:
    archive, folder = Path(archive), Path(folder)
    if not zipfile.is_zipfile(archive):
        return archive
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(folder)
    layers = sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".shp", ".gpkg"))
    if not layers:
        raise ValueError("the EFFIS archive holds no vector layer")
    return layers[0]


def _find(columns, names):
    low = {c.lower(): c for c in columns}
    for n in names:
        if n.lower() in low:
            return low[n.lower()]
    return None


def flood_geometry(path: Path, scenario: dict, crs: int = 3035):
    import geopandas as gpd
    import shapely

    g = gpd.read_file(path, layer=scenario["layer"])
    classes = scenario.get("classes")
    if classes:
        g = g[g[scenario.get("class_column", "flood_class")].isin(classes)]
    if g.empty:
        raise ValueError(f"the flood layer {scenario['layer']} has no polygons for {classes}")
    return shapely.make_valid(shapely.union_all(g.to_crs(crs).geometry.to_numpy()))


def fire_geometry(effis: Path, nuts: Path, scenario: dict, effis_cfg: dict, crs: int = 3035):
    import geopandas as gpd
    import pyogrio
    import shapely

    regions = gpd.read_file(nuts)
    rid = _find(regions.columns, ["NUTS_ID", "id"])
    regions = regions[regions[rid].isin(scenario["regions"])]
    if len(regions) != len(scenario["regions"]):
        raise ValueError(f"the NUTS file lacks some of {scenario['regions']}")
    layer_crs = pyogrio.read_info(effis).get("crs")
    if not layer_crs:
        raise ValueError("the EFFIS layer has no coordinate reference system")
    g = gpd.read_file(effis, bbox=tuple(regions.to_crs(layer_crs).total_bounds))
    if g.crs is None:
        g = g.set_crs(layer_crs)
    col = _find([c for c in g.columns if c != "geometry"], effis_cfg["date_fields"])
    if col is None:
        raise ValueError(f"no fire date field among {effis_cfg['date_fields']}")
    dates = pd.to_datetime(g[col].astype(str), errors="coerce", format="mixed")
    keep = (dates >= pd.Timestamp(scenario["start"])) & (dates <= pd.Timestamp(scenario["end"]) + pd.Timedelta(days=1))
    g = g[keep & g.geometry.notna() & g.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(crs)
    area = shapely.union_all(regions.to_crs(crs).geometry.to_numpy())
    g = g[g.intersects(area)]
    if g.empty:
        raise ValueError(f"no EFFIS fire in {scenario['regions']} between {scenario['start']} and {scenario['end']}")
    geom = shapely.make_valid(shapely.union_all(g.geometry.make_valid().to_numpy()))
    ha = geom.area / 1e4
    if ha < float(scenario.get("min_ha", 0)):
        raise ValueError(f"the burnt area of {scenario['key']} is {ha:,.0f} ha, below the expected {scenario['min_ha']:,.0f} ha")
    return geom


def scenario_geometry(paths: dict, scenario: dict, cfg: dict, crs: int = 3035):
    if scenario.get("kind", "flood") == "fire":
        return fire_geometry(paths["effis"], paths["nuts"], scenario, cfg["effis"], crs)
    return flood_geometry(paths["flood"], scenario, crs)


def to_lonlat(geom, crs: int = 3035):
    import geopandas as gpd

    return gpd.GeoSeries([geom], crs=crs).to_crs(4326).iloc[0]


def road_segments(pbf: Path, boxes: list) -> dict:
    import osmium

    a, b, lon1, lat1, lon2, lat2, main = [], [], [], [], [], [], []

    def inside(x, y):
        for x0, y0, x1, y1 in boxes:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return True
        return False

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
                px, py, pref, pin = prev
                here = inside(x, y)
                if here or pin:
                    a.append(pref)
                    b.append(n.ref)
                    lon1.append(px)
                    lat1.append(py)
                    lon2.append(x)
                    lat2.append(y)
                    main.append(drivable)
                prev = (x, y, n.ref, here)
            else:
                prev = (x, y, n.ref, inside(x, y))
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


def closures(cfg: dict, paths: dict, pbf: Path, work: Path) -> dict:
    import geopandas as gpd

    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    geoms = {s["key"]: scenario_geometry(paths, s, cfg) for s in cfg["scenarios"]}
    lonlat = {k: to_lonlat(g) for k, g in geoms.items()}
    pad = 0.02
    boxes = [(g.bounds[0] - pad, g.bounds[1] - pad, g.bounds[2] + pad, g.bounds[3] + pad) for g in lonlat.values()]
    seg = road_segments(pbf, boxes)
    out = {"segments_near": int(len(seg["a"])), "scenarios": []}
    for s in cfg["scenarios"]:
        key = s["key"]
        (work / key).mkdir(parents=True, exist_ok=True)
        gpd.GeoDataFrame(geometry=[geoms[key]], crs=3035).to_file(work / key / "area.gpkg", driver="GPKG")
        mask = closed_mask(seg, lonlat[key])
        n = write_closures(seg, mask, work / key / "closed.csv")
        idx = np.flatnonzero(mask)
        length = np.hypot((seg["lon2"][idx] - seg["lon1"][idx]) * np.cos(np.radians(seg["lat1"][idx])), seg["lat2"][idx] - seg["lat1"][idx]) * 111.32
        good = seg["drivable"][idx]
        order = idx[np.lexsort((-length, ~good))][:40]
        probes = [[int(seg["a"][i]), int(seg["b"][i]), float(seg["lon1"][i]), float(seg["lat1"][i]), float(seg["lon2"][i]), float(seg["lat2"][i])] for i in order]
        (work / key / "probes.json").write_text(json.dumps(probes), encoding="utf-8")
        out["scenarios"].append({"key": key, "bounds_3035": list(geoms[key].bounds), "closed_segments": int(mask.sum()), "closed_pairs": n, "closed_km": float(length.sum()), "area_km2": float(geoms[key].area / 1e6)})
        print(f"disaster {key}: {geoms[key].area / 1e6:,.1f} km², {int(mask.sum())} road segments closed, {length.sum():,.0f} km", flush=True)
    (work / "closures.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (work / "scenarios.txt").write_text("".join(s["key"] + "\n" for s in cfg["scenarios"]), encoding="utf-8")
    return out


def verify_closure(probes: list, base: str, service: str, get=osrm_json) -> dict:
    tested, avoided = 0, 0
    for a, b, lon1, lat1, lon2, lat2 in probes:
        q = f"/route/v1/driving/{lon1:.7f},{lat1:.7f};{lon2:.7f},{lat2:.7f}?overview=false&annotations=nodes&continue_straight=true"
        r0 = get(base.rstrip("/") + q)
        if r0.get("code") != "Ok":
            continue
        n0 = [n for leg in r0["routes"][0]["legs"] for n in leg["annotation"]["nodes"]]
        if not any((n0[i], n0[i + 1]) in {(a, b), (b, a)} for i in range(len(n0) - 1)):
            continue
        tested += 1
        r1 = get(service.rstrip("/") + q)
        if r1.get("code") in {"NoRoute", "NoSegment"}:
            avoided += 1
            continue
        if r1.get("code") != "Ok":
            raise RuntimeError(f"the routing service of the event answered {r1.get('code')}: {r1.get('message')}")
        n1 = [n for leg in r1["routes"][0]["legs"] for n in leg["annotation"]["nodes"]]
        if not any((n1[i], n1[i + 1]) in {(a, b), (b, a)} for i in range(len(n1) - 1)):
            avoided += 1
    if tested == 0:
        raise RuntimeError("the closure could not be checked: no probe road is used by the normal network")
    if avoided != tested:
        raise RuntimeError(f"the routing service still uses {tested - avoided} of {tested} roads that should be closed")
    return {"tested": tested, "avoided": avoided}


def study_cells(cells, bounds, study_km: float) -> np.ndarray:
    xy = cells[["x", "y"]].to_numpy()
    x0, y0, x1, y1 = bounds
    return (xy[:, 0] >= x0 - study_km * 1000) & (xy[:, 0] <= x1 + study_km * 1000) & (xy[:, 1] >= y0 - study_km * 1000) & (xy[:, 1] <= y1 + study_km * 1000)


def _cells_lonlat(cells, idx):
    import geopandas as gpd

    ll = gpd.GeoSeries(gpd.points_from_xy(cells["x"].to_numpy()[idx], cells["y"].to_numpy()[idx]), crs=3035).to_crs(4326)
    return np.column_stack([ll.x, ll.y])


def route_scenario(results: Path, cfg: dict, work: Path, key: str, service: str, exclude: str | None, batch: int = 100, get=http_json) -> Path:
    import geopandas as gpd
    import shapely

    results, work = Path(results), Path(work)
    info = next(x for x in json.loads((work / "closures.json").read_text(encoding="utf-8"))["scenarios"] if x["key"] == key)
    geom = gpd.read_file(work / key / "area.gpkg").geometry.iloc[0]
    cells = gpd.read_file(results / "cells.gpkg")
    idx = np.flatnonzero(study_cells(cells, info["bounds_3035"], float(cfg.get("study_km", 40))))
    hosp = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Hospitals used")
    hxy = gpd.GeoSeries(gpd.points_from_xy(hosp["lon"], hosp["lat"]), crs=4326).to_crs(3035)
    shapely.prepare(geom)
    open_ = ~shapely.contains_xy(geom, hxy.x.to_numpy(), hxy.y.to_numpy())
    h_ll = np.column_stack([hosp["lon"].to_numpy()[open_], hosp["lat"].to_numpy()[open_]])
    minutes, _ = drive_minutes(_cells_lonlat(cells, idx), h_ll, service, batch, get, exclude)
    sq = cells.geometry.iloc[idx]
    share = sq.intersection(geom).area.to_numpy() / sq.area.to_numpy()
    path = work / f"{key}.npz"
    np.savez_compressed(path, cells=idx.astype(np.int32), minutes=minutes.astype(np.float32), share=share.astype(np.float32), hospitals_inside=np.flatnonzero(~open_).astype(np.int32))
    print(f"disaster {key}: {len(idx)} squares routed, {int((~open_).sum())} hospitals inside", flush=True)
    return path


def _num(v, d=0):
    return None if v is None or not np.isfinite(v) else round(float(v), d)


def assemble(results: Path, out_dir: Path, cfg: dict, work: Path, base: str, minutes_limit: float, exclude: str | None, batch: int = 100, get=http_json) -> dict:
    import geopandas as gpd

    results, out_dir, work = Path(results), Path(out_dir), Path(work)
    out_dir.mkdir(parents=True, exist_ok=True)
    cells = gpd.read_file(results / "cells.gpkg", ignore_geometry=True)
    cells["lau_id"] = cells["lau_id"].astype(str)
    from egsupf.data import dimos_of_cells, dimos_of_communities

    cells["dimos_code"] = dimos_of_cells(cells)
    own = dimos_of_communities(cells)
    dim = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    name = dict(zip(dim["dimos_code"], dim["municipality"] if "municipality" in dim else dim["largest_community"]))
    region = dict(zip(dim["dimos_code"], dim["region"] if "region" in dim else dim["region_name"]))
    comm = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Communities", dtype={"lau_id": str})
    cname = dict(zip(comm["lau_id"], comm["lau_name"]))
    closures_info = {x["key"]: x for x in json.loads((work / "closures.json").read_text(encoding="utf-8"))["scenarios"]}
    vul = cells["vulnerable"].to_numpy(dtype=float)
    pop = cells["population"].to_numpy(dtype=float)
    loaded = {s["key"]: np.load(work / f"{s['key']}.npz") for s in cfg["scenarios"]}
    union = np.unique(np.concatenate([z["cells"] for z in loaded.values()]))
    hosp = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Hospitals used")
    m_all, _ = drive_minutes(_cells_lonlat(cells, union), np.column_stack([hosp["lon"], hosp["lat"]]), base, batch, get, exclude)
    base_of = dict(zip(union.tolist(), m_all.tolist()))
    delay_min = float(cfg.get("delay_min", 10))
    scen_out, mun_rows, comm_rows = [], [], []
    for s in cfg["scenarios"]:
        z = loaded[s["key"]]
        idx = z["cells"]
        m0 = np.array([base_of[i] for i in idx.tolist()], dtype=float)
        m1 = z["minutes"].astype(float)
        share = z["share"].astype(float)
        ok0 = np.isfinite(m0)
        outside = share < 0.5
        cut = ok0 & ~np.isfinite(m1) & outside
        pushed = ok0 & (m0 <= minutes_limit) & np.isfinite(m1) & (m1 > minutes_limit) & outside
        delay = np.where(ok0 & np.isfinite(m1), m1 - m0, np.nan)
        slowed = np.isfinite(delay) & (delay >= delay_min) & outside
        v, p = vul[idx], pop[idx]
        info = closures_info[s["key"]]
        verify = work / s["key"] / "verify.json"
        rows = [[int(i), None if not np.isfinite(m0[k]) else int(round(m0[k])), None if not np.isfinite(m1[k]) else int(round(m1[k])), int(round(share[k] * 100))] for k, i in enumerate(idx.tolist())]
        scen_out.append({
            "key": s["key"],
            "kind": s.get("kind", "flood"),
            "event": s["event"],
            "event_el": s["event_el"],
            "name": s["name"],
            "name_el": s["name_el"],
            "area_km2": info["area_km2"],
            "closed_km": info["closed_km"],
            "closed_segments": info["closed_segments"],
            "hospitals_inside": int(len(z["hospitals_inside"])),
            "squares": int(len(idx)),
            "vulnerable_inside": float((v * share).sum()),
            "residents_inside": float((p * share).sum()),
            "vulnerable_cut_off": float(v[cut].sum()),
            "residents_cut_off": float(p[cut].sum()),
            "vulnerable_pushed_beyond": float(v[pushed].sum()),
            "vulnerable_slowed": float(v[slowed].sum()),
            "median_delay_slowed": _num(float(np.median(delay[slowed])) if slowed.any() else None, 1),
            "verify": json.loads(verify.read_text(encoding="utf-8")) if verify.exists() else None,
            "cells": rows,
        })
        df = pd.DataFrame({"dimos_code": cells["dimos_code"].to_numpy()[idx], "lau_id": cells["lau_id"].to_numpy()[idx], "v": v, "w": v * share, "cut": np.where(cut, v, 0.0), "pushed": np.where(pushed, v, 0.0), "slowed": np.where(slowed, v, 0.0), "delay": np.where(slowed, delay * v, 0.0)})
        for code, r in df.groupby("dimos_code").sum(numeric_only=True).iterrows():
            if r["cut"] + r["pushed"] + r["slowed"] + r["w"] <= 0:
                continue
            mun_rows.append({"scenario": s["key"], "dimos_code": code, "municipality": name.get(code, code), "region": region.get(code, ""), "vulnerable_studied": round(r["v"]), "vulnerable_inside": round(r["w"]), "vulnerable_cut_off": round(r["cut"]), "vulnerable_pushed_beyond": round(r["pushed"]), "vulnerable_slowed": round(r["slowed"]), "mean_delay_slowed_min": round(r["delay"] / r["slowed"], 1) if r["slowed"] > 0 else None})
        for code, r in df.groupby("lau_id").sum(numeric_only=True).iterrows():
            if r["cut"] + r["pushed"] + r["slowed"] + r["w"] <= 0:
                continue
            comm_rows.append({"scenario": s["key"], "lau_id": code, "community": cname.get(code, code), "dimos_code": own.get(code, code[:4]), "municipality": name.get(own.get(code, code[:4]), own.get(code, code[:4])), "vulnerable_inside": round(r["w"]), "vulnerable_cut_off": round(r["cut"]), "vulnerable_pushed_beyond": round(r["pushed"]), "vulnerable_slowed": round(r["slowed"])})
    summary = {
        "egsupf_version": __version__,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "minutes": minutes_limit,
        "delay_min": delay_min,
        "study_km": float(cfg.get("study_km", 40)),
        "scenarios": scen_out,
        "municipalities": mun_rows,
    }
    if (work / "sources.json").exists():
        summary["sources"] = json.loads((work / "sources.json").read_text(encoding="utf-8")).get("retrieved", [])
        (out_dir / "sources.json").write_text((work / "sources.json").read_text(encoding="utf-8"), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    with pd.ExcelWriter(out_dir / "egsupf-disaster.xlsx") as xw:
        pd.DataFrame([{k: v for k, v in s.items() if k not in ("verify", "cells")} for s in scen_out]).to_excel(xw, sheet_name="Scenarios", index=False)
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
        "# EGSUPF disaster mode: who loses the road to a hospital when a flood or a wildfire returns",
        "",
        "Generated automatically by the workflow `data`, with the same road network as the rest of EGSUPF.",
        "",
        "## How it is made",
        "",
        f"Floods come from [THRIVE](https://github.com/uomoathens/thrive), which reads the Copernicus EMS activation EMSR692 of Storm Daniel. Wildfires come from the burnt areas mapped by the European Forest Fire Information System (Copernicus EFFIS). For each event every road segment of OpenStreetMap whose middle or ends lie inside the affected area is closed in the routing service (speed 0), except bridges and tunnels, and the closure is checked by routing across closed roads before any result is kept. Hospitals inside the area are taken out. For every inhabited square within {summary['study_km']:.0f} km of the area, the time by road to the nearest open public general hospital is computed with and without the event, never by ferry.",
        "",
        "## Results",
        "",
        f"| Event | Definition | Area (km²) | Roads closed (km) | Hospitals inside | Older people and children inside the area | Cut off from every hospital by road, outside the area | Pushed beyond {m:.0f} minutes | Delayed by {summary['delay_min']:.0f}+ minutes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in summary["scenarios"]:
        lines.append(f"| {s['event']} | {s['name']} | {_fmt(s['area_km2'])} | {_fmt(s['closed_km'])} | {s['hospitals_inside']} | {_fmt(s['vulnerable_inside'])} | {_fmt(s['vulnerable_cut_off'])} | {_fmt(s['vulnerable_pushed_beyond'])} | {_fmt(s['vulnerable_slowed'])} |")
    lines += [
        "",
        "## Limits",
        "",
        "Each event is the one mapped by satellite; a new flood or fire will not follow the same line. Roads are closed inside the mapped area, not where they were damaged, and bridges and tunnels stay open. During a wildfire roads are closed while it burns and reopen after it, so the fire results describe the days of the fire. Times assume free-flowing traffic on the roads that stay open.",
        "",
    ]
    return "\n".join(lines)
