import json
import re
from pathlib import Path

import numpy as np
import pandas as pd


def _safe(name: str) -> str:
    s = re.sub(r"[^\w .\-]", " ", str(name), flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def _gr(v: float, d: int) -> str:
    return f"{v:,.{d}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def municipality_sheet(d: pd.DataFrame, mins: list, kms: list, family: str) -> pd.DataFrame:
    out = pd.DataFrame({
        "Κωδικός Δήμου (ΕΛΣΤΑΤ)": d["dimos_code"],
        "Δήμος": d["municipality"],
        "Περιφερειακή Ενότητα": d.get("regional_unit"),
        "Κάτοικοι (ΕΛΣΤΑΤ 2021)": d.get("elstat_population"),
        "Κάτοικοι (πλέγμα απογραφής 1 km)": d["grid_population"].round(0),
        "65 ετών και άνω": d["over65"].round(0),
        "Κάτω των 15": d["under15"].round(0),
    })
    for s in mins:
        out[f"65+ ή κάτω των 15 πάνω από {s[:-3]} λεπτά από νοσοκομείο"] = d[f"underserved_{s}"].round(0)
        out[f"Ποσοστό πάνω από {s[:-3]} λεπτά από νοσοκομείο (%)"] = (d[f"share_underserved_{s}"] * 100).round(1)
    for s in kms:
        out[f"Ποσοστό πάνω από {s[:-2]} km σε ευθεία από νοσοκομείο (%)"] = (d[f"share_underserved_{s}"] * 100).round(1)
    if "mean_minutes_to_hospital" in d:
        out["Μέσος χρόνος ως το νοσοκομείο (λεπτά)"] = d["mean_minutes_to_hospital"].round(1)
    out["Κάτοικοι που χρειάζονται πλοίο για νοσοκομείο"] = d["population_no_hospital_on_landmass"].round(0)
    out["Ποσοστό της Περιφερειακής Ενότητας που κάηκε, 2016 έως σήμερα (%)"] = d["burnt_share_pct"].round(2)
    out["Κάτοικοι σε τετράγωνα που πλημμύρισαν με την κακοκαιρία Daniel"] = d["flood_exposed_population"].round(0)
    out["Δήμος προτεραιότητας με οδική σύνδεση με νοσοκομείο (σε κάθε όριο χρόνου που τους ξεχωρίζει)"] = np.where(d[f"robust_priority_{family}"].fillna(False).astype(bool), "ναι", "όχι")
    if "island_no_road" in d:
        out["Νησιωτικός Δήμος χωρίς οδική σύνδεση με νοσοκομείο"] = np.where(d["island_no_road"].fillna(False).astype(bool), "ναι", "όχι")
    return out


def extras(results_root: Path, cells) -> pd.DataFrame:
    from egsupf.site import clean, summer_of, vacancies_of

    by_dimos, by_centre, _ = vacancies_of(Path(results_root) / "data")
    summer, _ = summer_of(Path(results_root) / "data")
    centres = {}
    if by_centre and cells is not None and "primary_nearest" in cells.columns:
        sp = cells[cells["primary_nearest_kind"].fillna("") == "health centre"]
        w = sp.groupby(["dimos_code", sp["primary_nearest"].astype(str).map(clean)])["population"].sum()
        for code, g in w.groupby(level=0):
            g = g.droplevel(0)
            centres[code] = [n for n, v in g.items() if v >= 0.1 * g.sum() and n in by_centre]
    rows = []
    for code in set(by_dimos) | set(centres) | set(summer):
        now = sum(v[2] for v in by_dimos.get(code, [])) + sum(by_centre[n][1] for n in centres.get(code, []))
        soon = sum(v[3] for v in by_dimos.get(code, [])) + sum(by_centre[n][2] for n in centres.get(code, []))
        sm = summer.get(code)
        rows.append({"dimos_code": code, "vac_now": now, "vac_soon": soon, "visitors": sm[0] if sm else None, "per100": sm[1] if sm else None})
    return pd.DataFrame(rows, columns=["dimos_code", "vac_now", "vac_soon", "visitors", "per100"])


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
    cells = gpd.read_file(data / "cells.gpkg", ignore_geometry=True)
    from egsupf.data import dimos_of_cells

    cells["dimos_code"] = dimos_of_cells(cells)
    ex = extras(results_root, cells).set_index("dimos_code")
    ppath = results_root / "plan" / "summary.json"
    if ppath.exists():
        plan = json.loads(ppath.read_text(encoding="utf-8"))
        reg = cells["dimos_code"].map(dimoi.set_index("dimos_code")["region"])
        pairs = pd.DataFrame(plan.get("cells", []), columns=["cell", "unit"])
        pairs = pairs[pairs["unit"] > 0]
        pairs["region"] = reg.to_numpy()[pairs["cell"].to_numpy()]
        pairs["people"] = cells["vulnerable"].to_numpy()[pairs["cell"].to_numpy()]
        by_unit_region = pairs.groupby(["unit", "region"])["people"].sum()
    from egsupf import names

    official = names.load()
    written = []
    for _, r in regions.iterrows():
        name = r["region"]
        d = dimoi[dimoi["region"] == name].sort_values(f"share_underserved_{lead}", ascending=False)
        c = comm[comm["region"] == name].copy()
        beyond = f"underserved_{lead}"
        c = c[c[beyond] > 0].sort_values(beyond, ascending=False)
        summ = pd.DataFrame({
            "Στοιχείο": [
                "Περιφέρεια", "Δήμοι", "Κάτοικοι (ΕΛΣΤΑΤ 2021)", "Κάτοικοι (πλέγμα απογραφής 1 km)", "Ηλικιωμένοι (65+) και παιδιά (κάτω των 15)",
                *[f"Από αυτούς πάνω από {s[:-3]} λεπτά από δημόσιο γενικό νοσοκομείο" for s in mins],
                "Κάτοικοι που χρειάζονται πλοίο για νοσοκομείο", "Δήμοι προτεραιότητας με οδική σύνδεση με νοσοκομείο (σε κάθε όριο χρόνου που τους ξεχωρίζει)", "Νησιωτικοί Δήμοι χωρίς οδική σύνδεση με νοσοκομείο",
            ],
            "Τιμή": [
                name, int(r["municipalities"]), r["elstat_population"], round(r["grid_population"]), round(r["vulnerable"]),
                *[f"{_gr(r[f'underserved_{s}'], 0)} ({_gr(r[f'share_underserved_{s}'] * 100, 1)}%)" for s in mins],
                round(r["population_no_hospital_on_landmass"]), int(r["priority_municipalities"]) if pd.notna(r["priority_municipalities"]) else 0, int(r["island_municipalities"]) if pd.notna(r.get("island_municipalities")) else 0,
            ],
        })
        ms = municipality_sheet(d, mins, kms, family)
        key = d["dimos_code"].astype(str).str.split(".").str[0].str.zfill(4)
        if len(ex):
            ms["Κενές θέσεις ιατρών στα ιατρεία και τα Κέντρα Υγείας που εξυπηρετούν τον Δήμο"] = key.map(ex["vac_now"]).fillna(0).astype(int).to_numpy()
            ms["Θέσεις ιατρών που κενώνονται"] = key.map(ex["vac_soon"]).fillna(0).astype(int).to_numpy()
            ms["Θερινοί επισκέπτες ανά βράδυ, τον Ιούλιο και τον Αύγουστο (ΕΛΣΤΑΤ)"] = key.map(ex["visitors"]).round(0).to_numpy()
            ms["Θερινοί επισκέπτες ανά 100 κατοίκους"] = key.map(ex["per100"]).to_numpy()
        sheets = {"Σύνοψη": summ, "Δήμοι": ms}
        sheets["Κοινότητες"] = pd.DataFrame({
            "Κοινότητα": [("Κοινότητα " + names.apply(str(m), official).replace("Δήμος ", "")) if str(n).startswith("Ψευδοκοινοτ") else n for n, m in zip(c["lau_name"], c["municipality"])], "Δήμος": c["municipality"], "Κάτοικοι (πλέγμα απογραφής 1 km)": c["grid_population"].round(0),
            "65+ ή κάτω των 15": c["vulnerable"].round(0), f"Από αυτούς πάνω από {lead[:-3] + ' λεπτά' if lead.endswith('min') else lead[:-2] + ' km'} από νοσοκομείο": c[beyond].round(0),
            "Ποσοστό (%)": (c[f"share_underserved_{lead}"] * 100).round(1),
        })
        if plan is not None:
            rows = []
            for u in plan.get("units", []):
                here = float(by_unit_region.get((u["unit"], name), 0.0))
                if u.get("dimos_code") in set(d["dimos_code"]) or here > 0:
                    rows.append({"Μονάδα": u["unit"], "Τόπος": u["community"], "Δήμος της μονάδας": dimoi.set_index("dimos_code")["municipality"].get(u["dimos_code"], u["municipality"]), "Ηλικιωμένοι και παιδιά της Περιφέρειας που φτάνουν σε 45 λεπτά ή λιγότερο": round(here), "Σύνολο ηλικιωμένων και παιδιών που καλύπτει η μονάδα": round(u["people"])})
            sheets["Σχέδιο νέων μονάδων"] = pd.DataFrame(rows)
        from egsupf.site import SOURCE_EL

        src = sources.copy()
        src.insert(1, "Πηγή", [next((v for k, v in SOURCE_EL.items() if str(n).startswith(k)), n) for n in src["name"]])
        src = src.drop_duplicates("name")
        sheets["Πηγές"] = pd.DataFrame({"Πηγή": src["Πηγή"], "Διεύθυνση": src.get("url", pd.Series("", index=src.index)).fillna(""), "Ημερομηνία λήψης": src.get("retrieved_at", pd.Series("", index=src.index)).fillna("").astype(str).str.slice(0, 10), "Αποτύπωμα SHA-256": src.get("sha256", pd.Series("", index=src.index)).fillna("")})
        path = out_dir / f"{_safe(names.apply(name, official))}.xlsx"
        with pd.ExcelWriter(path, engine="openpyxl") as xw:
            for k, v in sheets.items():
                v = names.frame(v, official)
                v.to_excel(xw, sheet_name=k, index=False)
                ws = xw.sheets[k]
                for col in ws.columns:
                    width = max(len(str(col[0].value or "")), *(len(str(x.value or "")) for x in col[1:60])) if len(col) > 1 else len(str(col[0].value or ""))
                    ws.column_dimensions[col[0].column_letter].width = min(60, max(10, width + 2))
        written.append(path)
    print(f"regions: {len(written)} workbooks written to {out_dir}", flush=True)
    return written
