import json
import re
from pathlib import Path

import numpy as np
import pandas as pd


def _safe(name: str) -> str:
    s = re.sub(r"[^\w .\-]", " ", str(name), flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def municipality_sheet(d: pd.DataFrame, mins: list, kms: list, family: str) -> pd.DataFrame:
    out = pd.DataFrame({
        "Κωδικός Δήμου (ΕΛΣΤΑΤ)": d["dimos_code"],
        "Δήμος": d["municipality"],
        "Περιφερειακή Ενότητα": d.get("regional_unit"),
        "Κάτοικοι (ΕΛΣΤΑΤ 2021)": d.get("elstat_population"),
        "Κάτοικοι (πλέγμα 1 km)": d["grid_population"].round(0),
        "65 και άνω": d["over65"].round(0),
        "Κάτω των 15": d["under15"].round(0),
    })
    for s in mins:
        out[f"65+ ή κάτω των 15 πέρα από {s[:-3]} λεπτά"] = d[f"underserved_{s}"].round(0)
        out[f"Ποσοστό πέρα από {s[:-3]} λεπτά"] = d[f"share_underserved_{s}"].round(4)
    for s in kms:
        out[f"Ποσοστό πέρα από {s[:-2]} km σε ευθεία"] = d[f"share_underserved_{s}"].round(4)
    if "mean_minutes_to_hospital" in d:
        out["Μέσος χρόνος ως το νοσοκομείο (λεπτά)"] = d["mean_minutes_to_hospital"].round(1)
    out["Κάτοικοι που χρειάζονται πλοίο για νοσοκομείο"] = d["population_no_hospital_on_landmass"].round(0)
    out["Καμένο ποσοστό Περιφερειακής Ενότητας 2016 έως σήμερα (%)"] = d["burnt_share_pct"].round(2)
    out["Κάτοικοι σε κελιά που πλημμύρισαν στον Daniel"] = d["flood_exposed_population"].round(0)
    out["Δήμος προτεραιότητας (σε κάθε όριο)"] = np.where(d[f"robust_priority_{family}"].fillna(False).astype(bool), "ναι", "όχι")
    return out


def run(results_root: Path, out_dir: Path) -> list[Path]:
    import geopandas as gpd

    results_root = Path(results_root)
    data = results_root / "data"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = json.loads((data / "summary.json").read_text(encoding="utf-8"))
    fam = summary.get("families", {})
    mins, kms = fam.get("minutes", []), fam.get("km", [])
    family = "minutes" if mins else "km"
    lead = (mins or kms)[len(mins or kms) // 2]
    xl = data / "egsupf-data.xlsx"
    for old in out_dir.glob("*.xlsx"):
        old.unlink()
    if "Regions" not in pd.ExcelFile(xl).sheet_names or not summary.get("admin", {}).get("used"):
        print("regions: the official names of ELSTAT were not available in the data step; nothing written")
        return []
    dimoi = pd.read_excel(xl, sheet_name="Municipalities", dtype={"dimos_code": str})
    comm = pd.read_excel(xl, sheet_name="Communities", dtype={"lau_id": str, "dimos_code": str})
    regions = pd.read_excel(xl, sheet_name="Regions")
    sources = pd.read_excel(xl, sheet_name="Sources")
    if "region" not in comm:
        comm = comm.merge(dimoi[["dimos_code", "municipality", "region"]], on="dimos_code", how="left")
    plan = None
    ppath = results_root / "plan" / "summary.json"
    if ppath.exists():
        plan = json.loads(ppath.read_text(encoding="utf-8"))
        cells = gpd.read_file(data / "cells.gpkg", ignore_geometry=True)
        from egsupf.data import dimos_of_cells

        cells["dimos_code"] = dimos_of_cells(cells)
        reg = cells["dimos_code"].map(dimoi.set_index("dimos_code")["region"])
        pairs = pd.DataFrame(plan.get("cells", []), columns=["cell", "unit"])
        pairs = pairs[pairs["unit"] > 0]
        pairs["region"] = reg.to_numpy()[pairs["cell"].to_numpy()]
        pairs["people"] = cells["vulnerable"].to_numpy()[pairs["cell"].to_numpy()]
        by_unit_region = pairs.groupby(["unit", "region"])["people"].sum()
    written = []
    for _, r in regions.iterrows():
        name = r["region"]
        d = dimoi[dimoi["region"] == name].sort_values(f"share_underserved_{lead}", ascending=False)
        c = comm[comm["region"] == name].copy()
        beyond = f"underserved_{lead}"
        c = c[c[beyond] > 0].sort_values(beyond, ascending=False)
        summ = pd.DataFrame({
            "Στοιχείο": [
                "Περιφέρεια", "Δήμοι", "Κάτοικοι (ΕΛΣΤΑΤ 2021)", "Κάτοικοι (πλέγμα 1 km)", "65 και άνω ή κάτω των 15",
                *[f"Από αυτούς πέρα από {s[:-3]} λεπτά από δημόσιο γενικό νοσοκομείο" for s in mins],
                "Κάτοικοι που χρειάζονται πλοίο για νοσοκομείο", "Δήμοι προτεραιότητας (σε κάθε όριο)",
            ],
            "Τιμή": [
                name, int(r["municipalities"]), r["elstat_population"], round(r["grid_population"]), round(r["vulnerable"]),
                *[f"{r[f'underserved_{s}']:,.0f} ({r[f'share_underserved_{s}'] * 100:.1f} %)" for s in mins],
                round(r["population_no_hospital_on_landmass"]), int(r["priority_municipalities"]) if pd.notna(r["priority_municipalities"]) else 0,
            ],
        })
        sheets = {"Σύνοψη": summ, "Δήμοι": municipality_sheet(d, mins, kms, family)}
        sheets["Κοινότητες"] = pd.DataFrame({
            "Κοινότητα": c["lau_name"], "Δήμος": c["municipality"], "Κάτοικοι (πλέγμα)": c["grid_population"].round(0),
            "65+ ή κάτω των 15": c["vulnerable"].round(0), f"Από αυτούς πέρα από {lead[:-3] + ' λεπτά' if lead.endswith('min') else lead[:-2] + ' km'}": c[beyond].round(0),
            "Ποσοστό": c[f"share_underserved_{lead}"].round(4),
        })
        if plan is not None:
            rows = []
            for u in plan.get("units", []):
                here = float(by_unit_region.get((u["unit"], name), 0.0))
                if u.get("dimos_code") in set(d["dimos_code"]) or here > 0:
                    rows.append({"Μονάδα": u["unit"], "Τόπος": u["community"], "Δήμος της μονάδας": dimoi.set_index("dimos_code")["municipality"].get(u["dimos_code"], u["municipality"]), "Ηλικιωμένοι και παιδιά της Περιφέρειας που έρχονται εντός 45 λεπτών": round(here), "Σύνολο που καλύπτει η μονάδα": round(u["people"])})
            sheets["Σχέδιο νέων μονάδων"] = pd.DataFrame(rows)
        sheets["Πηγές"] = sources
        path = out_dir / f"{_safe(name)}.xlsx"
        with pd.ExcelWriter(path, engine="openpyxl") as xw:
            for k, v in sheets.items():
                v.to_excel(xw, sheet_name=k, index=False)
                ws = xw.sheets[k]
                for col in ws.columns:
                    width = max(len(str(col[0].value or "")), *(len(str(x.value or "")) for x in col[1:60])) if len(col) > 1 else len(str(col[0].value or ""))
                    ws.column_dimensions[col[0].column_letter].width = min(60, max(10, width + 2))
        written.append(path)
    print(f"regions: {len(written)} workbooks written to {out_dir}", flush=True)
    return written
