import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from egsupf import __version__
from egsupf.access import grouped_lattice_sum
from egsupf.roads import http_json


def demand_mask(cells: pd.DataFrame, minutes: float) -> np.ndarray:
    drive = cells["drive_min_hospital"].to_numpy(dtype=float) if "drive_min_hospital" in cells else np.full(len(cells), np.inf)
    land = np.isfinite(cells["dist_hospital_km"].fillna(np.inf).to_numpy(dtype=float))
    far = ~np.isfinite(drive) | (drive > minutes) | ~land
    return far & (cells["vulnerable"].to_numpy(dtype=float) > 0)


def candidates(cells: pd.DataFrame, demand: np.ndarray, weight: np.ndarray, min_population: float, proxy_km: float, count: int, block_km: float = 5.0) -> np.ndarray:
    xy = cells[["x", "y"]].to_numpy()
    land = cells["landmass_id"].to_numpy()
    proxy = grouped_lattice_sum(xy, np.where(demand, weight, 0.0), land, proxy_km * 1000.0, 1000.0)
    ok = (cells["population"].to_numpy(dtype=float) >= min_population) & (proxy > 0)
    idx = np.flatnonzero(ok)
    order = idx[np.argsort(-proxy[idx], kind="stable")]
    block = np.floor(xy[order, 0] / (block_km * 1000.0)).astype(np.int64) * 1000003 + np.floor(xy[order, 1] / (block_km * 1000.0)).astype(np.int64)
    _, first = np.unique(block, return_index=True)
    best = order[np.sort(first)]
    return best[:count]


def coverage(cand_ll, dem_ll, cand_xy, dem_xy, cand_land, dem_land, minutes: float, radius_km: float, service: str, group: int = 40, chunk: int = 250, get=http_json):
    covers = [np.zeros(0, dtype=np.int64) for _ in range(len(cand_ll))]
    if len(cand_ll) == 0 or len(dem_ll) == 0:
        return covers
    base = service.rstrip("/")
    order = np.lexsort((np.floor(cand_xy[:, 1] / 50000), np.floor(cand_xy[:, 0] / 50000)))
    limit = minutes * 60.0
    for g in range(0, len(order), group):
        members = order[g:g + group]
        found = {int(c): [] for c in members}
        for land in np.unique(cand_land[members]):
            ms = members[cand_land[members] == land]
            lo = cand_xy[ms].min(axis=0) - radius_km * 1000.0
            hi = cand_xy[ms].max(axis=0) + radius_km * 1000.0
            near = np.flatnonzero((dem_land == land) & (dem_xy[:, 0] >= lo[0]) & (dem_xy[:, 0] <= hi[0]) & (dem_xy[:, 1] >= lo[1]) & (dem_xy[:, 1] <= hi[1]))
            for s in range(0, len(near), chunk):
                part = near[s:s + chunk]
                pts = np.vstack([dem_ll[part], cand_ll[ms]])
                coords = ";".join(f"{x:.6f},{y:.6f}" for x, y in pts)
                k, m = len(part), len(ms)
                url = f"{base}/table/v1/driving/{coords}?sources={';'.join(str(i) for i in range(k))}&destinations={';'.join(str(i) for i in range(k, k + m))}&annotations=duration"
                r = get(url)
                if r.get("code") != "Ok":
                    raise RuntimeError(f"routing service answered {r.get('code')}: {r.get('message')}")
                d = np.array([[np.inf if v is None else float(v) for v in row] for row in r["durations"]], dtype=float)
                hit = d <= limit
                for j, c in enumerate(ms):
                    found[int(c)].append(part[hit[:, j]])
        for c, parts in found.items():
            covers[c] = np.unique(np.concatenate(parts)) if parts else np.zeros(0, dtype=np.int64)
    return covers


def greedy(covers, weight: np.ndarray, units: int) -> list[dict]:
    taken = np.zeros(len(weight), dtype=bool)
    plan = []
    for _ in range(units):
        best, gain = -1, 0.0
        for c, cov in enumerate(covers):
            if len(cov) == 0:
                continue
            g = float(weight[cov][~taken[cov]].sum())
            if g > gain:
                best, gain = c, g
        if best < 0 or gain <= 0:
            break
        new = covers[best][~taken[covers[best]]]
        taken[new] = True
        plan.append({"candidate": best, "new": new, "gain": gain})
    return plan


def _fmt(x, digits=0):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n/a"
    return f"{x:,.{digits}f}"


def report(summary: dict, units: pd.DataFrame) -> str:
    lines = [
        f"# EGSUPF plan: where new health units would bring the most older people and children within {summary['minutes']:.0f} minutes of care",
        "",
        "Generated automatically by `egsupf plan` inside the data step, with the same road network and routing service.",
        "",
        "## The question",
        "",
        f"{_fmt(summary['demand_people'])} residents aged 65+ or under 15 live more than {summary['minutes']:.0f} minutes by road from a public general hospital, or on land without one. If the health system could open a number of new units able to give first care (a health centre with emergency cover, an extended rural surgery or a mobile unit), where should they go so that as many of these people as possible are brought within {summary['minutes']:.0f} minutes?",
        "",
        "## How the places are chosen",
        "",
        f"Candidate places are inhabited squares with at least {summary['min_population']:.0f} residents; in every block of {summary['block_km']:.0f} by {summary['block_km']:.0f} km the one with the most people beyond reach around it is kept, so that candidates cover the whole country, and the {_fmt(summary['candidates'])} best of these are tested. For each candidate the routing service computes the time by road to every square beyond reach within {summary['radius_km']:.0f} km on the same land, and the candidate covers the squares it can reach within {summary['minutes']:.0f} minutes. Units are then added one at a time, each where it brings the most people not yet covered. This greedy method is guaranteed to reach at least 63 % of the best possible total for the same number of units, and in practice comes close to it.",
        "",
        "## The plan",
        "",
        f"With {len(units)} units, {_fmt(summary['reached_people'])} of the {_fmt(summary['demand_people'])} older people and children beyond reach ({summary['reached_share'] * 100:.1f} %) would be within {summary['minutes']:.0f} minutes.",
        "",
        "| Unit | Place | Municipality | Regional unit | People brought within reach | Of whom aged 65+ | Cumulative share |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for _, r in units.iterrows():
        lines.append(f"| {r['unit']} | {r['community']} | {r['municipality']} | {r['region']} | {_fmt(r['people'])} | {_fmt(r['over65'])} | {r['cumulative_share'] * 100:.1f} % |")
    lines += [
        "",
        "## Who is left",
        "",
        f"{_fmt(summary['island_people'])} of the people beyond reach live on islands or peninsulas without a hospital. A unit placed on such land helps only its own residents, so small islands rarely enter the plan; for them the answer is a unit on the island itself, a planned sea or air transfer, or both, and the workbook lists them in the sheet Islands.",
        "",
        "## Limits",
        "",
        "Times are by car in free-flowing traffic on OpenStreetMap roads. A unit gives first care; serious cases still need a hospital, so the plan shortens the time to first care, not to surgery. Staff, buildings and cost are not in the model; the plan shows where a unit would reach most people, and the decision on what to open stays with the health authorities.",
        "",
    ]
    return "\n".join(lines)


def run(results: Path, out_dir: Path, cfg: dict, service: str | None = None, get=http_json) -> dict:
    import geopandas as gpd

    from egsupf.site import clean

    service = service if service is not None else os.environ.get("EGSUPF_OSRM")
    if not service:
        raise RuntimeError("no routing service: the plan needs the road network of the data step")
    results, out_dir = Path(results), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    minutes = float(cfg.get("minutes", 45))
    units_n = int(cfg.get("units", 20))
    min_pop = float(cfg.get("min_population", 20))
    radius_km = float(cfg.get("radius_km", 75))
    proxy_km = float(cfg.get("proxy_km", 30))
    cand_n = int(cfg.get("candidates", 1500))
    cells = gpd.read_file(results / "cells.gpkg", ignore_geometry=True)
    cells["lau_id"] = cells["lau_id"].astype(str)
    cells["dimos_code"] = cells["lau_id"].str[:4]
    comm = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Communities", dtype={"lau_id": str})
    dim = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    cname = dict(zip(comm["lau_id"], comm["lau_name"].map(clean)))
    dname = dict(zip(dim["dimos_code"], dim["largest_community"].map(clean)))

    weight = cells["vulnerable"].to_numpy(dtype=float)
    demand = demand_mask(cells, minutes)
    dem_idx = np.flatnonzero(demand)
    cand_idx = candidates(cells, demand, weight, min_pop, proxy_km, cand_n, float(cfg.get("block_km", 5)))
    ll = gpd.GeoSeries(gpd.points_from_xy(cells["x"], cells["y"]), crs=3035).to_crs(4326)
    lonlat = np.column_stack([ll.x, ll.y])
    xy = cells[["x", "y"]].to_numpy()
    land = cells["landmass_id"].to_numpy()
    print(f"plan: {len(dem_idx)} squares beyond reach, {len(cand_idx)} candidate places", flush=True)
    covers = coverage(lonlat[cand_idx], lonlat[dem_idx], xy[cand_idx], xy[dem_idx], land[cand_idx], land[dem_idx], minutes, radius_km, service, get=get)
    w_dem = weight[dem_idx]
    plan = greedy(covers, w_dem, units_n)
    total = float(w_dem.sum())
    over65 = cells["over65"].to_numpy(dtype=float)[dem_idx]
    under15 = cells["under15"].to_numpy(dtype=float)[dem_idx]
    rows, cum = [], 0.0
    assign = np.zeros(len(dem_idx), dtype=int)
    for u, p in enumerate(plan, start=1):
        i = int(cand_idx[p["candidate"]])
        cum += p["gain"]
        assign[p["new"]] = u
        benefit = pd.Series(w_dem[p["new"]]).groupby(cells["dimos_code"].to_numpy()[dem_idx][p["new"]]).sum().sort_values(ascending=False)
        rows.append({
            "unit": u,
            "cell": i,
            "community": cname.get(cells.at[i, "lau_id"], cells.at[i, "lau_id"]),
            "municipality": dname.get(cells.at[i, "dimos_code"], cells.at[i, "dimos_code"]),
            "dimos_code": cells.at[i, "dimos_code"],
            "region": cells.at[i, "region_name"],
            "x": float(cells.at[i, "x"]),
            "y": float(cells.at[i, "y"]),
            "lon": float(lonlat[i, 0]),
            "lat": float(lonlat[i, 1]),
            "people": float(p["gain"]),
            "over65": float(over65[p["new"]].sum()),
            "under15": float(under15[p["new"]].sum()),
            "squares": int(len(p["new"])),
            "cumulative": cum,
            "cumulative_share": cum / total if total else 0.0,
            "municipalities_helped": ", ".join(f"{dname.get(k, k)} ({v:,.0f})" for k, v in benefit.head(3).items()),
        })
    units = pd.DataFrame(rows)
    island = ~np.isfinite(cells["dist_hospital_km"].fillna(np.inf).to_numpy(dtype=float))[dem_idx]
    isl = pd.DataFrame({"dimos_code": cells["dimos_code"].to_numpy()[dem_idx][island], "people": w_dem[island], "reached": assign[island] > 0})
    islands = isl.groupby("dimos_code").agg(people=("people", "sum"), reached=("reached", "mean")).reset_index().sort_values("people", ascending=False)
    islands["municipality"] = islands["dimos_code"].map(dname)
    summary = {
        "egsupf_version": __version__,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "minutes": minutes,
        "min_population": min_pop,
        "radius_km": radius_km,
        "block_km": float(cfg.get("block_km", 5)),
        "candidates": int(len(cand_idx)),
        "demand_squares": int(len(dem_idx)),
        "demand_people": total,
        "reached_people": cum,
        "reached_share": cum / total if total else 0.0,
        "island_people": float(w_dem[island].sum()),
        "units": rows,
        "curve": [r["cumulative_share"] for r in rows],
        "cells": [[int(dem_idx[k]), int(assign[k])] for k in range(len(dem_idx))],
    }
    with pd.ExcelWriter(out_dir / "egsupf-plan.xlsx") as xw:
        units.to_excel(xw, sheet_name="Plan", index=False)
        islands.to_excel(xw, sheet_name="Islands", index=False)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "report.md").write_text(report(summary, units), encoding="utf-8")
    print(f"plan: {len(rows)} units reach {cum:,.0f} of {total:,.0f} ({summary['reached_share'] * 100:.1f} %)", flush=True)
    return summary
