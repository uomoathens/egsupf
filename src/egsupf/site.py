import gzip
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

PREFIXES = ("Ψευδοκοινοτητα ", "Ψευδοκοινότητα ", "Κοινότητα ", "Δημοτική Κοινότητα ")


LOOKALIKE = str.maketrans("ABEHIKMNOPTXYZ", "ΑΒΕΗΙΚΜΝΟΡΤΧΥΖ")


def greek_letters(s: str) -> str:
    return " ".join(w.translate(LOOKALIKE) if any("\u0370" <= c <= "\u03ff" for c in w) else w for w in s.split(" "))


def clean(name) -> str:
    s = greek_letters(str(name or "").replace("\u2013", "-").replace("\u2014", "-").replace("¨", "").strip())
    for p in PREFIXES:
        if s.startswith(p):
            return s[len(p):]
    return s


CENSUS = Path("data/reference/MON_PLI_DHM_OIKISN_2021.xlsx")


def census_names():
    from egsupf.vacancies import communities, vocabulary

    if not CENSUS.exists():
        return None
    try:
        comms = communities(CENSUS)
    except Exception:
        return None
    return comms, vocabulary(comms)


def surgery_name(r, rs, census) -> str:
    from egsupf.vacancies import accent, local, vocabulary

    name = clean(str(r.get("name", "")))
    m = re.match(r"^((?:Π\.Π\.Ι\.|Π\.Ι\.)\s*)(.*)$", name)
    head, rest = (m.group(1), m.group(2)) if m else ("", name)
    if not rest or rest != rest.upper():
        return name
    code = "" if pd.isna(r.get("dimos_code")) else str(int(float(r.get("dimos_code")))).zfill(4)
    layers = [census[1]] if census else []
    if census and code:
        layers = local(layers, census[0], code)
    if "dimos_code" in rs and code:
        same = rs[rs["dimos_code"].astype(str).str.replace(".0", "", regex=False).str.zfill(4) == code]
        layers = [vocabulary(pd.DataFrame({"community": same.get("community", pd.Series(dtype=str)).fillna(""), "place": same.get("settlement", pd.Series(dtype=str)).fillna("")}))] + layers
    own = vocabulary(pd.DataFrame({"community": [r.get("community") if pd.notna(r.get("community")) else ""], "place": [r.get("settlement") if pd.notna(r.get("settlement")) else ""]}))
    vocab = [own] + layers
    done = accent(rest, vocab, strict=True)
    return head + done if done else name


def _num(v, digits=1):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(f):
        return None
    return round(f, digits)


def build_data(results: Path) -> dict:
    import geopandas as gpd

    summary = json.loads((results / "summary.json").read_text(encoding="utf-8"))
    sources = json.loads((results / "sources.json").read_text(encoding="utf-8"))
    checks = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Checks")
    dimoi = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    comm = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Communities", dtype={"lau_id": str, "dimos_code": str})
    cells = gpd.read_file(results / "cells.gpkg", ignore_geometry=True)
    cells["lau_id"] = cells["lau_id"].astype(str)
    from egsupf.data import dimos_of_cells

    cells["dimos_code"] = dimos_of_cells(cells)
    has_min = "drive_min_hospital" in cells
    has_pri = "drive_min_primary" in cells and "primary_checked" in cells
    has_care = "drive_min_care" in cells
    xmin, ymax = cells["x"].min(), cells["y"].max()
    ix = np.rint((cells["x"] - xmin) / 1000).astype(int)
    iy = np.rint((ymax - cells["y"]) / 1000).astype(int)
    dcodes = list(dimoi["dimos_code"])
    didx = {c: i for i, c in enumerate(dcodes)}
    ccodes = sorted(cells["lau_id"].unique())
    cidx = {c: i for i, c in enumerate(ccodes)}
    from egsupf import names as _names

    _official = _names.load()
    _muni = dict(zip(dimoi["dimos_code"], dimoi["municipality"].astype(str))) if "municipality" in dimoi else {}

    def cn(lau_name, code):
        n = str(lau_name or "")
        if n.startswith("Ψευδοκοινοτ") and code in _muni:
            m = _official.get(_muni[code].strip(), _muni[code])
            return re.sub(r"^(Δήμος|ΔΗΜΟΣ)\s+", "", m)
        return clean(n)

    cname = {k: cn(n, c) for k, n, c in zip(comm["lau_id"], comm["lau_name"], comm["dimos_code"])}
    no_land = ~np.isfinite(cells["dist_hospital_km"].fillna(np.inf).to_numpy())
    island = ~np.isfinite(cells["drive_min_hospital"].fillna(np.inf).to_numpy()) if has_min else no_land
    rows = []
    for k in range(len(cells)):
        r = cells.iloc[k]
        rows.append([
            int(ix.iloc[k]), int(iy.iloc[k]),
            -1 if island[k] or not has_min else int(round(r["drive_min_hospital"])),
            -1 if no_land[k] else int(round(r["dist_hospital_km"])),
            int(round(r["population"])), int(round(r["vulnerable"])),
            didx.get(r["dimos_code"], -1), cidx[r["lau_id"]],
            (-2 if not bool(r["primary_checked"]) else (-1 if not np.isfinite(r["drive_min_primary"]) else int(np.ceil(r["drive_min_primary"] - 1e-9)))) if has_pri else -2,
            (-1 if not np.isfinite(r["drive_min_care"]) else int(np.ceil(r["drive_min_care"] - 1e-9))) if has_care else -2,
        ])
    fam = summary.get("families", {})
    mins = fam.get("minutes", [])
    kms = fam.get("km", [])
    lead = "minutes" if mins else "km"
    regions_sheet = pd.read_excel(results / "egsupf-data.xlsx", sheet_name=None)
    reg_df = regions_sheet.get("Regions")
    lead_key = (mins or kms)[len(mins or kms) // 2] if (mins or kms) else None
    top_comm = {}
    if lead_key and f"underserved_{lead_key}" in comm:
        cc = comm[comm[f"underserved_{lead_key}"] > 0].sort_values(f"underserved_{lead_key}", ascending=False)
        for code, g in cc.groupby("dimos_code", sort=False):
            top_comm[code] = [[cn(r["lau_name"], code), int(round(r["vulnerable"])), int(round(r[f"underserved_{lead_key}"])), round(float(r[f"share_underserved_{lead_key}"]), 4)] for _, r in g.head(6).iterrows()]
    ype_by_dimos = {}
    if "primary_nearest" in cells.columns and "Health centres" in regions_sheet:
        hc = regions_sheet["Health centres"]
        if "ype" in hc:
            hy = {clean(n): str(y).split(".")[0] for n, y in zip(hc["name"].astype(str), hc["ype"]) if pd.notna(y) and str(y).strip() not in ("", "nan")}
            sp = cells[cells["primary_nearest_kind"].fillna("") == "health centre"]
            yy = sp["primary_nearest"].astype(str).map(lambda n: hy.get(clean(n)))
            w = sp.assign(y=yy).dropna(subset=["y"]).groupby(["dimos_code", "y"])["population"].sum()
            for code, g in w.groupby(level=0):
                g = g.droplevel(0).sort_values(ascending=False)
                tot = g.sum()
                ype_by_dimos[code] = [k for k, v in g.items() if v >= 0.25 * tot][:2]
    if "Regional surgeries" in regions_sheet:
        rs = regions_sheet["Regional surgeries"]
        if {"ype", "dimos_code"} <= set(rs.columns):
            for code, g in rs.dropna(subset=["ype", "dimos_code"]).groupby(rs["dimos_code"].astype(str).str.split(".").str[0].str.zfill(4)):
                if code not in ype_by_dimos:
                    ype_by_dimos[code] = [str(g["ype"].astype(str).str.split(".").str[0].value_counts().index[0])]
    vac_by_dimos, vac_by_centre, vac_meta = vacancies_of(results)
    summer_by_dimos, summer_meta = summer_of(results)
    centres_by_dimos = {}
    if vac_by_centre and "primary_nearest" in cells.columns:
        sp = cells[cells["primary_nearest_kind"].fillna("") == "health centre"]
        w = sp.groupby(["dimos_code", sp["primary_nearest"].astype(str).map(clean)])["population"].sum()
        for code, g in w.groupby(level=0):
            g = g.droplevel(0)
            centres_by_dimos[code] = [n for n, v in g.sort_values(ascending=False).items() if v >= 0.1 * g.sum() and n in vac_by_centre]
    unit_by_dimos = {}
    rem_by_dimos = {}
    ppath0 = results.parent / "plan" / "summary.json"
    if ppath0.exists():
        p0 = json.loads(ppath0.read_text(encoding="utf-8"))
        pairs = pd.DataFrame(p0.get("cells", []), columns=["cell", "unit"])
        pairs = pairs[pairs["unit"] > 0]
        if len(pairs):
            pairs["dimos"] = cells["dimos_code"].to_numpy()[pairs["cell"].to_numpy()]
            pairs["people"] = cells["vulnerable"].to_numpy()[pairs["cell"].to_numpy()]
            for (code, u), v in pairs.groupby(["dimos", "unit"])["people"].sum().items():
                unit_by_dimos.setdefault(code, []).append([int(u), int(round(v))])
        rp = pd.DataFrame((p0.get("remote") or {}).get("cells", []), columns=["cell", "unit"])
        rp = rp[rp["unit"] > 0]
        if len(rp):
            rp["dimos"] = cells["dimos_code"].to_numpy()[rp["cell"].to_numpy()]
            rp["people"] = cells["vulnerable"].to_numpy()[rp["cell"].to_numpy()]
            for (code, u), v in rp.groupby(["dimos", "unit"])["people"].sum().items():
                rem_by_dimos.setdefault(code, []).append([int(u), int(round(v))])
    ds = []
    for _, r in dimoi.iterrows():
        vul = float(r["vulnerable"] or 0)
        noh = float(r["population_no_hospital_on_landmass"] or 0)
        pop = float(r["grid_population"] or 0)
        mainland_min = None
        sel = cells[(cells["dimos_code"] == r["dimos_code"]) & ~island]
        if has_min and len(sel) and sel["population"].sum() > 0:
            ok = np.isfinite(sel["drive_min_hospital"])
            if ok.any():
                mainland_min = _num((sel.loc[ok, "population"] * sel.loc[ok, "drive_min_hospital"]).sum() / sel.loc[ok, "population"].sum())
        near = []
        if "primary_nearest" in cells.columns:
            sp = cells[(cells["dimos_code"] == r["dimos_code"]) & (cells["primary_nearest"].fillna("") != "")]
            if len(sp):
                fin = np.isfinite(sp["drive_min_primary"].astype(float))
                for (nm, kd), g in sp[fin].groupby(["primary_nearest", "primary_nearest_kind"]):
                    w = g["population"].sum()
                    near.append([clean(nm), "h" if kd == "hospital" else "c", int(round(g["vulnerable"].sum())), _num((g["population"] * g["drive_min_primary"]).sum() / w if w else np.nan, 1)])
                near = [n for n in near if n[2] > 0]
                near.sort(key=lambda x: -x[2])
        ds.append({
            "code": r["dimos_code"],
            "name": str(r["municipality"]) if "municipality" in r and pd.notna(r.get("municipality")) else clean(r["largest_community"]),
            "region": str(r["region"]) if "region" in r and pd.notna(r.get("region")) else r["region_name"],
            "ru": str(r["regional_unit"]) if "regional_unit" in r and pd.notna(r.get("regional_unit")) else "",
            "elstat": _num(r.get("elstat_population"), 0),
            "topComm": top_comm.get(r["dimos_code"], []),
            "units": sorted(unit_by_dimos.get(r["dimos_code"], []), key=lambda x: -x[1]),
            "unitsR": sorted(rem_by_dimos.get(r["dimos_code"], []), key=lambda x: -x[1]),
            "communities": int(r["communities"]) if pd.notna(r["communities"]) else 0,
            "pop": int(round(pop)),
            "vul": int(round(vul)),
            "noHosp": int(round(noh)),
            "islandShare": _num(noh / pop if pop else 0, 3),
            "km": _num(r["mean_km_to_hospital"]),
            "min": _num(r.get("mean_minutes_to_hospital")) if "mean_minutes_to_hospital" in r else mainland_min,
            "burnt": _num(r["burnt_share_pct"], 2),
            "flood": int(round(r["flood_exposed_population"] or 0)),
            "share": {s: _num(r[f"share_underserved_{s}"], 4) for s in mins + kms},
            "count": {s: int(round(r[f"underserved_{s}"] or 0)) for s in mins + kms},
            "priority": bool(r[f"robust_priority_{lead}"]) if f"robust_priority_{lead}" in r and pd.notna(r[f"robust_priority_{lead}"]) else False,
            "isl": bool(r["island_no_road"]) if "island_no_road" in r and pd.notna(r.get("island_no_road")) else False,
            "pChecked": bool(r["primary_checked"]) if "primary_checked" in r and pd.notna(r.get("primary_checked")) else False,
            "pMin": _num(r.get("mean_minutes_to_primary_care")) if "mean_minutes_to_primary_care" in r else None,
            "pCount": _num(r.get(f"underserved_primary_{summary.get('primary', {}).get('minutes', 30)}min"), 0) if summary.get("primary", {}).get("used") else None,
            "pNear": near[:6],
            "ype": ype_by_dimos.get(r["dimos_code"], []),
            "vac": vac_by_dimos.get(r["dimos_code"], []),
            "sum": summer_by_dimos.get(r["dimos_code"]),
            "vacC": [vac_by_centre[n] for n in centres_by_dimos.get(r["dimos_code"], [])],
            "cMin": _num(r.get("mean_minutes_to_care")) if has_care and "mean_minutes_to_care" in r else None,
            "cCount": _num(r.get(f"underserved_care_{summary.get('care', {}).get('minutes', 20)}min"), 0) if has_care and summary.get("care", {}).get("used") else None,
            "cShare": _num(r.get(f"share_underserved_care_{summary.get('care', {}).get('minutes', 20)}min"), 4) if has_care and summary.get("care", {}).get("used") else None,
        })
    road = summary.get("roads", {})
    model = None
    mpath = results.parent / "model" / "summary.json"
    if mpath.exists():
        ms = json.loads(mpath.read_text(encoding="utf-8"))
        model = {
            "version": ms.get("egsupf_version"),
            "target": ms.get("target_key"),
            "catchment": ms.get("catchment_km"),
            "features": ms.get("features"),
            "r2net": ms.get("r2_network_pooled"),
            "r2lin": ms.get("r2_linear_pooled"),
            "better": ms.get("regions_network_better"),
            "regions": ms.get("regions"),
            "reach": ms.get("network_choice_reach_ratio"),
            "base": ms.get("shapley_base"),
            "imp": ms.get("mean_abs_shapley"),
            "valid": [{"name": v["region"], "n": v["cells"], "net": v["r2_network"], "lin": v["r2_linear"]} for v in ms.get("validation", [])],
            "sites": [{
                "rank": x["rank"], "community": x["community"], "muni": x["municipality"], "region": x["region"],
                "ix": int(round((x["x"] - xmin) / 1000)), "iy": int(round((ymax - x["y"]) / 1000)),
                "need": x["need_counted"], "expo": x["exposure"], "sc": x["share_counted"], "sp": x["share_predicted"],
                "phi": [x[f"shap_{f}"] for f in ms.get("features", [])],
                "val": [x.get(f"value_{f}") for f in ms.get("features", [])],
            } for x in ms.get("sites", [])],
        }
    plan = None
    ppath = results.parent / "plan" / "summary.json"
    if ppath.exists():
        ps = json.loads(ppath.read_text(encoding="utf-8"))
        official = {d["code"]: d for d in ds}

        def plan_block(src):
            gain = {}
            cp = pd.DataFrame(src.get("cells", []), columns=["cell", "unit"])
            cp = cp[cp["unit"] > 0]
            if len(cp):
                cp["dimos"] = cells["dimos_code"].to_numpy()[cp["cell"].to_numpy()]
                cp["people"] = cells["vulnerable"].to_numpy()[cp["cell"].to_numpy()]
                for u, g in cp.groupby("unit"):
                    top = g.groupby("dimos")["people"].sum().sort_values(ascending=False).head(3)
                    gain[int(u)] = [[official[c]["name"] if c in official else c, int(round(v))] for c, v in top.items()]
            return {
                "minutes": src.get("minutes"),
                "demand": src.get("demand_people"),
                "island": src.get("island_people"),
                "units": [{"u": u["unit"], "community": u["community"], "muni": official[u["dimos_code"]]["name"] if u.get("dimos_code") in official else u["municipality"], "region": official[u["dimos_code"]]["region"] if u.get("dimos_code") in official else u["region"], "people": u["people"], "over65": u["over65"], "under15": u["under15"], "cum": u["cumulative_share"], "helped": gain.get(int(u["unit"]), []), "ix": int(round((u["x"] - xmin) / 1000)), "iy": int(round((ymax - u["y"]) / 1000))} for u in src.get("units", [])],
                "cells": src.get("cells", []),
            }

        plan = plan_block(ps)
        if ps.get("first_care") and ps["first_care"].get("units"):
            plan["fc"] = plan_block(ps["first_care"])
        if ps.get("remote") and ps["remote"].get("units"):
            plan["rem"] = plan_block(ps["remote"])
    if model is not None:
        model["fromPlan"] = bool(plan)
        if plan:
            at = {(u["ix"], u["iy"]): u for u in plan["units"]}
            for x in model["sites"]:
                u = at.get((x["ix"], x["iy"]))
                if u:
                    x["muni"], x["region"] = u["muni"], u["region"]
    regions_list = []
    if reg_df is not None:
        for _, r in reg_df.iterrows():
            regions_list.append({"name": str(r["region"]), "munis": int(r["municipalities"]) if pd.notna(r.get("municipalities")) else None, "elstat": _num(r.get("elstat_population"), 0), "pop": _num(r["grid_population"], 0), "vul": _num(r["vulnerable"], 0), "noHosp": _num(r["population_no_hospital_on_landmass"], 0), "prio": int(r["priority_municipalities"]) if pd.notna(r.get("priority_municipalities")) else 0, "isl": int(r["island_municipalities"]) if pd.notna(r.get("island_municipalities")) else 0, "count": {s: _num(r.get(f"underserved_{s}"), 0) for s in mins + kms}, "share": {s: _num(r.get(f"share_underserved_{s}"), 4) for s in mins + kms}})
    whatif = None
    wpath = results.parent / "plan" / "whatif.npz"
    if plan is not None and has_min and wpath.exists():
        wi = ps.get("whatif", {})
        whatif = {"thr": [int(t) for t in wi.get("thresholds", [])], "n": wi.get("candidates"), "pairs": wi.get("pairs"), "file": "whatif.bin.gz"}
    disaster = None
    dpath = results.parent / "disaster" / "summary.json"
    if dpath.exists() and has_min:
        ds_ = json.loads(dpath.read_text(encoding="utf-8"))
        disaster = {
            "minutes": ds_.get("minutes"),
            "delay": ds_.get("delay_min"),
            "version": ds_.get("egsupf_version"),
            "scenarios": [{k: v for k, v in x.items()} for x in ds_.get("scenarios", []) if "cells" in x],
            "municipalities": [{**m, "municipality": official[m["dimos_code"]]["name"] if plan is not None and m["dimos_code"] in official else m["municipality"]} for m in ds_.get("municipalities", [])] if ppath.exists() else ds_.get("municipalities", []),
        }
    pri = summary.get("primary", {})
    primary_d = None
    if pri.get("used"):
        primary_d = {"minutes": pri.get("minutes"), "found": pri.get("centres_found"), "used": pri.get("centres_used"), "accepted": pri.get("regions_accepted", []), "check": pri.get("check", []), "underserved": pri.get("underserved"), "vulChecked": pri.get("vulnerable_checked"), "source": pri.get("source"), "elstat": pri.get("elstat_source"), "official": pri.get("official_regions", []), "nOfficial": pri.get("centres_official", 0)}
    hs = regions_sheet.get("Hospitals used")
    hosp_pts = [[clean(str(r.get("hospital_name", ""))), round(float(r["lon"]), 5), round(float(r["lat"]), 5)] for _, r in hs.iterrows() if pd.notna(r.get("lon")) and pd.notna(r.get("lat"))] if hs is not None else []
    hcs = regions_sheet.get("Health centres")
    hc_pts = []
    if hcs is not None and len(hcs):
        acc = hcs["accepted"].fillna(False).astype(bool) if "accepted" in hcs else pd.Series(True, index=hcs.index)
        hc_pts = [[clean(str(r.get("name", ""))), round(float(r["lon"]), 5), round(float(r["lat"]), 5)] for _, r in hcs[acc].iterrows() if pd.notna(r.get("lon")) and pd.notna(r.get("lat"))]
    care = summary.get("care", {})
    care_d = None
    pi_pts = []
    if care.get("used") and has_care:
        care_d = {"minutes": care.get("minutes"), "listed": care.get("listed"), "placed": care.get("placed"), "share": care.get("share_placed"), "coverage": care.get("coverage", []), "hc": care.get("health_centres"), "hosp": care.get("hospitals"), "elstat": care.get("elstat_count"), "mListed": care.get("multi_listed"), "mPlaced": care.get("multi_placed"), "mElstat": care.get("multi_elstat"), "source": care.get("source"), "url": care.get("url"), "underserved": care.get("underserved")}
        rs = regions_sheet.get("Regional surgeries")
        census = census_names()
        if rs is not None and len(rs):
            ok = rs["placed"].fillna(False).astype(bool)
            pi_pts = [[surgery_name(r, rs, census), round(float(r["lon"]), 5), round(float(r["lat"]), 5), 1 if str(r.get("kind", "")) == "Π.Π.Ι." else 0] for _, r in rs[ok].iterrows() if pd.notna(r.get("lon")) and pd.notna(r.get("lat"))]
    bpath = results / "boundaries.geojson"
    bounds = None
    bound_source = None
    if bpath.exists():
        bj = json.loads(bpath.read_text(encoding="utf-8"))
        feats = []
        for f in bj.get("features", []):
            pr = f.get("properties", {})
            if pr.get("kind") == "dimos" and pr.get("code") in didx:
                feats.append({"type": "Feature", "properties": {"k": 0, "d": didx[pr["code"]]}, "geometry": f["geometry"]})
            elif pr.get("kind") == "region":
                feats.append({"type": "Feature", "properties": {"k": 1}, "geometry": f["geometry"]})
        bounds = {"type": "FeatureCollection", "features": feats}
        bsrc = bj.get("source")
        if bsrc and bsrc.get("name"):
            bound_source = {"name": bsrc["name"], "url": bsrc.get("url"), "at": bsrc.get("retrieved_at")}
    return {
        "geo": {"x0": float(xmin), "y0": float(ymax), "m": 1000},
        "hosp": hosp_pts,
        "hc": hc_pts,
        "pi": pi_pts,
        "care": care_d,
        "bounds": bool(bounds),
        "_bounds": bounds,
        "primary": primary_d,
        "disaster": disaster,
        "whatif": whatif,
        "regions": regions_list if summary.get("admin", {}).get("used") else [],
        "plan": plan,
        "vacancies": vac_meta,
        "summer": summer_meta,
        "model": model,
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "version": summary.get("egsupf_version"),
        "grid": summary.get("grid_label"),
        "cellsN": summary.get("cells"),
        "dimoiN": summary.get("dimoi"),
        "communitiesN": summary.get("communities"),
        "hospitals": summary.get("hospitals_used"),
        "hospitalDate": ", ".join(summary.get("hospital_reference_dates", [])),
        "road": {"used": bool(road.get("used")), "file": road.get("file"), "routed": road.get("cells_routed")},
        "lead": lead,
        "mins": mins,
        "kms": kms,
        "vulTotal": summary.get("vulnerable_total"),
        "under": summary.get("underserved"),
        "underShare": summary.get("underserved_share"),
        "noHosp": summary.get("no_hospital_on_landmass"),
        "wildfireYears": summary.get("wildfire_years", []),
        "checks": [{"name": c["check"], "got": int(c["egsupf"]), "official": int(c["official"]), "diff": float(c["relative_difference"]), "tol": float(c["tolerance"]), "ok": bool(c["within_tolerance"]), "source": c["source"]} for _, c in checks.iterrows()],
        "sources": source_list([{"name": s["name"], "url": s["url"], "at": s.get("retrieved_at")} for s in sources.get("retrieved", [])] + ([{"name": s["name"], "url": s["url"], "at": s.get("retrieved_at")} for s in ds_.get("sources", []) if s.get("key") in ("flood", "effis")] if disaster else []) + ([bound_source] if bound_source else []), summer_meta, vac_meta),
        "dimoi": ds,
        "communities": [cname.get(c, c) for c in ccodes],
        "cells": rows,
        "nx": int(ix.max()) + 1,
        "ny": int(iy.max()) + 1,
    }


def whatif_bytes(results: Path) -> bytes | None:
    import geopandas as gpd

    from egsupf.plan import demand_mask

    results = Path(results)
    ppath = results.parent / "plan" / "summary.json"
    wpath = results.parent / "plan" / "whatif.npz"
    if not ppath.exists() or not wpath.exists():
        return None
    cells = gpd.read_file(results / "cells.gpkg", ignore_geometry=True)
    if "drive_min_hospital" not in cells:
        return None
    thresholds = json.loads(ppath.read_text(encoding="utf-8")).get("whatif", {}).get("thresholds", [])
    beyond = np.zeros(len(cells), dtype=np.uint8)
    for k, t in enumerate(thresholds):
        beyond |= (demand_mask(cells, float(t)).astype(np.uint8) << k)
    w = np.load(wpath)
    cand = w["candidates"].astype("<u4")
    off = w["offsets"].astype("<u4")
    if len(cells) >= 65536:
        raise ValueError("the what-if file stores squares as 16-bit numbers and supports at most 65,535 squares")
    cell = w["cells"].astype("<u2")
    mins = w["minutes"].astype(np.uint8)
    head = np.array([len(cand), len(cell), len(cells), len(thresholds)], dtype="<u4")
    return gzip.compress(head.tobytes() + cand.tobytes() + off.tobytes() + cell.tobytes() + mins.tobytes() + beyond.tobytes(), 9, mtime=0)


def render(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return TEMPLATE.replace("__DATA__", payload)


def vacancies_of(results: Path) -> tuple[dict, dict, dict | None]:
    found = [p for p in (Path(results).parent.parent / "data" / "vacancies" / "posts.xlsx", Path("data") / "vacancies" / "posts.xlsx") if p.exists()]
    if not found:
        return {}, {}, None
    book = pd.read_excel(found[0], sheet_name=None, dtype=str)
    cur = book.get("current")
    if cur is None or cur.empty:
        return {}, {}, None
    cur = cur.fillna("")
    calls = {}
    for (y, a, d), _ in cur.groupby(["ype", "call_ada", "call_date"]):
        calls[str(y)] = [a, d]
    cur["n"] = pd.to_numeric(cur["posts"], errors="coerce").fillna(1).astype(int) if "posts" in cur.columns else 1
    def rows(g):
        now = int(g.loc[g["status"] == "κενή", "n"].sum())
        soon = g[g["status"] == "κενούμενη"]
        return now, int(soon["n"].sum()), (soon["date_in_call"].min() if len(soon) else "")
    by_dimos = {}
    own = cur["kind"].isin(["Π.Ι.", "Π.Π.Ι.", "Γ.Ν.-Κ.Υ."]) | ((cur["kind"] == "Κ.Υ.") & (cur["matched"] == ""))
    surg = cur[own & (cur["dimos_code"] != "") & (cur["ambiguous"] == "")]
    for (code, lab, comm, y, ada), g in surg.groupby(["dimos_code", "label", "community", "ype", "call_ada"]):
        now, soon, when = rows(g)
        by_dimos.setdefault(str(code).split(".")[0].zfill(4), []).append([lab, comm, now, soon, when, ada, str(y)])
    for v in by_dimos.values():
        v.sort(key=lambda x: (-x[2], -x[3], x[0]))
    by_centre = {}
    cen = cur[cur["kind"].isin(["Κ.Υ.", "Γ.Ν.-Κ.Υ."]) & (cur["matched"] != "")]
    for (name, y, ada), g in cen.groupby(["matched", "ype", "call_ada"]):
        now, soon, when = rows(g)
        by_centre[clean(name)] = [name, now, soon, when, ada, str(y)]
    as_of = ""
    src = book.get("source")
    if src is not None and len(src):
        hit = src[src["field"] == "as_of"]
        as_of = str(hit["value"].iloc[0]) if len(hit) else ""
    return by_dimos, by_centre, {"calls": calls, "asOf": as_of}


SOURCE_EL = {
    "Eurostat GISCO Local Administrative Units": "Eurostat GISCO, Τοπικές Διοικητικές Μονάδες 2021 (Δήμοι Καλλικράτη και Κλεισθένη)",
    "Eurostat GISCO NUTS 2021": "Eurostat GISCO, NUTS 2021, επίπεδο 3 (Περιφερειακές Ενότητες)",
    "Eurostat census grid 2021": "Eurostat, πλέγμα απογραφής 2021 (1 km), με βάση την απογραφή 2021 της ΕΛΣΤΑΤ",
    "ELSTAT, digital cartographic data": "ΕΛΣΤΑΤ, ψηφιακά χαρτογραφικά δεδομένα, όρια των Δήμων Καλλικράτη για την Απογραφή 2021, από τους χάρτες 1:50.000 της Γεωγραφικής Υπηρεσίας Στρατού",
    "Eurostat GISCO healthcare services": "Eurostat GISCO, υπηρεσίες υγείας, έκδοση 2023 (νοσοκομεία που δήλωσε η Ελλάδα)",
    "Eurostat GISCO education services": "Eurostat GISCO, υπηρεσίες εκπαίδευσης 2023 (σχολεία που δήλωσε το Υπουργείο Παιδείας)",
    "OpenStreetMap road network": "Οδικό δίκτυο της Ελλάδας από το OpenStreetMap, © OpenStreetMap contributors, ODbL 1.0 (απόσπασμα Geofabrik), διαδρομές με αυτοκίνητο μέσω OSRM",
    "Official lists of health centres": "Επίσημοι κατάλογοι Κέντρων Υγείας των επτά Υγειονομικών Περιφερειών του Υπουργείου Υγείας",
    "Ministry of Health, public primary health care units": "Υπουργείο Υγείας, δημόσιες μονάδες πρωτοβάθμιας φροντίδας: Περιφερειακά Ιατρεία (κατάλογος της 11ης Μαΐου 2022) και Πολυδύναμα Περιφερειακά Ιατρεία των επίσημων καταλόγων της 2ης και της 5ης ΥΠΕ, αντιστοιχισμένα με τους οικισμούς και τις κοινότητες της απογραφής 2021 της ΕΛΣΤΑΤ",
    "THRIVE results (uomoathens/thrive), Phase 3": "Αποτελέσματα του THRIVE (uomoathens/thrive), Φάση 3, πυρκαγιές",
    "THRIVE results (uomoathens/thrive), Phase 1": "Αποτελέσματα του THRIVE (uomoathens/thrive), Φάση 1, τετράγωνα της κακοκαιρίας Daniel",
    "ELSTAT, 2021 Population and Housing Census": "ΕΛΣΤΑΤ, Απογραφή Πληθυσμού και Κατοικιών 2021, μόνιμος πληθυσμός κατά οικισμό (επίσημα ονόματα και κωδικοί Περιφερειών, Περιφερειακών Ενοτήτων και Δήμων)",
    "THRIVE Phase 1, flood extent": "THRIVE Φάση 1, έκταση της πλημμύρας της κακοκαιρίας Daniel από το Copernicus EMS EMSR692",
    "Copernicus EFFIS burnt areas": "Copernicus EFFIS, καμένες εκτάσεις (Ευρωπαϊκό Σύστημα Πληροφοριών για τις Δασικές Πυρκαγιές)",
}


def source_list(items: list, summer_meta: dict | None, vac_meta: dict | None) -> list:
    out, seen = [], set()
    for s in items:
        if s["name"] in seen:
            continue
        seen.add(s["name"])
        el = next((v for k, v in SOURCE_EL.items() if s["name"].startswith(k)), None)
        out.append({**s, "nameEl": el} if el else s)
    if vac_meta:
        out.append({"name": "Diavgeia, calls and results of the Health Regions for personal doctors of regional surgeries and Health Centres", "nameEl": "Διαύγεια, προσκλήσεις και αποτελέσματα των Υγειονομικών Περιφερειών για προσωπικούς ιατρούς σε Περιφερειακά Ιατρεία και Κέντρα Υγείας", "url": "https://diavgeia.gov.gr", "at": vac_meta.get("asOf") or None})
    if summer_meta:
        y = summer_meta.get("year", "")
        out.append({"name": f"ELSTAT, survey STO12, arrivals and nights in hotels, rented rooms and campsites, tables 15, 04 and 13, year {y}", "nameEl": f"ΕΛΣΤΑΤ, έρευνα STO12, αφίξεις και διανυκτερεύσεις σε ξενοδοχεία, ενοικιαζόμενα καταλύματα και κάμπινγκ, πίνακες 15, 04 και 13, έτος {y}", "url": f"https://www.statistics.gr/el/statistics/-/publication/STO12/{y}", "at": None})
    return out


def summer_of(results: Path) -> tuple[dict, dict | None]:
    found = [p for p in (Path(results).parent.parent / "data" / "summer" / "summer.xlsx", Path("data") / "summer" / "summer.xlsx") if p.exists()]
    if not found:
        return {}, None
    t = pd.read_excel(found[0], sheet_name="municipalities", dtype=str).fillna("")
    if t.empty:
        return {}, None
    t["code"] = t["dimos_code"].str.split(".").str[0].str.zfill(4)
    out = {}
    for _, g in t.groupby(["published_as", "regional_unit"]):
        codes = list(g["code"])
        r = g.iloc[0]
        v, res = float(r["visitors_per_night_july_august"]), float(r["residents_2021"])
        for c in codes:
            out[c] = [int(round(v)), round(100 * v / res, 1) if res else None, [x for x in codes if x != c]]
    return out, {"year": str(t["year"].iloc[0]).split(".")[0]}


def write(results: Path, out: Path) -> Path:
    from egsupf import names

    data = names.apply(build_data(Path(results)), names.load())
    bounds = data.pop("_bounds", None)
    html = render(data)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    blob = whatif_bytes(Path(results)) if data.get("whatif") else None
    btarget = out.parent / "boundaries.json"
    if bounds:
        btarget.write_text(json.dumps(bounds, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    elif btarget.exists():
        btarget.unlink()
    target = out.parent / "whatif.bin.gz"
    if blob:
        target.write_bytes(blob)
    elif target.exists():
        target.unlink()
    return out


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EGSUPF: who lives far from a hospital in Greece</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.1/dist/maplibre-gl.css" integrity="sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK" crossorigin="anonymous">
<script src="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.1/dist/maplibre-gl.js" integrity="sha384-nXMl9YiLoSG5KBPTFgvxVuIqQQcqIvo0bFrvoEaGJC6r7IibIzF1S36Zbf/sKBtL" crossorigin="anonymous"></script>
<style>
.viz-root{color-scheme:light;--surface-0:#f4f3f0;--surface-1:#ffffff;--border:#e4e3df;--text-primary:#191919;--text-secondary:#52514e;--text-muted:#7a7973;--grid:#ebeae6;--s1:#257de0;--s2:#f47230;--none:#d9d8d3;--q1:#84b9f3;--q2:#519ced;--q3:#257de0;--q4:#1b64be;--q5:#0f4a96;--q6:#0e3d7e}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-0:#121211;--surface-1:#191919;--border:#33332f;--text-primary:#efefef;--text-secondary:#c3c2b7;--text-muted:#94938a;--grid:#2a2a27;--s1:#338ced;--s2:#e76624;--none:#3a3a37;--q1:#1757ac;--q2:#2370cd;--q3:#338ced;--q4:#519ced;--q5:#84b9f3;--q6:#b6d5f8}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-0:#121211;--surface-1:#191919;--border:#33332f;--text-primary:#efefef;--text-secondary:#c3c2b7;--text-muted:#94938a;--grid:#2a2a27;--s1:#338ced;--s2:#e76624;--none:#3a3a37;--q1:#1757ac;--q2:#2370cd;--q3:#338ced;--q4:#519ced;--q5:#84b9f3;--q6:#b6d5f8}
*{box-sizing:border-box}
body{margin:0}
.viz-root{background:var(--surface-0);color:var(--text-primary);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;min-height:100vh}
.wrap{max-width:1080px;margin:0 auto;padding:32px 20px 64px}
header h1{font-size:28px;line-height:1.2;margin:0 0 8px;letter-spacing:-.01em}
header p{margin:0;color:var(--text-secondary);max-width:780px}
.meta{font-size:13px;color:var(--text-muted);margin-top:10px}
.top{display:flex;justify-content:flex-end;gap:14px;font-size:13px;margin-bottom:10px}
.top label{display:flex;gap:6px;align-items:center;color:var(--text-secondary)}
.paid{margin:1.6rem 0 0;padding:1rem 1.2rem;border:1px solid var(--border);border-radius:10px}.paid ul{margin:.4rem 0 .8rem;padding-left:1.2rem}.paid li{margin:.2rem 0}.paidbtn{display:inline-block;padding:.55rem 1rem;border-radius:8px;background:#2f6f86;color:#fff!important;text-decoration:none;font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:24px 0}
.tile{background:var(--surface-1);border:1px solid var(--border);border-radius:12px;padding:16px}
.tile .label{font-size:13px;color:var(--text-secondary)}
.tile .value{font-size:30px;font-weight:600;margin:4px 0 2px;letter-spacing:-.01em}
.tile .sub{font-size:13px;color:var(--text-muted)}
.prop td{vertical-align:top;width:50%}
.prop .small{font-size:12px;color:var(--text-muted)}
section{background:var(--surface-1);border:1px solid var(--border);border-radius:12px;padding:20px;margin:16px 0}
section h2{font-size:19px;margin:0 0 4px}
section .lead{color:var(--text-secondary);margin:0 0 14px;max-width:820px}
.controls{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:0 0 12px}
.controls label{font-size:13px;color:var(--text-secondary);display:flex;gap:8px;align-items:center}
select{font:inherit;font-size:14px;padding:6px 10px;border-radius:8px;border:1px solid var(--border);background:var(--surface-0);color:var(--text-primary)}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;color:var(--text-secondary);margin:4px 0 10px}
.legend span{display:inline-flex;align-items:center;gap:6px}
.sq{width:12px;height:12px;border-radius:3px;display:inline-block}
.dot{width:10px;height:10px;border-radius:50%;display:inline-block}
.chart{position:relative;width:100%}
.find{margin:0 0 18px}
.plain{font-size:17px;line-height:1.6;margin:4px 0 14px;max-width:880px}
.findL{display:block;font-weight:600;font-size:18px;margin:0 0 8px}
.findBox{position:relative;max-width:620px}
#q{width:100%;font:inherit;font-size:17px;padding:13px 16px;border-radius:10px;border:1px solid var(--border);background:var(--surface-0);color:var(--text-primary);outline:none}
#q:focus{border-color:var(--s1);box-shadow:0 0 0 3px color-mix(in srgb,var(--s1) 25%,transparent)}
.qList{position:absolute;left:0;right:0;top:100%;margin-top:4px;background:var(--surface-1);border:1px solid var(--border);border-radius:10px;box-shadow:0 10px 28px rgba(0,0,0,.18);z-index:30;display:none;max-height:360px;overflow:auto}
.qList.on{display:block}
.qi{padding:10px 16px;cursor:pointer;display:flex;justify-content:space-between;align-items:baseline;gap:14px}
.qi small{color:var(--text-muted);text-align:right}
.qi.act,.qi[data-i]:hover{background:var(--surface-0)}
.qi.none{cursor:default;color:var(--text-muted)}
.gl{display:none;height:620px;border-radius:8px;overflow:hidden;background:var(--surface-1)}
.gl-on .gl{display:block}
.gl-on>canvas{display:none}
.chart:fullscreen{background:var(--surface-0)}
.chart:fullscreen .gl{height:100vh;border-radius:0}
#map:fullscreen{background:var(--surface-0)}
#map:fullscreen .gl{height:100vh;border-radius:0}
@media (max-width:640px){.gl{height:460px}}
select{max-width:100%}
.src a,.note a,section p a{overflow-wrap:anywhere}
@media (max-width:700px){section table{display:block;overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}.controls label{flex-wrap:wrap;max-width:100%}.controls label select{flex:1 1 100%;min-width:0}section{padding:16px 14px}}
.maplibregl-ctrl-attrib{font-size:11px}
.chart svg{display:block;width:100%;height:auto;overflow:visible}
canvas{display:block;width:100%;height:auto;border-radius:8px}
.tip{position:absolute;left:0;top:0;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:8px;padding:8px 10px;font-size:13px;box-shadow:0 4px 14px rgba(0,0,0,.14);visibility:hidden;min-width:180px;z-index:5;will-change:transform}
.tip.on{visibility:visible}
#cvh{position:absolute;left:0;top:0;pointer-events:none}
.chart svg,canvas{user-select:none;-webkit-user-select:none}
.tip b{display:block;margin-bottom:4px}
.tip .row{display:flex;justify-content:space-between;gap:14px;color:var(--text-secondary)}
.verdict{border-left:4px solid var(--s1);padding:8px 12px;background:var(--surface-0);border-radius:0 8px 8px 0;margin:10px 0 0}
details{margin-top:10px}
summary{cursor:pointer;color:var(--text-secondary);font-size:13px}
table{border-collapse:collapse;width:100%;font-size:13px;margin-top:8px}
th,td{text-align:right;padding:5px 8px;border-bottom:1px solid var(--border)}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){text-align:left}
#areaBody .num th:nth-child(2),#areaBody .num td:nth-child(2){text-align:right}
#wiTable th:nth-child(3),#wiTable td:nth-child(3){text-align:left}
th{color:var(--text-secondary);font-weight:600}
a{color:var(--s1)}
ul.src{padding-left:18px;margin:6px 0}
ul.src li{margin:4px 0;color:var(--text-secondary)}
.note{font-size:13px;color:var(--text-muted);margin-top:8px}
footer{font-size:13px;color:var(--text-muted);margin-top:24px}
.h3{font-size:15px;margin:18px 0 4px}
.axis text{fill:var(--text-muted);font-size:11px}
.axis line,.axis path{stroke:var(--grid)}
.lbl{fill:var(--text-primary);font-size:12px}
.lbl2{fill:var(--text-secondary);font-size:12px}
.letter{display:block;width:100%;max-width:880px;box-sizing:border-box;font:inherit;font-size:15px;line-height:1.55;padding:12px 14px;border:1px solid var(--border);border-radius:8px;background:var(--surface-0);color:var(--text-primary);resize:vertical}
.letbar{margin-top:8px}
.letbar .dosbtn:first-child{margin-left:0}
.dosbtn{margin-left:8px;padding:6px 12px;border-radius:8px;border:1px solid var(--s1);background:var(--s1);color:#fff;font-weight:600;cursor:pointer}
#dossier{display:none}
@media print{
@page{size:A4;margin:14mm}
.viz-root{display:none!important}
#dossier{display:block!important;color:#191919;font:10.5pt/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#fff}
#dossier h1{font-size:17pt;margin:0 0 2mm}
#dossier h2{font-size:12pt;margin:6mm 0 2mm;break-after:avoid}
#dossier .sub{color:#52514e;margin:0 0 4mm}
#dossier .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(30mm,1fr));gap:3mm;margin:3mm 0}
#dossier .kpi{border:1px solid #e4e3df;border-radius:3mm;padding:2.5mm 3mm}
#dossier .kpi b{display:block;font-size:15pt;margin-top:1mm}
#dossier .kpi span{color:#52514e;font-size:8.5pt}
#dossier table{border-collapse:collapse;width:100%;font-size:9pt;margin-top:1mm;break-inside:auto}
#dossier tr{break-inside:avoid}
#dossier th,#dossier td{text-align:right;padding:1.2mm 2mm;border-bottom:1px solid #e4e3df}
#dossier th:first-child,#dossier td:first-child{text-align:left}#dossier table.prop td,#dossier table.prop th{text-align:left;vertical-align:top;width:50%}
#dossier th{color:#52514e}
#dossier .lead{border-left:3px solid #257de0;padding:2mm 3mm;background:#f4f3f0;margin:3mm 0}
#dossier img{display:block;width:100%;max-height:88mm;object-fit:contain;border:1px solid #e4e3df;border-radius:3mm;margin-top:2mm;break-inside:avoid}
#dossier .fig{break-inside:avoid}
#dossier .leg{font-size:8.5pt;color:#52514e;margin-top:1mm}
#dossier .leg i{display:inline-block;width:3mm;height:3mm;margin:0 1mm 0 3mm;vertical-align:-.3mm}
#dossier .letterp{font-size:11pt;line-height:1.55;margin:2mm 0}
#dossier .pb{break-after:page}
#dossier .small{font-size:8.5pt;color:#7a7973}
#dossier .page{break-before:page}
}
</style>
</head>
<body>
<div class="viz-root">
<div class="wrap">
<div class="top">
<label><span data-t="lang"></span> <select id="lang"><option value="en">English</option><option value="el">Ελληνικά</option></select></label>
<label><span data-t="theme"></span> <select id="theme"><option value="" data-t="system"></option><option value="light" data-t="light"></option><option value="dark" data-t="dark"></option></select></label>
</div>
<header>
<h1 data-t="title"></h1>
<p data-t="intro"></p>
<div class="meta" id="meta"></div>
</header>
<div class="tiles" id="tiles"></div>
<section id="secArea">
<div class="find"><label for="q" class="findL" data-t="findL"></label><div class="findBox"><input id="q" type="search" autocomplete="off" spellcheck="false" aria-autocomplete="list" aria-controls="qList"><div id="qList" class="qList" role="listbox"></div></div></div>
<h2 data-t="areaH"></h2>
<p class="lead" data-t="areaL"></p>
<div class="controls">
<label><span data-t="regionL"></span> <select id="regSel"></select></label>
<label><span data-t="muniL"></span> <select id="muniSel"></select></label>
<span id="dl"></span>
</div>
<div id="areaPlain"></div>
<div class="tiles" id="areaTiles" style="margin:10px 0"></div>
<div id="areaBody"></div>
</section>
<section id="secMap">
<h2 data-t="mapH"></h2>
<p class="lead" data-t="mapL"></p>
<div class="controls">
<label><span data-t="view"></span> <select id="view"></select></label>
</div>
<div class="legend" id="mapLegend"></div>
<div class="chart" id="map"><div id="gl" class="gl"></div><canvas id="cv"></canvas><canvas id="cvh"></canvas><div class="tip" id="mapTip"></div></div>
<p class="note" data-t="mapN"></p>
</section>
<section id="secPlan">
<h2 data-t="planH"></h2>
<p class="lead" data-t="planL"></p>
<div class="controls"><label id="planModeL"><span data-t="modeL"></span> <select id="planMode"></select></label><label><span data-t="unitsL"></span> <input type="range" id="kSel" min="1" max="20" value="10" style="width:220px"> <b id="kVal"></b></label></div>
<div class="tiles" id="planTiles" style="margin:10px 0"></div>
<div class="legend" id="planLegend"></div>
<div class="chart" id="pmap"><div id="pgl" class="gl"></div><canvas id="pcv"></canvas><canvas id="pcvh" style="position:absolute;left:0;top:0;pointer-events:none"></canvas><div class="tip" id="pmapTip"></div></div>
<h3 class="h3" data-t="curveH"></h3>
<div class="chart" id="curve"><div class="tip" id="curveTip"></div></div>
<details open><summary data-t="asTable"></summary><div id="planTable"></div></details>
<p class="note" data-t="planN"></p>
</section>
<section id="secWhat">
<h2 data-t="wiH"></h2>
<p class="lead" data-t="wiL"></p>
<div class="controls">
<label id="wiModeL"><span data-t="modeL"></span> <select id="wiMode"></select></label>
<label><span data-t="wiThrL"></span> <select id="wiThr"></select></label>
<label><input type="checkbox" id="wiHeat" checked> <span data-t="wiHeatL"></span></label>
<button type="button" id="wiClear" data-t="wiClear"></button>
</div>
<div class="tiles" id="wiTiles" style="margin:10px 0"></div>
<div class="legend" id="wiLegend"></div>
<div class="chart" id="wmap"><div id="wgl" class="gl"></div><canvas id="wcv" style="cursor:crosshair"></canvas><div class="tip" id="wmapTip"></div></div>
<p class="note" id="wiMsg"></p>
<div id="wiList"></div>
<p class="note" data-t="wiN"></p>
</section>
<section id="secDis">
<h2 data-t="dzH"></h2>
<p class="lead" data-t="dzL"></p>
<div class="controls"><label><span data-t="dzSelL"></span> <select id="dzSel"></select></label></div>
<div class="tiles" id="dzTiles" style="margin:10px 0"></div>
<p class="note" id="dzFacts"></p>
<div class="legend" id="dzLegend"></div>
<div class="chart" id="dmap"><div id="dgl" class="gl"></div><canvas id="dcv"></canvas><div class="tip" id="dmapTip"></div></div>
<h3 class="h3" data-t="dzTblH"></h3>
<div id="dzTable"></div>
<p class="note" data-t="dzN"></p>
</section>
<section>
<h2 data-t="barH"></h2>
<p class="lead" data-t="barL"></p>
<div class="controls"><label><span data-t="threshold"></span> <select id="thr"></select></label></div>
<div class="legend" id="barLegend"></div>
<div class="chart" id="bars"><div class="tip" id="barTip"></div></div>
<details><summary data-t="asTable"></summary><div id="barTable"></div></details>
</section>
<section>
<h2 data-t="hazH"></h2>
<p class="lead" data-t="hazL"></p>
<div class="controls"><label><span data-t="hazard"></span> <select id="haz"></select></label></div>
<div class="legend" id="hazLegend"></div>
<div class="chart" id="hz"><div class="tip" id="hzTip"></div></div>
</section>
<section>
<h2 data-t="sctH"></h2>
<p class="lead" data-t="sctL"></p>
<div class="legend" id="sctLegend"></div>
<div class="chart" id="sct"><div class="tip" id="sctTip"></div></div>
</section>
<section id="secPri">
<h2 data-t="prH"></h2>
<p class="lead" data-t="prL"></p>
<div class="tiles" id="prTiles" style="margin:10px 0"></div>
<div id="prTable"></div>
<p class="note" data-t="prN"></p>
</section>
<section id="secCare">
<h2 data-t="careH"></h2>
<p class="lead" data-t="careL"></p>
<div class="tiles" id="careTiles" style="margin:10px 0"></div>
<div id="careTable"></div>
<p class="note" data-t="careN"></p>
</section>
<section>
<h2 data-t="checkH"></h2>
<p class="lead" data-t="checkL"></p>
<div id="checks"></div>
</section>
<section id="secModel">
<h2 data-t="modelH"></h2>
<p class="lead" data-t="modelL"></p>
<div class="verdict" id="modelVerdict"></div>
<h3 class="h3" data-t="validH"></h3>
<div class="legend" id="validLegend"></div>
<div class="chart" id="valid"><div class="tip" id="validTip"></div></div>
<h3 class="h3" data-t="impH"></h3>
<div class="chart" id="imp"><div class="tip" id="impTip"></div></div>
<h3 class="h3" data-t="sitesH"></h3>
<p class="lead" data-t="sitesL"></p>
<div class="controls"><label><span data-t="site"></span> <select id="siteSel"></select></label></div>
<div class="tiles" id="siteTiles" style="margin:10px 0"></div>
<div class="legend" id="phiLegend"></div>
<div class="chart" id="phi"><div class="tip" id="phiTip"></div></div>
<details><summary data-t="asTable"></summary><div id="sitesTable"></div></details>
</section>
<section>
<h2 data-t="methH"></h2>
<p class="lead" data-t="methL"></p>
<p class="lead" data-t="limits"></p>
<h2 data-t="srcH" style="margin-top:14px"></h2>
<ul class="src" id="sources"></ul>
</section>
<footer><span data-t="foot"></span> <a href="https://github.com/uomoathens/egsupf">github.com/uomoathens/egsupf</a> · <a href="https://uomoathens.github.io/thrive/">THRIVE</a> · <a href="https://uomoathens.github.io/buaro/">BUARO</a> · <a href="https://www.thriveresilience.eu/">thriveresilience.eu</a></footer>
</div>
</div>
<script>
const D=__DATA__;
const T={
en:{lang:"Language",theme:"Theme",system:"System",light:"Light",dark:"Dark",
title:"Who lives far from a hospital in Greece?",
intro:"EGSUPF turns the Equity-Aware Graph Spatio-Demographic Urban Planning Framework of the book City of the Future: Data-Driven Urban Design and AI Innovation (D. Sargiotis, Springer, forthcoming) into software that runs on official data for every inhabited square kilometre of Greece. It is a companion of <a href='https://uomoathens.github.io/thrive/'>THRIVE</a>, whose results on wildfires and floods it reads, and of <a href='https://uomoathens.github.io/buaro/'>BUARO</a>, which studies heat in Attica.",
meta:(d)=>`Results of EGSUPF ${d.version}, rebuilt ${when(d.generated)}. Census grid ${d.grid}; ${fmt(d.cellsN)} cells of 1 km; ${fmt(d.dimoiN)} municipalities; ${fmt(d.hospitals)} public general hospitals (reference date ${d.hospitalDate}).`,
t1:(x)=>`Older people and children more than ${x} from a hospital`,t1s:(s)=>`${pct(s)} of all residents aged 65+ or under 15`,
t2s:(s)=>`${pct(s)} of all older people and children`,t2:(x)=>`Older people and children more than ${x} from a hospital`,t3:"Residents who cannot reach a hospital without crossing the sea",t3s:"no road leads to a hospital",t4:"Priority municipalities",t4s:(x)=>`in the top 10 % of municipalities with a road to a hospital, by the share of older people and children beyond ${x}`,t5:"Island municipalities without a road to a hospital",t5s:"most residents need a ship or an aircraft",
checkH:"The check before anything else",checkL:"The 1 km grid is summed over Greece and compared with the official census totals of ELSTAT. Nothing is built on the grid unless both totals agree within tolerance.",
chk:["Check","EGSUPF","ELSTAT","Difference","Within tolerance"],yes:"yes",no:"no",
verdictOk:"Both totals agree with ELSTAT, so the results on this page can be used.",verdictNo:"The grid does not agree with ELSTAT; the results on this page are not to be used.",
mapH:"How far each square kilometre is from a hospital",mapL:"Each square is one inhabited square kilometre. Choose how to colour it. Hover for the place, the time and the people who live there.",
view:"Show",vMin:"Minutes by road",vKm:"Straight-line kilometres",vThr:(t)=>`Beyond ${t} minutes`,
noHospC:"A hospital only across the sea",glHosp:"Public general hospital",glHc:"Health Centre",glKind:"Type",glZoom:"Zoom with the + and − buttons, or hold Ctrl and scroll. Click a square to open its Municipality",findL:"Find your Municipality",qPh:"Type a municipality, town or village, e.g. Skopelos, Kalambaka, Karditsa",qMuni:"Municipality",qVillage:"Community",qNone:"Nothing found. Try another spelling or a nearby town",within:"Within",beyond:"Beyond",
mapN:"Road times are the fastest car route on OpenStreetMap, over roads and bridges but never by ferry, because the map does not hold ferry timetables. Places that no road connects to a hospital are shown apart.",
barH:"Where most older people and children are beyond reach",barL:"Number of residents aged 65+ or under 15 who live beyond the chosen time from a public general hospital, and their share of all such residents of the municipality. The 20 largest are shown. A municipality marked as a priority is a municipality with a road to a hospital in the top 10 % by share under every time, so its place does not depend on the threshold. A time beyond which more municipalities than the top 10 % have all of their older people and children cannot tell them apart and is not used. Islands without a road to a hospital form a list of their own.",
threshold:"Threshold",prio:"Priority under every threshold",other:"Other municipalities",
tbl:["Municipality","Region","Residents","Aged 65+ or under 15","Beyond","Share beyond","Need a sea crossing to reach a hospital","Priority"],count:"Aged 65+ or under 15 beyond",
sctH:"Straight line or road: how much the map changes",sctL:"Each dot is a municipality: mean straight-line distance to a hospital against mean time by road, weighted by residents. Points far above the trend are where mountains and winding roads make the trip longer than the distance suggests.",
mainland:"Municipality",xKm:"Mean straight-line distance (km)",yMin:"Mean time by road (minutes)",
hazH:"Where distance meets disaster: the link with THRIVE",hazL:"<a href='https://uomoathens.github.io/thrive/'>THRIVE</a> measures wildfires and the floods of Storm Daniel. Here each dot is a municipality: on the horizontal axis the hazard from THRIVE, on the vertical axis the share of older people and children beyond 45 minutes from a hospital. The top right is where both meet.",
hazard:"Hazard",hW:(y)=>`Burnt share of the regional unit, ${y} (%)`,hF:"Residents in cells under water in Storm Daniel",yShare:"Share beyond 45 minutes (%)",
methH:"Method",methL:"Population by age comes from the Eurostat census grid 2021, built from the 2021 census of ELSTAT. Hospitals are the public general hospitals that Greece reports to Eurostat. Health Centres come from the official lists of the Health Regions (ΥΠΕ) of the Ministry of Health, and regional surgeries from the official list of the Ministry of Health. Travel times are computed automatically with the OSRM routing software on the OpenStreetMap road network of Greece, over roads and bridges, never by ferry. Every square belongs to the municipality whose official boundary contains it (ELSTAT digital boundaries of the municipalities, 2021 census), with its official name and Region from the 2021 census of ELSTAT. Where the boundaries of two or more municipalities cross a square, its residents are shared between them in the municipal tables by the area of the square that lies in each. Where the nearest road of the map lies on another island or across the sea (for example Hydra, Agistri), the time is not taken through that road: only a unit on the same island counts, in a straight line at 30 km/h, and otherwise a ship is needed to reach a hospital.",
limits:"Limits. Times assume a car in free-flowing traffic and never use a ferry. Multi-purpose regional surgeries of the other Health Regions (1st, 3rd, 4th, 6th and 7th) are not included yet, nor the regional surgeries that could not be located with certainty (their number is shown in the section on regional surgeries). Small counts on the grid may be adjusted by the statistical office to protect confidentiality. The ranking shows where the gap is largest; it does not say what to build.",
srcH:"Sources",asTable:"Show as table",
foot:"© 2026 Dimitrios Sargiotis. All rights reserved. Road data © OpenStreetMap contributors, ODbL 1.0.",
res:"Residents",vul:"Aged 65+ or under 15",mins:"Minutes by road",km:"Straight line",muni:"Municipality",comm:"Community",sea:"sea crossing needed",share:"Share beyond",burnt:"Burnt share",flood:"Flooded residents",
modelH:"What the network of the book learns",modelL:"Each inhabited square kilometre is a node of a graph, joined to its neighbours on the same land. Two graph layers pass information between neighbours, as in the framework of the book, and learn for each place the share of older people and children within 15 km who live beyond 45 minutes of a hospital. The loss gives more weight to places with more older people and children, and every prediction is split exactly into the part each feature adds, with Shapley values.",
verdict:(m)=>`On regions it had not seen, the network explains ${pctn(m.r2net)} of the variation in the share beyond reach, against ${pctn(m.r2lin)} for a linear model on the same features without the graph, and does better in ${m.better} of ${m.regions} regions.`,
validH:"How well the network predicts regions it did not see in training (weighted R²: 1 means a perfect prediction)",net:"Graph network",lin:"Linear model, no graph",
impH:"What drives the share beyond reach (mean contribution, percentage points)",
sitesH:"The 20 places where a new service would reach the most older people and children",sitesL:"Places are chosen by the counted number of residents aged 65+ or under 15 within 15 km who live beyond 45 minutes, and no two places serve the same people. For the chosen place the bars show how each feature raises (right) or lowers (left) the share that the network predicts, against a typical Greek place.",
site:"Place",reached:"Older people and children beyond 45 minutes within 15 km",shareC:"Share counted",shareP:"Share predicted",raise:"Raises the share",lower:"Lowers the share",avg:"Typical Greek place (median)",pts:"points",
stbl:["Rank","Community","Municipality","Beyond reach","Share counted","Share predicted"],sitesMap:"Places where a new service would reach the most",
dosM:"Dossier of the municipality (print or PDF)",study:(m)=>m?"A study for your municipality":"A study for your region",dosR:"Dossier of the region (print or PDF)",
dT:"Access to hospital care: evidence dossier",dSub:(a,b)=>`${a} · ${b}`,dMade:(v,g,h)=>`Prepared with EGSUPF ${v} on ${g}, from official data: census grid 2021 (Eurostat, ELSTAT), ${h} public general hospitals (Eurostat GISCO), road network of OpenStreetMap.`,
vacH:"Vacant doctor posts in the surgeries of the municipality",vacN:(c,n)=>`From the latest ${n>1?"calls of the Health Regions":"call of the Health Region"} for personal doctors on Diavgeia: ${c}. Posts filled by later final results have been removed.`,vacNone:"No call of the Health Region of this municipality for doctors has been found on Diavgeia yet.",vacZero:"This call lists no vacant doctor post in a surgery of the municipality or at the Health Centre its residents reach first.",vacT:["Surgery","Community","Vacant posts","Posts falling vacant (by)"],letH:"Draft letter to the Health Region",letN:"A ready text with the figures of your municipality. You can change it here, and the dossier will print your version on its first page. The Health Region is the one of the Health Centres that most of your residents reach first: check it before sending.",letCopy:"Copy text",letReset:"Reset",d1:"1. The problem in numbers",d2:"2. Where the people beyond reach live",d3:"3. What would bring them within reach",d4:"4. Exposure to fires and floods (THRIVE)",d5:"5. How these numbers were made",
dK1:"Residents (ELSTAT 2021)",dK2:"Aged 65+ or under 15",dK3:(x)=>`Of them beyond ${x}`,dK4:"Need a sea crossing to reach a hospital",
dRank:(r,n,x,e,g)=>`By the share of older people and children beyond ${x}, the municipality ranks ${r} of ${n} ${g?"island municipalities without a road to a hospital":"municipalities with a road to a hospital"} of Greece${e>0?`, tied with ${e} more`:""}.`,dRankR:(r,n,x)=>`By the share of older people and children beyond ${x}, the region ranks ${r} of ${n}.`,dPrio:(x)=>`It is a priority municipality: among the municipalities of Greece with a road to a hospital, it is in the top 10 %, together with those tied at the cut, under ${x}.`,dIsl:"It is an island municipality without a road to a hospital: most residents need a ship or an aircraft, so it is listed with the other such islands and not in the ranking of the municipalities with a road to a hospital.",dNat:(a,b)=>`Greece as a whole: ${a} of older people and children beyond, the region: ${b}.`,
dBands:"Older people and children by travel time to the nearest public general hospital",dBandsH:["Travel time","Older people and children","Share"],dNoRoad:"No road to a hospital",
dMap:"Map: every inhabited square kilometre, coloured by travel time to the nearest public general hospital; numbered circles are units of the plan, T are units tested on the page.",
dPlanL:(x)=>`Units of the national plan of EGSUPF that would bring residents within ${x}:`,dPlanH:(x)=>["Unit","Place","Municipality of the unit",`Residents of the area brought within ${x}`],dPlanNone:"None of the 20 units of the national plan reaches the area: the plan puts each unit where it brings the most people within reach. A unit inside the municipality can be tested on the page, in the section What if a new unit opened here?, and it is then printed here.",
dWiL:(x)=>`Units tested on the page, with the older people and children of the area they bring within ${x}:`,dWiH:["Unit","Place","Municipality of the unit","Of the area, on its own","Of the area, with the units before it"],
dHz:["Burnt share of its regional unit, 2016 to 2026","Residents in squares that were under water in Storm Daniel"],dHzN:"From THRIVE (github.com/uomoathens/thrive), which measures wildfires from Copernicus EFFIS and the flood of Storm Daniel from Copernicus EMS.",
dMeth:(d)=>`Population by age comes from the 1 km census grid 2021 of Eurostat, built from the census of ELSTAT, and its totals for Greece differ from ELSTAT by at most ${d}. Times are the fastest car route on OpenStreetMap roads and bridges to the nearest public general hospital, never by ferry, in free-flowing traffic. A new unit means a point of first care able to receive patients; serious cases still need a hospital. Staff, buildings and cost are not in the model. Vacant doctor posts come from the calls and results of the Health Regions on Diavgeia. Summer visitors come from the nights in hotels, rented rooms and campsites of the ELSTAT survey STO12; private short-term rentals are not included. The proposals of the municipality rest on the competences of the Local Government Code (Law 5314/2026).`,
dMunH:["Municipality","Residents","Aged 65+ or under 15","Beyond","Share","Priority"],dLic:"© 2026 Dimitrios Sargiotis. All rights reserved. Road data © OpenStreetMap contributors, ODbL 1.0.",
areaH:"Your region and your municipality",areaL:"Choose a region, or go straight to a municipality. The map, the charts and the plan below follow your choice.",regionL:"Region",muniL:"Municipality",allGr:"All of Greece",allMun:"All municipalities",dlx:"Download the workbook of the region (Excel)",
aRes:"Residents (ELSTAT 2021)",aBeyond:(m)=>`Aged 65+ or under 15 beyond ${m}`,aNoH:"Need a sea crossing to reach a hospital",aPrio:"Priority municipalities",aMun:"Municipalities",
mtbl:(x)=>["Municipality","Residents","Aged 65+ or under 15",`Beyond ${x}`,"Share","Priority"],ctbl:(x)=>["Community","Aged 65+ or under 15",`Beyond ${x}`,"Share"],
worstC:"Communities where most older people and children are beyond reach",unitsHelp:"New units of the plan that would bring residents of this municipality within 45 minutes",noUnit:"None of the new units of the plan for the whole of Greece reaches this municipality. The plan puts each unit where it brings the most people within reach, so it seldom picks a municipality whose residents live in many small villages.",noNeed:"Almost all older people and children of the municipality already live within 45 minutes of a hospital, so the plan places no new unit here.",bestNote:"Computed with real road times for one inhabited square in every block of about 5 by 5 km, as in the section What if a new unit opened here?, where other places can be tested.",prioYes:(x)=>`Priority municipality: among municipalities with a road to a hospital, in the top 10 %, together with those tied at the cut, under ${x}`,islYes:"Island municipality without a road to a hospital: most residents need a ship or an aircraft. Here the answer is a unit on the island and a planned sea or air transfer.",
careH:"Regional surgeries: how far is the nearest ESY surgery",careL:"In villages, the first place of care is often the regional surgery (Περιφερειακό Ιατρείο). EGSUPF takes the regional surgeries from the official list of the Ministry of Health, finds each one in the settlement or community of the same name in the 2021 census of ELSTAT, and computes for every inhabited square the time by car to the nearest surgery of the Greek National Health System (ESY): a regional surgery, a Health Centre or a public general hospital.",careN:"A regional surgery is put on the map only when exactly one ELSTAT settlement or community of its name exists in its municipality; those that cannot be located with certainty are left out, and the reason is written in the Excel file. Where ELSTAT spells the name differently (for example Apeiranthos and Aperathou), the match was checked one by one. Each surgery is placed on its settlement as shown on OpenStreetMap when only one settlement of that name lies in its municipality; otherwise in the most populated 1 km square of its community. Surgeries whose place is not in the census under their name (for example Pserimos, Arkoi) are put on the map only if their settlement appears once on OpenStreetMap inside their municipality. Multi-purpose regional surgeries (Πολυδύναμα Περιφερειακά Ιατρεία) are included where an official list exists: all those of the 2nd Health Region (Piraeus and the Aegean islands) and those of Skyros, Styra and Alonissos from the 5th Health Region. The list of the Ministry for regional surgeries dates from May 2022.",careT1:"Regional surgeries on the map",careT1s:(n,e)=>`of ${fmt(n)} in the official list; ELSTAT counts ${fmt(e)} (2024)`,careT2:(m)=>`Older people and children more than ${m} minutes from an ESY surgery`,careT2s:"in the whole of Greece",careT3:"Hospitals · Health Centres · regional surgeries",careT3s:"the units counted in the calculation",careTbl:["Type","Health Region","In the official list","On the map","Share"],careTm:"Multi-purpose regional surgeries on the map",careTms:(n,e)=>`of ${fmt(n)} in the official lists found so far; ELSTAT counts ${fmt(e)} (2024)`,glPpi:"Multi-purpose regional surgery",kPi:"Regional surgery",kPpi:"Multi-purpose",vCare:"Minutes by car to the nearest ESY surgery (regional surgery, Health Centre or hospital)",noCareC:"No road leads to an ESY surgery",glPi:"Regional surgery",glPiL:"Regional or multi-purpose surgery",careC:"Minutes to an ESY surgery",aCare:"Minutes to the nearest ESY surgery",aCareS:(n,m)=>n==null?"mean time":`mean time; ${fmt(n)} older people and children are more than ${m} minutes away`,
prH:"Health Centres: first care, checked against ELSTAT",prL:"For most residents, the first place of care is the Health Centre, not the hospital. EGSUPF takes the Health Centres from the official lists that the Health Regions (ΥΠΕ) of the Ministry of Health publish, places each one on the map, and uses a region only where their number agrees with the census of Health Centres of ELSTAT. Where no official list could be read, it falls back on OpenStreetMap under the same check. In the regions used, the time to first care is the time to the nearest Health Centre or public general hospital.",
prT1:"Health Centres found",prT2:"Regions where the count agrees with ELSTAT",prT3:(x)=>`Older people and children beyond ${x} from first care`,prT3s:"in the regions that passed the check",
prTbl:["Region","Source","ELSTAT 2024","Found","Difference","Allowed","Used"],prSrc:["official list of the ΥΠΕ","OpenStreetMap"],prN:"ELSTAT, Census of Health Centres 2024 (published 25 June 2025): 312 Health Centres. A region is used only if the Health Centres found are the same number within 15 % (at least 2). Health Centres in other regions are left out, and their municipalities show no time to first care rather than a wrong one. Official lists of all seven Health Regions, retrieved 7 December 2026. Map data © OpenStreetMap contributors, ODbL 1.0.",
aPri:"Minutes to first care",aPriS:"mean time to a Health Centre or hospital",aPriNo:"not checked",aPriNoS:"the Health Centres found do not agree with ELSTAT for this region",vPri:"Minutes to first care (Health Centre or hospital)",priNot:"Region not checked",priC:"Minutes to first care",dK5:(x)=>`Beyond ${x} from first care`,
dzH:"Disaster mode: if a flood or a wildfire came back today",dzL:"Choose an event that struck Greece. Every road that lay inside the flooded or burnt area, as mapped by satellite, is closed in the road network, and the time to the nearest open public general hospital is computed again for every inhabited square nearby. The map shows who is inside the area, who is cut off from every hospital by road, and who would need much longer.",dzSelL:"Event",
dzT1f:"Older people and children inside the burnt area",dzT2sf:(v)=>`older people and children, outside the burnt area; ${v} residents in all`,dzT3f:(x)=>`Pushed beyond ${x} by the fire`,dzFactsF:(a,k,h,n)=>`Burnt area: ${a} km². Roads closed while it burns: ${k} km. Hospitals inside the burnt area: ${h}.`+(n?` The closure was checked on ${n} roads before any number was kept.`:""),dzL1f:"Inside the burnt area",dzAfterF:"During the fire",dzFire:"inside the burnt area",dzShareF:"Share of the square burnt",dzTblF:(x)=>["Municipality","Region","Older people and children inside the burnt area","Cut off by road","Pushed beyond "+x,"Delayed"],
dDf:(e,n,a,b,c)=>`${e}, if it came back today (${n}): ${a} older people and children of the area would be inside the burnt area, ${b} cut off from every hospital by road while it burns and ${c} pushed beyond 45 minutes or delayed by 10 minutes or more.`,
dzT1:"Older people and children in the water",dzT1s:(v)=>`${v} residents in all`,dzT2:"Cut off from every hospital by road",dzT2s:(v)=>`older people and children, outside the water; ${v} residents in all`,dzT3:(x)=>`Pushed beyond ${x} by the flood`,dzT4:(d)=>`Delayed by ${d} minutes or more`,dzT4s:(v)=>`half of them by more than ${v} minutes`,
dzFacts:(a,k,h,n)=>`Water: ${a} km². Roads closed: ${k} km. Hospitals under water: ${h}.`+(n?` The closure was checked on ${n} roads before any number was kept.`:""),
dzL1:"In the water",dzL2:"Cut off from every hospital by road",dzL3:(x,d)=>`Pushed beyond ${x}, or delayed by ${d}+ minutes`,dzL0:"Not affected",dzNoRoad:"no road",dzWater:"in the water",dzBefore:"Today",dzAfter:"With the flood",dzShareW:"Share of the square under water",
dzTblH:"Municipalities hit hardest",dzTbl:(x)=>["Municipality","Region","Older people and children in the water","Cut off by road","Pushed beyond "+x,"Delayed"],dzNone:"No municipality of the region you chose is affected by this flood.",
dzN:"Floods are those mapped by the Copernicus Emergency Management Service and measured by THRIVE (Storm Daniel, activation EMSR692, under three definitions so that no conclusion rests on one of them). Wildfires are the burnt areas mapped by the European Forest Fire Information System (Copernicus EFFIS). Roads are closed inside the mapped area; bridges and tunnels stay open, and damage outside it is not known. Roads close while a fire burns and reopen after it.",
dD:(e,n,a,b,c)=>`${e}, if it came back today (${n}): ${a} older people and children of the area would be in the water, ${b} cut off from every hospital by road and ${c} pushed beyond 45 minutes or delayed by 10 minutes or more.`,
wiH:"What if a new unit opened here?",wiL:"Click anywhere on the map to place a new health unit and see at once how many older people and children it would bring within reach. Place up to five and compare them. The darker squares show where a single unit would help the most. Choose whether a hospital or first care, a Health Centre or hospital, counts as care.",wiThrL:"Time by road up to",wiHeatL:"Show where a unit would help most",wiClear:"Clear the units",
wiT1:(x)=>`Older people and children brought within ${x}`,wiT1s:(n)=>`of ${fmt(n)} who are beyond it today`,wiT2r:"Of them in the region you chose",wiT2m:"Of them in the municipality you chose",wiT2:"Municipalities that gain",wiT3:"Units you are testing",
wiHere:"A unit here",wiAlone:"On its own",wiMore:"In addition to your other units",wiClick:"Click to add it",wiRemove:"Click to remove it",wiNone:"No inhabited place near here; move closer to a village or town.",wiMax:"Five units at most; remove one to add another.",wiFail:"The road times for this tool could not be loaded.",wiStart:"Click on the map to place the first unit.",
wiTbl:(x)=>["Unit","Place","Municipality","On its own",`Added to the units before it`,""],wiMun:(x)=>`Municipalities that gain, by people brought within ${x}`,wiMunTbl:(x)=>["Municipality","Region",`Brought within ${x}`],
wiLegNew:"Brought within reach by your units",wiLegFar:"Still beyond reach",wiLegOk:"Already within reach",wiLegHeat:"People a unit there would bring within reach",
wiN:"A unit here means a point of first care able to receive patients, as in the plan above. Times are by car on OpenStreetMap roads, computed for one inhabited square in every block of about 5 by 5 km, and your click is matched to the nearest of these. A unit helps only the places it can reach by road; routes never use a ferry. The numbers count residents aged 65+ or under 15 from the census grid of 2021.",
planH:"Plan: where new health units would bring the most people within reach",planL:"Choose how many new units the health system could open (a health centre with emergency cover, an extended rural surgery or a mobile unit). Choose also what counts as care: a hospital within 45 minutes, or first care, a Health Centre or hospital within 30 minutes. The map shows the older people and children beyond reach: in blue those the units would bring within reach, in orange those still beyond it. Units are added one at a time, each where it brings the most people not yet covered, with real road times. With the option farthest first, each person counts in proportion to their present time to a hospital, up to two hours, so remote mountain and island areas weigh more.",
unitsL:"New units",pBeyond:(x,m)=>m==="p"?`Older people and children beyond ${x} of first care today`:`Older people and children beyond ${x} of a hospital today`,pChecked:"in the regions where the Health Centres agree with ELSTAT",modeL:"Care counted",modeH:"Hospital",modeP:"First care: Health Centre or hospital",modeR:"Hospital, farthest first",alreadyH:(m)=>`Already within ${m} minutes of a hospital`,alreadyP:(m)=>`Already within ${m} minutes of first care`,dNearH:"Where first care is given today",dNearL:"For each square of the municipality, the nearest Health Centre or public general hospital by road; older people and children who reach each one first, and the mean time of all residents who do.",dNearTbl:["Place of first care","Kind","Older people and children","Mean minutes"],kindC:"Health Centre",kindH:"Hospital",pReached:(k,x)=>`Brought within ${x} by ${k} ${k===1?"unit":"units"}`,pLeft:"Still beyond reach",pIsl:(v)=>`of whom ${v} with no road to a hospital`,
reachedC:"Brought within reach",leftC:"Still beyond reach",unitC:"New unit",curveH:"How much each additional unit adds (share of older people and children beyond reach)",
ptbl:["Unit","Place","Municipality","Region","People brought within reach","Aged 65+","Under 15","Cumulative","Municipalities that gain most"],
planN:"Times are by car on OpenStreetMap roads. A unit gives first care; serious cases still need a hospital. Staff, buildings and cost are not in the model: the plan shows where a unit would reach most people, and the decision stays with the health authorities. Small islands rarely enter the plan, because a unit there helps only its own residents; for them the answer is a unit on the island, a planned sea or air transfer, or both.",
sitesPlanL:"These are the units of the plan above. For the chosen unit the bars show how each feature raises (right) or lowers (left) the share beyond reach that the network predicts there, against a typical Greek place.",
F:{population:"Residents",share65:"Share aged 65+",share15:"Share under 15",employment:"Employment rate",minutes:"Minutes to hospital",island:"Sea crossing needed to reach a hospital",burnt:"Burnt share of its regional unit",flood:"Share under water in Storm Daniel"},yesno:["no","yes"]},
el:{lang:"Γλώσσα",theme:"Εμφάνιση",system:"Αυτόματη",light:"Φωτεινή",dark:"Σκοτεινή",
title:"Ποιοι ζουν μακριά από νοσοκομείο στην Ελλάδα;",
intro:"Το EGSUPF δείχνει, για κάθε κατοικημένο τετραγωνικό χιλιόμετρο της Ελλάδας, πόσο απέχουν οι ηλικιωμένοι και τα παιδιά από νοσοκομείο, Κέντρο Υγείας και Περιφερειακό Ιατρείο, με επίσημα δεδομένα. Βασίζεται στο πλαίσιο Equity-Aware Graph Spatio-Demographic Urban Planning Framework του βιβλίου «City of the Future: Data-Driven Urban Design and AI Innovation» (Δ. Σαργιώτης, Springer, υπό έκδοση). Συνδέεται με το <a href='https://uomoathens.github.io/thrive/'>THRIVE</a>, από το οποίο παίρνει τα αποτελέσματα για τις πυρκαγιές και τις πλημμύρες, και με το <a href='https://uomoathens.github.io/buaro/'>BUARO</a>, που μελετά τη ζέστη στην Αττική.",
meta:(d)=>`Αποτελέσματα του EGSUPF ${d.version}, ενημέρωση ${when(d.generated)}. Πλέγμα απογραφής ${grEl(d.grid)}· ${fmt(d.cellsN)} κατοικημένα τετράγωνα του 1 km· ${fmt(d.dimoiN)} Δήμοι· ${fmt(d.hospitals)} δημόσια γενικά νοσοκομεία (ημερομηνία αναφοράς ${d.hospitalDate}).`,
t1:(x)=>`Ηλικιωμένοι και παιδιά πάνω από ${x} από νοσοκομείο`,t1s:(s)=>`το ${pct(s)} όλων των ηλικιωμένων (65+) και παιδιών (κάτω των 15) της χώρας`,
t2s:(s)=>`το ${pct(s)} των ηλικιωμένων και παιδιών της χώρας`,t2:(x)=>`Ηλικιωμένοι και παιδιά πάνω από ${x} από νοσοκομείο`,t3:"Κάτοικοι που για νοσοκομείο χρειάζονται πλοίο ή αεροδιακομιδή",t3s:"κανένας δρόμος δεν τους οδηγεί σε νοσοκομείο",t4:"Δήμοι προτεραιότητας",t4s:(x)=>`με οδική σύνδεση με νοσοκομείο, στο 10% με το μεγαλύτερο ποσοστό ηλικιωμένων και παιδιών πάνω από ${x}`,t5:"Νησιωτικοί Δήμοι χωρίς οδική σύνδεση με νοσοκομείο",t5s:"οι περισσότεροι κάτοικοι χρειάζονται πλοίο ή αεροδιακομιδή",
checkH:"Έλεγχος αξιοπιστίας: συμφωνούν τα δεδομένα με την ΕΛΣΤΑΤ;",checkL:"Πριν από κάθε υπολογισμό, οι κάτοικοι του πλέγματος του 1 km αθροίζονται για όλη την Ελλάδα και για κάθε Δήμο και συγκρίνονται με τα επίσημα στοιχεία της ΕΛΣΤΑΤ. Αν η διαφορά ξεπερνά το επιτρεπτό όριο, δεν δημοσιεύεται κανένα αποτέλεσμα.",
chk:["Έλεγχος","EGSUPF","ΕΛΣΤΑΤ","Διαφορά","Εντός ορίου"],yes:"ναι",no:"όχι",
verdictOk:"Τα δεδομένα συμφωνούν με την ΕΛΣΤΑΤ, άρα τα αποτελέσματα αυτής της σελίδας είναι αξιόπιστα.",verdictNo:"Τα δεδομένα δεν συμφωνούν με την ΕΛΣΤΑΤ· τα αποτελέσματα αυτής της σελίδας δεν πρέπει να χρησιμοποιηθούν.",
mapH:"Χάρτης: πόσο απέχει κάθε κατοικημένο τετραγωνικό χιλιόμετρο από νοσοκομείο",mapL:"Κάθε τετράγωνο είναι ένα κατοικημένο τετραγωνικό χιλιόμετρο. Διαλέξτε τι θα δείχνει ο χάρτης. Περάστε το ποντίκι πάνω από ένα τετράγωνο για να δείτε την κοινότητα, τον χρόνο και τους κατοίκους του.",
view:"Ο χάρτης δείχνει",vMin:"Λεπτά με αυτοκίνητο ως το νοσοκομείο",vKm:"Απόσταση σε ευθεία γραμμή από νοσοκομείο (km)",vThr:(t)=>`Ποιοι απέχουν πάνω από ${t} λεπτά από νοσοκομείο`,
noHospC:"Για νοσοκομείο χρειάζεται πλοίο",glHosp:"Δημόσιο γενικό νοσοκομείο",glHc:"Κέντρο Υγείας",glKind:"Είδος",glZoom:"Μεγέθυνση με τα κουμπιά + και − ή με Ctrl και ροδέλα. Με κλικ σε ένα τετράγωνο ανοίγει η καρτέλα του Δήμου του",findL:"Βρείτε τον Δήμο σας",qPh:"Γράψτε Δήμο, πόλη ή χωριό, π.χ. Σκόπελος, Καλαμπάκα, Καρδίτσα",qMuni:"Δήμος",qVillage:"Κοινότητα",qNone:"Δεν βρέθηκε. Δοκιμάστε άλλη γραφή ή μια κοντινή πόλη",within:"Εντός",beyond:"Πάνω από",
mapN:"Οι χρόνοι αντιστοιχούν στην ταχύτερη διαδρομή με αυτοκίνητο, σε δρόμους και γέφυρες του OpenStreetMap. Δεν περιλαμβάνουν πλοίο, γιατί δεν υπάρχουν διαθέσιμα δρομολόγια πλοίων. Όπου κανένας δρόμος δεν οδηγεί σε νοσοκομείο, το τετράγωνο εμφανίζεται με πορτοκαλί.",
barH:"Οι Δήμοι με τους περισσότερους ηλικιωμένους και παιδιά μακριά από νοσοκομείο",barL:"Για κάθε Δήμο: πόσοι κάτοικοι 65 ετών και άνω ή κάτω των 15 απέχουν από δημόσιο γενικό νοσοκομείο περισσότερο από το όριο χρόνου που επιλέγετε, και τι ποσοστό αποτελούν σε όλους τους ηλικιωμένους και τα παιδιά του Δήμου. Εμφανίζονται οι 20 Δήμοι με τους περισσότερους. «Δήμος προτεραιότητας» είναι ο Δήμος με οδική σύνδεση με νοσοκομείο που ανήκει στο 10% με το μεγαλύτερο ποσοστό σε κάθε όριο χρόνου, ώστε η κατάταξη να μην εξαρτάται από ένα μόνο όριο. Ένα όριο πέρα από το οποίο ζουν όλοι οι ηλικιωμένοι και τα παιδιά σε περισσότερους Δήμους από όσους χωρά το 10% δεν τους ξεχωρίζει, γι' αυτό δεν χρησιμοποιείται. Τα νησιά χωρίς οδική σύνδεση με νοσοκομείο αποτελούν δικό τους κατάλογο.",
threshold:"Όριο χρόνου",prio:"Δήμος προτεραιότητας",other:"Λοιποί Δήμοι",
tbl:["Δήμος","Περιφέρεια","Κάτοικοι","65+ ή κάτω των 15","Πάνω από","Ποσοστό πάνω από","Χρειάζονται πλοίο για νοσοκομείο","Δήμος προτεραιότητας"],count:"65+ ή κάτω των 15 που απέχουν πάνω από",
sctH:"Απόσταση σε ευθεία ή χρόνος στον δρόμο: γιατί μετρά ο δρόμος",sctL:"Κάθε κουκκίδα είναι ένας Δήμος. Ο οριζόντιος άξονας δείχνει τη μέση απόσταση των κατοίκων από νοσοκομείο σε ευθεία γραμμή και ο κάθετος τον μέσο χρόνο με αυτοκίνητο. Οι Δήμοι που βρίσκονται πολύ πάνω από τους υπόλοιπους είναι εκείνοι όπου τα βουνά και οι στροφές κάνουν τη διαδρομή πολύ μεγαλύτερη απ' όσο δείχνει η απόσταση σε ευθεία.",
mainland:"Δήμος",xKm:"Μέση απόσταση σε ευθεία (km)",yMin:"Μέσος χρόνος με αυτοκίνητο (λεπτά)",
hazH:"Απόσταση και κίνδυνος καταστροφής: η σύνδεση με το THRIVE",hazL:"Το <a href='https://uomoathens.github.io/thrive/'>THRIVE</a> μετρά τις πυρκαγιές και την πλημμύρα της κακοκαιρίας Daniel. Κάθε κουκκίδα είναι ένας Δήμος: ο οριζόντιος άξονας δείχνει τον κίνδυνο σύμφωνα με το THRIVE και ο κάθετος το ποσοστό ηλικιωμένων και παιδιών που απέχουν πάνω από 45 λεπτά από νοσοκομείο. Πάνω δεξιά βρίσκονται οι Δήμοι που έχουν και τα δύο προβλήματα.",
hazard:"Κίνδυνος",hW:(y)=>`Ποσοστό της Περιφερειακής Ενότητας που κάηκε, ${y} (%)`,hF:"Κάτοικοι σε τετράγωνα που πλημμύρισαν με την κακοκαιρία Daniel",yShare:"Ηλικιωμένοι και παιδιά πάνω από 45 λεπτά από νοσοκομείο (%)",
methH:"Μεθοδολογία",methL:"Ο πληθυσμός ανά ηλικία προέρχεται από το πλέγμα απογραφής 2021 της Eurostat, που βασίζεται στην απογραφή 2021 της ΕΛΣΤΑΤ. Τα νοσοκομεία είναι τα δημόσια γενικά νοσοκομεία που δηλώνει η Ελλάδα στη Eurostat. Τα Κέντρα Υγείας προέρχονται από τις επίσημες λίστες των Υγειονομικών Περιφερειών (ΥΠΕ) του Υπουργείου Υγείας και τα Περιφερειακά Ιατρεία από την επίσημη λίστα του Υπουργείου Υγείας. Οι χρόνοι υπολογίζονται αυτόματα με το λογισμικό διαδρομών OSRM πάνω στο οδικό δίκτυο της Ελλάδας του OpenStreetMap, σε δρόμους και γέφυρες, χωρίς πλοίο. Κάθε τετράγωνο ανήκει στον Δήμο μέσα στα επίσημα όρια του οποίου βρίσκεται (ψηφιακά όρια Δήμων της ΕΛΣΤΑΤ, απογραφή 2021), με το επίσημο όνομα και την Περιφέρεια από την απογραφή 2021 της ΕΛΣΤΑΤ. Όταν τα όρια δύο ή περισσότερων Δήμων περνούν μέσα από ένα τετράγωνο, οι κάτοικοί του μοιράζονται στους πίνακες των Δήμων ανάλογα με την έκταση του τετραγώνου που ανήκει στον καθένα. Σε όσα τετράγωνα ο πλησιέστερος δρόμος του χάρτη βρίσκεται σε άλλο νησί ή στην απέναντι στεριά (π.χ. Ύδρα, Αγκίστρι), ο χρόνος δεν υπολογίζεται μέσω εκείνου του δρόμου: μετρά μόνο μονάδα στο ίδιο νησί, σε ευθεία γραμμή με 30 km/h, αλλιώς για νοσοκομείο χρειάζεται πλοίο.",
limits:"Περιορισμοί. Οι χρόνοι υποθέτουν αυτοκίνητο χωρίς κυκλοφοριακή συμφόρηση και δεν περιλαμβάνουν πλοίο. Δεν περιλαμβάνονται ακόμη τα Πολυδύναμα Περιφερειακά Ιατρεία της 1ης, 3ης, 4ης, 6ης και 7ης ΥΠΕ, ούτε τα Περιφερειακά Ιατρεία που δεν εντοπίστηκαν με βεβαιότητα (ο αριθμός τους φαίνεται στην ενότητα των Περιφερειακών Ιατρείων). Μικρές τιμές του πλέγματος μπορεί να έχουν τροποποιηθεί από τη στατιστική αρχή για λόγους εμπιστευτικότητας. Η κατάταξη δείχνει πού είναι μεγαλύτερο το κενό· δεν υποδεικνύει τι πρέπει να κατασκευαστεί.",
srcH:"Πηγές",asTable:"Εμφάνιση ως πίνακας",
foot:"© 2026 Δημήτρης Σαργιώτης. Με την επιφύλαξη παντός δικαιώματος. Οδικά δεδομένα © OpenStreetMap contributors, ODbL 1.0.",
res:"Κάτοικοι",vul:"65+ ή κάτω των 15",mins:"Λεπτά ως νοσοκομείο",km:"Απόσταση σε ευθεία",muni:"Δήμος",comm:"Κοινότητα",sea:"μόνο με πλοίο",share:"Ποσοστό πάνω από",burnt:"Ποσοστό καμένης έκτασης",flood:"Κάτοικοι σε πλημμύρα",
modelH:"Τι δείχνει το μοντέλο τεχνητής νοημοσύνης του βιβλίου",modelL:"Το μοντέλο είναι ένα νευρωνικό δίκτυο γράφου, όπως στο πλαίσιο του βιβλίου. Κάθε κατοικημένο τετραγωνικό χιλιόμετρο είναι ένας κόμβος, συνδεδεμένος με τα γειτονικά του στην ίδια στεριά, και το δίκτυο μαθαίνει να προβλέπει για κάθε περιοχή τι ποσοστό των ηλικιωμένων και των παιδιών σε ακτίνα 15 km απέχει πάνω από 45 λεπτά από νοσοκομείο. Οι περιοχές με περισσότερους ηλικιωμένους και παιδιά μετρούν περισσότερο στην εκπαίδευση. Για κάθε πρόβλεψη, η μέθοδος Shapley δείχνει πόσο την ανεβάζει ή την κατεβάζει κάθε παράγοντας.",
verdict:(m)=>`Σε Περιφέρειες που δεν είχε δει, το δίκτυο εξηγεί το ${pctn(m.r2net)} των διαφορών στο ποσοστό ηλικιωμένων και παιδιών χωρίς πρόσβαση, έναντι ${pctn(m.r2lin)} για ένα απλό γραμμικό μοντέλο με τους ίδιους παράγοντες χωρίς τον γράφο, και είναι καλύτερο σε ${m.better} από τις ${m.regions} Περιφέρειες.`,
validH:"Πόσο σωστά προβλέπει το δίκτυο σε Περιφέρειες που δεν είδε στην εκπαίδευση (σταθμισμένο R²: 1 σημαίνει τέλεια πρόβλεψη)",net:"Δίκτυο γράφου",lin:"Γραμμικό μοντέλο, χωρίς γράφο",
impH:"Ποιοι παράγοντες ανεβάζουν ή κατεβάζουν το ποσοστό χωρίς πρόσβαση (μέση επίδραση σε ποσοστιαίες μονάδες)",
sitesH:"Οι 20 θέσεις όπου μια νέα μονάδα υγείας θα κάλυπτε τους περισσότερους ηλικιωμένους και παιδιά",sitesL:"Οι θέσεις επιλέγονται με βάση τον πραγματικό αριθμό κατοίκων 65+ ή κάτω των 15 που ζουν σε ακτίνα 15 km και απέχουν πάνω από 45 λεπτά από νοσοκομείο, χωρίς δύο θέσεις να καλύπτουν τους ίδιους ανθρώπους. Για τη θέση που επιλέγετε, οι μπάρες δείχνουν πόσο κάθε παράγοντας ανεβάζει (δεξιά) ή κατεβάζει (αριστερά) το ποσοστό που προβλέπει το μοντέλο, σε σύγκριση με μια τυπική περιοχή της Ελλάδας.",
site:"Θέση",reached:"Ηλικιωμένοι και παιδιά σε ακτίνα 15 km που απέχουν πάνω από 45 λεπτά",shareC:"Πραγματικό ποσοστό",shareP:"Ποσοστό κατά το μοντέλο",raise:"Ανεβάζει το ποσοστό",lower:"Κατεβάζει το ποσοστό",avg:"Τυπική περιοχή της Ελλάδας (η μεσαία τιμή)",pts:"ποσοστιαίες μονάδες",
stbl:["Σειρά","Κοινότητα","Δήμος","Χωρίς πρόσβαση","Πραγματικό ποσοστό","Ποσοστό κατά το μοντέλο"],sitesMap:"Θέσεις όπου μια νέα μονάδα θα κάλυπτε τους περισσότερους",
dosM:"Φάκελος Δήμου (εκτύπωση ή PDF)",study:(m)=>m?"Μελέτη για τον Δήμο σας":"Μελέτη για την Περιφέρειά σας",dosR:"Φάκελος Περιφέρειας (εκτύπωση ή PDF)",
dT:"Πρόσβαση σε υπηρεσίες υγείας: φάκελος τεκμηρίωσης",dSub:(a,b)=>`${a} · ${b}`,dMade:(v,g,h)=>`Συντάχθηκε με το EGSUPF ${v} στις ${g}, από επίσημα δεδομένα: πλέγμα απογραφής 2021 (Eurostat, ΕΛΣΤΑΤ), ${h} δημόσια γενικά νοσοκομεία (Eurostat GISCO), οδικό δίκτυο του OpenStreetMap.`,
vacH:"Κενές θέσεις ιατρών στα ιατρεία του Δήμου",vacN:(c,n)=>`${n>1?"Από τις πιο πρόσφατες προσκλήσεις των Υγειονομικών Περιφερειών":"Από την πιο πρόσφατη πρόσκληση της Υγειονομικής Περιφέρειας"} για προσωπικούς ιατρούς στη Διαύγεια: ${c}. Οι θέσεις που καλύφθηκαν με μεταγενέστερα οριστικά αποτελέσματα έχουν αφαιρεθεί.`,vacNone:"Δεν βρέθηκε ακόμη στη Διαύγεια πρόσκληση της Υγειονομικής Περιφέρειας του Δήμου για θέσεις ιατρών.",vacZero:"Στην πρόσκληση αυτή δεν εντοπίστηκε κενή θέση ιατρού σε ιατρείο του Δήμου ή στο Κέντρο Υγείας όπου φτάνουν πρώτα οι κάτοικοί του.",vacT:["Ιατρείο","Κοινότητα","Κενές θέσεις","Θέσεις που κενώνονται (έως)"],letH:"Σχέδιο επιστολής προς την Υγειονομική Περιφέρεια",letN:"Έτοιμο κείμενο με τα στοιχεία του Δήμου σας. Μπορείτε να το αλλάξετε εδώ, και ο φάκελος θα τυπώσει τη δική σας εκδοχή στην πρώτη του σελίδα. Η Υγειονομική Περιφέρεια ορίζεται από τα Κέντρα Υγείας όπου φτάνουν πρώτα οι περισσότεροι κάτοικοί σας: ελέγξτε την πριν από την αποστολή.",letCopy:"Αντιγραφή κειμένου",letReset:"Επαναφορά",d1:"1. Το πρόβλημα σε αριθμούς",d2:"2. Πού ζουν όσοι είναι μακριά",d3:"3. Τι θα τους εξασφάλιζε πρόσβαση",d4:"4. Έκθεση σε πυρκαγιές και πλημμύρες (THRIVE)",d5:"5. Πώς προέκυψαν οι αριθμοί",
dK1:"Κάτοικοι (ΕΛΣΤΑΤ 2021)",dK2:"65+ ή κάτω των 15",dK3:(x)=>`Από αυτούς, απέχουν πάνω από ${x}`,dK4:"Χρειάζονται πλοίο για νοσοκομείο",
dRank:(r,n,x,e,g)=>`Με βάση το ποσοστό ηλικιωμένων και παιδιών που απέχουν πάνω από ${x}, ο Δήμος είναι ${r}ος από ${n} ${g?"νησιωτικούς Δήμους χωρίς οδική σύνδεση με νοσοκομείο":"Δήμους με οδική σύνδεση με νοσοκομείο"} στην Ελλάδα${e>0?`, ισοβαθμώντας με ${e===1?"έναν ακόμη Δήμο":e+" ακόμη Δήμους"}`:""} (1ος είναι ο πιο απομακρυσμένος).`,dRankR:(r,n,x)=>`Με βάση το ποσοστό ηλικιωμένων και παιδιών που απέχουν πάνω από ${x}, η Περιφέρεια είναι ${r}η από ${n} (1η είναι η πιο απομακρυσμένη).`,dPrio:(x)=>`Είναι Δήμος προτεραιότητας: ανάμεσα στους Δήμους με οδική σύνδεση με νοσοκομείο, ανήκει στο 10% με το μεγαλύτερο ποσοστό, μαζί με όσους ισοβαθμούν, στα ${x}.`,dIsl:"Είναι νησιωτικός Δήμος χωρίς οδική σύνδεση με νοσοκομείο: οι περισσότεροι κάτοικοι χρειάζονται πλοίο ή αεροδιακομιδή, γι\u2019 αυτό εντάσσεται στον κατάλογο των νησιών αυτών και όχι στην κατάταξη των Δήμων με οδική σύνδεση.",dNat:(a,b)=>`Σε όλη την Ελλάδα το ποσοστό είναι ${a}, στην Περιφέρεια ${b}.`,
dBands:"Ηλικιωμένοι και παιδιά ανά χρόνο ως το πλησιέστερο δημόσιο γενικό νοσοκομείο",dBandsH:["Χρόνος","65+ ή κάτω των 15","Ποσοστό"],dNoRoad:"Χωρίς οδική σύνδεση με νοσοκομείο",
dMap:"Χάρτης: κάθε κατοικημένο τετραγωνικό χιλιόμετρο, χρωματισμένο με τον χρόνο ως το πλησιέστερο δημόσιο γενικό νοσοκομείο· οι αριθμημένοι κύκλοι είναι μονάδες του σχεδίου και τα σημάδια T μονάδες που δοκιμάσατε στη σελίδα.",
dPlanL:(x)=>`Μονάδες του εθνικού σχεδίου του EGSUPF που θα έφερναν κατοίκους εντός ${gen(x)}:`,dPlanH:(x)=>["Μονάδα","Τόπος","Δήμος της μονάδας",`Κάτοικοι της περιοχής που αποκτούν πρόσβαση εντός ${gen(x)}`],dPlanNone:"Καμία από τις 20 μονάδες του σχεδίου για όλη την Ελλάδα δεν φτάνει στην περιοχή, γιατί το σχέδιο βάζει κάθε μονάδα εκεί όπου καλύπτει τους περισσότερους ανθρώπους. Μια μονάδα μέσα στον Δήμο μπορεί να δοκιμαστεί στη σελίδα, στην ενότητα «Τι θα γινόταν αν άνοιγε εδώ μια νέα μονάδα;», και τότε τυπώνεται εδώ.",
dWiL:(x)=>`Μονάδες που δοκιμάστηκαν στη σελίδα, με τους ηλικιωμένους και τα παιδιά της περιοχής που φέρνουν εντός ${gen(x)}:`,dWiH:["Μονάδα","Τόπος","Δήμος της μονάδας","Κάτοικοι της περιοχής (μόνη της)","Κάτοικοι της περιοχής (μαζί με τις προηγούμενες)"],
dHz:["Ποσοστό της Περιφερειακής Ενότητας που κάηκε, 2016 έως 2026","Κάτοικοι σε τετράγωνα που πλημμύρισαν με την κακοκαιρία Daniel"],dHzN:"Από το THRIVE (github.com/uomoathens/thrive), που μετρά τις πυρκαγιές από το Copernicus EFFIS και την πλημμύρα της κακοκαιρίας Daniel από το Copernicus EMS.",
dMeth:(d)=>`Ο πληθυσμός ανά ηλικία προέρχεται από το πλέγμα 1 km της απογραφής 2021 της Eurostat, που βασίζεται στην απογραφή της ΕΛΣΤΑΤ, και τα σύνολά του για την Ελλάδα αποκλίνουν από την ΕΛΣΤΑΤ το πολύ ${d}. Οι χρόνοι είναι η ταχύτερη διαδρομή με αυτοκίνητο σε δρόμους και γέφυρες του OpenStreetMap ως το πλησιέστερο δημόσιο γενικό νοσοκομείο, ποτέ με πλοίο, σε ελεύθερη κυκλοφορία. Νέα μονάδα σημαίνει σημείο πρώτης φροντίδας που μπορεί να δεχτεί ασθενείς· τα σοβαρά περιστατικά χρειάζονται και πάλι νοσοκομείο. Το προσωπικό, τα κτίρια και το κόστος δεν μπαίνουν στο μοντέλο. Οι κενές θέσεις ιατρών προέρχονται από τις προσκλήσεις και τα αποτελέσματα των Υγειονομικών Περιφερειών στη Διαύγεια. Οι θερινοί επισκέπτες προέρχονται από τις διανυκτερεύσεις σε ξενοδοχεία, ενοικιαζόμενα καταλύματα και κάμπινγκ της έρευνας STO12 της ΕΛΣΤΑΤ· δεν περιλαμβάνεται η βραχυχρόνια μίσθωση ιδιωτών. Οι προτάσεις για τον Δήμο στηρίζονται στις αρμοδιότητες του Κώδικα Τοπικής Αυτοδιοίκησης (ν. 5314/2026).`,
dMunH:["Δήμος","Κάτοικοι","65+ ή κάτω των 15","Πάνω από","Ποσοστό","Δήμος προτεραιότητας"],dLic:"© 2026 Δημήτρης Σαργιώτης. Με την επιφύλαξη παντός δικαιώματος. Οδικά δεδομένα © OpenStreetMap contributors, ODbL 1.0.",
areaH:"Η Περιφέρειά σας και ο Δήμος σας",areaL:"Επιλέξτε Περιφέρεια ή κατευθείαν Δήμο. Ο χάρτης, τα γραφήματα και το σχέδιο παρακάτω προσαρμόζονται στην επιλογή σας.",regionL:"Περιφέρεια",muniL:"Δήμος",allGr:"Όλη η Ελλάδα",allMun:"Όλοι οι Δήμοι",dlx:"Λήψη του αρχείου της Περιφέρειας (Excel)",
aRes:"Κάτοικοι (ΕΛΣΤΑΤ 2021)",aBeyond:(m)=>`Ηλικιωμένοι και παιδιά πάνω από ${m} από νοσοκομείο`,aNoH:"Χρειάζονται πλοίο για νοσοκομείο",aPrio:"Δήμοι προτεραιότητας",aMun:"Δήμοι",
mtbl:(x)=>["Δήμος","Κάτοικοι","65+ ή κάτω των 15",`Πάνω από ${x}`,"Ποσοστό","Δήμος προτεραιότητας"],ctbl:(x)=>["Κοινότητα","65+ ή κάτω των 15",`Πάνω από ${x}`,"Ποσοστό"],
worstC:"Κοινότητες με τους περισσότερους ηλικιωμένους και παιδιά μακριά από νοσοκομείο",unitsHelp:"Νέες μονάδες του σχεδίου που θα έφερναν κατοίκους του Δήμου εντός 45 λεπτών",noUnit:"Καμία από τις νέες μονάδες του σχεδίου για όλη την Ελλάδα δεν φτάνει σε αυτόν τον Δήμο. Το σχέδιο βάζει κάθε μονάδα εκεί όπου καλύπτει τους περισσότερους ανθρώπους, οπότε σπάνια επιλέγει Δήμο με κατοίκους μοιρασμένους σε πολλά μικρά χωριά.",noNeed:"Σχεδόν όλοι οι ηλικιωμένοι και τα παιδιά του Δήμου ζουν ήδη σε απόσταση έως 45 λεπτών από νοσοκομείο, οπότε το σχέδιο δεν χρειάζεται νέα μονάδα εδώ.",bestNote:"Ο υπολογισμός γίνεται με πραγματικούς χρόνους διαδρομής, για ένα κατοικημένο τετράγωνο σε κάθε περιοχή περίπου 5 επί 5 km, όπως στην ενότητα «Τι θα γινόταν αν άνοιγε εδώ μια νέα μονάδα;», όπου μπορείτε να δοκιμάσετε και άλλα σημεία.",prioYes:(x)=>`Δήμος προτεραιότητας: ανάμεσα στους Δήμους με οδική σύνδεση με νοσοκομείο, ανήκει στο 10% με το μεγαλύτερο ποσοστό, μαζί με όσους ισοβαθμούν, στα ${x}`,islYes:"Νησιωτικός Δήμος χωρίς οδική σύνδεση με νοσοκομείο: οι περισσότεροι κάτοικοι χρειάζονται πλοίο ή αεροδιακομιδή. Εδώ η λύση είναι μονάδα στο νησί και προγραμματισμένη διακομιδή με πλοίο ή αεροσκάφος.",
careH:"Περιφερειακά Ιατρεία: πόσο απέχει το πλησιέστερο ιατρείο του ΕΣΥ",careL:"Στα χωριά, το πρώτο σημείο φροντίδας είναι συχνά το Περιφερειακό Ιατρείο. Το EGSUPF παίρνει τα Περιφερειακά Ιατρεία από την επίσημη λίστα του Υπουργείου Υγείας, εντοπίζει το καθένα στον οικισμό ή στην κοινότητα με το ίδιο όνομα στην απογραφή 2021 της ΕΛΣΤΑΤ και υπολογίζει, για κάθε κατοικημένο τετράγωνο, τον χρόνο με αυτοκίνητο ως το πλησιέστερο ιατρείο του ΕΣΥ: Περιφερειακό Ιατρείο, Κέντρο Υγείας ή δημόσιο γενικό νοσοκομείο.",careN:"Ένα Περιφερειακό Ιατρείο μπαίνει στον χάρτη μόνο όταν στον Δήμο του υπάρχει ακριβώς ένας οικισμός ή μία κοινότητα της ΕΛΣΤΑΤ με το ίδιο όνομα. Όσα δεν εντοπίζονται με βεβαιότητα μένουν εκτός, και ο λόγος καταγράφεται στο αρχείο Excel. Όπου το όνομα γράφεται διαφορετικά στην ΕΛΣΤΑΤ (π.χ. Απείρανθος και Απεράθου), η αντιστοίχιση ελέγχθηκε μία προς μία. Κάθε ιατρείο τοποθετείται στον οικισμό του όπως εμφανίζεται στο OpenStreetMap, όταν μέσα στον Δήμο του υπάρχει μόνο ένας οικισμός με αυτό το όνομα· αλλιώς στο πιο πυκνοκατοικημένο τετράγωνο του 1 km της κοινότητάς του. Όσα ιατρεία δεν εμφανίζονται στην απογραφή με το όνομά τους (π.χ. Ψέριμος, Αρκοί) μπαίνουν στον χάρτη μόνο αν ο οικισμός τους υπάρχει μία φορά στο OpenStreetMap μέσα στον Δήμο τους. Τα Πολυδύναμα Περιφερειακά Ιατρεία περιλαμβάνονται όπου υπάρχει επίσημη λίστα: όλα της 2ης ΥΠΕ (Πειραιάς και νησιά του Αιγαίου) και της Σκύρου, των Στύρων και της Αλοννήσου από την 5η ΥΠΕ. Η λίστα του Υπουργείου για τα Περιφερειακά Ιατρεία είναι του Μαΐου 2022.",careT1:"Περιφερειακά Ιατρεία στον χάρτη",careT1s:(n,e)=>`από τα ${fmt(n)} της επίσημης λίστας· η ΕΛΣΤΑΤ μετρά ${fmt(e)} (2024)`,careT2:(m)=>`Ηλικιωμένοι και παιδιά που απέχουν πάνω από ${m} λεπτά από ιατρείο του ΕΣΥ`,careT2s:"σε όλη την Ελλάδα",careT3:"Νοσοκομεία · Κέντρα Υγείας · Περιφερειακά Ιατρεία",careT3s:"οι μονάδες που μετρούν στον υπολογισμό",careTbl:["Είδος","Υγειονομική Περιφέρεια (ΥΠΕ)","Στην επίσημη λίστα","Στον χάρτη","Ποσοστό"],careTm:"Πολυδύναμα Περιφερειακά Ιατρεία στον χάρτη",careTms:(n,e)=>`από τα ${fmt(n)} των επίσημων λιστών που έχουμε ως τώρα· η ΕΛΣΤΑΤ μετρά ${fmt(e)} (2024)`,glPpi:"Πολυδύναμο Περιφερειακό Ιατρείο",kPi:"Περιφερειακό Ιατρείο",kPpi:"Πολυδύναμο",vCare:"Λεπτά με αυτοκίνητο ως το πλησιέστερο ιατρείο του ΕΣΥ (Περιφερειακό Ιατρείο, Κέντρο Υγείας ή νοσοκομείο)",noCareC:"Δεν υπάρχει οδική πρόσβαση σε ιατρείο του ΕΣΥ",glPi:"Περιφερειακό Ιατρείο",glPiL:"Περιφερειακό ή Πολυδύναμο Περιφερειακό Ιατρείο",careC:"Λεπτά ως ιατρείο του ΕΣΥ",aCare:"Λεπτά ως το πλησιέστερο ιατρείο του ΕΣΥ",aCareS:(n,m)=>n==null?"μέσος χρόνος":`μέσος χρόνος· ${fmt(n)} ηλικιωμένοι και παιδιά απέχουν πάνω από ${m} λεπτά`,
prH:"Κέντρα Υγείας: η πρώτη φροντίδα, ελεγμένη με την ΕΛΣΤΑΤ",prL:"Για τους περισσότερους κατοίκους, το πρώτο σημείο φροντίδας είναι το Κέντρο Υγείας, όχι το νοσοκομείο. Το EGSUPF παίρνει τα Κέντρα Υγείας από τις επίσημες λίστες που δημοσιεύουν οι Υγειονομικές Περιφέρειες (ΥΠΕ) του Υπουργείου Υγείας, τοποθετεί το καθένα στον χάρτη και λαμβάνει υπόψη μια Περιφέρεια μόνο όπου ο αριθμός τους συμφωνεί με την απογραφή Κέντρων Υγείας της ΕΛΣΤΑΤ. Όπου δεν υπήρχε επίσημη λίστα, χρησιμοποιεί το OpenStreetMap με τον ίδιο έλεγχο. Ο χρόνος ως την πρώτη φροντίδα είναι ο χρόνος με αυτοκίνητο ως το πλησιέστερο Κέντρο Υγείας ή δημόσιο γενικό νοσοκομείο.",
prT1:"Κέντρα Υγείας που βρέθηκαν",prT2:"Περιφέρειες όπου ο αριθμός συμφωνεί με την ΕΛΣΤΑΤ",prT3:(x)=>`Ηλικιωμένοι και παιδιά πάνω από ${x} από πρώτη φροντίδα`,prT3s:"στις Περιφέρειες που πέρασαν τον έλεγχο",
prTbl:["Περιφέρεια","Πηγή","ΕΛΣΤΑΤ 2024","Βρέθηκαν","Διαφορά","Επιτρεπτή απόκλιση","Χρησιμοποιείται"],prSrc:["επίσημη λίστα της ΥΠΕ","OpenStreetMap"],prN:"ΕΛΣΤΑΤ, Απογραφή Κέντρων Υγείας 2024 (δημοσίευση 25 Ιουνίου 2025): 312 Κέντρα Υγείας. Μια Περιφέρεια χρησιμοποιείται μόνο αν ο αριθμός των Κέντρων Υγείας που βρέθηκαν διαφέρει από τον αριθμό της ΕΛΣΤΑΤ το πολύ 15% (και τουλάχιστον 2 μονάδες). Σε όποια Περιφέρεια δεν περνά τον έλεγχο, οι Δήμοι δεν δείχνουν χρόνο ως την πρώτη φροντίδα, ώστε να μη δείξουν λάθος. Επίσημες λίστες και των επτά Υγειονομικών Περιφερειών, ανάκτηση 7 Δεκεμβρίου 2026. Δεδομένα χάρτη © OpenStreetMap contributors, ODbL 1.0.",
aPri:"Λεπτά ως την πρώτη φροντίδα",aPriS:"μέσος χρόνος ως Κέντρο Υγείας ή νοσοκομείο",aPriNo:"δεν υπολογίστηκε",aPriNoS:"τα Κέντρα Υγείας που βρέθηκαν δεν συμφωνούν με την ΕΛΣΤΑΤ για αυτή την Περιφέρεια",vPri:"Λεπτά με αυτοκίνητο ως την πρώτη φροντίδα (Κέντρο Υγείας ή νοσοκομείο)",priNot:"Δεν υπολογίστηκε για αυτή την Περιφέρεια",priC:"Λεπτά ως πρώτη φροντίδα",dK5:(x)=>`Πάνω από ${x} από πρώτη φροντίδα`,
dzH:"Σενάρια καταστροφής: τι θα γινόταν αν μια πλημμύρα ή πυρκαγιά του παρελθόντος συνέβαινε σήμερα",dzL:"Επιλέξτε ένα πραγματικό γεγονός που έπληξε την Ελλάδα. Όλοι οι δρόμοι μέσα στην έκταση που πλημμύρισε ή κάηκε, όπως την κατέγραψαν οι δορυφόροι, θεωρούνται κλειστοί, και ο χρόνος ως το πλησιέστερο δημόσιο γενικό νοσοκομείο που λειτουργεί υπολογίζεται ξανά για κάθε κατοικημένο τετράγωνο. Ο χάρτης δείχνει ποιοι βρίσκονται μέσα στην πληγείσα περιοχή, ποιοι μένουν χωρίς οδική πρόσβαση σε νοσοκομείο και ποιοι θα χρειάζονταν πολύ περισσότερο χρόνο.",dzSelL:"Γεγονός",
dzT1f:"Ηλικιωμένοι και παιδιά μέσα στην καμένη έκταση",dzT2sf:(v)=>`ηλικιωμένοι και παιδιά εκτός της καμένης έκτασης· ${v} κάτοικοι συνολικά`,dzT3f:(x)=>`Ξεπερνούν τα ${x} λόγω της πυρκαγιάς`,dzFactsF:(a,k,h,n)=>`Καμένη έκταση: ${a} km². Δρόμοι κλειστοί όσο καίει: ${k} km. Νοσοκομεία μέσα στην καμένη έκταση: ${h}.`+(n?` Πριν δημοσιευτεί οποιοσδήποτε αριθμός, ελέγχθηκε σε ${n} δρόμους ότι οι διαδρομές πράγματι τους αποφεύγουν.`:""),dzL1f:"Μέσα στην καμένη έκταση",dzAfterF:"Κατά την πυρκαγιά",dzFire:"μέσα στην καμένη έκταση",dzShareF:"Μέρος του τετραγώνου που κάηκε",dzTblF:(x)=>["Δήμος","Περιφέρεια","Ηλικιωμένοι και παιδιά στην καμένη έκταση","Χωρίς οδική πρόσβαση","Ξεπερνούν τα "+x,"Καθυστερούν"],
dDf:(e,n,a,b,c)=>`${e}, αν επέστρεφε σήμερα (${n}): ${a} ηλικιωμένοι και παιδιά της περιοχής θα ήταν μέσα στην καμένη έκταση, ${b} θα έμεναν χωρίς οδική πρόσβαση σε νοσοκομείο όσο καίει και ${c} θα ξεπερνούσαν τα 45 λεπτά ή θα καθυστερούσαν 10 λεπτά ή περισσότερο.`,
dzT1:"Ηλικιωμένοι και παιδιά μέσα στο νερό",dzT1s:(v)=>`${v} κάτοικοι συνολικά`,dzT2:"Μένουν χωρίς οδική πρόσβαση σε νοσοκομείο",dzT2s:(v)=>`ηλικιωμένοι και παιδιά εκτός της πλημμύρας· ${v} κάτοικοι συνολικά`,dzT3:(x)=>`Ξεπερνούν τα ${x} λόγω της πλημμύρας`,dzT4:(d)=>`Καθυστερούν ${d} λεπτά ή περισσότερο`,dzT4s:(v)=>`οι μισοί καθυστερούν πάνω από ${v} λεπτά`,
dzFacts:(a,k,h,n)=>`Πλημμυρισμένη έκταση: ${a} km². Κλειστοί δρόμοι: ${k} km. Νοσοκομεία μέσα στο νερό: ${h}.`+(n?` Πριν δημοσιευτεί οποιοσδήποτε αριθμός, ελέγχθηκε σε ${n} δρόμους ότι οι διαδρομές πράγματι τους αποφεύγουν.`:""),
dzL1:"Μέσα στο νερό",dzL2:"Χωρίς οδική πρόσβαση σε νοσοκομείο",dzL3:(x,d)=>`Ξεπερνούν τα ${x} ή καθυστερούν ${d}+ λεπτά`,dzL0:"Δεν επηρεάζονται",dzNoRoad:"χωρίς οδική πρόσβαση",dzWater:"μέσα στο νερό",dzBefore:"Σήμερα",dzAfter:"Με την πλημμύρα",dzShareW:"Μέρος του τετραγώνου στο νερό",
dzTblH:"Οι Δήμοι που πλήττονται περισσότερο",dzTbl:(x)=>["Δήμος","Περιφέρεια","Ηλικιωμένοι και παιδιά στο νερό","Χωρίς οδική πρόσβαση","Ξεπερνούν τα "+x,"Καθυστερούν"],dzNone:"Κανένας Δήμος της Περιφέρειας που επιλέξατε δεν επηρεάζεται από αυτό το γεγονός.",
dzN:"Οι πλημμύρες είναι αυτές που χαρτογράφησε η Υπηρεσία Διαχείρισης Εκτάκτων Αναγκών Copernicus και μέτρησε το THRIVE (Daniel, ενεργοποίηση EMSR692, με τρεις ορισμούς ώστε κανένα συμπέρασμα να μη στηρίζεται σε έναν μόνο). Οι πυρκαγιές είναι οι καμένες εκτάσεις του Ευρωπαϊκού Συστήματος Πληροφοριών για τις Δασικές Πυρκαγιές (Copernicus EFFIS). Οι δρόμοι κλείνουν μέσα στη χαρτογραφημένη έκταση· γέφυρες και σήραγγες μένουν ανοιχτές, και ζημιές εκτός αυτής δεν είναι γνωστές. Στις πυρκαγιές οι δρόμοι κλείνουν όσο καίει και ανοίγουν μετά.",
dD:(e,n,a,b,c)=>`${e}, αν επέστρεφε σήμερα (${n}): ${a} ηλικιωμένοι και παιδιά της περιοχής θα ήταν μέσα στο νερό, ${b} θα έμεναν χωρίς οδική πρόσβαση σε νοσοκομείο και ${c} θα ξεπερνούσαν τα 45 λεπτά ή θα καθυστερούσαν 10 λεπτά ή περισσότερο.`,
wiH:"Τι θα γινόταν αν άνοιγε εδώ μια νέα μονάδα;",wiL:"Κάντε κλικ σε οποιοδήποτε σημείο του χάρτη για να τοποθετήσετε μια νέα μονάδα υγείας και δείτε αμέσως πόσους ηλικιωμένους και πόσα παιδιά θα έφερνε εντός του χρόνου που επιλέγετε. Μπορείτε να τοποθετήσετε έως πέντε μονάδες και να τις συγκρίνετε. Τα πιο σκούρα τετράγωνα δείχνουν πού μία μονάδα θα βοηθούσε περισσότερο. Επιλέξτε επίσης αν μετράτε την απόσταση από νοσοκομείο ή από πρώτη φροντίδα (Κέντρο Υγείας ή νοσοκομείο).",wiThrL:"Όριο χρόνου με αυτοκίνητο",wiHeatL:"Δείξε πού θα βοηθούσε περισσότερο μια μονάδα",wiClear:"Αφαίρεση όλων των μονάδων",
wiT1:(x)=>`Ηλικιωμένοι και παιδιά που αποκτούν πρόσβαση εντός ${gen(x)}`,wiT1s:(n)=>`από τους ${fmt(n)} που σήμερα απέχουν περισσότερο`,wiT2r:"Από αυτούς στην Περιφέρεια που επιλέξατε",wiT2m:"Από αυτούς στον Δήμο που επιλέξατε",wiT2:"Δήμοι που ωφελούνται",wiT3:"Μονάδες που δοκιμάζετε",
wiHere:"Μονάδα εδώ",wiAlone:"Μόνη της",wiMore:"Επιπλέον των άλλων μονάδων σας",wiClick:"Κάντε κλικ για να την προσθέσετε",wiRemove:"Κάντε κλικ για να την αφαιρέσετε",wiNone:"Δεν υπάρχει κατοικημένο σημείο εδώ κοντά· πλησιάστε σε χωριό ή πόλη.",wiMax:"Έως πέντε μονάδες· αφαιρέστε μία για να προσθέσετε άλλη.",wiFail:"Δεν φορτώθηκαν οι χρόνοι διαδρομής αυτού του εργαλείου.",wiStart:"Κάντε κλικ στον χάρτη για να τοποθετήσετε την πρώτη μονάδα.",
wiTbl:(x)=>["Μονάδα","Τόπος","Δήμος","Μόνη της","Επιπλέον των προηγούμενων",""],wiMun:(x)=>`Δήμοι που ωφελούνται, με όσους έρχονται εντός ${gen(x)}`,wiMunTbl:(x)=>["Δήμος","Περιφέρεια",`Έρχονται εντός ${gen(x)}`],
wiLegNew:"Αποκτούν πρόσβαση με τις μονάδες σας",wiLegFar:"Παραμένουν μακριά",wiLegOk:"Έχουν ήδη πρόσβαση",wiLegHeat:"Πόσους θα κάλυπτε μια μονάδα εκεί",
wiN:"Μονάδα εδώ σημαίνει σημείο πρώτης φροντίδας που μπορεί να δεχτεί ασθενείς, όπως στο σχέδιο παραπάνω. Οι χρόνοι είναι με αυτοκίνητο στους δρόμους του OpenStreetMap, υπολογισμένοι για ένα κατοικημένο τετράγωνο σε κάθε περιοχή περίπου 5 επί 5 km, και το κλικ σας αντιστοιχίζεται στο πλησιέστερο από αυτά. Μια μονάδα βοηθά μόνο όσους μπορούν να φτάσουν σε αυτή με αυτοκίνητο· οι διαδρομές δεν χρησιμοποιούν ποτέ πλοίο. Οι αριθμοί μετρούν κατοίκους 65+ ή κάτω των 15 από το πλέγμα της απογραφής 2021.",
planH:"Σχέδιο: πού να ανοίξουν νέες μονάδες υγείας ώστε να αποκτήσουν πρόσβαση οι περισσότεροι",planL:"Επιλέξτε πόσες νέες μονάδες θα μπορούσε να ανοίξει το σύστημα υγείας (Κέντρο Υγείας με επείγοντα, ενισχυμένο Περιφερειακό Ιατρείο ή κινητή μονάδα). Επιλέξτε επίσης τι μετράμε: νοσοκομείο εντός 45 λεπτών ή πρώτη φροντίδα (Κέντρο Υγείας ή νοσοκομείο) εντός 30 λεπτών. Ο χάρτης δείχνει τους ηλικιωμένους και τα παιδιά που μένουν μακριά: με μπλε όσους οι μονάδες θα έφερναν σε πρόσβαση, με πορτοκαλί όσους μένουν μακριά. Οι μονάδες προστίθενται μία μία, η καθεμία εκεί όπου καλύπτει τους περισσότερους ακάλυπτους, με πραγματικούς χρόνους διαδρομής. Με την επιλογή «πρώτα οι πιο απομακρυσμένοι», κάθε άνθρωπος μετρά ανάλογα με το πόσο απέχει σήμερα από νοσοκομείο, έως δύο ώρες, ώστε οι ορεινές και νησιωτικές περιοχές να έχουν μεγαλύτερο βάρος.",
unitsL:"Νέες μονάδες",pBeyond:(x,m)=>m==="p"?`Ηλικιωμένοι και παιδιά που σήμερα απέχουν πάνω από ${x} από πρώτη φροντίδα`:`Ηλικιωμένοι και παιδιά που σήμερα απέχουν πάνω από ${x} από νοσοκομείο`,pChecked:"στις Περιφέρειες όπου τα Κέντρα Υγείας συμφωνούν με την ΕΛΣΤΑΤ",modeL:"Μετράμε την απόσταση από",modeH:"Νοσοκομείο",modeP:"Πρώτη φροντίδα (Κέντρο Υγείας ή νοσοκομείο)",modeR:"Νοσοκομείο, πρώτα οι πιο απομακρυσμένοι",alreadyH:(m)=>`Ήδη εντός ${m} λεπτών από νοσοκομείο`,alreadyP:(m)=>`Ήδη εντός ${m} λεπτών από πρώτη φροντίδα`,dNearH:"Πού δίνεται σήμερα η πρώτη φροντίδα",dNearL:"Για κάθε τετράγωνο του Δήμου βρίσκουμε το Κέντρο Υγείας ή δημόσιο γενικό νοσοκομείο όπου φτάνει κανείς πιο γρήγορα με αυτοκίνητο. Ο πίνακας δείχνει πόσοι ηλικιωμένοι και παιδιά εξυπηρετούνται από κάθε σημείο και τον μέσο χρόνο διαδρομής των κατοίκων.",dNearTbl:["Σημείο πρώτης φροντίδας","Είδος","Ηλικιωμένοι και παιδιά","Μέσος χρόνος (λεπτά)"],kindC:"Κέντρο Υγείας",kindH:"Νοσοκομείο",pReached:(k,x)=>`Εντός ${gen(x)} με ${k} ${k===1?"μονάδα":"μονάδες"}`,pLeft:"Μένουν μακριά",pIsl:(v)=>`από αυτούς ${v} χωρίς οδική πρόσβαση σε νοσοκομείο`,
reachedC:"Αποκτούν πρόσβαση",leftC:"Μένουν μακριά",unitC:"Νέα μονάδα",curveH:"Τι κερδίζουμε με κάθε επιπλέον μονάδα (ποσοστό των ηλικιωμένων και παιδιών χωρίς πρόσβαση που καλύπτεται)",
ptbl:["Μονάδα","Τόπος","Δήμος","Περιφέρεια","Αποκτούν πρόσβαση","65+","Κάτω των 15","Σωρευτικά (%)","Δήμοι που ωφελούνται περισσότερο"],
planN:"Οι χρόνοι είναι με αυτοκίνητο στους δρόμους του OpenStreetMap. Μια μονάδα δίνει πρώτη φροντίδα· τα σοβαρά περιστατικά χρειάζονται και πάλι νοσοκομείο. Το προσωπικό, τα κτίρια και το κόστος δεν μπαίνουν στο μοντέλο: το σχέδιο δείχνει πού μια μονάδα θα έφτανε στους περισσότερους, και η απόφαση μένει στις υγειονομικές αρχές. Τα μικρά νησιά σπάνια μπαίνουν στο σχέδιο, γιατί μια μονάδα εκεί καλύπτει μόνο τους δικούς τους κατοίκους· για αυτά η απάντηση είναι μονάδα στο νησί, οργανωμένη μεταφορά με πλοίο ή αεροσκάφος, ή και τα δύο.",
sitesPlanL:"Αυτές είναι οι μονάδες του σχεδίου παραπάνω. Για την επιλεγμένη μονάδα οι μπάρες δείχνουν πόσο κάθε παράγοντας ανεβάζει (δεξιά) ή κατεβάζει (αριστερά) το ποσοστό χωρίς πρόσβαση που προβλέπει το μοντέλο εκεί, σε σύγκριση με μια τυπική περιοχή της Ελλάδας.",
F:{population:"Κάτοικοι",share65:"Ποσοστό 65+",share15:"Ποσοστό κάτω των 15",employment:"Ποσοστό απασχόλησης",minutes:"Λεπτά ως το νοσοκομείο",island:"Για νοσοκομείο χρειάζεται πλοίο",burnt:"Ποσοστό της Περιφερειακής Ενότητας που κάηκε",flood:"Ποσοστό που πλημμύρισε με την κακοκαιρία Daniel"},yesno:["όχι","ναι"]}};
let L=(()=>{try{return localStorage.getItem("egsupf-lang")}catch(x){return null}})()||((navigator.language||"").startsWith("el")?"el":"en");
const t=(k)=>T[L][k];
const loc=()=>L==="el"?"el-GR":"en-GB";
const fmt=(v)=>v==null?"n/a":Number(v).toLocaleString(loc(),{maximumFractionDigits:0});
const PS=()=>L==="el"?"%":" %";
const pctn=(v)=>v==null?"n/a":Math.round(v*100)+PS();
const pct=(v,d=1)=>v==null?"n/a":(v*100).toLocaleString(loc(),{minimumFractionDigits:d,maximumFractionDigits:d})+PS();
const pcv=(v)=>v==null?"n/a":v.toLocaleString(loc(),{maximumFractionDigits:v>0&&v<1?2:1})+PS();
const css=(n)=>getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(n).trim();
const NS="http://www.w3.org/2000/svg";
function el(tag,attrs,parent){const e=document.createElementNS(NS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);if(parent)parent.appendChild(e);return e}
function tip(box,key,html,ev){if(box._key!==key){box.innerHTML=html;box._key=key;box._w=box.offsetWidth;box._h=box.offsetHeight}const p=box.parentElement.getBoundingClientRect();const cx=ev.clientX-p.left,cy=ev.clientY-p.top;let x=cx+16,y=cy+16;if(x+box._w>p.width)x=cx-box._w-16;if(x<0)x=0;box.style.transform=`translate(${Math.round(x)}px,${Math.round(y)}px)`;box.classList.add("on")}
function hide(box){box.classList.remove("on");box._key=null}
function onMove(node,fn,leave){let last=null,raf=0;node.addEventListener("mousemove",e=>{last=e;if(!raf)raf=requestAnimationFrame(()=>{raf=0;fn(last)})});node.addEventListener("mouseleave",()=>{if(raf){cancelAnimationFrame(raf);raf=0}leave()})}
function row(a,b){return `<div class="row"><span>${a}</span><span>${b}</span></div>`}
const mid=D.mins.length?D.mins[1]:D.kms[1];
const lab=(s)=>s.endsWith("min")?s.replace("min",L==="el"?" λεπτά":" minutes"):s.replace("km"," km");
function gen(x){return String(x).replace(" λεπτά"," λεπτών")}
const usedFam=(f)=>{const R=D.dimoi.filter(d=>!d.isl&&!String(d.code).startsWith("99"));const n=Math.max(1,Math.ceil(.1*R.length));const u=f.filter(s=>R.filter(d=>(d.share[s]||0)>=1-1e-9).length<=n);return u.length?u:f}; const prioLab=(f)=>{const u=usedFam(f);const out=f.filter(s=>!u.includes(s));if(!out.length)return listLab(f);const R=D.dimoi.filter(d=>!d.isl&&!String(d.code).startsWith("99"));const k=R.filter(d=>(d.share[out[0]]||0)>=1-1e-9).length;return listLab(u)+(L==="el"?` (στα ${listLab(out)} απέχουν όλοι οι ηλικιωμένοι και τα παιδιά σε ${fmt(k)} Δήμους, οπότε το όριο αυτό δεν τους ξεχωρίζει)`:` (beyond ${listLab(out)} all older people and children live in ${fmt(k)} municipalities, so that threshold cannot tell them apart)`)}; const when=(g)=>{const z=new Date(String(g).replace(" UTC","Z").replace(" ","T"));return isNaN(z)?g:z.toLocaleString(loc(),{day:"numeric",month:"long",year:"numeric",hour:"2-digit",minute:"2-digit",hourCycle:"h23",timeZone:"Europe/Athens"})+(L==="el"?" (ώρα Ελλάδας)":" (Greek time)")}; const listLab=(f)=>{const n=f.map(x=>parseInt(x));const u=f[0]&&f[0].endsWith("min")?(L==="el"?" λεπτά":" minutes"):" km";return n.length>1?n.slice(0,-1).join(", ")+(L==="el"?" και ":" and ")+n[n.length-1]+u:n.join("")+u};
function texts(){document.documentElement.lang=L;document.querySelectorAll("[data-t]").forEach(n=>{const v=t(n.dataset.t);if(typeof v==="string")n.innerHTML=v});document.getElementById("meta").textContent=t("meta")(D)}
function tiles(){const pr=D.dimoi.filter(d=>d.priority).length;const a=D.mins.length?D.mins[0]:D.kms[0],c=D.mins.length?D.mins[2]:D.kms[2];
const fam=D.mins.length?D.mins:D.kms;const items=[[t("t1")(lab(a)),fmt(D.under[a]),t("t1s")(D.underShare[a])],[t("t2")(lab(c)),fmt(D.under[c]),t("t2s")(D.underShare[c])],[t("t3"),fmt(D.noHosp),t("t3s")],[t("t4"),fmt(pr),t("t4s")(listLab(usedFam(fam)))],[t("t5"),fmt(D.dimoi.filter(d=>d.isl).length),t("t5s")]];
document.getElementById("tiles").innerHTML=items.map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]}</div></div>`).join("")}
function grEl(g){const M=["January","February","March","April","May","June","July","August","September","October","November","December"],G=["Ιανουαρίου","Φεβρουαρίου","Μαρτίου","Απριλίου","Μαΐου","Ιουνίου","Ιουλίου","Αυγούστου","Σεπτεμβρίου","Οκτωβρίου","Νοεμβρίου","Δεκεμβρίου"];let x=String(g).replace(/version/i,"έκδοση");M.forEach((m,i)=>{x=x.replace(m,G[i]).replace(m.slice(0,3)+" ",G[i]+" ")});return x}
function chkName(n){if(L!=="el")return n;const T={"Resident population, 2021 census":"Μόνιμος πληθυσμός, απογραφή 2021","Residents aged 65 and over, 2021 census":"Κάτοικοι 65 ετών και άνω, απογραφή 2021","Municipalities whose population on the 1 km grid is within 25 % of the 2021 census":"Δήμοι των οποίων ο πληθυσμός στο πλέγμα του 1 km απέχει έως 25% από την απογραφή 2021"};return T[n]||n}
function checks(){const h=t("chk");let s=`<table><tr>${h.map(x=>`<th>${x}</th>`).join("")}</tr>`;let ok=true;D.checks.forEach(c=>{ok=ok&&c.ok;const share=/^Municipalities whose/.test(c.name);const dcol=share?(L==="el"?`${pct(c.got/c.official)} των Δήμων (όριο ${pct(1-c.tol)})`:`${pct(c.got/c.official)} of municipalities (limit ${pct(1-c.tol)})`):`${(c.diff*100).toLocaleString(loc(),{minimumFractionDigits:2,maximumFractionDigits:2,signDisplay:"always"})} %`;s+=`<tr><td>${chkName(c.name)}</td><td>${fmt(c.got)}</td><td>${fmt(c.official)}</td><td>${dcol}</td><td>${c.ok?t("yes"):t("no")}</td></tr>`});s+="</table>";s+=`<div class="verdict">${ok?t("verdictOk"):t("verdictNo")}</div>`;document.getElementById("checks").innerHTML=s}
const BINS=[[0,15],[15,30],[30,45],[45,60],[60,90],[90,1e9]];const CBINS=[[0,5],[5,10],[10,15],[15,20],[20,30],[30,1e9]];const KBINS=[[0,5],[5,10],[10,20],[20,30],[30,45],[45,1e9]];
function binColor(v,bins){for(let i=0;i<bins.length;i++)if(v<bins[i][1])return css("--q"+(i+1));return css("--q6")}
const grid=new Map();D.cells.forEach((c,i)=>grid.set(c[0]*100000+c[1],i));
let SEL={region:"",muni:""};let VIEW={x0:0,y0:0,w:D.nx,h:D.ny};
const muniIdx=new Map();D.dimoi.forEach((d,i)=>muniIdx.set(d.code,i));
function inSel(c){const d=D.dimoi[c[6]];if(!d)return !SEL.region;if(SEL.muni)return d.code===SEL.muni;if(SEL.region)return d.region===SEL.region;return true}
let VIEWR={x0:0,y0:0,w:D.nx,h:D.ny};
function setView(){const m0=SEL.muni;SEL.muni="";box();VIEWR=VIEW;SEL.muni=m0;if(m0)box()}
function box(){if(!SEL.region&&!SEL.muni){VIEW={x0:0,y0:0,w:D.nx,h:D.ny};return}let a=1e9,b=1e9,c2=-1e9,d2=-1e9;D.cells.forEach(c=>{if(inSel(c)){a=Math.min(a,c[0]);b=Math.min(b,c[1]);c2=Math.max(c2,c[0]);d2=Math.max(d2,c[1])}});if(a>c2){VIEW={x0:0,y0:0,w:D.nx,h:D.ny};return}const m=Math.max(6,Math.round(Math.max(c2-a,d2-b)*0.08));a-=m;b-=m;c2+=m;d2+=m;let w=c2-a+1,h=d2-b+1;const ar=D.nx/D.ny;if(w/h<ar){const nw=h*ar;a-=(nw-w)/2;w=nw}else{const nh=w/ar;b-=(nh-h)/2;h=nh}VIEW={x0:a,y0:b,w,h}}
function views(){const v=document.getElementById("view");const cur=v.value;let o=[];if(D.road.used)o.push(["min",t("vMin")]);if(D.primary)o.push(["pmin",t("vPri")]);if(D.care)o.push(["cmin",t("vCare")]);o.push(["km",t("vKm")]);if(D.road.used)D.mins.forEach(m=>o.push(["thr"+parseInt(m),t("vThr")(parseInt(m))]));v.innerHTML=o.map(x=>`<option value="${x[0]}">${x[1]}</option>`).join("");v.value=o.some(x=>x[0]===cur)?cur:o[0][0]}
function cellCol(c,v,none,orange){let col;if(v==="cmin"){col=c[9]===-2?none:(c[9]<0?orange:binColor(c[9],CBINS))}else if(v==="pmin"){col=c[8]===-2?none:(c[8]<0?orange:binColor(c[8],BINS))}else if(v==="min"){col=c[2]<0?orange:binColor(c[2],BINS)}else if(v==="km"){col=c[3]<0?orange:binColor(c[3],KBINS)}else{const th=parseInt(v.slice(3));col=c[2]<0?orange:(c[2]>th?css("--q5"):none)}return col}
function mapLegend(v){const none=css("--none"),orange=css("--s2");const lg=document.getElementById("mapLegend");let items=[];if(v==="min"||v==="km"||v==="pmin"||v==="cmin"){const b=v==="km"?KBINS:(v==="cmin"?CBINS:BINS);const u=v!=="km"?(L==="el"?" λεπτά":" min"):" km";b.forEach((x,i)=>items.push([css("--q"+(i+1)),x[1]>1e8?`> ${x[0]}${u}`:`${x[0]} to ${x[1]}${u}`.replace(" to ",L==="el"?" έως ":" to ")]))}else{const th=parseInt(v.slice(3));items.push([none,`${t("within")} ${th}${L==="el"?" λεπτών":" min"}`]);items.push([css("--q5"),`${t("beyond")} ${th}${L==="el"?" λεπτά":" min"}`])}items.push([orange,v==="cmin"?t("noCareC"):t("noHospC")]);if(v==="pmin")items.push([none,t("priNot")]);lg.innerHTML=items.map(i=>`<span><i class="sq" style="background:${i[0]}"></i>${i[1]}</span>`).join("")+(GM.on?`<span><i class="dot" style="background:${css("--text-primary")};border:2px solid ${css("--surface-1")}"></i>${t("glHosp")}</span><span><i class="dot" style="background:${css("--surface-1")};border:2px solid ${css("--text-primary")}"></i>${t("glHc")}</span>${D.pi&&D.pi.length?`<span><i class="dot" style="background:${css("--s1")};border:2px solid ${css("--surface-1")}"></i>${t("glPiL")}</span>`:""}<span>${t("glZoom")}</span>`:"")+(D.model?`<span><i class="dot" style="background:transparent;border:2px solid ${css("--text-primary")}"></i>${t("sitesMap")}</span>`:"");}
function cellTip(best){const c=D.cells[best];const d=D.dimoi[c[6]]||{};return `<b>${D.communities[c[7]]}</b>`+row(t("muni"),d.name||"")+row(t("mins"),c[2]<0?t("sea"):fmt(c[2]))+row(t("km"),c[3]<0?t("sea"):fmt(c[3])+" km")+(D.primary?row(t("priC"),c[8]===-2?t("aPriNo"):(c[8]<0?t("sea"):fmt(c[8]))):"")+(D.care?row(t("careC"),c[9]<0?t("sea"):fmt(c[9])):"")+row(t("res"),fmt(c[4]))+row(t("vul"),fmt(c[5]))}
function drawCanvas(){document.getElementById("map").classList.remove("gl-on");GM.on=false;const cv=document.getElementById("cv");const w=document.getElementById("map").clientWidth;const s=w/VIEW.w;const h=Math.ceil(VIEW.h*s);const r=window.devicePixelRatio||1;cv.width=w*r;cv.height=h*r;cv.style.height=h+"px";const ov=document.getElementById("cvh");ov.width=w*r;ov.height=h*r;ov.style.width=w+"px";ov.style.height=h+"px";ov.getContext("2d").setTransform(r,0,0,r,0,0);ov._last=null;hide(document.getElementById("mapTip"));const g=cv.getContext("2d");g.scale(r,r);g.fillStyle=css("--surface-1");g.fillRect(0,0,w,h);const v=document.getElementById("view").value;const none=css("--none"),orange=css("--s2"),blue=css("--q2");const sz=Math.max(s,1.2);
const dim=SEL.region||SEL.muni;D.cells.forEach(c=>{if(dim&&!inSel(c)){g.globalAlpha=.15}else g.globalAlpha=1;const col=cellCol(c,v,none,orange);g.fillStyle=col;g.fillRect((c[0]-VIEW.x0)*s,(c[1]-VIEW.y0)*s,sz,sz)});g.globalAlpha=1;
mapLegend(v);cv._s=s;
if(D.model){g.lineWidth=2;g.strokeStyle=css("--text-primary");g.fillStyle=css("--text-primary");g.font="600 11px system-ui,sans-serif";D.model.sites.forEach(x=>{const cx=(x.ix+.5-VIEW.x0)*s,cy=(x.iy+.5-VIEW.y0)*s;g.beginPath();g.arc(cx,cy,Math.max(6,15*s/2),0,Math.PI*2);g.stroke();g.fillText(String(x.rank),cx+Math.max(7,15*s/2)+2,cy+4)})}}
function mapHover(ev){const cv=document.getElementById("cv");const r=cv.getBoundingClientRect();const s=cv._s;const fx=VIEW.x0+(ev.clientX-r.left)/s,fy=VIEW.y0+(ev.clientY-r.top)/s;const ix=Math.floor(fx),iy=Math.floor(fy);const on=document.getElementById("mapTip").classList.contains("on");const R=Math.max(3,Math.ceil((on?40:24)/s));let best=-1,bd=1e9;for(let dx=-R;dx<=R;dx++)for(let dy=-R;dy<=R;dy++){const i=grid.get((ix+dx)*100000+iy+dy);if(i===undefined)continue;const c=D.cells[i];const d=(c[0]+.5-fx)**2+(c[1]+.5-fy)**2;if(d<bd){bd=d;best=i}}const box=document.getElementById("mapTip");if(best<0){mapLeave();return}const c=D.cells[best];const d=D.dimoi[c[6]]||{};tip(box,"m"+best,cellTip(best),ev);const ov=document.getElementById("cvh");if(ov._last!==best){const g=ov.getContext("2d");g.clearRect(0,0,ov.width,ov.height);const z=Math.max(s,4);const cx=(c[0]+.5-VIEW.x0)*s,cy=(c[1]+.5-VIEW.y0)*s;g.lineWidth=2;g.strokeStyle=css("--text-primary");g.strokeRect(cx-z/2-2,cy-z/2-2,z+4,z+4);ov._last=best}}
function mapLeave(){hide(document.getElementById("mapTip"));const ov=document.getElementById("cvh");ov.getContext("2d").clearRect(0,0,ov.width,ov.height);ov._last=null}
const LAEA=(()=>{const a=6378137,e2=.0066943800229,e=Math.sqrt(e2),r=Math.PI/180,p0=52*r,l0=10*r;const q=s=>(1-e2)*(s/(1-e2*s*s)-Math.log((1-e*s)/(1+e*s))/(2*e));const qp=q(1),b1=Math.asin(q(Math.sin(p0))/qp),Rq=a*Math.sqrt(qp/2),Dd=a*Math.cos(p0)/Math.sqrt(1-e2*Math.sin(p0)**2)/(Rq*Math.cos(b1));return(X,Y)=>{const x=X-4321000,y=Y-3210000;const rho=Math.hypot(x/Dd,Dd*y);if(rho<1e-9)return[10,52];const C=2*Math.asin(rho/(2*Rq));const qq=qp*(Math.cos(C)*Math.sin(b1)+Dd*y*Math.sin(C)*Math.cos(b1)/rho);const lam=l0+Math.atan2(x*Math.sin(C),Dd*rho*Math.cos(b1)*Math.cos(C)-Dd*Dd*y*Math.sin(b1)*Math.sin(C));let ph=Math.asin(qq/2);for(let k=0;k<8;k++){const s=Math.sin(ph);ph+=(1-e2*s*s)**2/(2*Math.cos(ph))*(qq/(1-e2)-s/(1-e2*s*s)+Math.log((1-e*s)/(1+e*s))/(2*e))}return[lam/r,ph/r]}})();
const GM={m:null,on:false,ready:false,key:null,dark:null,lang:null,font:null,fb:false};let CLL=null;
function isDark(){return getComputedStyle(document.querySelector(".viz-root")).colorScheme.includes("dark")}
function gStyle(){return "https://tiles.openfreemap.org/styles/"+(isDark()?"dark":"positron")}
function gPlain(){return{version:8,glyphs:"https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",sources:{},layers:[{id:"bg",type:"background",paint:{"background-color":css("--surface-1")}}]}}
function cellPolys(){if(CLL)return CLL;const G=D.geo,h=G.m/2,cache=new Map();const P=(i,j)=>{const k=i*100000+j;let v=cache.get(k);if(!v){const z=LAEA(G.x0+i*G.m-h,G.y0-j*G.m+h);v=[Math.round(z[0]*1e5)/1e5,Math.round(z[1]*1e5)/1e5];cache.set(k,v)}return v};CLL=D.cells.map(c=>{const a=P(c[0],c[1]);return[a,P(c[0]+1,c[1]),P(c[0]+1,c[1]+1),P(c[0],c[1]+1),a]});return CLL}
function cellLL(c){const G=D.geo;return LAEA(G.x0+c[0]*G.m,G.y0-c[1]*G.m)}
function gBounds(){const P=cellPolys();let a=180,b=90,c2=-180,d2=-90,n=0;const dim=SEL.region||SEL.muni;D.cells.forEach((c,i)=>{if(dim&&!inSel(c))return;n++;P[i].forEach(p=>{a=Math.min(a,p[0]);b=Math.min(b,p[1]);c2=Math.max(c2,p[0]);d2=Math.max(d2,p[1])})});if(!n)return gBoundsAll();return[[a,b],[c2,d2]]}
function gBoundsAll(){const P=cellPolys();let a=180,b=90,c2=-180,d2=-90;P.forEach(r=>r.forEach(p=>{a=Math.min(a,p[0]);b=Math.min(b,p[1]);c2=Math.max(c2,p[0]);d2=Math.max(d2,p[1])}));return[[a,b],[c2,d2]]}
function gCells(){const v=document.getElementById("view").value;const P=cellPolys();const dim=SEL.region||SEL.muni;const none=css("--none"),orange=css("--s2");return{type:"FeatureCollection",features:D.cells.map((c,i)=>({type:"Feature",id:i,properties:{c:cellCol(c,v,none,orange),o:dim&&!inSel(c)?.12:.8},geometry:{type:"Polygon",coordinates:[P[i]]}}))}}
function gCellPts(fc){return{type:"FeatureCollection",features:fc.features.map(f=>({type:"Feature",id:f.id,properties:f.properties,geometry:{type:"Point",coordinates:cellLL(D.cells[f.id])}}))}}
function gPts(list){return{type:"FeatureCollection",features:list.map((p,i)=>({type:"Feature",id:i,properties:{n:p[0],m:p[3]||0},geometry:{type:"Point",coordinates:[p[1],p[2]]}}))}}
function gSites(){return{type:"FeatureCollection",features:(D.model?D.model.sites:[]).map(x=>({type:"Feature",properties:{r:String(x.rank)},geometry:{type:"Point",coordinates:cellLL([x.ix,x.iy])}}))}}
function gLocale(){const el=L==="el";return{"CooperativeGesturesHandler.WindowsHelpText":el?"Για μεγέθυνση του χάρτη κρατήστε πατημένο το Ctrl και γυρίστε τη ροδέλα":"Hold Ctrl and scroll to zoom the map","CooperativeGesturesHandler.MacHelpText":el?"Για μεγέθυνση του χάρτη κρατήστε πατημένο το ⌘ και γυρίστε τη ροδέλα":"Hold ⌘ and scroll to zoom the map","CooperativeGesturesHandler.MobileHelpText":el?"Μετακινήστε τον χάρτη με δύο δάχτυλα":"Use two fingers to move the map","NavigationControl.ZoomIn":el?"Μεγέθυνση":"Zoom in","NavigationControl.ZoomOut":el?"Σμίκρυνση":"Zoom out","NavigationControl.ResetBearing":el?"Επαναφορά":"Reset","FullscreenControl.Enter":el?"Πλήρης οθόνη":"Full screen","FullscreenControl.Exit":el?"Έξοδος από πλήρη οθόνη":"Exit full screen"}}
function gOK(){if(!window.maplibregl||!D.geo)return false;if(GM.failed)return false;try{const c=document.createElement("canvas");return !!(c.getContext("webgl2")||c.getContext("webgl"))}catch(x){return false}}
function drawMap(){if(!gOK())return drawCanvas();try{gDraw()}catch(x){console.warn(x);GM.failed=true;if(GM.m){try{GM.m.remove()}catch(y){}GM.m=null}GM.on=false;drawCanvas()}}
function gDraw(){const box=document.getElementById("map");box.classList.add("gl-on");GM.on=true;hide(document.getElementById("mapTip"));const v=document.getElementById("view").value;mapLegend(v);const dk=isDark();if(GM.m&&(dk!==GM.dark||L!==GM.lang)){GM.m.remove();GM.m=null;GM.ready=false}if(!GM.m){GM.dark=dk;GM.lang=L;GM.ready=false;GM.key=null;GM.fb=false;const m=new maplibregl.Map({container:"gl",style:gStyle(),bounds:gBounds(),fitBoundsOptions:{padding:24},cooperativeGestures:true,attributionControl:{compact:true},locale:gLocale(),minZoom:4.5,maxZoom:14,dragRotate:false,pitchWithRotate:false,touchPitch:false,renderWorldCopies:false});GM.m=m;m.touchZoomRotate.disableRotation();m.addControl(new maplibregl.NavigationControl({showCompass:false}),"top-right");m.addControl(new maplibregl.FullscreenControl({container:box}),"top-right");m.on("style.load",gLayers);m.on("error",e=>{if(e&&e.error)console.warn("map:",e.error.message||e.error);if(GM.m===m&&!GM.ready&&!GM.fb&&!m.isStyleLoaded()){GM.fb=true;m.setStyle(gPlain())}});const t0=setTimeout(()=>{if(GM.m===m&&!GM.ready){GM.fb=true;m.setStyle(gPlain())}},9000);m.once("style.load",()=>clearTimeout(t0));gHover(m);return}if(GM.ready)gUpdate()}
function gLayers(){const m=GM.m;if(!m)return;const st=m.getStyle();const sym=st.layers.find(l=>l.type==="symbol"&&l.layout&&l.layout["text-font"]);GM.font=sym?sym.layout["text-font"]:["Noto Sans Regular"];const first=sym?sym.id:undefined;st.layers.forEach(l=>{if(l.type==="symbol"&&l.layout&&l.layout["text-field"]&&l.source)m.setLayoutProperty(l.id,"text-field",L==="el"?["coalesce",["get","name:el"],["get","name"]]:["coalesce",["get","name:en"],["get","name_en"],["get","name:latin"],["get","name"]])});
const tp=css("--text-primary"),s1=css("--surface-1"),ts=css("--text-secondary");const fc=gCells();m.addSource("cells",{type:"geojson",data:fc});m.addSource("cellp",{type:"geojson",data:gCellPts(fc)});m.addLayer({id:"cells-lo",type:"circle",source:"cellp",maxzoom:8,paint:{"circle-color":["get","c"],"circle-opacity":["get","o"],"circle-radius":["interpolate",["linear"],["zoom"],4.5,1.1,6,1.7,8,3.4],"circle-stroke-width":0}},first);m.addLayer({id:"cells",type:"fill",source:"cells",minzoom:7.6,paint:{"fill-color":["get","c"],"fill-opacity":["get","o"],"fill-antialias":false}},first);m.addLayer({id:"cells-hl",type:"line",source:"cells",filter:["==",["id"],-1],paint:{"line-color":tp,"line-width":2}},first);
if(D.bounds){m.addSource("bounds",{type:"geojson",data:"boundaries.json"});m.addLayer({id:"dimoi",type:"line",source:"bounds",filter:["==",["get","k"],0],minzoom:6.2,paint:{"line-color":ts,"line-width":["interpolate",["linear"],["zoom"],6.2,.4,10,1.3],"line-opacity":.7}},first);m.addLayer({id:"regions",type:"line",source:"bounds",filter:["==",["get","k"],1],paint:{"line-color":tp,"line-width":["interpolate",["linear"],["zoom"],5,.7,10,2.2],"line-opacity":.75}},first);m.addLayer({id:"dimos-sel",type:"line",source:"bounds",filter:["==",["get","d"],-1],paint:{"line-color":tp,"line-width":3}})}
m.addSource("pi",{type:"geojson",data:gPts(D.pi||[])});m.addLayer({id:"pi",type:"circle",source:"pi",minzoom:7.5,paint:{"circle-radius":["interpolate",["linear"],["zoom"],7.5,2,11,4.5],"circle-color":css("--s1"),"circle-stroke-color":s1,"circle-stroke-width":1}});m.addSource("hc",{type:"geojson",data:gPts(D.hc||[])});m.addSource("hosp",{type:"geojson",data:gPts(D.hosp||[])});m.addLayer({id:"hc",type:"circle",source:"hc",minzoom:6,paint:{"circle-radius":["interpolate",["linear"],["zoom"],6,2.5,11,5.5],"circle-color":s1,"circle-stroke-color":tp,"circle-stroke-width":1.5}});m.addLayer({id:"hosp",type:"circle",source:"hosp",paint:{"circle-radius":["interpolate",["linear"],["zoom"],5,3.5,11,7.5],"circle-color":tp,"circle-stroke-color":s1,"circle-stroke-width":2}});
if(D.model){m.addSource("sites",{type:"geojson",data:gSites()});m.addSource("sitest",{type:"geojson",data:gSites()});m.addLayer({id:"sites",type:"circle",source:"sites",paint:{"circle-radius":["interpolate",["linear"],["zoom"],5,8,10,14],"circle-color":"rgba(0,0,0,0)","circle-stroke-color":tp,"circle-stroke-width":2}});m.addLayer({id:"sites-n",type:"symbol",source:"sitest",layout:{"text-field":["get","r"],"text-font":GM.font,"text-size":12,"text-offset":[1.4,0],"text-anchor":"left","text-allow-overlap":true},paint:{"text-color":tp,"text-halo-color":s1,"text-halo-width":1.5}})}
GM.ready=true;GM.key=null;gUpdate()}
function gUpdate(){const m=GM.m;if(!m||!GM.ready)return;const fc=gCells();m.getSource("cells").setData(fc);m.getSource("cellp").setData(gCellPts(fc));m.setFilter("cells-hl",["==",["id"],-1]);if(m.getLayer("dimos-sel"))m.setFilter("dimos-sel",["==",["get","d"],SEL.muni?(muniIdx.get(SEL.muni)??-1):-1]);const key=SEL.region+"|"+SEL.muni;if(key!==GM.key){const first=GM.key===null;GM.key=key;m.fitBounds(gBounds(),{padding:30,maxZoom:10.5,duration:first?0:700})}}
function gHover(m){const box=document.getElementById("mapTip");let last=-2;const leave=()=>{hide(box);if(GM.ready&&m.getLayer("cells-hl"))m.setFilter("cells-hl",["==",["id"],-1]);last=-2;m.getCanvas().style.cursor=""};m.on("mousemove",e=>{if(!GM.ready)return;const ids=["hosp","hc","pi","sites","cells","cells-lo"].filter(x=>m.getLayer(x));const fs=m.queryRenderedFeatures([[e.point.x-3,e.point.y-3],[e.point.x+3,e.point.y+3]],{layers:ids});if(!fs.length){leave();return}const p=fs.find(f=>f.layer.id==="hosp")||fs.find(f=>f.layer.id==="hc")||fs.find(f=>f.layer.id==="pi");const ev=e.originalEvent;if(p){const kind=p.layer.id==="hosp"?t("glHosp"):(p.layer.id==="hc"?t("glHc"):(p.properties.m?t("glPpi"):t("glPi")));tip(box,p.layer.id+p.id,`<b>${p.properties.n}</b>`+row(t("glKind"),kind),ev);if(last!==-1){m.setFilter("cells-hl",["==",["id"],-1]);last=-1}m.getCanvas().style.cursor="default";return}const c=fs.find(f=>f.layer.id==="cells")||fs.find(f=>f.layer.id==="cells-lo");if(!c){leave();return}const i=c.id;tip(box,"m"+i,cellTip(i),ev);if(i!==last){m.setFilter("cells-hl",["==",["id"],i]);last=i}m.getCanvas().style.cursor="crosshair"});m.on("mouseout",leave);m.on("movestart",()=>hide(box));m.on("click",e=>{if(!GM.ready)return;const fs=m.queryRenderedFeatures([[e.point.x-3,e.point.y-3],[e.point.x+3,e.point.y+3]],{layers:["cells","cells-lo"].filter(x=>m.getLayer(x))});if(!fs.length)return;const c=D.cells[fs[0].id];const d=D.dimoi[c[6]];if(!d||d.code===SEL.muni)return;SEL.region=d.region;SEL.muni=d.code;document.getElementById("q").value="";applySel();document.getElementById("secArea").scrollIntoView({behavior:"smooth",block:"start"})})}
function thrOpts(){const s=document.getElementById("thr");const cur=s.value;const all=[...D.mins,...D.kms];s.innerHTML=all.map(x=>`<option value="${x}">${lab(x)}</option>`).join("");s.value=all.includes(cur)?cur:mid}
function nice(m){const raw=(m||1)/5;const p=Math.pow(10,Math.floor(Math.log10(raw)));for(const f of[1,2,2.5,5,10]){if(f*p>=raw)return f*p}return 10*p}
function short(r){const s=String(r||"").split(",")[0];return s.length>22?s.slice(0,21)+"…":s}
function bars(){const box=document.getElementById("bars");box.querySelectorAll("svg").forEach(n=>n.remove());const th=document.getElementById("thr").value;const list=[...D.dimoi].filter(d=>d.count[th]>0&&(!SEL.region||d.region===SEL.region)).sort((a,b)=>b.count[th]-a.count[th]).slice(0,20);const W=box.clientWidth,lw=Math.min(300,W*0.4),H=list.length*26+30,pw=W-lw-110;const svg=el("svg",{viewBox:`0 0 ${W} ${H}`});box.prepend(svg);const mx=Math.max(...list.map(d=>d.count[th]),1);const st=nice(mx);const top=Math.ceil(mx/st)*st;
for(let v=0;v<=top+1e-9;v+=st){const x=lw+v/top*pw;el("line",{x1:x,x2:x,y1:0,y2:H-24,stroke:css("--grid")},svg);const tx=el("text",{x:x,y:H-8,"text-anchor":"middle","font-size":11,fill:css("--text-muted")},svg);tx.textContent=fmt(v)}
const rects=[];list.forEach((d,i)=>{const y=i*26+4;const nm=el("text",{x:lw-8,y:y+13,"text-anchor":"end",class:"lbl"},svg);nm.textContent=(d.priority?"● ":"")+d.name.replace(/^(ΔΗΜΟΣ|Δήμος) /,"");const w=Math.max(2,d.count[th]/top*pw);rects.push(el("rect",{x:lw,y:y,width:w,height:18,rx:4,fill:d.priority?css("--s2"):css("--s1")},svg));const v=el("text",{x:lw+w+6,y:y+13,class:"lbl2"},svg);v.textContent=fmt(d.count[th])+" ("+pct(d.share[th],0)+")"});
const layer=el("rect",{x:0,y:0,width:W,height:list.length*26+4,fill:"transparent"},svg);let cur=-1;const tb=document.getElementById("barTip");
const setHi=(k)=>{if(k===cur)return;cur=k;rects.forEach((r,j)=>r.setAttribute("fill-opacity",k<0||j===k?1:.4))};
onMove(layer,ev=>{const r=svg.getBoundingClientRect();const y=(ev.clientY-r.top)*(H/r.height);const k=Math.min(list.length-1,Math.max(0,Math.floor((y-1)/26)));const d=list[k];setHi(k);tip(tb,"b"+k+th,`<b>${d.name}</b>`+row(d.region,"")+row(t("res"),fmt(d.pop))+row(t("vul"),fmt(d.vul))+row(`${t("count")} ${lab(th)}`,fmt(d.count[th]))+row(`${t("share")} ${lab(th)}`,pct(d.share[th]))+row(t("noHospC"),fmt(d.noHosp)),ev)},()=>{setHi(-1);hide(tb)});
document.getElementById("barLegend").innerHTML=`<span><i class="sq" style="background:${css("--s2")}"></i>${t("prio")} (●)</span><span><i class="sq" style="background:${css("--s1")}"></i>${t("other")}</span>`;
const h=t("tbl");let s=`<table><tr>${h.map((x,i)=>`<th>${i===4||i===5?x+" "+lab(th):x}</th>`).join("")}</tr>`;list.forEach(d=>{s+=`<tr><td>${d.name}</td><td>${d.region}</td><td>${fmt(d.pop)}</td><td>${fmt(d.vul)}</td><td>${fmt(d.count[th])}</td><td>${pct(d.share[th])}</td><td>${fmt(d.noHosp)}</td><td>${d.priority?t("yes"):t("no")}</td></tr>`});document.getElementById("barTable").innerHTML=s+"</table>"}
function scatter(id,tipId,pts,xl,yl,legend){const box=document.getElementById(id);box.querySelectorAll("svg").forEach(n=>n.remove());const W=box.clientWidth,H=Math.min(420,W*0.62),m={l:56,r:16,t:10,b:44};const svg=el("svg",{viewBox:`0 0 ${W} ${H}`});box.prepend(svg);const xs=pts.map(p=>p.x),ys=pts.map(p=>p.y);const sx=nice(Math.max(...xs)),sy=nice(Math.max(...ys));const xm=Math.ceil(Math.max(...xs)/sx)*sx||1,ym=Math.ceil(Math.max(...ys)/sy)*sy||1;const X=v=>m.l+v/xm*(W-m.l-m.r),Y=v=>H-m.b-v/ym*(H-m.t-m.b);
for(let yv=0;yv<=ym+1e-9;yv+=sy){el("line",{x1:m.l,x2:W-m.r,y1:Y(yv),y2:Y(yv),stroke:css("--grid")},svg);const a=el("text",{x:m.l-6,y:Y(yv)+4,"text-anchor":"end","font-size":11,fill:css("--text-muted")},svg);a.textContent=fmt(yv)}for(let xv=0;xv<=xm+1e-9;xv+=sx){const b=el("text",{x:X(xv),y:H-m.b+16,"text-anchor":"middle","font-size":11,fill:css("--text-muted")},svg);b.textContent=sx<1?xv.toFixed(1):fmt(xv)}
const xt=el("text",{x:(m.l+W-m.r)/2,y:H-6,"text-anchor":"middle","font-size":12,fill:css("--text-secondary")},svg);xt.textContent=xl;const yt=el("text",{x:14,y:(H-m.b)/2,"text-anchor":"middle","font-size":12,fill:css("--text-secondary"),transform:`rotate(-90 14 ${(H-m.b)/2})`},svg);yt.textContent=yl;
pts.forEach(p=>{p.px=X(p.x);p.py=Y(p.y);el("circle",{cx:p.px,cy:p.py,r:p.big?6:4.5,fill:p.c,stroke:css("--surface-1"),"stroke-width":2},svg)});
const hl=el("circle",{r:9,fill:"none",stroke:css("--text-primary"),"stroke-width":2,visibility:"hidden"},svg);const layer=el("rect",{x:0,y:0,width:W,height:H,fill:"transparent"},svg);const tb=document.getElementById(tipId);let cur=-1;
onMove(layer,ev=>{const r=svg.getBoundingClientRect();const k=W/r.width;const mx=(ev.clientX-r.left)*k,my=(ev.clientY-r.top)*k;let best=-1,bd=Infinity;pts.forEach((p,i)=>{const d=(p.px-mx)**2+(p.py-my)**2;if(d<bd){bd=d;best=i}});if(best<0){hl.setAttribute("visibility","hidden");cur=-1;hide(tb);return}const p=pts[best];if(best!==cur){hl.setAttribute("cx",p.px);hl.setAttribute("cy",p.py);hl.setAttribute("visibility","visible");cur=best}tip(tb,id+best,p.tip,ev)},()=>{hl.setAttribute("visibility","hidden");cur=-1;hide(tb)});
document.getElementById(legend[0]).innerHTML=legend[1].map(l=>`<span><i class="dot" style="background:${l[0]}"></i>${l[1]}</span>`).join("")}
function sct(){const pts=D.dimoi.filter(d=>d.km!=null&&d.min!=null).map(d=>({x:d.km,y:d.min,c:d.priority?css("--s2"):css("--s1"),big:d.priority,tip:`<b>${d.name}</b>`+row(d.region,"")+row(t("km"),fmt(d.km)+" km")+row(t("mins"),fmt(d.min))+row(t("res"),fmt(d.pop))}));scatter("sct","sctTip",pts,t("xKm"),t("yMin"),["sctLegend",[[css("--s2"),t("prio")],[css("--s1"),t("other")]]])}
function hazOpts(){const s=document.getElementById("haz");const cur=s.value;const y=D.wildfireYears.length?`${D.wildfireYears[0]}-${D.wildfireYears[D.wildfireYears.length-1]}`.replace("-",L==="el"?" έως ":" to "):"";s.innerHTML=`<option value="w">${t("hW")(y)}</option><option value="f">${t("hF")}</option>`;s.value=cur||"w"}
function haz(){const k=document.getElementById("haz").value;const th=D.mins.length?D.mins[1]:D.kms[1];const list=D.dimoi.filter(d=>d.share[th]!=null&&(k==="w"?d.burnt!=null:d.flood>0));const pts=list.map(d=>({x:k==="w"?d.burnt:d.flood,y:d.share[th]*100,c:d.priority?css("--s2"):css("--s1"),big:d.priority,tip:`<b>${d.name}</b>`+row(d.region,"")+row(k==="w"?t("burnt"):t("flood"),k==="w"?pcv(d.burnt):fmt(d.flood))+row(`${t("share")} ${lab(th)}`,pct(d.share[th]))+row(t("vul"),fmt(d.vul))}));scatter("hz","hzTip",pts,k==="w"?document.getElementById("haz").selectedOptions[0].textContent:t("hF"),t("yShare"),["hazLegend",[[css("--s2"),t("prio")],[css("--s1"),t("other")]]])}
let PM="h",WIM="h";const PA={};function PL(){return PM==="p"&&D.plan&&D.plan.fc?D.plan.fc:(PM==="r"&&D.plan&&D.plan.rem?D.plan.rem:D.plan)}function pAssign(){if(!PA[PM]){const m=new Map();const P=PL();if(P)P.cells.forEach(c=>m.set(c[0],c[1]));PA[PM]=m}return PA[PM]}function modeOpts(id,ok,cur){const sel=document.getElementById(id);const rem=id==="planMode"&&D.plan&&D.plan.rem;document.getElementById(id+"L").style.display=ok||rem?"":"none";sel.innerHTML=`<option value="h">${t("modeH")}</option>${ok?`<option value="p">${t("modeP")}</option>`:""}${rem?`<option value="r">${t("modeR")}</option>`:""}`;sel.value=cur}function already(m){return PM==="p"?t("alreadyP")(m):t("alreadyH")(m)}
function planUI(){const P=PL();const sec=document.getElementById("secPlan");if(!P||!P.units.length){sec.style.display="none";return}sec.style.display="";modeOpts("planMode",!!(D.plan&&D.plan.fc),PM);const px=lab(P.minutes+"min");const sl=document.getElementById("kSel");sl.max=P.units.length;if(+sl.value>P.units.length)sl.value=P.units.length;const k=+sl.value;document.getElementById("kVal").textContent=k;const reached=P.units[k-1].cum*P.demand;
document.getElementById("planTiles").innerHTML=[[t("pBeyond")(px,PM),fmt(P.demand),PM!=="p"?t("pIsl")(fmt(P.island)):t("pChecked")],[t("pReached")(k,px),fmt(reached),pct(P.units[k-1].cum)],[t("pLeft"),fmt(P.demand-reached),pct(1-P.units[k-1].cum)]].map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]}</div></div>`).join("");
drawPlanMap(k);curve(k);const h=t("ptbl");let s=`<table><tr>${h.map(x=>`<th>${x}</th>`).join("")}</tr>`;P.units.slice(0,k).forEach(u=>{s+=`<tr><td>${u.u}</td><td>${u.community}</td><td>${u.muni}</td><td>${u.region}</td><td>${fmt(u.people)}</td><td>${fmt(u.over65)}</td><td>${fmt(u.under15)}</td><td>${pct(u.cum)}</td><td style="text-align:left">${u.helped.map(x=>`${x[0]} (${fmt(x[1])})`).join(", ")}</td></tr>`});document.getElementById("planTable").innerHTML=s+"</table>"}
function drawPlanMap(k){drawPlanCanvas(k);gxRun("plan",PLANO,()=>{})}
function drawPlanCanvas(k){const VIEW=VIEWR;const P=PL();const cv=document.getElementById("pcv");const w=document.getElementById("pmap").clientWidth;const s=w/VIEW.w;const h=Math.ceil(VIEW.h*s);const r=window.devicePixelRatio||1;cv.width=w*r;cv.height=h*r;cv.style.height=h+"px";const ov=document.getElementById("pcvh");ov.width=w*r;ov.height=h*r;ov.style.width=w+"px";ov.style.height=h+"px";ov.getContext("2d").setTransform(r,0,0,r,0,0);ov._last=null;const g=cv.getContext("2d");g.scale(r,r);g.fillStyle=css("--surface-1");g.fillRect(0,0,w,h);const none=css("--none"),blue=css("--s1"),orange=css("--s2");const sz=Math.max(s,1.2);
const dim=SEL.region;const m0=SEL.muni;SEL.muni="";const sel=D.cells.map(inSel);SEL.muni=m0;D.cells.forEach((c,i)=>{g.globalAlpha=(dim&&!sel[i])||(PM==="p"&&c[8]===-2)?.15:1;const a=pAssign().get(i);g.fillStyle=a===undefined?none:(a>0&&a<=k?blue:orange);g.fillRect((c[0]-VIEW.x0)*s,(c[1]-VIEW.y0)*s,sz,sz)});g.globalAlpha=1;
g.lineWidth=2;g.strokeStyle=css("--text-primary");g.font="600 11px system-ui,sans-serif";P.units.slice(0,k).forEach(u=>{const cx=(u.ix+.5-VIEW.x0)*s,cy=(u.iy+.5-VIEW.y0)*s;g.fillStyle=css("--surface-1");g.beginPath();g.arc(cx,cy,7,0,Math.PI*2);g.fill();g.stroke();g.fillStyle=css("--text-primary");g.textAlign="center";g.fillText(String(u.u),cx,cy+4)});g.textAlign="start";cv._s=s;
document.getElementById("planLegend").innerHTML=`<span><i class="sq" style="background:${blue}"></i>${t("reachedC")}</span><span><i class="sq" style="background:${orange}"></i>${t("leftC")}</span><span><i class="sq" style="background:${none}"></i>${already(P.minutes)}</span><span><i class="dot" style="background:${css("--surface-1")};border:2px solid ${css("--text-primary")}"></i>${t("unitC")}</span>`}
function planHover(ev){const VIEW=VIEWR;const P=PL();const cv=document.getElementById("pcv");const r=cv.getBoundingClientRect();const s=cv._s;const fx=VIEW.x0+(ev.clientX-r.left)/s,fy=VIEW.y0+(ev.clientY-r.top)/s;const k=+document.getElementById("kSel").value;let bu=null,bd=1e9;P.units.slice(0,k).forEach(u=>{const d=(u.ix+.5-fx)**2+(u.iy+.5-fy)**2;if(d<bd){bd=d;bu=u}});const box=document.getElementById("pmapTip");if(bu&&Math.sqrt(bd)*s<14){tip(box,"u"+bu.u,`<b>${t("unitC")} ${bu.u}: ${bu.community}</b>`+row(t("muni"),bu.muni)+row(t("reachedC"),fmt(bu.people))+row(t("ptbl")[5],fmt(bu.over65))+row(t("ptbl")[6],fmt(bu.under15)),ev);return}
const ix=Math.floor(fx),iy=Math.floor(fy);const on=box.classList.contains("on");const R=Math.max(3,Math.ceil((on?40:24)/s));let best=-1,b2=1e9;for(let dx=-R;dx<=R;dx++)for(let dy=-R;dy<=R;dy++){const i=grid.get((ix+dx)*100000+iy+dy);if(i===undefined)continue;const c=D.cells[i];const d=(c[0]+.5-fx)**2+(c[1]+.5-fy)**2;if(d<b2){b2=d;best=i}}if(best<0){hide(box);return}const c=D.cells[best];const a=pAssign().get(best);const st=PM==="p"&&c[8]===-2?t("priNot"):a===undefined?already(P.minutes):(a>0&&a<=k?`${t("reachedC")} (${t("unitC").toLowerCase()} ${a})`:t("leftC"));tip(box,"c"+best+k,`<b>${D.communities[c[7]]}</b>`+row(t("muni"),(D.dimoi[c[6]]||{}).name||"")+row(PM==="p"?t("priC"):t("mins"),PM==="p"?(c[8]===-2?"":c[8]<0?t("sea"):fmt(c[8])):(c[2]<0?t("sea"):fmt(c[2])))+row(t("vul"),fmt(c[5]))+row("",st),ev)}
function curve(k){const P=PL();const box=document.getElementById("curve");box.querySelectorAll("svg").forEach(n=>n.remove());const W=box.clientWidth,H=260,m={l:50,r:16,t:10,b:36};const n=P.units.length;const X=i=>m.l+(i/n)*(W-m.l-m.r),Y=v=>H-m.b-v*(H-m.t-m.b);const svg=el("svg",{viewBox:`0 0 ${W} ${H}`});box.prepend(svg);
[0,.25,.5,.75,1].forEach(v=>{el("line",{x1:m.l,x2:W-m.r,y1:Y(v),y2:Y(v),stroke:css("--grid")},svg);const a=el("text",{x:m.l-6,y:Y(v)+4,"text-anchor":"end","font-size":11,fill:css("--text-muted")},svg);a.textContent=Math.round(v*100)+" %"});
for(let i=0;i<=n;i+=Math.max(1,Math.round(n/10))){const a=el("text",{x:X(i),y:H-m.b+16,"text-anchor":"middle","font-size":11,fill:css("--text-muted")},svg);a.textContent=i}const xt=el("text",{x:(m.l+W-m.r)/2,y:H-4,"text-anchor":"middle","font-size":12,fill:css("--text-secondary")},svg);xt.textContent=t("unitsL");
const pts=[[0,0],...P.units.map((u,i)=>[i+1,u.cum])];el("path",{d:pts.map((p,i)=>(i?"L":"M")+X(p[0])+","+Y(p[1])).join(""),fill:"none",stroke:css("--s1"),"stroke-width":2},svg);pts.slice(1).forEach(p=>el("circle",{cx:X(p[0]),cy:Y(p[1]),r:p[0]===k?6:3.5,fill:p[0]<=k?css("--s1"):css("--surface-1"),stroke:css("--s1"),"stroke-width":2},svg));
const hl=el("line",{y1:m.t,y2:H-m.b,stroke:css("--text-muted"),"stroke-dasharray":"3 3",visibility:"hidden"},svg);const lay=el("rect",{x:m.l,y:0,width:W-m.l-m.r,height:H-m.b,fill:"transparent"},svg);const tb=document.getElementById("curveTip");
onMove(lay,ev=>{const r=svg.getBoundingClientRect();const mx=(ev.clientX-r.left)*(W/r.width);const i=Math.max(1,Math.min(n,Math.round((mx-m.l)/(W-m.l-m.r)*n)));const u=P.units[i-1];hl.setAttribute("x1",X(i));hl.setAttribute("x2",X(i));hl.setAttribute("visibility","visible");tip(tb,"k"+i,`<b>${i} · ${u.community}</b>`+row(t("reachedC"),"+"+fmt(u.people))+row(L==="el"?"Σωρευτικά":"Cumulative",pct(u.cum)),ev)},()=>{hl.setAttribute("visibility","hidden");hide(tb)})}
const NUTS2={EL30:["Attica","Αττική"],EL41:["North Aegean","Βόρειο Αιγαίο"],EL42:["South Aegean","Νότιο Αιγαίο"],EL43:["Crete","Κρήτη"],EL51:["Eastern Macedonia and Thrace","Ανατολική Μακεδονία και Θράκη"],EL52:["Central Macedonia","Κεντρική Μακεδονία"],EL53:["Western Macedonia","Δυτική Μακεδονία"],EL54:["Epirus","Ήπειρος"],EL61:["Thessaly","Θεσσαλία"],EL62:["Ionian Islands","Ιόνια Νησιά"],EL63:["Western Greece","Δυτική Ελλάδα"],EL64:["Central Greece","Στερεά Ελλάδα"],EL65:["Peloponnese","Πελοπόννησος"]};
function nuts2(n){const m=String(n).match(/EL\d\d/);return m&&NUTS2[m[0]]?NUTS2[m[0]][L==="el"?1:0]:n}
function model(){const m=D.model;const sec=document.getElementById("secModel");if(!m){sec.style.display="none";return}sec.style.display="";document.getElementById("modelVerdict").textContent=t("verdict")(m);document.querySelector('#secModel [data-t="sitesL"]').innerHTML=m.fromPlan?t("sitesPlanL"):t("sitesL");
const vb=document.getElementById("valid");vb.querySelectorAll("svg").forEach(n=>n.remove());const W=vb.clientWidth,lw=Math.min(260,W*0.36),rows=m.valid,H=rows.length*24+34,lo=-0.5,hi=1,X=v=>lw+(Math.max(lo,Math.min(hi,v))-lo)/(hi-lo)*(W-lw-30);const svg=el("svg",{viewBox:`0 0 ${W} ${H}`});vb.prepend(svg);
[-0.5,0,0.25,0.5,0.75,1].forEach(v=>{el("line",{x1:X(v),x2:X(v),y1:0,y2:H-26,stroke:v===0?css("--text-muted"):css("--grid")},svg);const a=el("text",{x:X(v),y:H-10,"text-anchor":"middle","font-size":11,fill:css("--text-muted")},svg);a.textContent=v.toLocaleString(loc())});
const pts=[];rows.forEach((r,i)=>{const y=i*24+12;const nm=el("text",{x:lw-8,y:y+4,"text-anchor":"end",class:"lbl"},svg);nm.textContent=nuts2(r.name);el("line",{x1:X(r.lin),x2:X(r.net),y1:y,y2:y,stroke:css("--grid"),"stroke-width":2},svg);const off=[];[[r.lin,css("--s2"),t("lin")],[r.net,css("--s1"),t("net")]].forEach(q=>{el("circle",{cx:X(q[0]),cy:y,r:5.5,fill:q[1],stroke:css("--surface-1"),"stroke-width":2},svg);if(q[0]<lo)off.push(`${q[2]} ${q[0].toLocaleString(loc(),{minimumFractionDigits:2,maximumFractionDigits:2})}`)});if(off.length){const a=el("text",{x:X(lo)+12,y:y+4,"font-size":11,fill:css("--text-muted")},svg);a.textContent="◂ "+off.join(" · ")}pts.push({y,r})});
const lay=el("rect",{x:0,y:0,width:W,height:H-26,fill:"transparent"},svg);const vt=document.getElementById("validTip");onMove(lay,ev=>{const rr=svg.getBoundingClientRect();const yy=(ev.clientY-rr.top)*(H/rr.height);const k=Math.max(0,Math.min(rows.length-1,Math.floor(yy/24)));const r=rows[k];tip(vt,"v"+k,`<b>${nuts2(r.name)}</b>`+row(t("net"),r.net.toLocaleString(loc(),{minimumFractionDigits:3,maximumFractionDigits:3}))+row(t("lin"),r.lin.toLocaleString(loc(),{minimumFractionDigits:3,maximumFractionDigits:3}))+row(t("res").replace(/.*/,L==="el"?"Τετράγωνα":"Squares"),fmt(r.n)),ev)},()=>hide(vt));
document.getElementById("validLegend").innerHTML=`<span><i class="dot" style="background:${css("--s1")}"></i>${t("net")}</span><span><i class="dot" style="background:${css("--s2")}"></i>${t("lin")}</span>`;
const ib=document.getElementById("imp");ib.querySelectorAll("svg").forEach(n=>n.remove());const feats=m.features.map(f=>({f,v:m.imp[f]*100})).sort((a,b)=>b.v-a.v);const H2=feats.length*26+30,lw2=Math.min(300,W*0.4),mx=Math.max(...feats.map(x=>x.v));const st=nice(mx),top=Math.ceil(mx/st)*st,pw=W-lw2-70;const s2=el("svg",{viewBox:`0 0 ${W} ${H2}`});ib.prepend(s2);
for(let v=0;v<=top+1e-9;v+=st){const x=lw2+v/top*pw;el("line",{x1:x,x2:x,y1:0,y2:H2-24,stroke:css("--grid")},s2);const a=el("text",{x:x,y:H2-8,"text-anchor":"middle","font-size":11,fill:css("--text-muted")},s2);a.textContent=fmt(v)}
feats.forEach((q,i)=>{const y=i*26+4;const nm=el("text",{x:lw2-8,y:y+13,"text-anchor":"end",class:"lbl"},s2);nm.textContent=t("F")[q.f];const w=Math.max(2,q.v/top*pw);el("rect",{x:lw2,y,width:w,height:18,rx:4,fill:css("--s1")},s2);const v=el("text",{x:lw2+w+6,y:y+13,class:"lbl2"},s2);v.textContent=q.v.toLocaleString(loc(),{maximumFractionDigits:1})});
const ss=document.getElementById("siteSel");const cur=ss.value;ss.innerHTML=m.sites.map(x=>`<option value="${x.rank-1}">${x.rank}. ${x.community} · ${x.muni}</option>`).join("");ss.value=cur||"0";siteDetail();
const h=t("stbl");let tb=`<table><tr>${h.map(x=>`<th>${x}</th>`).join("")}</tr>`;m.sites.forEach(x=>{tb+=`<tr><td>${x.rank}</td><td>${x.community}</td><td>${x.muni}</td><td>${fmt(x.need)}</td><td>${pct(x.sc,0)}</td><td>${pct(x.sp,0)}</td></tr>`});document.getElementById("sitesTable").innerHTML=tb+"</table>"}
function fval(f,v){if(v==null)return "";if(f==="island")return t("yesno")[v>0?1:0];if(f==="minutes")return v>=180?t("sea"):fmt(v)+(L==="el"?" λεπτά":" min");if(f==="population")return fmt(Math.expm1(v));if(f==="burnt")return v.toLocaleString(loc(),{maximumFractionDigits:1})+" %";return pct(v,0)}
function siteDetail(){const m=D.model;if(!m)return;const x=m.sites[+document.getElementById("siteSel").value||0];
document.getElementById("siteTiles").innerHTML=[[t("reached"),fmt(x.need),x.region],[t("shareC"),pct(x.sc,0),""],[t("shareP"),pct(x.sp,0),`${t("avg")}: ${pct(m.base,0)}`]].map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]}</div></div>`).join("");
const box=document.getElementById("phi");box.querySelectorAll("svg").forEach(n=>n.remove());const W=box.clientWidth,lw=Math.min(300,W*0.4);const items=m.features.map((f,i)=>({f,v:x.phi[i]*100,raw:x.val?x.val[i]:null})).sort((a,b)=>Math.abs(b.v)-Math.abs(a.v));const H=items.length*26+30;const mx=Math.max(...items.map(q=>Math.abs(q.v)),1);const st=nice(mx);const top=Math.ceil(mx/st)*st;const pw=W-lw-60;const X=v=>lw+(v+top)/(2*top)*pw;const svg=el("svg",{viewBox:`0 0 ${W} ${H}`});box.prepend(svg);
for(let v=-top;v<=top+1e-9;v+=st){el("line",{x1:X(v),x2:X(v),y1:0,y2:H-24,stroke:Math.abs(v)<1e-9?css("--text-muted"):css("--grid")},svg);const a=el("text",{x:X(v),y:H-8,"text-anchor":"middle","font-size":11,fill:css("--text-muted")},svg);a.textContent=(v>0?"+":"")+fmt(v)}
const rects=[];items.forEach((q,i)=>{const y=i*26+4;const nm=el("text",{x:lw-8,y:y+13,"text-anchor":"end",class:"lbl"},svg);nm.textContent=t("F")[q.f]+": "+fval(q.f,q.raw);const x0=X(Math.min(0,q.v)),w=Math.max(2,Math.abs(X(q.v)-X(0)));rects.push(el("rect",{x:x0,y,width:w,height:18,rx:4,fill:q.v>=0?css("--s1"):css("--s2")},svg));const v=el("text",{x:q.v>=0?x0+w+6:x0-6,y:y+13,"text-anchor":q.v>=0?"start":"end",class:"lbl2"},svg);v.textContent=(q.v>=0?"+":"")+q.v.toLocaleString(loc(),{maximumFractionDigits:1})});
const lay=el("rect",{x:0,y:0,width:W,height:items.length*26+4,fill:"transparent"},svg);const pt=document.getElementById("phiTip");let c=-1;onMove(lay,ev=>{const rr=svg.getBoundingClientRect();const yy=(ev.clientY-rr.top)*(H/rr.height);const k=Math.max(0,Math.min(items.length-1,Math.floor((yy-1)/26)));if(k!==c){c=k;rects.forEach((r,j)=>r.setAttribute("fill-opacity",j===k?1:.4))}const q=items[k];tip(pt,"p"+k+x.rank,`<b>${t("F")[q.f]}</b>`+row(L==="el"?"Τιμή εδώ":"Value here",fval(q.f,q.raw))+row(q.v>=0?t("raise"):t("lower"),Math.abs(q.v).toLocaleString(loc(),{maximumFractionDigits:1})+" "+t("pts")),ev)},()=>{c=-1;rects.forEach(r=>r.setAttribute("fill-opacity",1));hide(pt)});
document.getElementById("phiLegend").innerHTML=`<span><i class="sq" style="background:${css("--s1")}"></i>${t("raise")}</span><span><i class="sq" style="background:${css("--s2")}"></i>${t("lower")}</span>`}
function regFile(n){return "../results/regions/"+encodeURIComponent(n.replace(/[^\p{L}\p{N} ._-]/gu," ").replace(/\s+/g," ").trim()+".xlsx")}
function areaOpts(){const rs=document.getElementById("regSel");rs.innerHTML=`<option value="">${t("allGr")}</option>`+[...D.regions].sort((a,b)=>a.name.localeCompare(b.name,"el")).map(r=>`<option value="${r.name}">${r.name}</option>`).join("");rs.value=SEL.region;const ms=document.getElementById("muniSel");const list=D.dimoi.filter(d=>!SEL.region||d.region===SEL.region).sort((a,b)=>a.name.localeCompare(b.name,"el"));const twin=n=>D.dimoi.filter(x=>x.name===n).length>1;const opt=d=>`<option value="${d.code}">${d.name}${twin(d.name)?` (${String(d.region||"").replace(/^Περιφέρεια\s+/,"")})`:""}</option>`;if(SEL.region)ms.innerHTML=`<option value="">${t("allMun")}</option>`+list.map(opt).join("");else{const g={};list.forEach(d=>(g[d.region]=g[d.region]||[]).push(d));ms.innerHTML=`<option value="">${t("allMun")}</option>`+Object.keys(g).sort((a,b)=>a.localeCompare(b,"el")).map(r=>`<optgroup label="${r}">${g[r].map(opt).join("")}</optgroup>`).join("")}ms.value=SEL.muni}
const YPE={el:{"1":"1ης Υγειονομικής Περιφέρειας Αττικής","2":"2ης Υγειονομικής Περιφέρειας Πειραιώς και Αιγαίου","3":"3ης Υγειονομικής Περιφέρειας Μακεδονίας","4":"4ης Υγειονομικής Περιφέρειας Μακεδονίας και Θράκης","5":"5ης Υγειονομικής Περιφέρειας Θεσσαλίας και Στερεάς Ελλάδας","6":"6ης Υγειονομικής Περιφέρειας Πελοποννήσου, Ιονίων Νήσων, Ηπείρου και Δυτικής Ελλάδας","7":"7ης Υγειονομικής Περιφέρειας Κρήτης"},en:{"1":"1st Health Region of Attica","2":"2nd Health Region of Piraeus and the Aegean","3":"3rd Health Region of Macedonia","4":"4th Health Region of Macedonia and Thrace","5":"5th Health Region of Thessaly and Central Greece","6":"6th Health Region of the Peloponnese, Ionian Islands, Epirus and Western Greece","7":"7th Health Region of Crete"}};
const esc=s=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
const LET={};
function letter(d,mk){const el=L==="el";const mm=parseInt(mk);const isD=/^(Δήμος|ΔΗΜΟΣ)\s/.test(d.name);const gen=isD?"του "+d.name.replace(/^(Δήμος|ΔΗΜΟΣ)\s+/,"Δήμου "):d.name;const ys=((d.ype&&d.ype.length)?d.ype:[...new Set(vacList(d).map(v=>v.y))]).filter(y=>YPE.el[y]);const to=ys.length?ys.map(y=>el?"τη Διοίκηση της "+YPE.el[y]:"The Governor of the "+YPE.en[y]).join(el?"\n      ":"\n    "):(el?"τη Διοίκηση της αρμόδιας Υγειονομικής Περιφέρειας":"The Governor of the competent Health Region");const unit=D.road.used?(el?"λεπτά":"minutes"):"km";
let x=el?`Προς: ${to}\nΚοιν.: Υπουργείο Υγείας\n\nΘέμα: Πρόσβαση των κατοίκων ${gen} σε υπηρεσίες υγείας\n\n`:`To: ${to}\nCopy: Ministry of Health\n\nSubject: Access of the residents of ${d.name} to health services\n\n`;
x+=el?`Με βάση επίσημα στοιχεία (απογραφή της ΕΛΣΤΑΤ 2021, κατάλογοι μονάδων του Υπουργείου Υγείας και των Υγειονομικών Περιφερειών), όπως τα επεξεργάστηκε το EGSUPF ${D.version}:\n\n`:`Based on official data (ELSTAT 2021 census, lists of units of the Ministry of Health and of the Health Regions), as processed by EGSUPF ${D.version}:\n\n`;
x+=plain(d,mk)+"\n\n";
const top=(d.topComm||[]).slice(0,3).filter(c=>c[2]>0);
if(top.length){const li=top.map(c=>`${c[0]} (${fmt(c[2])})`);const and=el?" και ":" and ";const ls=li.length>1?li.slice(0,-1).join(", ")+and+li[li.length-1]:li[0];x+=(el?`Οι περισσότεροι ηλικιωμένοι και παιδιά πάνω από ${mm} ${unit} από νοσοκομείο ζουν ${li.length>1?"στις κοινότητες":"στην κοινότητα"} ${ls}.\n\n`:`Most of the older people and children more than ${mm} ${unit} from a hospital live in the ${li.length>1?"communities":"community"} of ${ls}.\n\n`)}
const asks=asksOf(d,mk);
x+=(el?"Ζητούμε να εξεταστούν κατά προτεραιότητα:\n":"We ask that the following be considered as a priority:\n")+asks.map((a,i)=>`${i+1}. ${a}${i<asks.length-1?(el?"·":";"):"."}`).join("\n")+"\n\n";
x+=el?"Τα αναλυτικά στοιχεία επισυνάπτονται στον φάκελο τεκμηρίωσης.\n\nΜε τιμή,\n\nΟ/Η Δήμαρχος":"The detailed figures are attached in the evidence dossier.\n\nYours faithfully,\n\nThe Mayor";
return toEn(x)}
function vdate(v){if(!v)return "";const p=String(v).slice(0,10).split("-");return p.length===3?`${+p[2]}/${+p[1]}/${p[0]}`:v}
function vacList(d){return [...(d.vac||[]).map(v=>({n:v[0],c:v[1],now:v[2],soon:v[3],when:v[4],ada:v[5],y:v[6]})),...(d.vacC||[]).map(v=>({n:v[0],c:"",now:v[1],soon:v[2],when:v[3],ada:v[4],y:v[5]}))]}
function andJoin(a){const el=L==="el";const w=el?" και ":" and ";return a.length>1?a.slice(0,-1).join(", ")+w+a[a.length-1]:(a[0]||"")}
function ownOf(d,mk){const el=L==="el";const top=(d.topComm||[]).slice(0,3).filter(c=>c[2]>0);const and=el?" και ":" and ";const names=top.map(c=>c[0]);const ls=names.length>1?names.slice(0,-1).join(", ")+and+names[names.length-1]:(names[0]||"");const pn=(d.pNear||[]).filter(n=>!/Κρατούμεν/i.test(n[0]));const near=pn.find(n=>n[1]==="c")||pn[0];const out=[];
if(D.primary&&d.pChecked&&d.pCount>0){const pt=pn.reduce((a,n)=>a+n[2],0);const one=near&&pt>0&&near[2]>=0.9*pt;out.push(el?[`Τακτική μεταφορά ηλικιωμένων και ατόμων με αναπηρία ${one?`προς το ${near[0]}`:"προς το πλησιέστερο Κέντρο Υγείας"}, με οχήματα του Δήμου ή μισθωμένα λεωφορεία, για τις περιοχές όπου ${fmt(d.pCount)} ηλικιωμένοι και παιδιά απέχουν πάνω από ${D.primary.minutes} λεπτά από την πρώτη φροντίδα`,"άρθρο 347 παρ. 3 και 4 ν. 5314/2026"]:[`Regular transport of older and disabled people ${one?`to ${near[0]}`:"to the nearest Health Centre"}, with municipal vehicles or hired coaches, for the areas where ${fmt(d.pCount)} older people and children are more than ${D.primary.minutes} minutes from first care`,"art. 347(3) and (4), Law 5314/2026"])}
if(top.length)out.push(el?[`Προτεραιότητα για ${names.length>1?"τις κοινότητες":"την κοινότητα"} ${ls} στο πρόγραμμα «Βοήθεια στο Σπίτι», ώστε νοσηλευτής και κοινωνικός λειτουργός να επισκέπτονται τακτικά τους ηλικιωμένους που μένουν μόνοι`,"Παράρτημα 10.7.1.10 ν. 5314/2026 · άρθρο 91 ν. 4583/2018"]:[`Priority for ${ls} in the "Help at Home" programme, so that a nurse and a social worker regularly visit older people who live alone`,"Annex 10.7.1.10, Law 5314/2026 · art. 91, Law 4583/2018"]);
const V=vacList(d).filter(v=>v.now>0||v.soon>0);if(V.length)out.push(el?["Συζήτηση των κενών θέσεων ιατρών στη Διοικούσα Επιτροπή του Το.Π.Φ.Υ., όπου μετέχει δημοτικός σύμβουλος του Δήμου της έδρας του Κέντρου Υγείας, με αίτημα χρονοδιαγράμματος κάλυψης","Παράρτημα 7.4.1.4 ν. 5314/2026 · άρθρο 16 ν. 4486/2017"]:["Raise the vacant doctor posts in the Governing Committee of the local primary care network (Το.Π.Φ.Υ.), where a councillor of the municipality that hosts the Health Centre sits, and ask for a timetable to fill them","Annex 7.4.1.4, Law 5314/2026 · art. 16, Law 4486/2017"]);
const big=D.summer&&d.sum&&d.sum[1]!=null&&d.sum[1]>=20;let u=null;if(D.plan&&d.units&&d.units.length)u=D.plan.units[d.units[0][0]-1];else if(D.plan&&D.plan.rem&&d.unitsR&&d.unitsR.length)u=D.plan.rem.units[d.unitsR[0][0]-1];
if(u||big)out.push(el?[`Προγραμματική σύμβαση με την Υγειονομική Περιφέρεια για ${u?(kyIn(u.community,u.muni)?`την υποστήριξη του ${kyIn(u.community,u.muni).replace(/^Κέντρο/,"Κέντρου")}`:`τη στέγαση και την υποστήριξη μονάδας υγείας στην κοινότητα ${u.community}`):""}${u&&big?" και ":""}${big?"τη στέγαση των ιατρών και των διασωστών της θερινής ενίσχυσης τον Ιούλιο και τον Αύγουστο":""}`,"άρθρο 654 ν. 5314/2026"]:[`Programme contract with the Health Region for ${u?(kyIn(u.community,u.muni)?`supporting the ${kyIn(u.community,u.muni)}`:`housing and supporting a health unit in the community of ${u.community}`):""}${u&&big?" and ":""}${big?"housing the doctors and paramedics of the Summer reinforcement in July and August":""}`,"art. 654, Law 5314/2026"]);
return out}
function propBlock(d,mk,tag){tag=tag||"h3";const el=L==="el";const own=ownOf(d,mk);const ask=asksOf(d,mk).map(a=>a.charAt(0).toUpperCase()+a.slice(1));const n=Math.max(own.length,ask.length);if(!n)return "";let h=`<${tag}${tag==="h3"?' class="h3"':""}>${el?"Προτάσεις: τι κάνει ο Δήμος και τι ζητά":"Proposals: what the municipality does and what it asks for"}</${tag}><p class="note">${el?"Η πρώτη στήλη περιέχει μέτρα που ο Δήμος μπορεί να πάρει ο ίδιος, με βάση τις αρμοδιότητες του Κώδικα Τοπικής Αυτοδιοίκησης (ν. 5314/2026). Η δεύτερη περιέχει όσα ζητά από την Υγειονομική Περιφέρεια και το Υπουργείο Υγείας, όπως στην επιστολή.":"The first column lists measures the municipality can take itself, under the Local Government Code (Law 5314/2026). The second lists what it asks of the Health Region and the Ministry of Health, as in the letter."}</p>`;
h+=`<table class="prop"><tr><th>${el?"Ο Δήμος μπορεί ο ίδιος":"The municipality can itself"}</th><th>${el?"Ο Δήμος ζητά από την ΥΠΕ και το Υπουργείο Υγείας":"The municipality asks the Health Region and the Ministry of Health"}</th></tr>`;for(let i=0;i<n;i++){const o=own[i],a=ask[i];h+=`<tr><td>${o?`${o[0]}<br><span class="small">${o[1]}</span>`:""}</td><td>${a||""}</td></tr>`}return h+"</table>"}
function fold(v){return String(v).normalize("NFD").replace(/[\u0300-\u036f]/g,"").toUpperCase().trim()}
function unitFull(n){const el=L==="el";const r=String(n).replace(/^Π\.Π\.Ι\.\s*/,el?"Πολυδύναμο Περιφερειακό Ιατρείο ":"multi-purpose regional surgery ").replace(/^Π\.Ι\.\s*/,el?"Περιφερειακό Ιατρείο ":"regional surgery ");return r}
function unitGen(n){return unitFull(n).replace(/^Πολυδύναμο Περιφερειακό Ιατρείο/,"του Πολυδύναμου Περιφερειακού Ιατρείου").replace(/^Περιφερειακό Ιατρείο/,"του Περιφερειακού Ιατρείου").replace(/^Κέντρο Υγείας/,"του Κέντρου Υγείας")}
const BEST={};
function bestOf(d){if(!WI||!D.road.used||!D.plan)return null;if(d.code in BEST)return BEST[d.code];const di=D.dimoi.indexOf(d);const m=D.plan.minutes||45;const k45=WI.thr.indexOf(m);if(di<0||k45<0)return BEST[d.code]=null;const bit=1<<k45;let tot=0;D.cells.forEach((c,i)=>{if(c[6]===di&&(WI.bey[i]&bit))tot+=c[5]});if(!tot)return BEST[d.code]=null;tot=Math.max(tot,(d.count&&d.count[m+"min"])||0);const gain=k=>{let g=0;for(let p=WI.off[k];p<WI.off[k+1];p++){if(WI.mn[p]>m)continue;const c=WI.cell[p];if(D.cells[c][6]===di&&(WI.bey[c]&bit))g+=D.cells[c][5]}return g};let top=null;for(let k=0;k<WI.cand.length;k++){if(D.cells[WI.cand[k]][6]!==di)continue;const g=gain(k);if(!top||g>top.g)top={k,g}}if(!top||top.g<100)return BEST[d.code]=null;const idx=new Map();D.cells.forEach((c,i)=>idx.set(c[0]+","+c[1],i));let ex=null;[...(D.pi||[]).map(u=>[u[0],u[1],u[2]]),...(D.hc||[]).map(u=>[u[0],u[1],u[2]])].forEach(u=>{const q=llCell(u[1],u[2]);const ci=idx.get(Math.floor(q[0])+","+Math.floor(q[1]));if(ci==null||D.cells[ci][6]!==di)return;const k=wiNear(q[0],q[1]);if(k<0)return;const g=gain(k);if(!ex||g>ex.g)ex={n:u[0],g}});const V=vacList(d);const seen=new Set([...(D.pi||[]),...(D.hc||[])].map(u=>fold(String(u[0]).replace(/^(Π\.Π\.Ι\.|Π\.Ι\.|Κέντρο Υγείας)\s*/,""))));V.filter(v=>v.c&&/Ιατρείο/.test(v.n)&&!seen.has(fold(v.c))).forEach(v=>{let g=-1;for(let k=0;k<WI.cand.length;k++){const cc=D.cells[WI.cand[k]];if(cc[6]===di&&fold(D.communities[cc[7]])===fold(v.c))g=Math.max(g,gain(k))}if(g>=0&&(!ex||g>ex.g))ex={n:v.n,g}});if(ex&&ex.g>=0.9*top.g){const rest=fold(String(ex.n).replace(/^(Π\.Π\.Ι\.|Π\.Ι\.|Κέντρο Υγείας)\s*/,""));const v=V.find(v=>v.now>0&&(fold(v.n)===fold(ex.n)||fold(v.c)===rest||fold(v.n).endsWith(" "+rest)));return BEST[d.code]={n:ex.n,g:ex.g,tot,vac:v?v.now:0}}return BEST[d.code]={c:D.communities[D.cells[WI.cand[top.k]][7]],g:top.g,tot}}
function bestText(d){const b=bestOf(d);if(!b)return "";const el=L==="el";const m=D.plan.minutes||45;const sh=pct(b.g/b.tot,0);const ky=/^Κέντρο Υγείας/.test(b.n||"");if(b.n)return el?`Αν το ${unitFull(b.n)} ενισχυθεί ${ky?"με επείγουσα κάλυψη":"ώστε να δέχεται ασθενείς ως σημείο πρώτης φροντίδας με εφημερία"}, θα έφερνε σε απόσταση έως ${m} λεπτών ${fmt(b.g)} από τους ${fmt(b.tot)} ηλικιωμένους και παιδιά του Δήμου που σήμερα απέχουν πάνω από ${m} λεπτά από νοσοκομείο (${sh}). Από όλα τα σημεία του Δήμου, αυτό καλύπτει τους περισσότερους ή σχεδόν τους περισσότερους.${b.vac?` Το ιατρείο έχει σήμερα ${b.vac===1?"μία κενή θέση ιατρού":fmt(b.vac)+" κενές θέσεις ιατρών"}, που πρέπει να ${b.vac===1?"καλυφθεί":"καλυφθούν"} πρώτα.`:""}`:`If the ${unitFull(b.n)} were strengthened ${ky?"with emergency cover":"to receive patients as a point of first care with on-call cover"}, it would bring within ${m} minutes ${fmt(b.g)} of the ${fmt(b.tot)} older people and children of the municipality who live more than ${m} minutes from a hospital today (${sh}). Of all places in the municipality, it reaches the most people, or nearly the most.${b.vac?` It has ${b.vac===1?"one vacant doctor post":fmt(b.vac)+" vacant doctor posts"} today, to be filled first.`:""}`;return el?`Η καλύτερη θέση για ένα νέο σημείο πρώτης φροντίδας μέσα στον Δήμο είναι η κοινότητα ${b.c}: θα έφερνε σε απόσταση έως ${m} λεπτών ${fmt(b.g)} από τους ${fmt(b.tot)} ηλικιωμένους και παιδιά του Δήμου που σήμερα απέχουν πάνω από ${m} λεπτά από νοσοκομείο (${sh}).`:`The best place for a new point of first care inside the municipality is the community of ${b.c}: it would bring within ${m} minutes ${fmt(b.g)} of the ${fmt(b.tot)} older people and children of the municipality who live more than ${m} minutes from a hospital today (${sh}).`}
function bestAsk(d){const b=bestOf(d);if(!b)return "";const el=L==="el";const m=D.plan.minutes||45;const ky=/^Κέντρο Υγείας/.test(b.n||"");if(b.n)return el?`η ενίσχυση ${unitGen(b.n)} ${ky?"με επείγουσα κάλυψη":"ως σημείου πρώτης φροντίδας με εφημερία"}${b.vac?`, με πρώτη την κάλυψη ${b.vac===1?"της κενής του θέσης":"των κενών του θέσεων"}`:""}· σύμφωνα με την ανάλυση, θα έφερνε σε απόσταση έως ${m} λεπτών ${fmt(b.g)} από τους ${fmt(b.tot)} ηλικιωμένους και παιδιά του Δήμου μας που σήμερα απέχουν πάνω από ${m} λεπτά από νοσοκομείο`:`strengthening the ${unitFull(b.n)} ${ky?"with emergency cover":"as a point of first care with on-call cover"}${b.vac?", starting with its vacant post"+(b.vac===1?"":"s"):""}; the analysis finds it would bring within ${m} minutes ${fmt(b.g)} of the ${fmt(b.tot)} older people and children of the municipality who live more than ${m} minutes from a hospital today`;return el?`η δημιουργία σημείου πρώτης φροντίδας στην κοινότητα ${b.c}· σύμφωνα με την ανάλυση, θα έφερνε σε απόσταση έως ${m} λεπτών ${fmt(b.g)} από τους ${fmt(b.tot)} ηλικιωμένους και παιδιά του Δήμου μας που σήμερα απέχουν πάνω από ${m} λεπτά από νοσοκομείο`:`a new point of first care in the community of ${b.c}; the analysis finds it would bring within ${m} minutes ${fmt(b.g)} of the ${fmt(b.tot)} older people and children of the municipality who live more than ${m} minutes from a hospital today`}
function paidBlock(d){const el=L==="el";const it=el?["Φάκελος τεκμηρίωσης για το Δημοτικό ή το Περιφερειακό Συμβούλιο (PDF)","Σχέδιο επιστολής προς την Υγειονομική Περιφέρεια και το Υπουργείο Υγείας","Το ιατρείο ή το σημείο που, αν ενισχυθεί, φέρνει τους περισσότερους κατοίκους σε απόσταση έως 45 λεπτών από φροντίδα",`Οι κενές θέσεις ιατρών στα ιατρεία που εξυπηρετούν ${d?"τον Δήμο":"τους Δήμους"}, από τη Διαύγεια`,"Μέτρα που μπορεί να πάρει ο ίδιος ο Δήμος, με βάση τον Κώδικα Τοπικής Αυτοδιοίκησης","Πίνακας ανά κοινότητα (Excel) και τι αλλάζει όταν μια πλημμύρα ή πυρκαγιά κλείνει τους δρόμους","Αντιστοίχιση με τους κοινούς κανόνες του Πλαισίου της ΕΕ για την Κλιματική Ανθεκτικότητα"]:["Evidence dossier for the municipal or regional council (PDF)","Draft letter to the Health Region and the Ministry of Health","The surgery or place that, if strengthened, would bring most residents within 45 minutes of care",`Vacant doctor posts in the surgeries that serve ${d?"the municipality":"the municipalities"}, from Diavgeia`,"Measures the municipality can take itself, under the Local Government Code","Table by community (Excel) and what changes when a flood or a wildfire closes the roads","Mapping to the common rules of the EU Framework for Climate Resilience"];return `<div class="paid"><h3 class="h3">${el?(d?"Η μελέτη για τον Δήμο σας":"Η μελέτη για την Περιφέρειά σας"):(d?"The study for your municipality":"The study for your region")}</h3><p>${el?"Τα παρακάτω παραδίδονται με τη μελέτη «Πρόσβαση σε Υγεία» του THRIVE:":"The following are delivered with the THRIVE study Access to Health:"}</p><ul>${it.map(x=>`<li>${x}</li>`).join("")}</ul><p><a class="paidbtn" href="https://www.thriveresilience.eu/${el?"":"en/"}#ygeia">${el?"Ζητήστε τη μελέτη: thriveresilience.eu":"Request the study: thriveresilience.eu"}</a></p></div>`}
function kyIn(comm,muni){const c=fold(comm);const ds=D.dimoi.filter(e=>!muni||e.name===muni);for(const e of ds)for(const n of e.pNear||[])if(n[1]==="c"&&!/ΚΡΑΤΟΥΜΕΝ/.test(fold(n[0]))&&fold(n[0]).endsWith(" "+c))return n[0];return ""}
function remBlock(d){const P=D.plan&&D.plan.rem;if(!P||!d.unitsR||!d.unitsR.length)return "";const el=L==="el";return `<h3 class="h3">${el?"Μονάδες του σχεδίου «πρώτα οι πιο απομακρυσμένοι» που θα έφερναν κατοίκους του Δήμου εντός 45 λεπτών":"Units of the farthest first plan that would bring residents of this municipality within 45 minutes"}</h3><table><tr><th>${t("ptbl")[0]}</th><th>${t("ptbl")[1]}</th><th>${t("ptbl")[2]}</th><th>${el?"Κάτοικοι του Δήμου που αποκτούν πρόσβαση εντός 45 λεπτών":"Residents of this municipality brought within 45 minutes"}</th></tr>${d.unitsR.map(x=>{const u=P.units[x[0]-1];return `<tr><td>${x[0]}</td><td>${u.community}</td><td>${u.muni}</td><td>${fmt(x[1])}</td></tr>`}).join("")}</table>`}
function extraH(){const el=L==="el";return [...(D.vacancies?[el?"Κενές θέσεις ιατρών":"Vacant doctor posts"]:[]),...(D.summer?[el?"Θερινοί επισκέπτες ανά 100 κατοίκους":"Summer visitors per 100 residents"]:[])]}
function extraC(d){const v=vacList(d).reduce((a,x)=>a+x.now,0);return (D.vacancies?`<td>${v?fmt(v):""}</td>`:"")+(D.summer?`<td>${d.sum&&d.sum[1]!=null?sumPP(d.sum[1]):""}</td>`:"")}
function asksOf(d,mk){const el=L==="el";const top=(d.topComm||[]).slice(0,3).filter(c=>c[2]>0);const asks=[vacAsk(d)||(el?`η πλήρης στελέχωση και η τακτική λειτουργία των Περιφερειακών Ιατρείων και του Κέντρου Υγείας που εξυπηρετούν ${top.length>1?"τις παραπάνω κοινότητες":(top.length?"την παραπάνω κοινότητα":"τον Δήμο μας")}`:`full staffing and regular opening of the regional surgeries and of the Health Centre that serve ${top.length>1?"these communities":(top.length?"this community":"our municipality")}`)];if(D.plan&&d.units&&d.units.length){const u=D.plan.units[d.units[0][0]-1];const um=u&&u.muni&&u.muni!==d.name?` (${u.muni})`:"";if(u){const ky=kyIn(u.community,u.muni);asks.push(ky?(el?`η ενίσχυση του ${ky.replace(/^Κέντρο/,"Κέντρου")}${um}, που ήδη λειτουργεί στην κοινότητα, με επείγουσα κάλυψη· σύμφωνα με την ανάλυση, μια τέτοια μονάδα εκεί θα έφερνε ${fmt(d.units[0][1])} ηλικιωμένους και παιδιά του Δήμου μας σε απόσταση έως ${(D.plan.minutes||45)} λεπτών`:`strengthening the existing ${ky}${um} with emergency cover; the analysis finds that such a unit there would bring ${fmt(d.units[0][1])} older people and children of the municipality within ${(D.plan.minutes||45)} minutes`):(el?`η δημιουργία ή η ενίσχυση μονάδας υγείας στην κοινότητα ${u.community}${um}, που σύμφωνα με την ανάλυση θα έφερνε ${fmt(d.units[0][1])} ηλικιωμένους και παιδιά του Δήμου μας σε απόσταση έως ${(D.plan.minutes||45)} λεπτών από αυτήν`:`a new or strengthened health unit in the community of ${u.community}${um}, which the analysis finds would bring ${fmt(d.units[0][1])} older people and children of the municipality within ${(D.plan.minutes||45)} minutes of it`))}}if(!(D.plan&&d.units&&d.units.length)&&D.plan&&D.plan.rem&&d.unitsR&&d.unitsR.length){const u=D.plan.rem.units[d.unitsR[0][0]-1];if(u){const um=u.muni&&u.muni!==d.name?` (${u.muni})`:"";const ky=kyIn(u.community,u.muni);asks.push(el?`${ky?`η ενίσχυση του ${ky.replace(/^Κέντρο/,"Κέντρου")}${um}, που ήδη λειτουργεί στην κοινότητα, με επείγουσα κάλυψη`:`η δημιουργία ή η ενίσχυση μονάδας υγείας στην κοινότητα ${u.community}${um}`}· σύμφωνα με το σχέδιο που δίνει προτεραιότητα στους πιο απομακρυσμένους κατοίκους, μια τέτοια μονάδα θα έφερνε ${fmt(d.unitsR[0][1])} ηλικιωμένους και παιδιά του Δήμου μας σε απόσταση έως ${(D.plan.minutes||45)} λεπτών`:`${ky?`strengthening the existing ${ky}${um} with emergency cover`:`a new or strengthened health unit in the community of ${u.community}${um}`}; under the plan that puts the farthest residents first, such a unit would bring ${fmt(d.unitsR[0][1])} older people and children of the municipality within ${(D.plan.minutes||45)} minutes`)}}
if(D.summer&&d.sum&&d.sum[1]!=null&&d.sum[1]>=20)asks.push(el?`η θερινή ενίσχυση των ιατρείων, του Κέντρου Υγείας και του ΕΚΑΒ τον Ιούλιο και τον Αύγουστο, όταν ο πληθυσμός που εξυπηρετούν αυξάνεται κατά ${sumPP(d.sum[1])} άτομα για κάθε 100 κατοίκους`:`a Summer reinforcement of the surgeries, the Health Centre and EKAB in July and August, when the population they serve grows by ${sumPP(d.sum[1])} people for every 100 residents`);if(d.noHosp===0&&(d.count[mk]||0)>0&&(d.share[mk]||0)>=0.25)asks.push(el?`η διασφάλιση έγκαιρης διακομιδής με ασθενοφόρο του ΕΚΑΒ για τους ${fmt(d.count[mk])} ηλικιωμένους και παιδιά που απέχουν πάνω από ${parseInt(mk)} ${D.road.used?"λεπτά":"km"} από νοσοκομείο`:`timely transfer by EKAB ambulance for the ${fmt(d.count[mk])} older people and children who live more than ${parseInt(mk)} ${D.road.used?"minutes":"km"} from a hospital`);
if(!(d.units&&d.units.length)&&!(d.unitsR&&d.unitsR.length)){const ba=bestAsk(d);if(ba)asks.splice(1,0,ba)}
if(d.noHosp>0)asks.push(el?`η διασφάλιση έγκαιρης διακομιδής για τους ${fmt(d.noHosp)} κατοίκους που χρειάζονται πλοίο για να φτάσουν σε νοσοκομείο`:`timely transfer for the ${fmt(d.noHosp)} residents who need a ship to reach a hospital`);return asks}
function vacAsk(d){const el=L==="el";const V=vacList(d);const now=V.filter(v=>v.now>0);const soon=V.filter(v=>v.soon>0);if(!now.length&&!soon.length)return "";const adas=[...new Set(V.map(v=>v.ada))];const pos=n=>el?(n===1?"1 θέση":fmt(n)+" θέσεις"):(n===1?"1 post":fmt(n)+" posts");const names=now.slice(0,5).map(v=>(el?"στο ":"at the ")+v.n+" ("+pos(v.now)+")");if(now.length>5)names.push(el?`σε ακόμη ${fmt(now.length-5)} ιατρεία`:`at ${fmt(now.length-5)} more surgeries`);const ref=el?`, που περιλαμβάνονται ${adas.length>1?"στις προσκλήσεις των Υγειονομικών Περιφερειών με ΑΔΑ":"στην πρόσκληση της Υγειονομικής Περιφέρειας με ΑΔΑ"} ${andJoin(adas)}`:`, listed in the ${adas.length>1?"calls of the Health Regions":"call of the Health Region"} with ADA ${andJoin(adas)}`;let x="";const one=now.reduce((a,v)=>a+v.now,0)===1;if(now.length)x=el?`${one?"η κάλυψη της κενής θέσης ιατρού":"η κάλυψη των κενών θέσεων ιατρού"} ${andJoin(names)}${one?ref.replace("που περιλαμβάνονται","που περιλαμβάνεται"):ref}, ώστε ${now.length===1?"να λειτουργεί":"να λειτουργούν"} τακτικά`:`${one?"filling the vacant doctor post":"filling the vacant doctor posts"} ${andJoin(names)}${ref}, so that ${now.length===1?"it opens":"they open"} regularly`;const ns=soon.reduce((a,v)=>a+v.soon,0);if(ns){const last=soon.map(v=>v.when).filter(Boolean).sort().pop();const g=el?(ns===1?"1 θέσης ιατρού που κενώνεται":fmt(ns)+" θέσεων ιατρού που κενώνονται"):(ns===1?"1 doctor post":fmt(ns)+" doctor posts");x+=x?(el?`, καθώς και η έγκαιρη κάλυψη ${g} έως ${vdate(last)}`:`, and timely replacement for ${g} falling vacant by ${vdate(last)}`):(el?`η έγκαιρη κάλυψη ${g} έως ${vdate(last)}${ref}`:`timely replacement for ${g} falling vacant by ${vdate(last)}${ref}`)}return x}
function vacBlock(d,tag){const V=D.vacancies;if(!V)return "";tag=tag||"h3";const ys=[...new Set([...(d.ype||[]),...vacList(d).map(v=>v.y)])].filter(y=>V.calls[y]);let h=`<${tag}${tag==="h3"?' class="h3"':""}>${t("vacH")}</${tag}>`;if(!ys.length)return h+`<p class="note">${t("vacNone")}</p>`;const calls=ys.map(y=>`<a href="https://diavgeia.gov.gr/doc/${encodeURIComponent(V.calls[y][0])}" target="_blank" rel="noopener">${V.calls[y][0]}</a> (${vdate(V.calls[y][1])})`).join(", ");h+=`<p class="note">${t("vacN")(calls,ys.length)}</p>`;const rows=vacList(d);if(!rows.length)return h+`<p class="note">${t("vacZero")}</p>`;return h+`<table class="num"><tr>${t("vacT").map(x=>`<th>${x}</th>`).join("")}</tr>${rows.map(r=>`<tr><td>${r.n}</td><td>${r.c}</td><td>${fmt(r.now)}</td><td>${r.soon?fmt(r.soon)+(r.when?" ("+vdate(r.when)+")":""):""}</td></tr>`).join("")}</table>`}
function letUI(d,mk){const key=d.code+"|"+L;const txt=LET[key]??letter(d,mk);return `<h3 class="h3">${t("letH")}</h3><p class="note">${t("letN")}</p><textarea id="letTxt" class="letter" rows="22" spellcheck="true">${esc(txt)}</textarea><div class="letbar"><button type="button" class="dosbtn" id="letCopy">${t("letCopy")}</button><button type="button" class="dosbtn" id="letReset">${t("letReset")}</button></div>`}
function letWire(d,mk){const key=d.code+"|"+L;const ta=document.getElementById("letTxt");if(!ta)return;ta.addEventListener("input",()=>{LET[key]=ta.value});document.getElementById("letCopy").addEventListener("click",()=>{ta.select();try{navigator.clipboard.writeText(ta.value)}catch(e){document.execCommand("copy")}});document.getElementById("letReset").addEventListener("click",()=>{delete LET[key];ta.value=letter(d,mk)})}
function sumPP(p){const el=L==="el";return p==null?"":p>=1?fmt(Math.round(p)):(el?"λιγότεροι από 1":"fewer than 1")}
function sumWith(d){const el=L==="el";const ns=(d.sum&&d.sum[2]||[]).map(c=>{const x=D.dimoi.find(e=>e.code===c);return x?(el?x.name.replace(/^(ΔΗΜΟΣ|Δήμος)\s+/,"τον Δήμο "):x.name):""}).filter(Boolean);const and=el?" και ":" and ";return ns.length>1?ns.slice(0,-1).join(", ")+and+ns[ns.length-1]:(ns[0]||"")}
function sumLine(d){if(!D.summer||!d.sum||d.sum[1]==null||d.sum[1]<5)return "";const el=L==="el";const v=d.sum[0],w=sumWith(d),pp=sumPP(d.sum[1]),y=D.summer.year;return w?(el?` Τον Ιούλιο και τον Αύγουστο ο Δήμος μαζί με ${w} φιλοξενούν κατά μέσο όρο ${fmt(v)} επισκέπτες κάθε βράδυ σε ξενοδοχεία, ενοικιαζόμενα καταλύματα και κάμπινγκ, ${pp} για κάθε 100 κατοίκους τους (η ΕΛΣΤΑΤ δημοσιεύει αυτούς τους Δήμους μαζί· στοιχεία ${y}, χωρίς τη βραχυχρόνια μίσθωση ιδιωτών).`:` In July and August the municipality together with ${w} hosts on average ${fmt(v)} visitors every night in hotels, rented rooms and campsites, ${pp} for every 100 residents (ELSTAT publishes these municipalities together; data of ${y}, private short-term rentals not included).`):(el?` Τον Ιούλιο και τον Αύγουστο ο Δήμος φιλοξενεί κατά μέσο όρο ${fmt(v)} επισκέπτες κάθε βράδυ σε ξενοδοχεία, ενοικιαζόμενα καταλύματα και κάμπινγκ, ${pp} για κάθε 100 κατοίκους (ΕΛΣΤΑΤ ${y}, χωρίς τη βραχυχρόνια μίσθωση ιδιωτών).`:` In July and August the municipality hosts on average ${fmt(v)} visitors every night in hotels, rented rooms and campsites, ${pp} for every 100 residents (ELSTAT ${y}, private short-term rentals not included).`)}
function plain(d,mk){const el=L==="el";const mm=parseInt(mk);const res=d.elstat??d.pop;const c=d.count[mk]||0;const nm=el?d.name.replace(/^(ΔΗΜΟΣ|Δήμος)\s+/,"Δήμο "):d.name;const by=D.road.used?(el?" με αυτοκίνητο":" by road"):"";const unit=D.road.used?(el?"λεπτά":"minutes"):"km";const allSea=d.noHosp>0&&d.noHosp>=0.99*d.pop;const by2=d.noHosp>0?"":by;const tail=d.noHosp>0?(el?" ή χρειάζονται πλοίο για να φτάσουν εκεί":" or need a ship to reach one"):"";let x=el?`Στον ${nm} ζουν ${fmt(res)} κάτοικοι. `:`${fmt(res)} people live in ${nm}. `;if(d.elstat&&d.pop<0.8*d.elstat)x+=el?`Το πλέγμα της απογραφής εντοπίζει ${fmt(d.pop)} από αυτούς, και οι αριθμοί που ακολουθούν αφορούν μόνο όσους εντοπίζει. `:`The census grid locates ${fmt(d.pop)} of them, and the figures that follow cover only those it locates. `;x+=allSea?"":c>0&&(d.share[mk]||0)>=0.9995?(el?`Όλοι οι ${fmt(c)} ηλικιωμένοι και τα παιδιά του Δήμου απέχουν πάνω από ${mm} ${unit}${by2} από δημόσιο γενικό νοσοκομείο${tail}. `:`All ${fmt(c)} older people and children of the municipality live more than ${mm} ${unit}${by2} from a public general hospital${tail}. `):c>0?(el?`${fmt(c)} ηλικιωμένοι και παιδιά (${pct(d.share[mk])}) απέχουν πάνω από ${mm} ${unit}${by2} από δημόσιο γενικό νοσοκομείο${tail}. `:`${fmt(c)} older people and children (${pct(d.share[mk])}) live more than ${mm} ${unit}${by2} from a public general hospital${tail}. `):(el?`Όλοι οι ηλικιωμένοι και τα παιδιά φτάνουν σε δημόσιο γενικό νοσοκομείο μέσα σε ${mm} ${unit}${by}. `:`All older people and children reach a public general hospital within ${mm} ${unit}${by}. `);if(d.noHosp>0)x+=d.noHosp>=0.99*d.pop?(el?"Κανένας δρόμος δεν οδηγεί από τον Δήμο σε νοσοκομείο: για νοσοκομείο χρειάζεται πλοίο ή αεροδιακομιδή. ":"No road leads from the municipality to a hospital: reaching one needs a ship or an air ambulance. "):(el?`${fmt(d.noHosp)} κάτοικοι χρειάζονται πλοίο για να φτάσουν σε νοσοκομείο. `:`${fmt(d.noHosp)} residents need a ship to reach a hospital. `);if(D.road.used&&d.min!=null&&!allSea)x+=el?`Ο μέσος χρόνος με αυτοκίνητο ως το πλησιέστερο δημόσιο γενικό νοσοκομείο είναι ${fmt(d.min)} λεπτά${d.noHosp>0?" για όσους έχουν οδική σύνδεση":""}. `:`The mean time by car to the nearest public general hospital is ${fmt(d.min)} minutes${d.noHosp>0?" for those with a road to one":""}. `;if(D.primary&&d.pChecked&&d.pMin!=null)x+=el?`Η πρώτη φροντίδα, σε Κέντρο Υγείας ή νοσοκομείο, απέχει κατά μέσο όρο ${fmt(d.pMin)} λεπτά με αυτοκίνητο.`:`First care, at a Health Centre or a hospital, is on average ${fmt(d.pMin)} minutes away by road.`;if(D.care&&d.cMin!=null)x+=el?` Το πλησιέστερο ιατρείο του ΕΣΥ (Περιφερειακό Ιατρείο, Κέντρο Υγείας ή νοσοκομείο) απέχει κατά μέσο όρο ${mins1(d.cMin)} με αυτοκίνητο.`:` The nearest ESY surgery (regional surgery, Health Centre or hospital) is on average ${mins1(d.cMin)} away by road.`;x+=sumLine(d);return x.replace(/\s{2,}/g," ").trim()}
function mins1(v){const el=L==="el";if(v<1)return el?"λιγότερο από 1 λεπτό":"less than 1 minute";const r=Math.round(v);return r===1?(el?"1 λεπτό":"1 minute"):fmt(v)+(el?" λεπτά":" minutes")}
function area(){document.getElementById("secArea").style.display=D.regions.length?"":"none";if(!D.regions.length)return;areaOpts();const mk=D.mins.length?D.mins[1]:D.kms[1];const mm=parseInt(mk);const T2=document.getElementById("areaTiles"),B=document.getElementById("areaBody");document.getElementById("dl").innerHTML="";
if(SEL.muni){const d=D.dimoi[muniIdx.get(SEL.muni)];const gridN=(L==="el"?"Στο πλέγμα της απογραφής: ":"On the census grid: ")+fmt(d.pop);T2.innerHTML=[[t("aRes"),fmt(d.elstat??d.pop),d.ru+"<br>"+gridN],[t("aBeyond")(lab(mk)),fmt(d.count[mk]),pct(d.share[mk])],[t("aNoH"),fmt(d.noHosp),L==="el"?"κάτοικοι (πλέγμα απογραφής)":"residents on the grid"],...(D.primary?[d.pChecked?[t("aPri"),d.pMin!=null?fmt(d.pMin):(L==="el"?"Με πλοίο":"By sea"),t("aPriS")]:[t("aPri"),t("aPriNo"),t("aPriNoS")]]:[]),...(D.care?[[t("aCare"),d.cMin!=null?(d.cMin<1?"< 1":fmt(d.cMin)):(L==="el"?"Με πλοίο":"By sea"),t("aCareS")(d.cCount,D.care.minutes)]]:[]),...(D.summer&&d.sum?[[L==="el"?"Επισκέπτες ανά βράδυ, τον Ιούλιο και τον Αύγουστο":"Visitors per night, July and August",fmt(d.sum[0]),(d.sum[2].length?(L==="el"?`μαζί με ${sumWith(d).replace(/τον Δήμο /g,"Δήμο ")}: ${sumPP(d.sum[1])} ανά 100 κατοίκους τους (ΕΛΣΤΑΤ ${D.summer.year})`:`together with ${sumWith(d)}: ${sumPP(d.sum[1])} per 100 of their residents (ELSTAT ${D.summer.year})`):(L==="el"?`${sumPP(d.sum[1])} ανά 100 κατοίκους (ΕΛΣΤΑΤ ${D.summer.year})`:`${sumPP(d.sum[1])} per 100 residents (ELSTAT ${D.summer.year})`))]]:[]),D.road.used?[t("mins"),d.min!=null?fmt(d.min):(L==="el"?"Με πλοίο":"By sea"),d.min!=null?(L==="el"?"μέσος χρόνος, όπου υπάρχει οδική σύνδεση με νοσοκομείο":"mean time, where a road leads to a hospital"):(L==="el"?"οι περισσότεροι κάτοικοι δεν έχουν οδική σύνδεση με νοσοκομείο":"most residents have no road to a hospital")]:[t("vKm"),d.km!=null?fmt(d.km):(L==="el"?"Με πλοίο":"By sea"),L==="el"?"μέση απόσταση σε ευθεία από νοσοκομείο":"mean straight-line distance to a hospital"]].map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]||""}</div></div>`).join("");
document.getElementById("areaPlain").innerHTML=`<p class="plain">${plain(d,mk)}</p>`;let h=(d.priority?`<div class="verdict">${t("prioYes")(prioLab(D.mins.length?D.mins:D.kms))}</div>`:(d.isl?`<div class="verdict">${t("islYes")}</div>`:""));h+=`<h3 class="h3">${t("worstC")}</h3><table class="num"><tr>${t("ctbl")(lab(mk)).map(x=>`<th>${x}</th>`).join("")}</tr>${d.topComm.map(c=>`<tr><td>${c[0]}</td><td>${fmt(c[1])}</td><td>${fmt(c[2])}</td><td>${pct(c[3],0)}</td></tr>`).join("")}</table>`+nearBlock(d);
h+=`<h3 class="h3">${t("unitsHelp")}</h3>`;if(D.plan&&d.units.length){h+=`<table><tr><th>${t("ptbl")[0]}</th><th>${t("ptbl")[1]}</th><th>${t("ptbl")[2]}</th><th>${L==="el"?"Κάτοικοι του Δήμου που αποκτούν πρόσβαση εντός 45 λεπτών":"Residents of this municipality brought within 45 minutes"}</th></tr>${d.units.map(x=>{const u=D.plan.units[x[0]-1];return `<tr><td>${x[0]}</td><td>${u.community}</td><td>${u.muni}</td><td>${fmt(x[1])}</td></tr>`}).join("")}</table>`}else{const few=(d.count[(D.plan&&D.plan.minutes||45)+"min"]||0)<50&&!d.noHosp;h+=`<p class="note">${few?t("noNeed"):t("noUnit")}</p>`};h+=remBlock(d);h+=paidBlock(d);B.innerHTML=h;return}
document.getElementById("areaPlain").innerHTML="";const R=SEL.region?D.regions.find(r=>r.name===SEL.region):null;const agg=R?R:{elstat:D.checks[0]?D.checks[0].official:null,count:D.under,share:D.underShare,noHosp:D.noHosp,prio:D.dimoi.filter(d=>d.priority).length,isl:D.dimoi.filter(d=>d.isl).length,munis:D.dimoi.length};
T2.innerHTML=[[t("aRes"),fmt(agg.elstat),`${t("aMun")}: ${fmt(agg.munis)}`],[t("aBeyond")(lab(mk)),fmt(agg.count[mk]),pct(agg.share[mk])],[t("aNoH"),fmt(agg.noHosp),""],[t("aPrio"),fmt(agg.prio),L==="el"?"με οδική σύνδεση με νοσοκομείο":"with a road to a hospital"],[t("t5"),fmt(agg.isl||0),""]].map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]||""}</div></div>`).join("");
if(!R){B.innerHTML="";return}const ml=D.dimoi.filter(d=>d.region===SEL.region).sort((a,b)=>(b.share[mk]||0)-(a.share[mk]||0));B.innerHTML=`<table id="munTable" class="num"><tr>${t("mtbl")(lab(mk)).map(x=>`<th>${x}</th>`).join("")}</tr>${ml.map(d=>`<tr data-c="${d.code}" style="cursor:pointer"><td>${d.name}</td><td>${fmt(d.elstat??d.pop)}</td><td>${fmt(d.vul)}</td><td>${fmt(d.count[mk])}</td><td>${pct(d.share[mk],0)}</td><td>${d.priority?t("yes"):(d.isl?(L==="el"?"νησί χωρίς οδική σύνδεση":"island, no road"):"")}</td></tr>`).join("")}</table>`+paidBlock(null);B.querySelectorAll("tr[data-c]").forEach(tr=>tr.addEventListener("click",()=>{SEL.muni=tr.dataset.c;applySel()}))}
let DZ=0;
function dzK(s,a,b){return t(s.kind==="fire"?b:a)}
function dzStatus(r,m,dl){if(r[3]>=50)return 1;if(r[1]!=null&&r[2]==null)return 2;if(r[1]!=null&&r[2]!=null&&((r[1]<=m&&r[2]>m)||r[2]-r[1]>=dl))return 3;return 0}
function dz(){const S=D.disaster;const sec=document.getElementById("secDis");if(!S||!S.scenarios.length){sec.style.display="none";return}sec.style.display="";const sel=document.getElementById("dzSel");if(!sel.options.length||sel._l!==L){const ev=[];S.scenarios.forEach((s,i)=>{const e=L==="el"?s.event_el:s.event;let g=ev.find(x=>x[0]===e);if(!g){g=[e,[]];ev.push(g)}g[1].push([i,L==="el"?s.name_el:s.name])});sel.innerHTML=ev.map(g=>`<optgroup label="${g[0]}">${g[1].map(o=>`<option value="${o[0]}">${g[1].length>1?g[0]+" · "+o[1]:g[0]}</option>`).join("")}</optgroup>`).join("");sel.value=String(DZ);sel._l=L}
const s=S.scenarios[DZ];const x=lab(S.minutes+"min");
document.getElementById("dzTiles").innerHTML=[[dzK(s,"dzT1","dzT1f"),fmt(s.vulnerable_inside),t("dzT1s")(fmt(s.residents_inside))],[t("dzT2"),fmt(s.vulnerable_cut_off),dzK(s,"dzT2s","dzT2sf")(fmt(s.residents_cut_off))],[dzK(s,"dzT3","dzT3f")(x),fmt(s.vulnerable_pushed_beyond),""],[t("dzT4")(S.delay),fmt(s.vulnerable_slowed),s.median_delay_slowed!=null?t("dzT4s")(fmt(s.median_delay_slowed)):""]].map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]||""}</div></div>`).join("");
document.getElementById("dzFacts").innerHTML=dzK(s,"dzFacts","dzFactsF")(fmt(s.area_km2),fmt(s.closed_km),s.hospitals_inside,s.verify?s.verify.tested:null);
const ml=S.municipalities.filter(r=>r.scenario===s.key&&(!SEL.region||r.region===SEL.region)).sort((a,b)=>(b.vulnerable_cut_off+b.vulnerable_pushed_beyond+b.vulnerable_inside)-(a.vulnerable_cut_off+a.vulnerable_pushed_beyond+a.vulnerable_inside)).slice(0,15);
document.getElementById("dzTable").innerHTML=ml.length?`<table class="num"><tr>${dzK(s,"dzTbl","dzTblF")(x).map(z=>`<th>${z}</th>`).join("")}</tr>${ml.map(r=>`<tr><td>${r.municipality}</td><td>${r.region}</td><td>${fmt(r.vulnerable_inside)}</td><td>${fmt(r.vulnerable_cut_off)}</td><td>${fmt(r.vulnerable_pushed_beyond)}</td><td>${fmt(r.vulnerable_slowed)}</td></tr>`).join("")}</table>`:`<p class="note">${t("dzNone")}</p>`;
dzIdx=null;dzDraw()}
function dzView(s){const S=D.disaster;let a=1e9,b=1e9,c2=-1e9,d2=-1e9;const hit=s.cells.filter(r=>dzStatus(r,S.minutes,S.delay)>0);(hit.length?hit:s.cells).forEach(r=>{const c=D.cells[r[0]];a=Math.min(a,c[0]);b=Math.min(b,c[1]);c2=Math.max(c2,c[0]);d2=Math.max(d2,c[1])});const m=Math.max(8,Math.round(Math.max(c2-a,d2-b)*.25));a-=m;b-=m;c2+=m;d2+=m;let w=c2-a+1,h=d2-b+1;const ar=1.25;if(w/h<ar){const nw=h*ar;a-=(nw-w)/2;w=nw}else{const nh=w/ar;b-=(nh-h)/2;h=nh}return {x0:a,y0:b,w,h}}
function dzDraw(){dzCanvas();gxRun("dz",DZO,()=>{})}
function dzCanvas(){const S=D.disaster;const s=S.scenarios[DZ];const V=dzView(s);const cv=document.getElementById("dcv");const w=document.getElementById("dmap").clientWidth;const sc=w/V.w;const h=Math.ceil(V.h*sc);const r=window.devicePixelRatio||1;cv.width=w*r;cv.height=h*r;cv.style.height=h+"px";const g=cv.getContext("2d");g.scale(r,r);g.fillStyle=css("--surface-1");g.fillRect(0,0,w,h);const sz=Math.max(sc,1.2);const col=[css("--none"),s.kind==="fire"?css("--s2"):css("--q2"),s.kind==="fire"?css("--q2"):css("--s2"),css("--q6")];const dim=SEL.region;
s.cells.forEach(row=>{const c=D.cells[row[0]];const d=D.dimoi[c[6]];g.globalAlpha=dim&&d&&d.region!==SEL.region?.25:1;g.fillStyle=col[dzStatus(row,S.minutes,S.delay)];g.fillRect((c[0]-V.x0)*sc,(c[1]-V.y0)*sc,sz,sz)});g.globalAlpha=1;cv._s=sc;cv._v=V;
document.getElementById("dzLegend").innerHTML=[[col[1],dzK(s,"dzL1","dzL1f")],[col[2],t("dzL2")],[col[3],t("dzL3")(lab(S.minutes+"min"),S.delay)],[col[0],t("dzL0")]].map(z=>`<span><i class="sq" style="background:${z[0]}"></i>${z[1]}</span>`).join("")}
let dzIdx=null;
function dzHover(ev){const S=D.disaster;const s=S.scenarios[DZ];const cv=document.getElementById("dcv");const R=cv.getBoundingClientRect();const sc=cv._s,V=cv._v;const fx=V.x0+(ev.clientX-R.left)/sc,fy=V.y0+(ev.clientY-R.top)/sc;if(!dzIdx){dzIdx=new Map();s.cells.forEach((row,k)=>{const c=D.cells[row[0]];dzIdx.set(c[0]*100000+c[1],k)})}let best=-1,bd=1e9;const ix=Math.floor(fx),iy=Math.floor(fy);const box=document.getElementById("dmapTip");const RR=Math.max(3,Math.ceil((box.classList.contains("on")?40:24)/sc));for(let dx=-RR;dx<=RR;dx++)for(let dy=-RR;dy<=RR;dy++){const k=dzIdx.get((ix+dx)*100000+iy+dy);if(k===undefined)continue;const c=D.cells[s.cells[k][0]];const d=(c[0]+.5-fx)**2+(c[1]+.5-fy)**2;if(d<bd){bd=d;best=k}}if(best<0){hide(box);return}
const row=s.cells[best];const c=D.cells[row[0]];const d=D.dimoi[c[6]];const mm=v=>v==null?t("dzNoRoad"):fmt(v)+(L==="el"?" λεπτά":" min");tip(box,"d"+best+"_"+DZ,`<b>${D.communities[c[7]]}</b>`+row2(t("muni"),d?d.name:"")+row2(t("vul"),fmt(c[5]))+row2(t("dzBefore"),mm(row[1]))+row2(dzK(s,"dzAfter","dzAfterF"),row[3]>=50?dzK(s,"dzWater","dzFire"):mm(row[2]))+(row[3]>0?row2(dzK(s,"dzShareW","dzShareF"),row[3]+" %"):""),ev)}
function row2(a,b){return row(a,b)}

function dosDis(codes){const S=D.disaster;if(!S||!S.scenarios.length)return "";const seen=new Set();let h="";S.scenarios.forEach(s=>{if(seen.has(s.event))return;seen.add(s.event);let a=0,b=0,c=0;S.municipalities.forEach(r=>{if(r.scenario===s.key&&codes.has(r.dimos_code)){a+=r.vulnerable_inside;b+=r.vulnerable_cut_off;c+=r.vulnerable_pushed_beyond+r.vulnerable_slowed}});if(a+b+c>0)h+=`<p>${dzK(s,"dD","dDf")(L==="el"?s.event_el:s.event,L==="el"?s.name_el:s.name,fmt(a),fmt(b),fmt(c))}</p>`});return h}
function dosMap(test){const P=["#84b9f3","#519ced","#257de0","#1b64be","#0f4a96","#0e3d7e"];let a=1e9,b=1e9,c2=-1e9,d2=-1e9;D.cells.forEach(c=>{if(test(c)){a=Math.min(a,c[0]);b=Math.min(b,c[1]);c2=Math.max(c2,c[0]);d2=Math.max(d2,c[1])}});const m=Math.max(4,Math.round(Math.max(c2-a,d2-b)*.06));a-=m;b-=m;c2+=m;d2+=m;const w=c2-a+1,h=d2-b+1;const s=Math.min(1400/w,800/h),H=Math.ceil(h*s),Wd=Math.ceil(w*s);const cv=document.createElement("canvas");cv.width=Wd;cv.height=H;const g=cv.getContext("2d");g.fillStyle="#ffffff";g.fillRect(0,0,Wd,H);const sz=Math.max(s,1.5);
const bins=D.road.used?BINS:KBINS;D.cells.forEach(c=>{if(c[0]<a||c[0]>c2||c[1]<b||c[1]>d2)return;g.globalAlpha=test(c)?1:.18;const v=D.road.used?c[2]:c[3];let k=bins.findIndex(x=>v<x[1]);if(k<0)k=5;g.fillStyle=v<0?"#f47230":P[k];g.fillRect((c[0]-a)*s,(c[1]-b)*s,sz,sz)});g.globalAlpha=1;
const units=[];if(D.plan)D.plan.units.forEach(u=>{if(u.ix>=a&&u.ix<=c2&&u.iy>=b&&u.iy<=d2)units.push([u.ix,u.iy,String(u.u)])});if(WI)WIP.forEach((k,i)=>{const c=D.cells[WI.cand[k]];units.push([c[0],c[1],"T"+(i+1)])});g.lineWidth=2.5;g.font="700 15px system-ui,sans-serif";g.textAlign="center";units.forEach(u=>{const x=(u[0]+.5-a)*s,y=(u[1]+.5-b)*s;g.fillStyle="#ffffff";g.strokeStyle="#191919";g.beginPath();g.arc(x,y,14,0,Math.PI*2);g.fill();g.stroke();g.fillStyle="#191919";g.fillText(u[2],x,y+5)});
const unit=D.road.used?(L==="el"?" λεπτά":" min"):" km";const leg=bins.map((x,i)=>`<i style="background:${P[i]}"></i>${x[1]>1e8?"> "+x[0]:x[0]+(L==="el"?" έως ":" to ")+x[1]}${unit}`).join("")+`<i style="background:#f47230"></i>${t("dNoRoad")}`;return {src:cv.toDataURL("image/png"),leg}}
function dosBands(cells){const edges=D.road.used?[0,15,30,45,60,90]:[0,5,10,20,30,45];const n=new Array(edges.length+1).fill(0);let tot=0;cells.forEach(c=>{tot+=c[5];const v=D.road.used?c[2]:c[3];if(v<0){n[edges.length]+=c[5];return}let i=edges.length-1;for(let j=0;j<edges.length-1;j++)if(v<edges[j+1]){i=j;break}n[i]+=c[5]});const u=D.road.used?(L==="el"?" λεπτά":" minutes"):" km";
const label=i=>i===edges.length?t("dNoRoad"):(i===edges.length-1?(L==="el"?"πάνω από ":"over ")+edges[i]+u:edges[i]+(L==="el"?" έως ":" to ")+edges[i+1]+u);
return `<table><tr>${t("dBandsH").map(x=>`<th>${x}</th>`).join("")}</tr>${n.map((v,i)=>`<tr><td>${label(i)}</td><td>${fmt(v)}</td><td>${tot?pct(v/tot,1):"n/a"}</td></tr>`).join("")}</table>`}
function dosWhatIf(inArea){if(!WI||!WIP.length)return "";const taken=new Set();const rows=WIP.map((k,i)=>{const own=new Set();wiCover(k,null,own);let alone=0;own.forEach(c=>{if(inArea(D.cells[c]))alone+=D.cells[c][5]});const add=new Set();wiCover(k,taken,add);let more=0;add.forEach(c=>{taken.add(c);if(inArea(D.cells[c]))more+=D.cells[c][5]});const c=D.cells[WI.cand[k]];const dm=D.dimoi[c[6]];return `<tr><td>T${i+1}</td><td>${D.communities[c[7]]}</td><td>${dm?dm.name:""}</td><td>${fmt(alone)}</td><td>${fmt(more)}</td></tr>`});return `<p>${t("dWiL")(lab(WIT+"min"))}</p><table><tr>${t("dWiH").map(z=>`<th>${z}</th>`).join("")}</tr>${rows.join("")}</table>`}
function dosPlan(per){const x=lab((D.plan.minutes||45)+"min");const us=[...per.entries()].sort((p,q)=>q[1]-p[1]);return us.length?`<p>${t("dPlanL")(x)}</p><table><tr>${t("dPlanH")(x).map(z=>`<th>${z}</th>`).join("")}</tr>${us.map(([u,v])=>{const p=D.plan.units[u-1];return `<tr><td>${u}</td><td>${p.community}</td><td>${p.muni}</td><td>${fmt(v)}</td></tr>`}).join("")}</table>`:`<p>${t("dPlanNone")}</p>`}
function dossier(){const mk=D.mins.length?D.mins[1]:D.kms[1];const x=lab(mk);const fam=D.mins.length?D.mins:D.kms;const B=document.getElementById("dossier");const today=new Date().toLocaleDateString(loc(),{year:"numeric",month:"long",day:"numeric"});let h="";
const head=(title,sub)=>`<h1>${title}</h1><p class="sub">${sub}</p><p class="small">${t("dT")}. ${t("dMade")(D.version,today,D.hospitals)}</p>`;
const kpis=(a,b,c,d,e)=>`<div class="kpis">${[[t("dK1"),a,""],[t("dK2"),b,""],[t("dK3")(x),c[0],c[1]],[t("dK4"),d,""],...(e?[[t("dK5")(lab(D.primary.minutes+"min")),e[0],e[1]]]:[])].map(k=>`<div class="kpi"><span>${k[0]}</span><b>${k[1]}</b><span>${k[2]}</span></div>`).join("")}</div>`;
const nat=pct(D.underShare[mk],1);let inArea,cells;
if(SEL.muni){const di=muniIdx.get(SEL.muni);const d=D.dimoi[di];const R=D.regions.find(r=>r.name===d.region);inArea=c=>c[6]===di;cells=D.cells.filter(inArea);const my=d.share[mk]||0;const RK=D.dimoi.filter(z=>!String(z.code).startsWith("99")&&!!z.isl===!!d.isl);const rank=1+RK.filter(z=>(z.share[mk]||0)>my+1e-9).length;const tie=RK.filter(z=>Math.abs((z.share[mk]||0)-my)<=1e-9).length-(String(d.code).startsWith("99")?0:1);const unranked=String(d.code).startsWith("99");
h+=head(d.name,t("dSub")(d.region,d.ru));{const lt=document.getElementById("letTxt");h+=`<h2>${t("letH")}</h2><div class="letterp">${esc(lt?lt.value:letter(d,mk)).replace(/\n/g,"<br>")}</div><div class="pb"></div>`}h+=`<h2>${t("d1")}</h2>`+kpis(fmt(d.elstat??d.pop),fmt(d.vul),[fmt(d.count[mk]),pct(d.share[mk],1)],fmt(d.noHosp),D.primary?(d.pChecked?[fmt(d.pCount),d.pMin!=null?`${t("aPriS")}: ${fmt(d.pMin)} ${L==="el"?"λεπτά":"min"}`:""]:[t("aPriNo"),t("aPriNoS")]):null);
h+=`<div class="lead">${unranked?(L==="el"?"Το Άγιο Όρος δεν είναι Δήμος και μένει εκτός κατάταξης.":"Mount Athos is not a municipality and is left out of the ranking."):(d.isl?"":t("dRank")(rank,RK.length,x,tie,d.isl))}${d.priority?" "+t("dPrio")(prioLab(fam)):(d.isl?" "+t("dIsl"):"")} ${t("dNat")(nat,R?pct(R.share[mk],1):"n/a")}</div>`;h+=vacBlock(d,"h3");h+=propBlock(d,mk,"h3");
const mp=dosMap(inArea);h+=`<div class="fig"><img src="${mp.src}" alt=""><div class="leg">${t("dMap")}<br>${mp.leg}</div></div>`;h+=`<p><b>${t("dBands")}</b></p>`+dosBands(cells);
h+=`<h2>${t("d2")}</h2><table><tr>${t("ctbl")(x).map(z=>`<th>${z}</th>`).join("")}</tr>${d.topComm.map(c=>`<tr><td>${c[0]}</td><td>${fmt(c[1])}</td><td>${fmt(c[2])}</td><td>${pct(c[3],0)}</td></tr>`).join("")}</table>`;if(d.pChecked&&d.pNear&&d.pNear.length)h+=`<p><b>${t("dNearH")}</b></p><p class="small">${t("dNearL")}</p><table><tr>${t("dNearTbl").map(z=>`<th>${z}</th>`).join("")}</tr>${d.pNear.map(n=>`<tr><td>${n[0]}</td><td>${n[1]==="h"?t("kindH"):t("kindC")}</td><td>${fmt(n[2])}</td><td>${n[3]==null?"":fmt(n[3])}</td></tr>`).join("")}</table>`;
h+=`<h2>${t("d3")}</h2>`;if(D.plan&&!(d.units&&d.units.length)&&bestText(d))h+=`<p>${bestText(d)}</p><p class="small">${t("bestNote")}</p>`;else if(D.plan)h+=dosPlan(new Map(d.units.map(u=>[u[0],u[1]])));h+=dosWhatIf(inArea);
h+=`<h2>${t("d4")}</h2><table><tr><td>${t("dHz")[0]}</td><td>${d.burnt==null?"n/a":pcv(d.burnt)}</td></tr><tr><td>${t("dHz")[1]}</td><td>${fmt(d.flood)}</td></tr></table>`+dosDis(new Set([d.code]))+`<p class="small">${t("dHzN")}</p>`}
else{const R=D.regions.find(r=>r.name===SEL.region);const idx=new Set();D.dimoi.forEach((d,i)=>{if(d.region===SEL.region)idx.add(i)});inArea=c=>idx.has(c[6]);cells=D.cells.filter(inArea);const rank=[...D.regions].sort((p,q)=>(q.share[mk]||0)-(p.share[mk]||0)).findIndex(z=>z.name===R.name)+1;
h+=head(R.name,t("dSub")(`${t("aMun")}: ${fmt(R.munis)}`,`${t("aPrio")}: ${fmt(R.prio)}`));h+=`<h2>${t("d1")}</h2>`+kpis(fmt(R.elstat),fmt(R.vul),[fmt(R.count[mk]),pct(R.share[mk],1)],fmt(R.noHosp));
h+=`<div class="lead">${t("dRankR")(rank,D.regions.length,x)} ${t("dNat")(nat,pct(R.share[mk],1))}</div>`;const mp=dosMap(inArea);h+=`<div class="fig"><img src="${mp.src}" alt=""><div class="leg">${t("dMap")}<br>${mp.leg}</div></div>`;h+=`<p><b>${t("dBands")}</b></p>`+dosBands(cells);
const ml=D.dimoi.filter(d=>d.region===SEL.region).sort((p,q)=>(q.share[mk]||0)-(p.share[mk]||0));h+=`<h2>${t("d2")}</h2><table><tr>${[...t("dMunH").map((z,i)=>i===3?z+" "+x:z),...extraH()].map(z=>`<th>${z}</th>`).join("")}</tr>${ml.map(d=>`<tr><td>${d.name}</td><td>${fmt(d.elstat??d.pop)}</td><td>${fmt(d.vul)}</td><td>${fmt(d.count[mk])}</td><td>${pct(d.share[mk],0)}</td><td>${d.priority?t("yes"):(d.isl?(L==="el"?"νησί χωρίς οδική σύνδεση":"island, no road"):"")}</td>${extraC(d)}</tr>`).join("")}</table>`;
h+=`<h2>${t("d3")}</h2>`;if(D.plan){const per=new Map();ml.forEach(d=>d.units.forEach(u=>per.set(u[0],(per.get(u[0])||0)+u[1])));h+=dosPlan(per)}h+=dosWhatIf(inArea);if(D.disaster){h+=`<h2>${t("d4")}</h2>`+dosDis(new Set(ml.map(d=>d.code)))}}
h+=`<h2>${t("d5")}</h2><p>${t("dMeth")(D.checks.filter(c=>c.official>1000).length?pct(Math.max(...D.checks.filter(c=>c.official>1000).map(c=>Math.abs(c.diff))),2):"n/a")}</p><p class="small">${D.sources.map(z=>`${L==="el"&&z.nameEl?z.nameEl:z.name}${z.at?` (${String(z.at).slice(0,10)})`:""}`).join("; ")}.</p><p class="small">${t("dLic")}</p>`;
B.innerHTML=h;enWalk(B);const imgs=[...B.querySelectorAll("img")];Promise.all(imgs.map(i=>i.complete?1:new Promise(r=>{i.onload=r;i.onerror=r}))).then(()=>window.print())}
function applySel(){hashWrite();setView();if(WI)wiUI();if(D.disaster)dz();if(SEL.muni&&D.plan){const d=D.dimoi[muniIdx.get(SEL.muni)];const k=document.getElementById("kSel");const need=PM==="h"?Math.max(0,...d.units.map(x=>x[0])):0;if(need>+k.value)k.value=need}area();findText();drawMap();bars();planUI()}
let WI=null,WIP=[],WIT=45;const WIH={};
const WIB=[[1,500],[500,1000],[1000,2500],[2500,5000],[5000,10000],[10000,1e12]];
async function wiLoad(){const sec=document.getElementById("secWhat");if(!D.whatif||!D.road.used){sec.style.display="none";return}try{const r=await fetch(D.whatif.file);if(!r.ok)throw new Error(String(r.status));let b=await r.arrayBuffer();const z=new Uint8Array(b,0,2);if(z[0]===31&&z[1]===139)b=await new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();const h=new Uint32Array(b,0,4);const nC=h[0],nP=h[1],nX=h[2];let o=16;const cand=new Uint32Array(b,o,nC);o+=4*nC;const off=new Uint32Array(b,o,nC+1);o+=4*(nC+1);const cell=new Uint16Array(b,o,nP);o+=2*nP;const mn=new Uint8Array(b,o,nP);o+=nP;const bey=new Uint8Array(b,o,nX);WI={cand,off,cell,mn,bey,thr:D.whatif.thr};wiUI();if(SEL.muni)area()}catch(e){document.getElementById("wiMsg").textContent=t("wiFail")}}
function wiBit(){const k=WI.thr.indexOf(WIT);return k<0?0:1<<k}
function wiBey(c,bit){if(WIM==="h")return WI.bey[c]&bit;const p=D.cells[c][8];return p===-1||p>WIT}function wiCover(k,taken,out){const bit=wiBit();let g=0;for(let p=WI.off[k];p<WI.off[k+1];p++){if(WI.mn[p]>WIT)continue;const c=WI.cell[p];if(!wiBey(c,bit))continue;if(taken&&taken.has(c))continue;if(out)out.add(c);g+=D.cells[c][5]}return g}
function wiHeat(){const key=WIM+WIT;if(!WIH[key]){const a=new Float64Array(WI.cand.length);for(let k=0;k<a.length;k++)a[k]=wiCover(k,null,null);WIH[key]=a}return WIH[key]}
function wiTaken(){const s=new Set();WIP.forEach(k=>wiCover(k,s,s));return s}
function wiBeyondTotal(){const bit=wiBit();let n=0;D.cells.forEach((c,i)=>{if(wiBey(i,bit))n+=c[5]});return n}
function wiNear(fx,fy){let best=-1,bd=1e9;for(let k=0;k<WI.cand.length;k++){const c=D.cells[WI.cand[k]];const d=(c[0]+.5-fx)**2+(c[1]+.5-fy)**2;if(d<bd){bd=d;best=k}}return bd<=16?best:-1}
function wiUI(){if(!WI)return;modeOpts("wiMode",!!(D.primary&&D.primary.accepted&&D.primary.accepted.length),WIM);const sel=document.getElementById("wiThr");if(!sel.options.length){sel.innerHTML=WI.thr.map(x=>`<option value="${x}">${x} ${L==="el"?"λεπτά":"minutes"}</option>`).join("");sel.value=String(WIT)}
const x=lab(WIT+"min");const taken=new Set();const gains=WIP.map(k=>{const alone=wiCover(k,null,null);const more=wiCover(k,taken,taken);return [alone,more]});const total=gains.reduce((a,g)=>a+g[1],0);
const by=new Map();taken.forEach(c=>{const d=D.cells[c][6];by.set(d,(by.get(d)||0)+D.cells[c][5])});
let t2=[t("wiT2"),fmt(by.size),""];if(SEL.muni){const di=muniIdx.get(SEL.muni);t2=[t("wiT2m"),fmt(by.get(di)||0),D.dimoi[di].name]}else if(SEL.region){let n=0;by.forEach((v,d)=>{if(D.dimoi[d]&&D.dimoi[d].region===SEL.region)n+=v});t2=[t("wiT2r"),fmt(n),SEL.region]}
document.getElementById("wiTiles").innerHTML=[[t("wiT1")(x),fmt(total),t("wiT1s")(wiBeyondTotal())],t2,[t("wiT3"),`${WIP.length} / 5`,""]].map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]||""}</div></div>`).join("");
let h="";if(WIP.length){const hd=t("wiTbl")(x);h+=`<table class="num" id="wiTable"><tr>${hd.map(z=>`<th>${z}</th>`).join("")}</tr>${WIP.map((k,i)=>{const c=D.cells[WI.cand[k]];const dm=D.dimoi[c[6]];return `<tr><td>${i+1}</td><td>${D.communities[c[7]]}</td><td>${dm?dm.name:""}</td><td>${fmt(gains[i][0])}</td><td>${fmt(gains[i][1])}</td><td><button type="button" data-i="${i}" aria-label="remove">×</button></td></tr>`}).join("")}</table>`;
const top=[...by.entries()].sort((a,b)=>b[1]-a[1]).slice(0,10);h+=`<h3 class="h3">${t("wiMun")(x)}</h3><table class="num"><tr>${t("wiMunTbl")(x).map(z=>`<th>${z}</th>`).join("")}</tr>${top.map(([d,v])=>`<tr><td>${D.dimoi[d]?D.dimoi[d].name:""}</td><td>${D.dimoi[d]?D.dimoi[d].region:""}</td><td>${fmt(v)}</td></tr>`).join("")}</table>`}
const L2=document.getElementById("wiList");L2.innerHTML=h;L2.querySelectorAll("button[data-i]").forEach(b=>b.addEventListener("click",()=>{WIP.splice(+b.dataset.i,1);wiUI()}));
document.getElementById("wiMsg").textContent=WIP.length?"":t("wiStart");wiDraw(taken)}
function wiDraw(taken){wiCanvas(taken);WIO.taken=taken;gxRun("wi",WIO,()=>{})}
function wiCanvas(taken){const VIEW=VIEWR;const cv=document.getElementById("wcv");const w=document.getElementById("wmap").clientWidth;const s=w/VIEW.w;const h=Math.ceil(VIEW.h*s);const r=window.devicePixelRatio||1;cv.width=w*r;cv.height=h*r;cv.style.height=h+"px";const g=cv.getContext("2d");g.scale(r,r);g.fillStyle=css("--surface-1");g.fillRect(0,0,w,h);const none=css("--none"),blue=css("--s1"),orange=css("--s2");const sz=Math.max(s,1.2);const bit=wiBit();
const dim=SEL.region;const m0=SEL.muni;SEL.muni="";const sel=D.cells.map(inSel);SEL.muni=m0;
D.cells.forEach((c,i)=>{g.globalAlpha=(dim&&!sel[i])||(WIM==="p"&&c[8]===-2)?.25:1;g.fillStyle=taken.has(i)?blue:(wiBey(i,bit)&&c[5]>0?orange:none);g.fillRect((c[0]-VIEW.x0)*s,(c[1]-VIEW.y0)*s,sz,sz)});g.globalAlpha=1;
const heat=document.getElementById("wiHeat").checked;let leg=`<span><i class="sq" style="background:${blue}"></i>${t("wiLegNew")}</span><span><i class="sq" style="background:${orange}"></i>${t("wiLegFar")}</span><span><i class="sq" style="background:${none}"></i>${t("wiLegOk")}</span>`;
if(heat){const a=wiHeat();g.globalAlpha=.8;for(let k=0;k<a.length;k++){if(a[k]<1)continue;let b=0;while(b<WIB.length-1&&a[k]>=WIB[b][1])b++;const c=D.cells[WI.cand[k]];g.fillStyle=css("--q"+(b+1));g.fillRect((c[0]-2-VIEW.x0)*s,(c[1]-2-VIEW.y0)*s,Math.max(5*s,2),Math.max(5*s,2))}g.globalAlpha=1;leg+=`<span>${t("wiLegHeat")}:</span>`+WIB.map((x,i)=>`<span><i class="sq" style="background:${css("--q"+(i+1))}"></i>${i===WIB.length-1?fmt(x[0])+"+":fmt(x[0])+(L==="el"?" έως ":" to ")+fmt(x[1]-1)}</span>`).join("")}
g.lineWidth=2;g.strokeStyle=css("--text-primary");g.font="600 11px system-ui,sans-serif";WIP.forEach((k,i)=>{const c=D.cells[WI.cand[k]];const cx=(c[0]+.5-VIEW.x0)*s,cy=(c[1]+.5-VIEW.y0)*s;g.fillStyle=css("--surface-1");g.beginPath();g.arc(cx,cy,8,0,Math.PI*2);g.fill();g.stroke();g.fillStyle=css("--text-primary");g.textAlign="center";g.fillText(String(i+1),cx,cy+4)});g.textAlign="start";cv._s=s;
document.getElementById("wiLegend").innerHTML=leg}
function wiPos(ev){const VIEW=VIEWR;const cv=document.getElementById("wcv");const r=cv.getBoundingClientRect();const s=cv._s;return [VIEW.x0+(ev.clientX-r.left)/s,VIEW.y0+(ev.clientY-r.top)/s,s]}
function wiHit(fx,fy,s){for(let i=0;i<WIP.length;i++){const c=D.cells[WI.cand[WIP[i]]];if(Math.hypot(c[0]+.5-fx,c[1]+.5-fy)*s<11)return i}return -1}
function wiHover(ev){if(!WI)return;const [fx,fy,s]=wiPos(ev);const box=document.getElementById("wmapTip");const hit=wiHit(fx,fy,s);if(hit>=0){const c=D.cells[WI.cand[WIP[hit]]];tip(box,"p"+hit,`<b>${t("unitC")} ${hit+1}: ${D.communities[c[7]]}</b>`+row(t("muni"),D.dimoi[c[6]]?D.dimoi[c[6]].name:"")+`<div class="row"><span>${t("wiRemove")}</span><span></span></div>`,ev);return}
const k=wiNear(fx,fy);if(k<0){tip(box,"none",t("wiNone"),ev);return}const c=D.cells[WI.cand[k]];const x=lab(WIT+"min");const alone=wiHeat()[k];const more=WIP.length?wiCover(k,wiTaken(),null):alone;tip(box,"k"+k+"_"+WIP.join(","),`<b>${t("wiHere")}: ${D.communities[c[7]]}</b>`+row(t("muni"),D.dimoi[c[6]]?D.dimoi[c[6]].name:"")+row(t("wiAlone")+` (${L==="el"?"έως":"up to"} ${x})`,fmt(alone))+(WIP.length?row(t("wiMore"),fmt(more)):"")+`<div class="row"><span>${WIP.length>=5?t("wiMax"):t("wiClick")}</span><span></span></div>`,ev)}
function wiClick(ev){if(!WI)return;const [fx,fy,s]=wiPos(ev);const hit=wiHit(fx,fy,s);hide(document.getElementById("wmapTip"));if(hit>=0){WIP.splice(hit,1);wiUI();return}const k=wiNear(fx,fy);if(k<0||WIP.length>=5||WIP.includes(k))return;if(!WIP.length)document.getElementById("wiHeat").checked=false;WIP.push(k);wiUI()}
function careUI(){const C=D.care;const sec=document.getElementById("secCare");if(!sec)return;if(!C){sec.style.display="none";return}sec.style.display="";document.getElementById("careTiles").innerHTML=[[t("careT1"),fmt(C.placed),t("careT1s")(C.listed,C.elstat)],...(C.mListed?[[t("careTm"),fmt(C.mPlaced),t("careTms")(C.mListed,C.mElstat)]]:[]),[t("careT2")(C.minutes),fmt(C.underserved),t("careT2s")],[t("careT3"),`${fmt(C.hosp)} · ${fmt(C.hc)} · ${fmt(C.placed+(C.mPlaced||0))}`,t("careT3s")]].map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]||""}</div></div>`).join("");document.getElementById("careTable").innerHTML=`<table class="num"><tr>${t("careTbl").map(z=>`<th>${z}</th>`).join("")}</tr>${C.coverage.map(r=>`<tr><td style="text-align:left">${r.kind==="Π.Π.Ι."?t("kPpi"):t("kPi")}</td><td style="text-align:left">${r.ype}${L==="el"?"η ΥΠΕ":""}</td><td>${fmt(r.listed)}</td><td>${fmt(r.placed)}</td><td>${pct(r.share)}</td></tr>`).join("")}</table>`}
function prUI(){const P=D.primary;const sec=document.getElementById("secPri");if(!P){sec.style.display="none";return}sec.style.display="";const x=lab(P.minutes+"min");const used=P.check.filter(r=>r.accepted).length;
document.getElementById("prTiles").innerHTML=[[t("prT1"),fmt(P.found),`${fmt(P.used)} ${L==="el"?"χρησιμοποιούνται":"used"}`],[t("prT2"),`${used} / ${P.check.length}`,""],[t("prT3")(x),fmt(P.underserved),t("prT3s")]].map(i=>`<div class="tile"><div class="label">${i[0]}</div><div class="value">${i[1]}</div><div class="sub">${i[2]||""}</div></div>`).join("");
document.getElementById("prTable").innerHTML=`<table class="num"><tr>${t("prTbl").map(z=>`<th>${z}</th>`).join("")}</tr>${P.check.map(r=>`<tr><td>${L==="el"?r.region_el:r.region}</td><td style="text-align:left">${t("prSrc")[(P.official||[]).includes(r.nuts2)?0:1]}</td><td>${fmt(r.elstat_2024)}</td><td>${fmt(r.found_on_map)}</td><td>${r.difference>0?"+":""}${fmt(r.difference)}</td><td>±${fmt(r.allowed)}</td><td>${r.accepted?t("yes"):t("no")}</td></tr>`).join("")}</table>`}
function sources(){document.getElementById("sources").innerHTML=D.sources.map(s=>`<li>${L==="el"&&s.nameEl?s.nameEl:s.name}. <a href="${s.url}">${s.url.replace(/^https?:\/\//,"").slice(0,80)}</a>${s.at?` (${s.at.slice(0,10)})`:""}</li>`).join("")}
const LAEAF=(()=>{const a=6378137,e2=.0066943800229,e=Math.sqrt(e2),r=Math.PI/180,p0=52*r,l0=10*r;const q=s=>(1-e2)*(s/(1-e2*s*s)-Math.log((1-e*s)/(1+e*s))/(2*e));const qp=q(1),b1=Math.asin(q(Math.sin(p0))/qp),Rq=a*Math.sqrt(qp/2),Dd=a*Math.cos(p0)/Math.sqrt(1-e2*Math.sin(p0)**2)/(Rq*Math.cos(b1));return(lon,lat)=>{const b=Math.asin(q(Math.sin(lat*r))/qp);const dl=lon*r-l0;const B=Rq*Math.sqrt(2/(1+Math.sin(b1)*Math.sin(b)+Math.cos(b1)*Math.cos(b)*Math.cos(dl)));return[4321000+B*Dd*Math.cos(b)*Math.sin(dl),3210000+(B/Dd)*(Math.cos(b1)*Math.sin(b)-Math.sin(b1)*Math.cos(b)*Math.cos(dl))]}})();
function llCell(lng,lat){const G=D.geo;const p=LAEAF(lng,lat);return[(p[0]-G.x0)/G.m+.5,(G.y0-p[1])/G.m+.5]}
const GX={};const EMPTYFC={type:"FeatureCollection",features:[]};
function gLabels(m){const st=m.getStyle();const sym=st.layers.find(l=>l.type==="symbol"&&l.layout&&l.layout["text-font"]);GM.font=sym?sym.layout["text-font"]:(GM.font||["Noto Sans Regular"]);st.layers.forEach(l=>{if(l.type==="symbol"&&l.layout&&l.layout["text-field"]&&l.source)m.setLayoutProperty(l.id,"text-field",L==="el"?["coalesce",["get","name:el"],["get","name"]]:["coalesce",["get","name:en"],["get","name_en"],["get","name:latin"],["get","name"]])});return sym?sym.id:undefined}
function gOutlines(m,first){if(!D.bounds)return;const tp=css("--text-primary"),ts=css("--text-secondary");m.addSource("bounds",{type:"geojson",data:"boundaries.json"});m.addLayer({id:"dimoi",type:"line",source:"bounds",filter:["==",["get","k"],0],minzoom:6.2,paint:{"line-color":ts,"line-width":["interpolate",["linear"],["zoom"],6.2,.4,10,1.3],"line-opacity":.7}},first);m.addLayer({id:"regions",type:"line",source:"bounds",filter:["==",["get","k"],1],paint:{"line-color":tp,"line-width":["interpolate",["linear"],["zoom"],5,.7,10,2.2],"line-opacity":.75}},first);m.addLayer({id:"dimos-sel",type:"line",source:"bounds",filter:["==",["get","d"],-1],paint:{"line-color":tp,"line-width":3}})}
function gBoundsOf(test){const P=cellPolys();let a=180,b=90,c2=-180,d2=-90,n=0;D.cells.forEach((c,i)=>{if(!test(c,i))return;n++;P[i].forEach(p=>{a=Math.min(a,p[0]);b=Math.min(b,p[1]);c2=Math.max(c2,p[0]);d2=Math.max(d2,p[1])})});return n?[[a,b],[c2,d2]]:gBoundsAll()}
function gBoundsRegion(){return SEL.region?gBoundsOf(c=>{const d=D.dimoi[c[6]];return d&&d.region===SEL.region}):gBoundsAll()}
function gxPoly(c,i,props){return{type:"Feature",id:i,properties:props,geometry:{type:"Polygon",coordinates:[cellPolys()[i]]}}}
function gxCellFC(list){return{type:"FeatureCollection",features:list.map(x=>gxPoly(D.cells[x[0]],x[0],x[1]))}}
function gxPtFC(fc){return{type:"FeatureCollection",features:fc.features.map(f=>({type:"Feature",id:f.id,properties:f.properties,geometry:{type:"Point",coordinates:cellLL(D.cells[f.id])}}))}}
function gxAddCells(m,id,first,colour,opacity){m.addSource(id,{type:"geojson",data:EMPTYFC});m.addSource(id+"p",{type:"geojson",data:EMPTYFC});m.addLayer({id:id+"-p",type:"circle",source:id+"p",maxzoom:8,paint:{"circle-color":colour,"circle-opacity":opacity,"circle-radius":["interpolate",["linear"],["zoom"],4.5,1.1,6,1.7,8,3.4],"circle-stroke-width":0}},first);m.addLayer({id:id+"-f",type:"fill",source:id,minzoom:7.6,paint:{"fill-color":colour,"fill-opacity":opacity,"fill-antialias":false}},first);m.addLayer({id:id+"-h",type:"line",source:id,filter:["==",["id"],-1],paint:{"line-color":css("--text-primary"),"line-width":2}},first)}
function gxSetCells(m,id,fc){m.getSource(id).setData(fc);m.getSource(id+"p").setData(gxPtFC(fc))}
function gxNumbers(m,id,fill){const tp=css("--text-primary"),s1=css("--surface-1");m.addSource(id,{type:"geojson",data:EMPTYFC});m.addSource(id+"t",{type:"geojson",data:EMPTYFC});m.addLayer({id:id,type:"circle",source:id,paint:{"circle-radius":["interpolate",["linear"],["zoom"],5,9,10,13],"circle-color":fill||s1,"circle-stroke-color":tp,"circle-stroke-width":2}});m.addLayer({id:id+"-n",type:"symbol",source:id+"t",layout:{"text-field":["get","n"],"text-font":GM.font||["Noto Sans Regular"],"text-size":12,"text-allow-overlap":true,"text-ignore-placement":true},paint:{"text-color":tp}})}
function gxNumFC(list){return{type:"FeatureCollection",features:list.map(x=>({type:"Feature",id:x[0],properties:{n:String(x[1]),u:x[1]},geometry:{type:"Point",coordinates:x[2]}}))}}
function gxQuery(m,e,ids,px){const p=px||3;return m.queryRenderedFeatures([[e.point.x-p,e.point.y-p],[e.point.x+p,e.point.y+p]],{layers:ids.filter(x=>m.getLayer(x))})}
function gxMap(id,o){let s=GX[id];const box=document.getElementById(o.box);const dk=isDark();if(s&&(dk!==s.dark||L!==s.lang)){s.m.remove();delete GX[id];s=null}box.classList.add("gl-on");if(s){if(s.ready)gxUpdate(s);return s}
s={dark:dk,lang:L,ready:false,fb:false,key:null,o};GX[id]=s;const m=new maplibregl.Map({container:o.gl,style:gStyle(),bounds:o.bounds(),fitBoundsOptions:{padding:24},cooperativeGestures:true,attributionControl:{compact:true},locale:gLocale(),minZoom:4.5,maxZoom:14,dragRotate:false,pitchWithRotate:false,touchPitch:false,renderWorldCopies:false});s.m=m;m.touchZoomRotate.disableRotation();m.addControl(new maplibregl.NavigationControl({showCompass:false}),"top-right");m.addControl(new maplibregl.FullscreenControl({container:box}),"top-right");
m.on("style.load",()=>gxLayers(s));m.on("error",e=>{if(e&&e.error)console.warn("map:",e.error.message||e.error);if(GX[id]===s&&!s.ready&&!s.fb&&!m.isStyleLoaded()){s.fb=true;m.setStyle(gPlain())}});const t0=setTimeout(()=>{if(GX[id]===s&&!s.ready&&!s.fb){s.fb=true;m.setStyle(gPlain())}},9000);m.once("style.load",()=>clearTimeout(t0));
const tb=document.getElementById(o.tip);let hl=-2;const clear=()=>{if(hl!==-2&&s.o.cells&&m.getLayer(s.o.cells+"-h"))m.setFilter(s.o.cells+"-h",["==",["id"],-1]);hl=-2};m.on("mousemove",e=>{if(!s.ready)return;const r=o.hover(m,e);if(!r){hide(tb);clear();m.getCanvas().style.cursor="";return}tip(tb,r[0],r[1],e.originalEvent);m.getCanvas().style.cursor=r[2]||"crosshair";const h=r[3]===undefined?-1:r[3];if(h!==hl&&s.o.cells&&m.getLayer(s.o.cells+"-h")){m.setFilter(s.o.cells+"-h",["==",["id"],h]);hl=h}});m.on("mouseout",()=>{hide(tb);clear()});m.on("movestart",()=>hide(tb));if(o.click)m.on("click",e=>{if(s.ready){hide(tb);o.click(m,e)}});return s}
function gxLayers(s){const m=s.m;const first=gLabels(m);gOutlines(m,first);s.o.layers(m,first);s.ready=true;s.key=null;gxUpdate(s)}
function gxUpdate(s){const m=s.m;s.o.update(m);if(m.getLayer("dimos-sel"))m.setFilter("dimos-sel",["==",["get","d"],SEL.muni?(muniIdx.get(SEL.muni)??-1):-1]);const key=s.o.key();if(key!==s.key){const f=s.key===null;s.key=key;m.fitBounds(s.o.bounds(),{padding:30,maxZoom:10.5,duration:f?0:700})}}
function gxRun(id,o,fallback){if(!gOK())return fallback();try{gxMap(id,o)}catch(x){console.warn(x);GM.failed=true;Object.keys(GX).forEach(k=>{try{GX[k].m.remove()}catch(y){}delete GX[k]});document.querySelectorAll(".gl-on").forEach(n=>n.classList.remove("gl-on"));fallback()}}
const PLANO={box:"pmap",gl:"pgl",tip:"pmapTip",cells:"pc",bounds:gBoundsRegion,key:()=>SEL.region+"|"+PM,
layers:(m,first)=>{gxAddCells(m,"pc",first,["case",["<",["get","a"],-1],css("--none"),["all",[">",["get","a"],0],["<=",["get","a"],["literal",0]]],css("--s1"),css("--s2")],["get","o"]);gxNumbers(m,"pu");PLANO.sig=null},
paintK:(m,k)=>{const col=["case",["<",["get","a"],-1],css("--none"),["all",[">",["get","a"],0],["<=",["get","a"],k]],css("--s1"),css("--s2")];m.setPaintProperty("pc-f","fill-color",col);m.setPaintProperty("pc-p","circle-color",col);m.setFilter("pu",["<=",["get","u"],k]);m.setFilter("pu-n",["<=",["get","u"],k])},
update:m=>{const P=PL();const k=+document.getElementById("kSel").value;const sig=PM+"|"+SEL.region+"|"+L;if(PLANO.sig!==sig){PLANO.sig=sig;const as=pAssign();const dim=SEL.region;gxSetCells(m,"pc",gxCellFC(D.cells.map((c,i)=>{const a=as.get(i);const d=D.dimoi[c[6]];const out=(dim&&!(d&&d.region===dim))||(PM==="p"&&c[8]===-2);return[i,{a:a===undefined?-2:a,o:out?.12:.8}]})));const pfc=gxNumFC(P.units.map(u=>[u.u,u.u,cellLL([u.ix,u.iy])]));m.getSource("pu").setData(pfc);m.getSource("put").setData(pfc)}PLANO.paintK(m,k)},
hover:(m,e)=>{const P=PL();const k=+document.getElementById("kSel").value;const fs=gxQuery(m,e,["pu","pc-f","pc-p"]);const uf=fs.find(f=>f.layer.id==="pu");if(uf){const bu=P.units.find(u=>u.u===uf.properties.u);if(bu)return["u"+bu.u,`<b>${t("unitC")} ${bu.u}: ${bu.community}</b>`+row(t("muni"),bu.muni)+row(t("reachedC"),fmt(bu.people))+row(t("ptbl")[5],fmt(bu.over65))+row(t("ptbl")[6],fmt(bu.under15)),"default"]}const cf=fs.find(f=>f.layer.id!=="pu");if(!cf)return null;const i=cf.id;const c=D.cells[i];const a=pAssign().get(i);const st=PM==="p"&&c[8]===-2?t("priNot"):a===undefined?already(P.minutes):(a>0&&a<=k?`${t("reachedC")} (${t("unitC").toLowerCase()} ${a})`:t("leftC"));return["c"+i+"_"+k,`<b>${D.communities[c[7]]}</b>`+row(t("muni"),(D.dimoi[c[6]]||{}).name||"")+row(PM==="p"?t("priC"):t("mins"),PM==="p"?(c[8]===-2?"":c[8]<0?t("sea"):fmt(c[8])):(c[2]<0?t("sea"):fmt(c[2])))+row(t("vul"),fmt(c[5]))+row("",st),"crosshair",i]}};
const WIO={box:"wmap",gl:"wgl",tip:"wmapTip",cells:"wc",bounds:gBoundsRegion,key:()=>SEL.region,
layers:(m,first)=>{gxAddCells(m,"wc",first,["get","c"],["get","o"]);m.addSource("wh",{type:"geojson",data:EMPTYFC});m.addLayer({id:"wh",type:"fill",source:"wh",paint:{"fill-color":["get","c"],"fill-opacity":.55,"fill-antialias":false}},first);gxNumbers(m,"wp");WIO.hsig=null},
update:m=>{const taken=WIO.taken||new Set();const bit=wiBit();const dim=SEL.region;const none=css("--none"),blue=css("--s1"),orange=css("--s2");gxSetCells(m,"wc",gxCellFC(D.cells.map((c,i)=>{const d=D.dimoi[c[6]];const out=(dim&&!(d&&d.region===dim))||(WIM==="p"&&c[8]===-2);return[i,{c:taken.has(i)?blue:(wiBey(i,bit)&&c[5]>0?orange:none),o:out?.15:.8}]})));const heat=document.getElementById("wiHeat").checked;const hs=heat?WIM+"|"+WIT+"|"+(isDark()?1:0):"off";if(WIO.hsig!==hs){WIO.hsig=hs;let fc=EMPTYFC;if(heat){const a=wiHeat();const G=D.geo;const P=(i,j)=>{const z=LAEA(G.x0+i*G.m-G.m/2,G.y0-j*G.m+G.m/2);return[Math.round(z[0]*1e5)/1e5,Math.round(z[1]*1e5)/1e5]};const f=[];for(let k=0;k<a.length;k++){if(a[k]<1)continue;let b=0;while(b<WIB.length-1&&a[k]>=WIB[b][1])b++;const c=D.cells[WI.cand[k]];const x0=c[0]-2,y0=c[1]-2;const p=P(x0,y0);f.push({type:"Feature",id:k,properties:{c:css("--q"+(b+1))},geometry:{type:"Polygon",coordinates:[[p,P(x0+5,y0),P(x0+5,y0+5),P(x0,y0+5),p]]}})}fc={type:"FeatureCollection",features:f}}m.getSource("wh").setData(fc)}const wfc=gxNumFC(WIP.map((k,i)=>[i+1,i+1,cellLL(D.cells[WI.cand[k]])]));m.getSource("wp").setData(wfc);m.getSource("wpt").setData(wfc)},
hover:(m,e)=>{if(!WI)return null;const pf=gxQuery(m,e,["wp"],12)[0];if(pf){const hit=pf.id-1;const c=D.cells[WI.cand[WIP[hit]]];return["p"+hit,`<b>${t("unitC")} ${hit+1}: ${D.communities[c[7]]}</b>`+row(t("muni"),D.dimoi[c[6]]?D.dimoi[c[6]].name:"")+`<div class="row"><span>${t("wiRemove")}</span><span></span></div>`,"pointer"]}const [fx,fy]=llCell(e.lngLat.lng,e.lngLat.lat);const k=wiNear(fx,fy);if(k<0)return["none",t("wiNone"),"default"];const c=D.cells[WI.cand[k]];const x=lab(WIT+"min");const alone=wiHeat()[k];const more=WIP.length?wiCover(k,wiTaken(),null):alone;return["k"+k+"_"+WIP.join(","),`<b>${t("wiHere")}: ${D.communities[c[7]]}</b>`+row(t("muni"),D.dimoi[c[6]]?D.dimoi[c[6]].name:"")+row(t("wiAlone")+` (${L==="el"?"έως":"up to"} ${x})`,fmt(alone))+(WIP.length?row(t("wiMore"),fmt(more)):"")+`<div class="row"><span>${WIP.length>=5?t("wiMax"):t("wiClick")}</span><span></span></div>`,"crosshair",WI.cand[k]]},
click:(m,e)=>{if(!WI)return;const pf=gxQuery(m,e,["wp"],12)[0];if(pf){WIP.splice(pf.id-1,1);wiUI();return}const [fx,fy]=llCell(e.lngLat.lng,e.lngLat.lat);const k=wiNear(fx,fy);if(k<0||WIP.length>=5||WIP.includes(k))return;if(!WIP.length)document.getElementById("wiHeat").checked=false;WIP.push(k);wiUI()}};
const DZO={box:"dmap",gl:"dgl",tip:"dmapTip",cells:"dc",bounds:()=>{const S=D.disaster;const s=S.scenarios[DZ];const hit=s.cells.filter(r=>dzStatus(r,S.minutes,S.delay)>0);const set=new Set((hit.length?hit:s.cells).map(r=>r[0]));const b=gBoundsOf((c,i)=>set.has(i));const dx=(b[1][0]-b[0][0])*.25,dy=(b[1][1]-b[0][1])*.25;return[[b[0][0]-dx,b[0][1]-dy],[b[1][0]+dx,b[1][1]+dy]]},key:()=>String(DZ),
layers:(m,first)=>{gxAddCells(m,"dc",first,["get","c"],["get","o"])},
update:m=>{const S=D.disaster;const s=S.scenarios[DZ];const col=[css("--none"),s.kind==="fire"?css("--s2"):css("--q2"),s.kind==="fire"?css("--q2"):css("--s2"),css("--q6")];const dim=SEL.region;DZO.row=new Map();gxSetCells(m,"dc",gxCellFC(s.cells.map((r,k)=>{DZO.row.set(r[0],k);const c=D.cells[r[0]];const d=D.dimoi[c[6]];const st=dzStatus(r,S.minutes,S.delay);return[r[0],{c:col[st],o:dim&&d&&d.region!==dim?.2:(st?.85:.45)}]})))},
hover:(m,e)=>{const S=D.disaster;const s=S.scenarios[DZ];const f=gxQuery(m,e,["dc-f","dc-p"])[0];if(!f)return null;const k=DZO.row.get(f.id);if(k===undefined)return null;const r=s.cells[k];const c=D.cells[r[0]];const d=D.dimoi[c[6]];const mm=v=>v==null?t("dzNoRoad"):fmt(v)+(L==="el"?" λεπτά":" min");return["d"+k+"_"+DZ,`<b>${D.communities[c[7]]}</b>`+row(t("muni"),d?d.name:"")+row(t("vul"),fmt(c[5]))+row(t("dzBefore"),mm(r[1]))+row(dzK(s,"dzAfter","dzAfterF"),r[3]>=50?dzK(s,"dzWater","dzFire"):mm(r[2]))+(r[3]>0?row(dzK(s,"dzShareW","dzShareF"),r[3]+" %"):""),"crosshair",r[0]]}};
function nrm(s){return String(s||"").normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase().replace(/ς/g,"σ").replace(/\s+/g," ").trim()}
const GRL={α:"a",β:"v",γ:"g",δ:"d",ε:"e",ζ:"z",η:"i",θ:"th",ι:"i",κ:"k",λ:"l",μ:"m",ν:"n",ξ:"x",ο:"o",π:"p",ρ:"r",σ:"s",τ:"t",υ:"y",φ:"f",χ:"ch",ψ:"ps",ω:"o"};
const REG_EN={"Περιφέρεια Ανατολικής Μακεδονίας και Θράκης":"Region of Eastern Macedonia and Thrace","Περιφέρεια Κεντρικής Μακεδονίας":"Region of Central Macedonia","Περιφέρεια Δυτικής Μακεδονίας":"Region of Western Macedonia","Περιφέρεια Ηπείρου":"Region of Epirus","Περιφέρεια Θεσσαλίας":"Region of Thessaly","Περιφέρεια Ιονίων Νήσων":"Region of the Ionian Islands","Περιφέρεια Δυτικής Ελλάδας":"Region of Western Greece","Περιφέρεια Στερεάς Ελλάδας":"Region of Central Greece","Περιφέρεια Αττικής":"Region of Attica","Περιφέρεια Πελοποννήσου":"Region of the Peloponnese","Περιφέρεια Βορείου Αιγαίου":"Region of the North Aegean","Περιφέρεια Νοτίου Αιγαίου":"Region of the South Aegean","Περιφέρεια Κρήτης":"Region of Crete","Άγιο Όρος (Αυτοδιοίκητο)":"Mount Athos (self-governing)"};
const PHR_EN=[[/Πολυδύναμο Περιφερειακό Ιατρείο(?=\s+[Α-ΩΆ-Ώ])/g,"Multi-purpose Regional Surgery of"],[/Περιφερειακό Ιατρείο(?=\s+[Α-ΩΆ-Ώ])/g,"Regional Surgery of"],[/Κέντρο Υγείας(?=\s+[Α-ΩΆ-Ώ0-9])/g,"Health Centre of"],[/Πολυδύναμο Περιφερειακό Ιατρείο/g,"Multi-purpose Regional Surgery"],[/Περιφερειακό Ιατρείο/g,"Regional Surgery"],[/Κέντρο Υγείας/g,"Health Centre"],[/Π\.Π\.Ι\.\s*/g,"Multi-purpose Regional Surgery of "],[/Π\.Ι\.\s*/g,"Regional Surgery of "],[/Περιφερειακή Ενότητα\s+/g,"Regional Unit of "],[/(^|[\s(])(Δήμος|ΔΗΜΟΣ)\s+/g,"$1Municipality of "],[/(^|[\s(])Κοινότητα\s+/g,"$1Community of "],[/ΓΕΝΙΚΟ ΝΟΣΟΚΟΜΕΙΟ|ΓΕΝ\. ΝΟΣΟΚ\.|ΓΕΝΙΚΟ ΝΟΣΟΚ\.|Γενικό Νοσοκομείο/g,"General Hospital"],[/\bΚ\.Υ\./g,"Health Centre"]];
const TR1={α:"a",β:"v",γ:"g",δ:"d",ε:"e",ζ:"z",η:"i",θ:"th",ι:"i",κ:"k",λ:"l",μ:"m",ν:"n",ξ:"x",ο:"o",π:"p",ρ:"r",σ:"s",ς:"s",τ:"t",υ:"y",φ:"f",χ:"ch",ψ:"ps",ω:"o",ϊ:"i",ϋ:"y"};
function elot(w){const up=w.length>1&&w===w.toUpperCase();const s=w.normalize("NFD").replace(/́/g,"").normalize("NFC").toLowerCase();let o="";for(let i=0;i<s.length;i++){const c=s[i],n=s[i+1]||"",n2=s[i+2]||"";if(c==="γ"&&"γκξχ".includes(n)&&n){o+=n==="γ"?"ng":n==="κ"?"gk":n==="ξ"?"nx":"nch";i++;continue}if(c==="ο"&&n==="υ"){o+="ou";i++;continue}if("αεη".includes(c)&&n==="υ"){o+=TR1[c]+(n2&&"αεηιοωυβγδζλμνρ".includes(n2)?"v":"f");i++;continue}if(c==="μ"&&n==="π"){o+=i===0?"b":"mp";i++;continue}o+=TR1[c]??c}if(up)return o.toUpperCase();return w[0]===w[0].toUpperCase()&&w[0]!==w[0].toLowerCase()?o.charAt(0).toUpperCase()+o.slice(1):o}
function toEn(x){if(L!=="en"||x==null)return x;let s=String(x);if(!/[Ͱ-Ͽἀ-῿]/.test(s))return s;Object.keys(REG_EN).forEach(k=>{if(s.includes(k))s=s.split(k).join(REG_EN[k])});PHR_EN.forEach(([r,v])=>{s=s.replace(r,v)});s=s.replace(/\b(in|of|at|to|for|from|by|with)\s+(Municipality of|Multi-purpose Regional Surgery of|Regional Surgery of|Health Centre of|Region of|Regional Unit of|Community of)/g,"$1 the $2");return s.replace(/\S+/g,w=>/\d/.test(w)&&/[Ͱ-Ͽ]/.test(w)?w:w.replace(/[Ͱ-Ͽἀ-῿]+/g,elot))}
function enWalk(root){if(L!=="en"||!root)return;const tw=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,{acceptNode:n=>n.parentNode&&/^(SCRIPT|STYLE|TEXTAREA)$/.test(n.parentNode.nodeName)?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT});const a=[];while(tw.nextNode())a.push(tw.currentNode);a.forEach(n=>{const v=n.nodeValue;if(/[Ͱ-Ͽἀ-῿]/.test(v)){const w=toEn(v);if(w!==v)n.nodeValue=w}});root.querySelectorAll&&root.querySelectorAll("textarea").forEach(t=>{if(/[Ͱ-Ͽ]/.test(t.value))t.value=toEn(t.value)})}
let ENOBS=null;function enObserve(){if(ENOBS){ENOBS.disconnect();ENOBS=null}if(L!=="en")return;enWalk(document.body);let busy=false;ENOBS=new MutationObserver(ms=>{if(busy)return;busy=true;try{ms.forEach(m=>{m.addedNodes.forEach(n=>{if(n.nodeType===3){if(n.parentNode&&!/^(SCRIPT|STYLE|TEXTAREA)$/.test(n.parentNode.nodeName)&&/[Ͱ-Ͽ]/.test(n.nodeValue))n.nodeValue=toEn(n.nodeValue)}else if(n.nodeType===1)enWalk(n)});if(m.type==="characterData"&&m.target.nodeType===3&&/[Ͱ-Ͽ]/.test(m.target.nodeValue)){const w=toEn(m.target.nodeValue);if(w!==m.target.nodeValue)m.target.nodeValue=w}})}finally{busy=false}});ENOBS.observe(document.body,{childList:true,subtree:true,characterData:true})}
function lat(s){return nrm(s).split("").map(ch=>GRL[ch]??ch).join("")}
function shortName(n){return String(n||"").replace(/^(ΔΗΜΟΣ|Δήμος)\s+/,"")}
let FIDX=null;
function findIdx(){if(FIDX)return FIDX;const out=[];D.dimoi.forEach((d,i)=>{const s=shortName(d.name);out.push({k:0,d:i,label:s,sub:d.region,a:nrm(s),b:lat(s)})});const cd=new Map();D.cells.forEach(c=>{if(c[6]>=0&&!cd.has(c[7]))cd.set(c[7],c[6])});const seen=new Set(out.map(x=>x.a));cd.forEach((di,ci)=>{const n=D.communities[ci];if(!n)return;const a=nrm(n);const key=a+"|"+di;if(seen.has(key))return;seen.add(key);out.push({k:1,d:di,label:n,sub:D.dimoi[di]?D.dimoi[di].name:"",a,b:lat(n)})});FIDX=out;return out}
function findRun(q){const a0=nrm(q),b0=lat(q);if(a0.length<2)return[];const vs=[[a0,b0,0]];for(let k=1;k<=2;k++)if(a0.length-k>=4)vs.push([a0.slice(0,-k),b0.slice(0,-k),k*6]);const st=w=>w.length>=5?w.slice(0,-2):(w.length>=4?w.slice(0,-1):w);const wa=a0.replace(/[.,]/g," ").split(" ").filter(Boolean).map(st),wb=b0.replace(/[.,]/g," ").split(" ").filter(Boolean).map(st);const allw=(key,ws)=>{const kw=key.split(" ");return ws.every(w=>kw.some(k=>k.startsWith(w)))};const r=[];findIdx().forEach(x=>{let best=-1;vs.forEach(([a,b,p])=>{let s=-1;if(x.a.startsWith(a)||x.b.startsWith(b))s=0;else if(x.a.includes(" "+a)||x.b.includes(" "+b))s=1;else if(x.a.includes(a)||x.b.includes(b))s=2;if(s>=0){const v=s*2+x.k*5+p;if(best<0||v<best)best=v}});if(best<0&&(allw(x.a,wa)||allw(x.b,wb)))best=14+x.k*5;if(best>=0)r.push([best,x])});r.sort((p,q2)=>p[0]-q2[0]||p[1].label.localeCompare(q2[1].label,"el"));const used=new Set();const res=[];for(const [,x] of r){const key=x.k+"|"+x.d+"|"+x.a;if(used.has(key))continue;used.add(key);res.push(x);if(res.length>=8)break}return res}
let FSEL=-1,FRES=[];
function findShow(){const q=document.getElementById("q"),box=document.getElementById("qList");FRES=findRun(q.value);FSEL=FRES.length?0:-1;if(!q.value.trim()){box.classList.remove("on");box.innerHTML="";return}box.innerHTML=FRES.length?FRES.map((x,i)=>`<div class="qi${i===FSEL?" act":""}" role="option" data-i="${i}"><span>${x.k?x.label:"<b>"+x.label+"</b>"}</span><small>${x.k?t("qVillage")+" · "+x.sub:t("qMuni")+" · "+x.sub}</small></div>`).join(""):`<div class="qi none">${t("qNone")}</div>`;box.classList.add("on");box.querySelectorAll(".qi[data-i]").forEach(el=>el.addEventListener("mousedown",e=>{e.preventDefault();findPick(+el.dataset.i)}))}
function findPick(i){const x=FRES[i];if(!x)return;const d=D.dimoi[x.d];const q=document.getElementById("q");q.value=x.k?`${x.label} (${shortName(d.name)})`:shortName(d.name);document.getElementById("qList").classList.remove("on");SEL.region=d.region;SEL.muni=d.code;applySel();q.blur();document.getElementById("secArea").scrollIntoView({behavior:"smooth",block:"start"})}
function findKey(e){const box=document.getElementById("qList");if(e.key==="ArrowDown"||e.key==="ArrowUp"){if(!FRES.length)return;e.preventDefault();FSEL=(FSEL+(e.key==="ArrowDown"?1:FRES.length-1))%FRES.length;box.querySelectorAll(".qi").forEach((el,i)=>el.classList.toggle("act",i===FSEL));const el=box.querySelectorAll(".qi")[FSEL];if(el)el.scrollIntoView({block:"nearest"})}else if(e.key==="Enter"){e.preventDefault();if(FSEL>=0)findPick(FSEL)}else if(e.key==="Escape"){box.classList.remove("on")}}
function findInit(){const q=document.getElementById("q");q.addEventListener("input",findShow);q.addEventListener("keydown",findKey);q.addEventListener("focus",()=>{if(q.value.trim()&&!SEL.muni)findShow()});q.addEventListener("blur",()=>setTimeout(()=>document.getElementById("qList").classList.remove("on"),120))}
function findText(){const q=document.getElementById("q");q.placeholder=t("qPh");if(SEL.muni){const d=D.dimoi[muniIdx.get(SEL.muni)];if(d&&!q.value)q.value=shortName(d.name)}else if(document.activeElement!==q)q.value=""}
function hashWrite(){const h=SEL.muni?"d="+SEL.muni:(SEL.region?"r="+encodeURIComponent(SEL.region):"");try{history.replaceState(null,"",h?"#"+h:location.pathname+location.search)}catch(x){}}
function hashRead(){const h=decodeURIComponent(location.hash.replace(/^#/,""));if(h.startsWith("d=")){const i=muniIdx.get(h.slice(2));if(i!==undefined){SEL.muni=D.dimoi[i].code;SEL.region=D.dimoi[i].region}}else if(h.startsWith("r=")){const r=h.slice(2);if(D.dimoi.some(d=>d.region===r)){SEL.region=r;SEL.muni=""}}}
function nearBlock(d){if(!(D.primary&&d.pChecked&&d.pNear&&d.pNear.length))return "";return `<h3 class="h3">${t("dNearH")}</h3><p class="note">${t("dNearL")}</p><table><tr>${t("dNearTbl").map(z=>`<th>${z}</th>`).join("")}</tr>${d.pNear.map(n=>`<tr><td>${n[0]}</td><td>${n[1]==="h"?t("kindH"):t("kindC")}</td><td>${fmt(n[2])}</td><td>${n[3]==null?"":fmt(n[3])}</td></tr>`).join("")}</table>`}
function all(){texts();findText();tiles();area();prUI();careUI();dz();if(WI){document.getElementById("wiThr").innerHTML="";wiUI()}checks();views();drawMap();thrOpts();bars();planUI();model();sct();hazOpts();haz();sources()}
document.getElementById("lang").value=L;document.getElementById("lang").addEventListener("change",e=>{const was=L;L=e.target.value;try{localStorage.setItem("egsupf-lang",L)}catch(x){}if(was==="en"&&L==="el"){location.reload();return}all();enObserve()});
const th=document.getElementById("theme");th.addEventListener("change",()=>{if(th.value)document.documentElement.setAttribute("data-theme",th.value);else document.documentElement.removeAttribute("data-theme");all()});
document.getElementById("view").addEventListener("change",drawMap);document.getElementById("thr").addEventListener("change",bars);document.getElementById("haz").addEventListener("change",haz);document.getElementById("siteSel").addEventListener("change",siteDetail);document.getElementById("kSel").addEventListener("input",planUI);document.getElementById("dzSel").addEventListener("change",e=>{DZ=+e.target.value;dz()});onMove(document.getElementById("dcv"),dzHover,()=>hide(document.getElementById("dmapTip")));document.getElementById("wiThr").addEventListener("change",e=>{WIT=+e.target.value;wiUI()});document.getElementById("wiMode").addEventListener("change",e=>{WIM=e.target.value;wiUI()});document.getElementById("planMode").addEventListener("change",e=>{PM=e.target.value;planUI()});document.getElementById("wiHeat").addEventListener("change",()=>wiUI());document.getElementById("wiClear").addEventListener("click",()=>{WIP=[];wiUI()});onMove(document.getElementById("wcv"),wiHover,()=>hide(document.getElementById("wmapTip")));document.getElementById("wcv").addEventListener("click",wiClick);document.getElementById("regSel").addEventListener("change",e=>{SEL.region=e.target.value;SEL.muni="";applySel()});document.getElementById("muniSel").addEventListener("change",e=>{SEL.muni=e.target.value;if(SEL.muni)SEL.region=D.dimoi[muniIdx.get(SEL.muni)].region;applySel()});onMove(document.getElementById("pcv"),planHover,()=>hide(document.getElementById("pmapTip")));
onMove(document.getElementById("cv"),mapHover,mapLeave);
let rt;window.addEventListener("resize",()=>{clearTimeout(rt);rt=setTimeout(()=>{drawMap();bars();planUI();if(WI)wiUI();if(D.disaster)dzDraw();model();sct();haz()},150)});
findInit();hashRead();all();enObserve();wiLoad();
window.addEventListener("hashchange",()=>{const a=SEL.muni,b=SEL.region;if(!location.hash.replace(/^#/,"")){SEL.muni="";SEL.region=""}else hashRead();if(SEL.muni!==a||SEL.region!==b){document.getElementById("q").value="";applySel()}});
</script>
<div id="dossier"></div>
</body>
</html>
"""
