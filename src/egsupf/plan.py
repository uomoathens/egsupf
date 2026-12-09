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
    far = ~np.isfinite(drive) | (drive > minutes)
    return far & (cells["vulnerable"].to_numpy(dtype=float) > 0)


def candidates(cells: pd.DataFrame, demand: np.ndarray, weight: np.ndarray, min_population: float, proxy_km: float, count: int | None, block_km: float = 5.0) -> np.ndarray:
    xy = cells[["x", "y"]].to_numpy()
    land = cells["landmass_id"].to_numpy()
    proxy = grouped_lattice_sum(xy, np.where(demand, weight, 0.0), land, proxy_km * 1000.0, 1000.0)
    ok = (cells["population"].to_numpy(dtype=float) >= min_population) & (proxy > 0)
    idx = np.flatnonzero(ok)
    order = idx[np.argsort(-proxy[idx], kind="stable")]
    block = np.floor(xy[order, 0] / (block_km * 1000.0)).astype(np.int64) * 1000003 + np.floor(xy[order, 1] / (block_km * 1000.0)).astype(np.int64)
    _, first = np.unique(block, return_index=True)
    best = order[np.sort(first)]
    return best[:count] if count else best


def coverage(cand_ll, dem_ll, cand_xy, dem_xy, cand_land, dem_land, minutes: float, radius_km: float, service: str, group: int = 40, chunk: int = 250, get=http_json, exclude: str | None = None):
    times = coverage_times(cand_ll, dem_ll, cand_xy, dem_xy, cand_land, dem_land, minutes, radius_km, service, group, chunk, get, exclude)
    return [idx for idx, _ in times]


def coverage_times(cand_ll, dem_ll, cand_xy, dem_xy, cand_land, dem_land, minutes: float, radius_km: float, service: str, group: int = 40, chunk: int = 250, get=http_json, exclude: str | None = None):
    empty = (np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.uint8))
    covers = [empty for _ in range(len(cand_ll))]
    if len(cand_ll) == 0 or len(dem_ll) == 0:
        return covers
    base = service.rstrip("/")
    order = np.lexsort((np.floor(cand_xy[:, 1] / 50000), np.floor(cand_xy[:, 0] / 50000)))
    limit = minutes * 60.0
    for g in range(0, len(order), group):
        members = order[g:g + group]
        found = {int(c): [] for c in members}
        for land in ([None] if exclude else np.unique(cand_land[members])):
            ms = members if land is None else members[cand_land[members] == land]
            lo = cand_xy[ms].min(axis=0) - radius_km * 1000.0
            hi = cand_xy[ms].max(axis=0) + radius_km * 1000.0
            same = np.ones(len(dem_xy), dtype=bool) if land is None else dem_land == land
            near = np.flatnonzero(same & (dem_xy[:, 0] >= lo[0]) & (dem_xy[:, 0] <= hi[0]) & (dem_xy[:, 1] >= lo[1]) & (dem_xy[:, 1] <= hi[1]))
            for s in range(0, len(near), chunk):
                part = near[s:s + chunk]
                pts = np.vstack([dem_ll[part], cand_ll[ms]])
                coords = ";".join(f"{x:.6f},{y:.6f}" for x, y in pts)
                k, m = len(part), len(ms)
                url = f"{base}/table/v1/driving/{coords}?sources={';'.join(str(i) for i in range(k))}&destinations={';'.join(str(i) for i in range(k, k + m))}&annotations=duration" + (f"&exclude={exclude}" if exclude else "")
                r = get(url)
                if r.get("code") != "Ok":
                    raise RuntimeError(f"routing service answered {r.get('code')}: {r.get('message')}")
                d = np.array([[np.inf if v is None else float(v) for v in row] for row in r["durations"]], dtype=float)
                hit = d <= limit
                for j, c in enumerate(ms):
                    found[int(c)].append((part[hit[:, j]], np.ceil(d[hit[:, j], j] / 60.0)))
        for c, parts in found.items():
            if parts:
                idx = np.concatenate([a for a, _ in parts]).astype(np.int64)
                mins = np.concatenate([b for _, b in parts])
                srt = np.argsort(idx, kind="stable")
                idx, mins = idx[srt], mins[srt]
                keep = np.ones(len(idx), dtype=bool)
                keep[1:] = idx[1:] != idx[:-1]
                covers[c] = (idx[keep], np.clip(mins[keep], 0, 255).astype(np.uint8))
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
        f"Candidate places are inhabited squares with at least {summary['min_population']:.0f} residents; in every block of {summary['block_km']:.0f} by {summary['block_km']:.0f} km that has people beyond reach within {summary['radius_km']:.0f} km, the square with the most such people around it is kept, so that candidates cover the whole country, and all {_fmt(summary['candidates'])} of them are tested. For each candidate the routing service computes the time by road to every square beyond reach within {summary['radius_km']:.0f} km, never by ferry, and the candidate covers the squares it can reach within {summary['minutes']:.0f} minutes. Units are then added one at a time, each where it brings the most people not yet covered. This greedy method is guaranteed to reach at least 63 % of the best possible total for the same number of units, and in practice comes close to it.",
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
    ]
    fc = summary.get("first_care")
    if fc:
        lines += [
            f"## First care within {fc['minutes']:.0f} minutes",
            "",
            f"The plan above counts only hospitals as care. Version 0.12.0 also plans for first care: a square is already served when a Health Centre or a public general hospital is within {fc['minutes']:.0f} minutes by road, using the Health Centres of the official lists in the regions that passed the check against ELSTAT. In those regions {_fmt(fc['demand_people'])} older people and children live beyond {fc['minutes']:.0f} minutes of first care. With {len(fc['units'])} new units placed the same way, {_fmt(fc['reached_people'])} of them ({fc['reached_share'] * 100:.1f} %) would be brought within reach. The units are in the sheet Plan first care of the workbook.",
            "",
            "| Unit | Place | Municipality | Regional unit | People brought within reach | Cumulative share |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for r in fc["units"]:
            lines.append(f"| {r['unit']} | {r['community']} | {r['municipality']} | {r['region']} | {_fmt(r['people'])} | {r['cumulative_share'] * 100:.1f} % |")
        lines += [""]
    rm = summary.get("remote")
    if rm:
        lines += [
            "## Farthest first",
            "",
            f"The plan above counts every person beyond reach the same, so it favours places where many people live close together. A second plan uses the same candidates and road times but gives each person a weight equal to their present time to a hospital divided by {summary['minutes']:.0f} minutes, capped at {rm['cap_minutes']:.0f} minutes, so that a person two hours away counts as much as {rm['cap_minutes'] / summary['minutes']:.1f} people just beyond {summary['minutes']:.0f} minutes. With {len(rm['units'])} units it brings {_fmt(rm['reached_people'])} older people and children ({rm['reached_share'] * 100:.1f} %) within {summary['minutes']:.0f} minutes. The units are in the sheet Plan farthest first of the workbook.",
            "",
            "| Unit | Place | Municipality | Regional unit | People brought within reach | Cumulative share |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for r in rm["units"]:
            lines.append(f"| {r['unit']} | {r['community']} | {r['municipality']} | {r['region']} | {_fmt(r['people'])} | {r['cumulative_share'] * 100:.1f} % |")
        lines += [""]
    lines += [
        "## Who is left",
        "",
        f"{_fmt(summary['island_people'])} of the people beyond reach live where no road leads to a hospital, mostly on islands. A unit there helps only the people it can reach by road, so small islands rarely enter the plan; for them the answer is a unit on the island itself, a planned sea or air transfer, or both, and the workbook lists them in the sheet Islands.",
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
    cand_n = int(cfg.get("candidates", 0))
    thresholds = sorted(float(t) for t in cfg.get("thresholds", [minutes]))
    if minutes not in thresholds:
        thresholds = sorted(set(thresholds) | {minutes})
    cells = gpd.read_file(results / "cells.gpkg", ignore_geometry=True)
    cells["lau_id"] = cells["lau_id"].astype(str)
    from egsupf.data import dimos_of_cells

    cells["dimos_code"] = dimos_of_cells(cells)
    comm = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Communities", dtype={"lau_id": str})
    dim = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    cname = dict(zip(comm["lau_id"], comm["lau_name"].map(clean)))
    dname = dict(zip(dim["dimos_code"], dim["largest_community"].map(clean)))

    weight = cells["vulnerable"].to_numpy(dtype=float)
    wide = demand_mask(cells, thresholds[0])
    demand = demand_mask(cells, minutes)
    dem_idx = np.flatnonzero(wide)
    in_plan = demand[dem_idx]
    cand_idx = candidates(cells, wide, weight, min_pop, proxy_km, cand_n, float(cfg.get("block_km", 5)))
    ll = gpd.GeoSeries(gpd.points_from_xy(cells["x"], cells["y"]), crs=3035).to_crs(4326)
    lonlat = np.column_stack([ll.x, ll.y])
    xy = cells[["x", "y"]].to_numpy()
    land = cells["landmass_id"].to_numpy()
    print(f"plan: {len(dem_idx)} squares beyond reach, {len(cand_idx)} candidate places", flush=True)
    times = coverage_times(lonlat[cand_idx], lonlat[dem_idx], xy[cand_idx], xy[dem_idx], land[cand_idx], land[dem_idx], thresholds[-1], radius_km, service, get=get, exclude=cfg.get("exclude"))
    covers = [idx[(m <= minutes) & in_plan[idx]] for idx, m in times]
    w_dem = np.where(in_plan, weight[dem_idx], 0.0)
    plan = greedy(covers, w_dem, units_n)
    total = float(w_dem.sum())
    counts = np.array([len(idx) for idx, _ in times], dtype=np.int64)
    np.savez_compressed(
        out_dir / "whatif.npz",
        candidates=cand_idx.astype(np.int32),
        offsets=np.concatenate([[0], np.cumsum(counts)]).astype(np.int64),
        cells=(dem_idx[np.concatenate([idx for idx, _ in times])] if counts.sum() else np.zeros(0, dtype=np.int64)).astype(np.int32),
        minutes=(np.concatenate([m for _, m in times]) if counts.sum() else np.zeros(0, dtype=np.uint8)).astype(np.uint8),
    )
    over65 = cells["over65"].to_numpy(dtype=float)[dem_idx]
    under15 = cells["under15"].to_numpy(dtype=float)[dem_idx]

    def unit_rows(plan, w, total):
        rows, cum = [], 0.0
        assign = np.zeros(len(dem_idx), dtype=int)
        for u, p in enumerate(plan, start=1):
            i = int(cand_idx[p["candidate"]])
            cum += p["gain"]
            assign[p["new"]] = u
            benefit = pd.Series(w[p["new"]]).groupby(cells["dimos_code"].to_numpy()[dem_idx][p["new"]]).sum().sort_values(ascending=False)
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
        return rows, cum, assign

    rows, cum, assign = unit_rows(plan, w_dem, total)
    first_care = None
    if "drive_min_primary" in cells and "primary_checked" in cells and cells["primary_checked"].fillna(False).astype(bool).any():
        pm = float(cfg.get("first_care_minutes", 30))
        prim = cells["drive_min_primary"].astype(float).to_numpy()
        checked = cells["primary_checked"].fillna(False).astype(bool).to_numpy()
        far_p = checked & (~np.isfinite(prim) | (prim > pm)) & (weight > 0) & wide
        in_p = far_p[dem_idx]
        covers_p = [idx[(m <= pm) & in_p[idx]] for idx, m in times]
        w_p = np.where(in_p, weight[dem_idx], 0.0)
        total_p = float(w_p.sum())
        rows_p, cum_p, assign_p = unit_rows(greedy(covers_p, w_p, units_n), w_p, total_p)
        missed = int((checked & (~np.isfinite(prim) | (prim > pm)) & (weight > 0) & ~wide).sum())
        first_care = {
            "minutes": pm,
            "demand_squares": int(in_p.sum()),
            "demand_people": total_p,
            "reached_people": cum_p,
            "reached_share": cum_p / total_p if total_p else 0.0,
            "outside_tested_squares": missed,
            "checked_people": float(weight[checked].sum()),
            "units": rows_p,
            "curve": [r["cumulative_share"] for r in rows_p],
            "cells": [[int(dem_idx[k]), int(assign_p[k])] for k in range(len(dem_idx)) if in_p[k]],
        }
    cap = float(cfg.get("remote_cap_minutes", 120))
    drive_dem = cells["drive_min_hospital"].astype(float).to_numpy()[dem_idx] if "drive_min_hospital" in cells else np.full(len(dem_idx), np.inf)
    far_w = np.where(np.isfinite(drive_dem), np.clip(drive_dem, minutes, cap), cap) / minutes
    plan_r = greedy(covers, w_dem * far_w, units_n)
    for p in plan_r:
        p["gain"] = float(w_dem[p["new"]].sum())
    rows_r, cum_r, assign_r = unit_rows(plan_r, w_dem, total)
    remote = {
        "minutes": minutes,
        "cap_minutes": cap,
        "demand_people": total,
        "island_people": None,
        "reached_people": cum_r,
        "reached_share": cum_r / total if total else 0.0,
        "units": rows_r,
        "curve": [r["cumulative_share"] for r in rows_r],
        "cells": [[int(dem_idx[k]), int(assign_r[k])] for k in range(len(dem_idx)) if in_plan[k]],
    }
    units = pd.DataFrame(rows)
    island = ~np.isfinite(cells["drive_min_hospital"].fillna(np.inf).to_numpy(dtype=float))[dem_idx] & in_plan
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
        "demand_squares": int(in_plan.sum()),
        "whatif": {"file": "whatif.npz", "thresholds": thresholds, "squares": int(len(dem_idx)), "pairs": int(counts.sum()), "candidates": int(len(cand_idx))},
        "demand_people": total,
        "reached_people": cum,
        "reached_share": cum / total if total else 0.0,
        "island_people": float(w_dem[island].sum()),
        "units": rows,
        "curve": [r["cumulative_share"] for r in rows],
        "cells": [[int(dem_idx[k]), int(assign[k])] for k in range(len(dem_idx)) if in_plan[k]],
        "first_care": first_care,
        "remote": remote,
    }
    remote["island_people"] = summary["island_people"]
    with pd.ExcelWriter(out_dir / "egsupf-plan.xlsx") as xw:
        units.to_excel(xw, sheet_name="Plan", index=False)
        islands.to_excel(xw, sheet_name="Islands", index=False)
        if first_care is not None:
            pd.DataFrame(first_care["units"]).to_excel(xw, sheet_name="Plan first care", index=False)
        pd.DataFrame(remote["units"]).to_excel(xw, sheet_name="Plan farthest first", index=False)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "report.md").write_text(report(summary, units), encoding="utf-8")
    print(f"plan: {len(rows)} units reach {cum:,.0f} of {total:,.0f} ({summary['reached_share'] * 100:.1f} %)", flush=True)
    return summary
