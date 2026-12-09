import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

gpd = pytest.importorskip("geopandas")
from shapely.geometry import box

from egsupf.data import run
from egsupf.download import LocalFetcher

X0, Y0 = 5300000, 1900000


def unit_boxes():
    return {
        "A": box(X0, Y0, X0 + 10000, Y0 + 10000),
        "B": box(X0 + 10000, Y0, X0 + 40000, Y0 + 10000),
        "C": box(X0 + 60000, Y0, X0 + 64000, Y0 + 4000),
        "F": box(X0 - 10000, Y0, X0, Y0 + 10000),
    }


def write_lau(path):
    b = unit_boxes()
    gdf = gpd.GeoDataFrame({
        "CNTR_CODE": ["EL", "EL", "EL", "AL"],
        "LAU_ID": ["01010101", "01010102", "02010101", "99999999"],
        "LAU_NAME": ["ΔΗΜΟΣ Α", "ΔΗΜΟΣ Β", "ΔΗΜΟΣ ΝΗΣΟΥ", "Foreign"],
        "POP_2021": [1000, 3000, 160, 500],
    }, geometry=[b["A"], b["B"], b["C"], b["F"]], crs=3035)
    gdf.to_file(path, driver="GPKG")


def write_nuts(path):
    b = unit_boxes()
    gdf = gpd.GeoDataFrame({
        "NUTS_ID": ["EL611", "EL422", "AL011"],
        "NAME_LATN": ["Mainland unit", "Island unit", "Neighbour"],
    }, geometry=[b["A"].union(b["B"]), b["C"], b["F"]], crs=3035).to_crs(4326)
    path.write_text(gdf.to_json(), encoding="utf-8")


def grid_frame():
    rows = []
    for i in range(-10, 40):
        for j in range(10):
            x, y = X0 + 1000 * i, Y0 + 1000 * j
            if i < 0:
                rows.append((x, y, 50, 10, 5, 35, 20))
            elif i < 10:
                rows.append((x, y, 10, 2, 1, 7, 4))
            else:
                rows.append((x, y, 10, 3, 1, 6, 3))
    for i in range(60, 64):
        for j in range(4):
            rows.append((X0 + 1000 * i, Y0 + 1000 * j, 10, 4, -9999 if (i, j) == (60, 0) else 2, 4, 2))
    df = pd.DataFrame(rows, columns=["x", "y", "T", "Y_GE65", "Y_LT15", "Y_1564", "EMP"])
    geoms = [box(x, y, x + 1000, y + 1000) for x, y in zip(df["x"], df["y"])]
    return gpd.GeoDataFrame(df.drop(columns=["x", "y"]), geometry=geoms, crs=3035)


def write_grid(path, tmp):
    gp = tmp / "ESTAT_Census_2021_V3.gpkg"
    grid_frame().to_file(gp, layer="census2021", driver="GPKG")
    with zipfile.ZipFile(path, "w") as zf:
        zf.write(gp, "ESTAT_Census_2021_V3.gpkg")
        zf.writestr("read.me", "test")


def write_hospitals(path):
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy([X0 + 500, X0 + 35500, X0 + 61500], [Y0 + 500, Y0 + 500, Y0 + 1500]), crs=3035).to_crs(4326)
    df = pd.DataFrame({
        "id": ["EL_GR1", "EL_GR2", "EL_GR3"],
        "hospital_name": ["ΓΕΝΙΚΟ Α", "ΙΔΙΩΤΙΚΗ ΚΛΙΝΙΚΗ", "ΨΥΧΙΑΤΡΙΚΗ ΝΗΣΟΥ"],
        "lat": pts.geometry.y, "lon": pts.geometry.x,
        "emergency": ["YES", "YES", "NO"],
        "facility_type": ["ΓΕΝΙΚΑ ΝΟΣΟΚΟΜΕΙΑ", "ΓΕΝΙΚΑ ΝΟΣΟΚΟΜΕΙΑ", "ΝΕΥΡΟΨΥΧΙΑΤΡΙΚΑ"],
        "public_private": ["PUBLIC", "PRIVATE", "PUBLIC"],
        "ref_date": ["31/12/2023"] * 3,
    })
    path.write_bytes(df.to_csv(index=False).encode("utf-8-sig"))


def write_schools(path):
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy([X0 + 5500, X0 + 25500, X0 + 62500], [Y0 + 5500, Y0 + 5500, Y0 + 2500]), crs=3035).to_crs(4326)
    df = pd.DataFrame({"id": ["EL_1", "EL_2", "EL_3"], "name": ["ΔΗΜΟΤΙΚΟ 1", "ΛΥΚΕΙΟ", "ΔΗΜΟΤΙΚΟ ΝΗΣΟΥ"], "lat": pts.geometry.y, "lon": pts.geometry.x, "levels": ["1", "2", ""], "ref_date": ["08/11/2023"] * 3})
    path.write_bytes(df.to_csv(index=False).encode("utf-8-sig"))


def write_wildfire(path):
    df = pd.DataFrame({
        "region_id": ["EL611", "EL611", "EL422", "EL422"],
        "region_name": ["Mainland unit", "Mainland unit", "Island unit", "Island unit"],
        "year": [2021, 2022, 2021, 2022],
        "burnt_ha": [100.0, 300.0, 0.0, 16.0],
        "area_ha": [40000.0, 40000.0, 1600.0, 1600.0],
        "share_pct": [0.25, 0.75, 0.0, 1.0],
        "fires": [1, 2, 0, 1],
    })
    with pd.ExcelWriter(path) as xw:
        df.to_excel(xw, sheet_name="Burnt share by region", index=False)


def write_flood(path):
    geoms = [box(X0 + 1000 * i, Y0, X0 + 1000 * (i + 1), Y0 + 1000) for i in range(20, 23)]
    gpd.GeoDataFrame({"cell_id": ["a", "b", "c"], "flooded_share_cems_maximum": [0.5, 0.2, 0.0]}, geometry=geoms, crs=3035).to_file(path, layer="cells", driver="GPKG")


def write_admin(path):
    rows = [
        (1, 0, " ", " ", " ", "ΣΥΝΟΛΟ ΧΩΡΑΣ", 4160),
        (2, 3, "1", "31", " ", "ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ", 4000),
        (3, 4, "1", "31", "01", "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ ΛΑΡΙΣΑΣ", 4000),
        (4, 5, "1", "31", "0101", "ΔΗΜΟΣ ΔΟΚΙΜΗΣ", 4000),
        (5, 3, "4", "62", " ", "ΠΕΡΙΦΕΡΕΙΑ ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ", 160),
        (6, 4, "4", "62", "02", "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ ΝΗΣΟΥ", 160),
        (7, 5, "4", "62", "0201", "ΔΗΜΟΣ ΝΗΣΟΥ", 170),
        (8, 7, "4", "62", "02010101", "Δημοτική Κοινότητα Νήσου", 170),
    ]
    df = pd.DataFrame(rows, columns=["Α/Α", "Γεωγραφικό επίπεδο", "NUTS1", "NUTS2", "Γεωγραφικός κωδικός", "Περιγραφή", "Μόνιμος πληθυσμός"])
    df.to_excel(path, index=False)


CONFIG = """
[analysis]
country = "EL"
crs = 3035
cell_size_m = 1000

[grid]
name = "test grid"
urls = ["https://t/grid-missing.zip", "https://t/grid.zip"]
labels = ["missing", "test version"]
population = ["T"]
over65 = ["Y_GE65"]
under15 = ["Y_LT15"]
age15to64 = ["Y_1564"]
employed = ["EMP"]
land = ["LAND_SURFACE"]

[municipalities]
name = "test units"
url = "https://t/lau.gpkg"
id = ["LAU_ID"]
label = ["LAU_NAME"]
population = ["POP_2021"]
country = ["CNTR_CODE"]

[admin]
name = "test admin"
url = "https://t/admin.xlsx"

[regions]
name = "test nuts"
url = "https://t/nuts.geojson"

[hospitals]
name = "test hospitals"
url = "https://t/hosp.csv"
public_private = ["PUBLIC"]
facility_type = ["ΓΕΝΙΚΑ ΝΟΣΟΚΟΜΕΙΑ"]

[schools]
name = "test schools"
url = "https://t/schools.csv"
level = "1"

[roads]
name = "test roads"
url = "https://t/roads.pbf"
thresholds_min = [10, 20, 30]
exclude = "ferry"
batch = 7

[thrive]
name = "THRIVE test"
wildfire_url = "https://t/phase-c.xlsx"
wildfire_sheet = "Burnt share by region"
flood_url = "https://t/cells.gpkg"
flood_column = "flooded_share_cems_maximum"

[access]
thresholds_km = [10, 20, 30]
catchment_km = 2
top_share = 0.2

[[check]]
key = "population"
name = "Population"
official = 4160
tolerance = 0.001
source = "test"

[[check]]
key = "over65"
name = "Aged 65+"
official = 1164
tolerance = 0.001
source = "test"
"""


@pytest.fixture()
def result(tmp_path):
    files = {
        "https://t/lau.gpkg": tmp_path / "lau.gpkg",
        "https://t/nuts.geojson": tmp_path / "nuts.geojson",
        "https://t/grid.zip": tmp_path / "grid.zip",
        "https://t/hosp.csv": tmp_path / "hosp.csv",
        "https://t/schools.csv": tmp_path / "schools.csv",
        "https://t/phase-c.xlsx": tmp_path / "phase-c.xlsx",
        "https://t/cells.gpkg": tmp_path / "cells.gpkg",
        "https://t/admin.xlsx": tmp_path / "admin.xlsx",
    }
    write_admin(files["https://t/admin.xlsx"])
    write_lau(files["https://t/lau.gpkg"])
    write_nuts(files["https://t/nuts.geojson"])
    write_grid(files["https://t/grid.zip"], tmp_path)
    write_hospitals(files["https://t/hosp.csv"])
    write_schools(files["https://t/schools.csv"])
    write_wildfire(files["https://t/phase-c.xlsx"])
    write_flood(files["https://t/cells.gpkg"])
    cfg = tmp_path / "config.toml"
    cfg.write_text(CONFIG, encoding="utf-8")
    out = tmp_path / "out"
    summary = run(cfg, out, LocalFetcher(files), osrm="")
    return summary, out


def fake_osrm(url):
    import urllib.parse

    if "/nearest/" in url:
        return {"code": "Ok"}
    path, query = url.split("?", 1)
    coords = [tuple(map(float, c.split(","))) for c in path.split("/table/v1/driving/")[1].split(";")]
    q = urllib.parse.parse_qs(query)
    src = [int(i) for i in q["sources"][0].split(";")]
    dst = [int(i) for i in q["destinations"][0].split(";")]
    pts = gpd.GeoSeries(gpd.points_from_xy([c[0] for c in coords], [c[1] for c in coords]), crs=4326).to_crs(3035)
    rows = []
    for i in src:
        row = []
        for j in dst:
            if (pts.iloc[i].x > X0 + 50000) != (pts.iloc[j].x > X0 + 50000):
                row.append(None if "exclude=ferry" in url else 30000.0)
            else:
                row.append(pts.iloc[i].distance(pts.iloc[j]) / 1000.0 * 60.0)
        rows.append(row)
    return {"code": "Ok", "durations": rows, "sources": [{"distance": 12.5} for _ in src]}


@pytest.fixture()
def routed(result, tmp_path):
    summary, out = result
    cfg = out.parent / "config.toml"
    files = {k: v for k, v in {
        "https://t/lau.gpkg": out.parent / "lau.gpkg",
        "https://t/nuts.geojson": out.parent / "nuts.geojson",
        "https://t/grid.zip": out.parent / "grid.zip",
        "https://t/hosp.csv": out.parent / "hosp.csv",
        "https://t/schools.csv": out.parent / "schools.csv",
        "https://t/phase-c.xlsx": out.parent / "phase-c.xlsx",
        "https://t/cells.gpkg": out.parent / "cells.gpkg",
        "https://t/admin.xlsx": out.parent / "admin.xlsx",
    }.items()}
    meta = out.parent / "meta.json"
    meta.write_text(json.dumps({"url": "https://t/roads.pbf", "file": "greece-261204.osm.pbf", "sha256": "ab" * 32, "bytes": 1, "retrieved_at": "2026-12-05T00:00:00+00:00"}), encoding="utf-8")
    import os
    os.environ["EGSUPF_OSM_META"] = str(meta)
    try:
        out2 = out.parent / "out2"
        s2 = run(cfg, out2, LocalFetcher(files), osrm="http://osrm.test", http=fake_osrm)
    finally:
        os.environ.pop("EGSUPF_OSM_META", None)
    return s2, out2


def test_totals_and_foreign_cells(result):
    summary, out = result
    assert summary["cells"] == 416
    assert summary["foreign_cells_dropped"] == 20
    assert summary["checks_passed"]
    assert summary["grid_label"] == "test version"
    assert summary["communities"] == 3
    assert summary["dimoi"] == 2
    assert summary["landmasses"] == 2
    assert summary["roads"]["used"] is False
    assert summary["families"] == {"km": ["10km", "20km", "30km"]}


def test_hospital_filter_and_island(result):
    summary, out = result
    assert summary["hospitals_used"] == 1
    assert summary["no_hospital_on_landmass"] == 160
    cells = gpd.read_file(out / "cells.gpkg")
    island = cells[cells["lau_id"] == "02010101"]
    assert island["dist_hospital_km"].isna().all()
    assert island["dist_hospital_line_km"].notna().all()


def test_suppressed_age_is_not_counted(result):
    summary, out = result
    assert summary["cells_with_suppressed_ages"] == 1
    cells = gpd.read_file(out / "cells.gpkg")
    assert cells["vulnerable"].sum() == pytest.approx(100 * 3 + 300 * 4 + 15 * 6)


def test_underserved_by_threshold(result):
    summary, out = result
    cells = gpd.read_file(out / "cells.gpkg")
    d = cells["dist_hospital_km"].fillna(np.inf)
    for t in (10, 20, 30):
        assert summary["underserved"][f"{t}km"] == pytest.approx(cells.loc[d > t, "vulnerable"].sum())


def test_thrive_hazards_joined(result):
    summary, out = result
    assert summary["wildfire_years"] == [2021, 2022]
    assert summary["flood_cells"] == 3
    cells = gpd.read_file(out / "cells.gpkg")
    assert cells.loc[cells["lau_id"] == "01010101", "burnt_share_pct"].iloc[0] == pytest.approx(1.0)
    assert cells.loc[cells["lau_id"] == "02010101", "burnt_share_pct"].iloc[0] == pytest.approx(1.0)
    assert cells["flood_share"].max() == pytest.approx(0.5)


def test_island_is_listed_apart_and_the_mainland_is_ranked(result):
    summary, out = result
    units = pd.read_excel(out / "egsupf-data.xlsx", sheet_name="Communities", dtype={"lau_id": str, "dimos_code": str})
    assert list(units.loc[units["island_no_road"], "lau_id"]) == ["02010101"]
    assert list(units.loc[units["robust_priority_km"], "lau_id"]) == ["01010102"]
    assert units.loc[units["lau_id"] == "01010101", "lau_population"].iloc[0] == 1000
    dimoi = pd.read_excel(out / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    assert sorted(dimoi["dimos_code"]) == ["0101", "0201"]
    dimoi = dimoi.set_index("dimos_code")
    assert bool(dimoi.loc["0201", "island_no_road"]) and not bool(dimoi.loc["0201", "robust_priority_km"])
    assert not bool(dimoi.loc["0101", "island_no_road"])
    assert dimoi.loc["0101", "grid_population"] == 4000
    assert dimoi.loc["0101", "largest_community"] == "ΔΗΜΟΣ Β"
    assert dimoi.loc["0201", "municipality"] == "ΔΗΜΟΣ ΝΗΣΟΥ"
    assert dimoi.loc["0101", "region"] == "ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ"
    assert dimoi.loc["0201", "elstat_population"] == 170
    regions = pd.read_excel(out / "egsupf-data.xlsx", sheet_name="Regions")
    assert set(regions["region"]) == {"ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ", "ΠΕΡΙΦΕΡΕΙΑ ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ"}
    assert regions["grid_population"].sum() == 4160
    assert summary["admin"]["codes_matched"] == 2
    assert dimoi.loc["0101", "communities"] == 2


def test_schools_reported_not_ranked(result):
    summary, out = result
    assert summary["schools_used_in_ranking"] is False
    assert summary["schools_all"] == 3
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "not used in any ranking" in report


def test_road_times(routed):
    summary, out = routed
    assert summary["roads"]["used"] is True
    assert summary["roads"]["file"] == "greece-261204.osm.pbf"
    assert summary["families"]["minutes"] == ["10min", "20min", "30min"]
    cells = gpd.read_file(out / "cells.gpkg")
    island = cells["lau_id"] == "02010101"
    assert cells.loc[island, "drive_min_hospital"].isna().all()
    main = cells.loc[~island]
    assert np.allclose(main["drive_min_hospital"], main["dist_hospital_km"], atol=0.01)
    assert summary["roads"]["cells_without_route"] == int(island.sum())
    dimoi = pd.read_excel(out / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    isl = dimoi[dimoi["dimos_code"] == "0201"].iloc[0]
    assert pd.isna(isl["mean_minutes_to_hospital"])
    assert isl["share_underserved_30min"] == 1.0
    assert "catchment_need_20min" in cells.columns
    d = cells["drive_min_hospital"].fillna(np.inf)
    assert summary["underserved"]["20min"] == pytest.approx(cells.loc[d > 20, "vulnerable"].sum())
    sources = json.loads((out / "sources.json").read_text(encoding="utf-8"))
    assert "roads" in {s["key"] for s in sources["retrieved"]}
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "beyond 20 minutes" in report
    assert "greece-261204.osm.pbf" in report


def test_outputs_written(result):
    summary, out = result
    for name in ("cells.gpkg", "egsupf-data.xlsx", "summary.json", "sources.json", "preflight.json", "report.md"):
        assert (out / name).exists()
    sources = json.loads((out / "sources.json").read_text(encoding="utf-8"))
    assert {s["key"] for s in sources["retrieved"]} == {"municipalities", "regions", "grid", "hospitals", "schools", "thrive_wildfire", "thrive_flood", "admin"}
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "within tolerance" in report
    assert chr(8211) not in report and chr(8212) not in report


def test_site_page(routed):
    from egsupf.site import build_data, render

    summary, out = routed
    data = build_data(out)
    assert data["lead"] == "minutes"
    assert len(data["cells"]) == 416
    assert {d["code"] for d in data["dimoi"]} == {"0101", "0201"}
    island = next(d for d in data["dimoi"] if d["code"] == "0201")
    assert island["isl"] is True and island["priority"] is False
    assert island["min"] is None
    assert all(c[2] == -1 for c in data["cells"] if c[6] == data["dimoi"].index(island))
    assert island["name"] == "ΔΗΜΟΣ ΝΗΣΟΥ"
    assert island["region"] == "ΠΕΡΙΦΕΡΕΙΑ ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ"
    assert island["ru"] == "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ ΝΗΣΟΥ"
    assert island["elstat"] == 170
    assert island["topComm"] and island["topComm"][0][1] >= island["topComm"][-1][1]
    assert {r["name"] for r in data["regions"]} == {"ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ", "ΠΕΡΙΦΕΡΕΙΑ ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ"}
    html = render(data)
    assert html.startswith("<!DOCTYPE html>")
    assert "__DATA__" not in html
    assert 'id="regSel"' in html and 'id="muniSel"' in html
    assert chr(8211) not in html and chr(8212) not in html


def test_region_workbooks(routed, tmp_path):
    from egsupf.regions import run as run_regions

    summary, out = routed
    root = tmp_path / "results"
    import shutil
    shutil.copytree(out, root / "data")
    run_regions(root, root / "regions")
    files = sorted(x.name for x in (root / "regions").glob("*.xlsx"))
    assert files == ["Περιφέρεια Θεσσαλίας.xlsx", "Περιφέρεια Νοτίου Αιγαίου.xlsx"]
    book = pd.ExcelFile(root / "regions" / "Περιφέρεια Νοτίου Αιγαίου.xlsx")
    assert {"Σύνοψη", "Δήμοι", "Κοινότητες", "Πηγές"} <= set(book.sheet_names)
    dimoi = pd.read_excel(book, sheet_name="Δήμοι")
    assert len(dimoi) == 1 and dimoi.iloc[0, 1] == "ΔΗΜΟΣ ΝΗΣΟΥ" and str(dimoi.iloc[0, 0]).endswith("201")


def test_model_and_page(routed, tmp_path):
    from egsupf.model import run as run_model
    from egsupf.site import build_data, render

    summary, out = routed
    data_dir = tmp_path / "results" / "data"
    data_dir.parent.mkdir(parents=True)
    import shutil
    shutil.copytree(out, data_dir)
    ms = run_model(data_dir, tmp_path / "results" / "model", epochs=60, sites=3)
    assert ms["regions"] == 2
    assert ms["shapley_efficiency_gap"] < 1e-9
    assert 1 <= len(ms["sites"]) <= 3
    assert ms["sites"][0]["need_counted"] == max(s["need_counted"] for s in ms["sites"])
    report = (tmp_path / "results" / "model" / "report.md").read_text(encoding="utf-8")
    assert "Check on regions the network has not seen" in report
    assert chr(8211) not in report and chr(8212) not in report
    data = build_data(data_dir)
    assert data["model"] is not None
    assert len(data["model"]["sites"][0]["phi"]) == 8
    html = render(data)
    assert "siteSel" in html


def test_plan_reaches_people(routed, tmp_path):
    from egsupf.plan import run as run_plan

    summary, out = routed
    ps = run_plan(out, tmp_path / "plan", {"minutes": 10, "units": 3, "min_population": 5, "radius_km": 40, "proxy_km": 10, "candidates": 50}, service="http://osrm.test", get=fake_osrm)
    assert ps["demand_people"] > 0
    assert 1 <= len(ps["units"]) <= 3
    gains = [u["people"] for u in ps["units"]]
    assert gains == sorted(gains, reverse=True)
    assert ps["reached_people"] == pytest.approx(sum(gains))
    assert ps["reached_share"] <= 1.0
    import geopandas as gpd2
    cells = gpd2.read_file(out / "cells.gpkg")
    d = cells["drive_min_hospital"].fillna(np.inf)
    far = (d > 10) & (cells["vulnerable"] > 0)
    assert ps["demand_people"] == pytest.approx(cells.loc[far, "vulnerable"].sum())
    assert (tmp_path / "plan" / "egsupf-plan.xlsx").exists()
    rep = (tmp_path / "plan" / "report.md").read_text(encoding="utf-8")
    assert chr(8211) not in rep and chr(8212) not in rep
    rm = ps["remote"]
    assert 1 <= len(rm["units"]) <= 3
    assert rm["demand_people"] == pytest.approx(ps["demand_people"])
    assert rm["reached_people"] == pytest.approx(sum(u["people"] for u in rm["units"]))
    assert rm["reached_people"] <= ps["demand_people"] + 1e-6
    reached = {c for c, u in rm["cells"] if u > 0}
    assert sum(float(cells.loc[c, "vulnerable"]) for c in reached) == pytest.approx(rm["reached_people"])
    assert "Plan farthest first" in pd.ExcelFile(tmp_path / "plan" / "egsupf-plan.xlsx").sheet_names
    assert "Farthest first" in rep


def test_whatif_matches_plan(routed, tmp_path):
    import shutil

    from egsupf.plan import demand_mask, run as run_plan
    from egsupf.site import write

    summary, out = routed
    root = tmp_path / "results"
    shutil.copytree(out, root / "data")
    urls = []

    def spy(url):
        urls.append(url)
        return fake_osrm(url)

    ps = run_plan(root / "data", root / "plan", {"minutes": 20, "units": 3, "min_population": 5, "radius_km": 40, "proxy_km": 40, "thresholds": [10, 20, 30], "exclude": "ferry"}, service="http://osrm.test", get=spy)
    assert urls and all("exclude=ferry" in u for u in urls)
    w = np.load(root / "plan" / "whatif.npz")
    assert ps["whatif"]["candidates"] == len(w["candidates"]) and ps["whatif"]["pairs"] == len(w["cells"])
    assert w["minutes"].max() <= 30
    cells = gpd.read_file(root / "data" / "cells.gpkg")
    vul = cells["vulnerable"].to_numpy()
    d20 = demand_mask(cells, 20)
    first = ps["units"][0]
    k = int(np.flatnonzero(w["candidates"] == first["cell"])[0])
    sl = slice(w["offsets"][k], w["offsets"][k + 1])
    hit = w["cells"][sl][(w["minutes"][sl] <= 20) & d20[w["cells"][sl]]]
    assert vul[hit].sum() == pytest.approx(first["people"])
    page = write(root / "data", root / "site" / "index.html")
    import gzip

    blob = gzip.decompress((page.parent / "whatif.bin.gz").read_bytes())
    head = np.frombuffer(blob[:16], dtype="<u4")
    n_c, n_p, n_x, n_t = (int(v) for v in head)
    assert (n_c, n_p, n_x, n_t) == (len(w["candidates"]), len(w["cells"]), len(cells), 3)
    o = 16 + 4 * n_c + 4 * (n_c + 1) + 2 * n_p + n_p
    bey = np.frombuffer(blob[o:o + n_x], dtype=np.uint8)
    assert len(blob) == o + n_x
    for bit, t in enumerate([10, 20, 30]):
        assert np.array_equal((bey >> bit) & 1, demand_mask(cells, t).astype(np.uint8))
    html = (page).read_text(encoding="utf-8")
    assert 'id="secWhat"' in html and '"whatif":{' in html
    assert 'id="dossier"' in html and "function dossier()" in html and "@media print" in html


def test_admin_falls_back_to_official_copy(result, tmp_path):
    import hashlib

    summary, out = result
    ref = tmp_path / "ref"
    ref.mkdir()
    shutil_copy = (out.parent / "admin.xlsx").read_bytes()
    (ref / "admin.xlsx").write_bytes(shutil_copy)
    digest = hashlib.sha256(shutil_copy).hexdigest()
    conf_dir = tmp_path / "conf"
    conf_dir.mkdir()
    text = CONFIG.replace('url = "https://t/admin.xlsx"\n', f'url = "https://t/admin-refused.xlsx"\ncopy = "ref/admin.xlsx"\nsha256 = "{digest}"\n')
    assert "admin-refused" in text
    cfg = conf_dir / "config.toml"
    cfg.write_text(text, encoding="utf-8")
    files = {
        "https://t/lau.gpkg": out.parent / "lau.gpkg",
        "https://t/nuts.geojson": out.parent / "nuts.geojson",
        "https://t/grid.zip": out.parent / "grid.zip",
        "https://t/hosp.csv": out.parent / "hosp.csv",
        "https://t/schools.csv": out.parent / "schools.csv",
        "https://t/phase-c.xlsx": out.parent / "phase-c.xlsx",
        "https://t/cells.gpkg": out.parent / "cells.gpkg",
    }
    s = run(cfg, tmp_path / "out3", LocalFetcher(files), osrm="")
    assert s["admin"]["used"] is True
    sources = json.loads((tmp_path / "out3" / "sources.json").read_text(encoding="utf-8"))
    item = next(x for x in sources["retrieved"] if x["key"] == "admin")
    assert item["sha256"] == digest and item["copy_in_repository"].endswith("ref/admin.xlsx")
    regions = pd.read_excel(tmp_path / "out3" / "egsupf-data.xlsx", sheet_name="Regions")
    assert set(regions["region"]) == {"ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ", "ΠΕΡΙΦΕΡΕΙΑ ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ"}


def test_no_results_without_road_times_when_routing_fails(result, tmp_path):
    summary, out = result
    files = {
        "https://t/lau.gpkg": out.parent / "lau.gpkg",
        "https://t/nuts.geojson": out.parent / "nuts.geojson",
        "https://t/grid.zip": out.parent / "grid.zip",
        "https://t/hosp.csv": out.parent / "hosp.csv",
        "https://t/schools.csv": out.parent / "schools.csv",
        "https://t/phase-c.xlsx": out.parent / "phase-c.xlsx",
        "https://t/cells.gpkg": out.parent / "cells.gpkg",
        "https://t/admin.xlsx": out.parent / "admin.xlsx",
    }

    def down(url):
        raise OSError("connection refused")

    with pytest.raises(RuntimeError, match="no results are written without road times"):
        run(out.parent / "config.toml", tmp_path / "out4", LocalFetcher(files), osrm="http://osrm.test", http=down)


def test_coverage_tests_every_candidate():
    from egsupf.plan import coverage_times

    cand_xy = np.array([[i * 1000.0, 0.0] for i in range(7)])
    dem_xy = np.array([[i * 1000.0 + 10.0, 0.0] for i in range(7)])
    ll = np.column_stack([cand_xy[:, 0] / 100000.0, cand_xy[:, 1]])
    dll = np.column_stack([dem_xy[:, 0] / 100000.0, dem_xy[:, 1]])

    def get(url):
        import urllib.parse

        path, query = url.split("?", 1)
        pts = [tuple(map(float, c.split(","))) for c in path.split("/table/v1/driving/")[1].split(";")]
        q = urllib.parse.parse_qs(query)
        src = [int(i) for i in q["sources"][0].split(";")]
        dst = [int(i) for i in q["destinations"][0].split(";")]
        return {"code": "Ok", "durations": [[abs(pts[i][0] - pts[j][0]) * 100000.0 / 1000.0 * 60.0 for j in dst] for i in src]}

    times = coverage_times(ll, dll, cand_xy, dem_xy, np.zeros(7, int), np.zeros(7, int), 1.5, 10, "http://x", group=2, chunk=3, get=get, exclude="ferry")
    assert [sorted(idx.tolist()) for idx, _ in times] == [[0, 1], [0, 1, 2], [1, 2, 3], [2, 3, 4], [3, 4, 5], [4, 5, 6], [5, 6]]
    assert [m.tolist() for _, m in times][0] == [1, 2]


def _flood_file(path):
    from shapely.geometry import box as b

    obs = gpd.GeoDataFrame({"flood_class": ["Flooded area", "Flood trace"]}, geometry=[b(X0 + 10000, Y0 - 5000, X0 + 12000, Y0 + 15000), b(X0 + 12000, Y0 - 5000, X0 + 13000, Y0 + 15000)], crs=3035)
    obs.to_file(path, layer="observed-by-class", driver="GPKG")
    gpd.GeoDataFrame(geometry=[b(X0 + 10000, Y0 - 5000, X0 + 13000, Y0 + 15000)], crs=3035).to_file(path, layer="cems-maximum-water-extent", driver="GPKG")


EV = {"kind": "flood", "event": "Flood", "event_el": "Πλημμύρα"}
DIS = {
    "study_km": 40,
    "delay_min": 10,
    "effis": {"date_fields": ["FIREDATE"]},
    "scenarios": [
        {**EV, "key": "standing", "layer": "observed-by-class", "classes": ["Flooded area"], "name": "Observed standing water", "name_el": "Νερό"},
        {**EV, "key": "observed", "layer": "observed-by-class", "classes": ["Flooded area", "Flood trace"], "name": "Observed water and traces", "name_el": "Νερό και ίχνη"},
        {**EV, "key": "maximum", "layer": "cems-maximum-water-extent", "name": "Maximum", "name_el": "Μέγιστο"},
    ],
}


def _band_get(x_lo, x_hi):
    import urllib.parse

    def get(url):
        r = fake_osrm(url)
        if "/table/" not in url:
            return r
        path, query = url.split("?", 1)
        coords = [tuple(map(float, c.split(","))) for c in path.split("/table/v1/driving/")[1].split(";")]
        q = urllib.parse.parse_qs(query)
        src = [int(i) for i in q["sources"][0].split(";")]
        dst = [int(i) for i in q["destinations"][0].split(";")]
        pts = gpd.GeoSeries(gpd.points_from_xy([c[0] for c in coords], [c[1] for c in coords]), crs=4326).to_crs(3035)
        for a, i in enumerate(src):
            for b2, j in enumerate(dst):
                lo, hi = sorted([pts.iloc[i].x, pts.iloc[j].x])
                if hi >= x_lo and lo <= x_hi:
                    r["durations"][a][b2] = None
        return r

    return get


def test_disaster_counts_who_is_cut_off(routed, tmp_path):
    from egsupf.disaster import assemble, route_scenario

    summary, out = routed
    flood = tmp_path / "flood.gpkg"
    _flood_file(flood)
    work = tmp_path / "work"
    bands = {"standing": (X0 + 10000, X0 + 12000), "observed": (X0 + 10000, X0 + 13000), "maximum": (X0 + 10000, X0 + 13000)}
    from egsupf.disaster import scenario_geometry

    info = {"scenarios": []}
    for s in DIS["scenarios"]:
        (work / s["key"]).mkdir(parents=True, exist_ok=True)
        geom = scenario_geometry({"flood": flood}, s, DIS)
        gpd.GeoDataFrame(geometry=[geom], crs=3035).to_file(work / s["key"] / "area.gpkg", driver="GPKG")
        info["scenarios"].append({"key": s["key"], "bounds_3035": list(geom.bounds), "closed_segments": 3, "closed_pairs": 6, "closed_km": 1.5, "area_km2": 40.0})
    (work / "closures.json").write_text(json.dumps(info), encoding="utf-8")
    for s in DIS["scenarios"]:
        route_scenario(out, DIS, work, s["key"], "http://scen", "ferry", 7, _band_get(*bands[s["key"]]))
    res = assemble(out, tmp_path / "disaster", DIS, work, "http://osrm.test", 20, "ferry", 7, fake_osrm)
    cells = gpd.read_file(out / "cells.gpkg")
    main = cells["lau_id"].str[:4] != "0201"
    cx = cells.geometry.centroid.x
    for s in res["scenarios"]:
        lo, hi = bands[s["key"]]
        expected = cells.loc[main & (cx >= hi), "vulnerable"].sum()
        assert s["vulnerable_cut_off"] == pytest.approx(expected)
        assert s["vulnerable_inside"] > 0
        assert len(s["cells"]) == len(np.load(work / f"{s['key']}.npz")["cells"])
    st = res["scenarios"][0]
    inside = cells.loc[main & (cx > X0 + 10000) & (cx < X0 + 12000), "vulnerable"].sum()
    assert st["vulnerable_inside"] == pytest.approx(inside)
    assert (tmp_path / "disaster" / "egsupf-disaster.xlsx").exists()
    rep = (tmp_path / "disaster" / "report.md").read_text(encoding="utf-8")
    assert chr(8211) not in rep and chr(8212) not in rep


def test_disaster_closes_only_roads_under_water(tmp_path):
    import osmium

    from egsupf.disaster import closures

    flood = tmp_path / "flood.gpkg"
    _flood_file(flood)
    ll = gpd.GeoSeries(gpd.points_from_xy([X0 + 9000, X0 + 11000, X0 + 14000, X0 + 9000, X0 + 11000, X0 + 14000, X0 + 30000, X0 + 31000], [Y0 + 500] * 3 + [Y0 + 2500] * 3 + [Y0 + 500] * 2), crs=3035).to_crs(4326)
    pbf = tmp_path / "t.osm.pbf"
    w = osmium.SimpleWriter(str(pbf), overwrite=True)
    for i, p in enumerate(ll, start=1):
        w.add_node(osmium.osm.mutable.Node(id=i, location=(p.x, p.y)))
    w.add_way(osmium.osm.mutable.Way(id=100, nodes=[1, 2, 3], tags={"highway": "primary"}))
    w.add_way(osmium.osm.mutable.Way(id=101, nodes=[4, 5, 6], tags={"highway": "primary", "bridge": "yes"}))
    w.add_way(osmium.osm.mutable.Way(id=102, nodes=[7, 8], tags={"highway": "primary"}))
    w.add_node(osmium.osm.mutable.Node(id=9, location=(ll.iloc[1].x, ll.iloc[1].y + 0.005)))
    w.add_node(osmium.osm.mutable.Node(id=10, location=(ll.iloc[1].x + 0.03, ll.iloc[1].y + 0.005)))
    w.add_way(osmium.osm.mutable.Way(id=103, nodes=[9, 10], tags={"highway": "track"}))
    w.close()
    info = closures(DIS, {"flood": flood}, pbf, tmp_path / "work")
    rows = (tmp_path / "work" / "standing" / "closed.csv").read_text(encoding="utf-8").split()
    assert {"1,2,0", "2,1,0", "2,3,0", "3,2,0"} <= set(rows)
    assert not any(r.startswith("4,") or r.startswith("5,") for r in rows)
    probes = json.loads((tmp_path / "work" / "standing" / "probes.json").read_text(encoding="utf-8"))
    assert {tuple(p[:2]) for p in probes[:2]} == {(1, 2), (2, 3)}
    assert (9, 10) in {tuple(p[:2]) for p in probes}
    assert (tmp_path / "work" / "standing" / "area.gpkg").exists() and len(info["scenarios"][0]["bounds_3035"]) == 4


def test_disaster_refuses_a_network_that_ignores_the_closure():
    from egsupf.disaster import verify_closure

    probes = [[1, 2, 22.0, 39.5, 22.01, 39.5]]

    def base(url):
        return {"code": "Ok", "routes": [{"legs": [{"annotation": {"nodes": [9, 1, 2, 8]}}]}]}

    def closed(url):
        if url.startswith("http://scen"):
            return {"code": "Ok", "routes": [{"legs": [{"annotation": {"nodes": [9, 1, 5, 2, 8]}}]}]}
        return base(url)

    def open_(url):
        return base(url)

    assert verify_closure(probes, "http://base", "http://scen", closed) == {"tested": 1, "avoided": 1}
    with pytest.raises(RuntimeError, match="still uses"):
        verify_closure(probes, "http://base", "http://scen", open_)
    with pytest.raises(RuntimeError, match="could not be checked"):
        verify_closure(probes, "http://base", "http://scen", lambda u: {"code": "Ok", "routes": [{"legs": [{"annotation": {"nodes": [9, 8]}}]}]})


def test_disaster_counts_no_route_answered_with_http_400_as_closed():
    import http.server
    import threading

    from egsupf.disaster import verify_closure

    answers = {"/base": (200, {"code": "Ok", "routes": [{"legs": [{"annotation": {"nodes": [9, 1, 2, 8]}}]}]}), "/noroute": (400, {"code": "NoRoute", "message": "Impossible route between points"}), "/nosegment": (400, {"code": "NoSegment", "message": "Could not find a matching segment"}), "/bad": (400, {"code": "InvalidQuery", "message": "Query string malformed"})}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            code, body = answers["/" + self.path.split("/")[1]]
            data = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    root = f"http://127.0.0.1:{server.server_port}"
    probes = [[1, 2, 22.0, 39.5, 22.01, 39.5]]
    try:
        assert verify_closure(probes, root + "/base", root + "/noroute") == {"tested": 1, "avoided": 1}
        assert verify_closure(probes, root + "/base", root + "/nosegment") == {"tested": 1, "avoided": 1}
        with pytest.raises(Exception):
            verify_closure(probes, root + "/base", root + "/bad")
    finally:
        server.shutdown()


def test_fire_area_follows_dates_and_regions(tmp_path):
    from shapely.geometry import box as b

    from egsupf.disaster import fire_geometry

    nuts = gpd.GeoDataFrame({"NUTS_ID": ["EL642", "EL511"]}, geometry=[b(X0, Y0, X0 + 50000, Y0 + 50000), b(X0 + 60000, Y0, X0 + 110000, Y0 + 50000)], crs=3035).to_crs(4326)
    nuts.to_file(tmp_path / "nuts.geojson", driver="GeoJSON")
    fires = gpd.GeoDataFrame({"FIREDATE": ["2021-08-03 11:00:00", "2021-08-05", "2021-07-01", "2021-08-04"]}, geometry=[b(X0 + 1000, Y0 + 1000, X0 + 11000, Y0 + 11000), b(X0 + 20000, Y0 + 20000, X0 + 25000, Y0 + 25000), b(X0 + 30000, Y0 + 30000, X0 + 40000, Y0 + 40000), b(X0 + 70000, Y0 + 1000, X0 + 80000, Y0 + 11000)], crs=3035).to_crs(4326)
    fires.to_file(tmp_path / "effis.gpkg", driver="GPKG")
    sc = {"key": "f", "kind": "fire", "regions": ["EL642"], "start": "2021-08-02", "end": "2021-08-20", "min_ha": 1000}
    geom = fire_geometry(tmp_path / "effis.gpkg", tmp_path / "nuts.geojson", sc, {"date_fields": ["FIREDATE"]})
    assert geom.area / 1e4 == pytest.approx(10000 + 2500, rel=0.01)
    with pytest.raises(ValueError, match="below the expected"):
        fire_geometry(tmp_path / "effis.gpkg", tmp_path / "nuts.geojson", {**sc, "min_ha": 20000}, {"date_fields": ["FIREDATE"]})
    with pytest.raises(ValueError, match="no EFFIS fire"):
        fire_geometry(tmp_path / "effis.gpkg", tmp_path / "nuts.geojson", {**sc, "start": "2022-01-01", "end": "2022-02-01"}, {"date_fields": ["FIREDATE"]})


PRIMARY = """
[primary]
minutes = 10
source = "test map"
elstat_source = "test census"
elstat_url = "https://t/elstat"
tolerance_share = 0.15
tolerance_min = 0

[primary.elstat.EL61]
name = "Mainland"
name_el = "Ηπειρωτική"
count = 2

[primary.elstat.EL42]
name = "Island"
name_el = "Νησί"
count = 1
"""


def test_health_centres_count_only_where_elstat_agrees(result, tmp_path):
    import os

    import osmium

    summary, out = result
    ll = gpd.GeoSeries(gpd.points_from_xy([X0 + 20500, X0 + 30500, X0 + 20550, X0 + 25500], [Y0 + 500, Y0 + 500, Y0 + 520, Y0 + 500]), crs=3035).to_crs(4326)
    pbf = tmp_path / "hc.osm.pbf"
    w = osmium.SimpleWriter(str(pbf), overwrite=True)
    tags = [{"amenity": "clinic", "name": "Κέντρο Υγείας Α"}, {"amenity": "doctors", "name": "Κ.Υ. Β"}, {"amenity": "clinic", "name": "Κέντρο Υγείας Α"}, {"amenity": "clinic", "name": "Κέντρο Ψυχικής Υγείας Γ"}]
    for i, (p, tg) in enumerate(zip(ll, tags), start=1):
        w.add_node(osmium.osm.mutable.Node(id=i, location=(p.x, p.y), tags=tg))
    w.close()
    cfg = out.parent / "config_primary.toml"
    cfg.write_text((out.parent / "config.toml").read_text(encoding="utf-8") + PRIMARY, encoding="utf-8")
    files = {
        "https://t/lau.gpkg": out.parent / "lau.gpkg",
        "https://t/nuts.geojson": out.parent / "nuts.geojson",
        "https://t/grid.zip": out.parent / "grid.zip",
        "https://t/hosp.csv": out.parent / "hosp.csv",
        "https://t/schools.csv": out.parent / "schools.csv",
        "https://t/phase-c.xlsx": out.parent / "phase-c.xlsx",
        "https://t/cells.gpkg": out.parent / "cells.gpkg",
        "https://t/admin.xlsx": out.parent / "admin.xlsx",
    }
    os.environ["EGSUPF_OSM_PBF"] = str(pbf)
    try:
        s = run(cfg, tmp_path / "out5", LocalFetcher(files), osrm="http://osrm.test", http=fake_osrm)
    finally:
        os.environ.pop("EGSUPF_OSM_PBF", None)
    p = s["primary"]
    assert p["used"] and p["centres_found"] == 2 and p["centres_used"] == 2
    assert p["regions_accepted"] == ["EL61"]
    cells = gpd.read_file(tmp_path / "out5" / "cells.gpkg")
    main = cells["region_id"].str.startswith("EL61")
    assert cells.loc[main, "primary_checked"].all() and not cells.loc[~main, "primary_checked"].any()
    m = cells.loc[main]
    assert (m["drive_min_primary"] <= m["drive_min_hospital"] + 1e-6).all()
    assert (m["drive_min_primary"] < m["drive_min_hospital"] - 1e-6).any()
    assert cells.loc[~main, "drive_min_primary"].isna().all()
    book = pd.ExcelFile(tmp_path / "out5" / "egsupf-data.xlsx")
    assert {"Health centres", "Health centres check"} <= set(book.sheet_names)
    chk = pd.read_excel(book, sheet_name="Health centres check").set_index("nuts2")
    assert bool(chk.loc["EL61", "accepted"]) and not bool(chk.loc["EL42", "accepted"])
    dim = pd.read_excel(book, sheet_name="Municipalities", dtype={"dimos_code": str}).set_index("dimos_code")
    assert not bool(dim.loc["0201", "primary_checked"]) and pd.isna(dim.loc["0201", "mean_minutes_to_primary_care"])
    assert bool(dim.loc["0101", "primary_checked"])


def test_health_centres_from_official_list_snap_to_the_map_and_replace_it(result, tmp_path):
    import hashlib
    import os

    import osmium

    from egsupf.primary import load_official

    summary, out = result
    ll = gpd.GeoSeries(gpd.points_from_xy([X0 + 20500, X0 + 30500, X0 + 20900, X0 + 26500, X0 + 62000], [Y0 + 500, Y0 + 500, Y0 + 900, Y0 + 500, Y0 + 2000]), crs=3035).to_crs(4326)
    pbf = tmp_path / "hc2.osm.pbf"
    w = osmium.SimpleWriter(str(pbf), overwrite=True)
    w.add_node(osmium.osm.mutable.Node(id=1, location=(ll.x[0], ll.y[0]), tags={"amenity": "clinic", "name": "Κέντρο Υγείας Α"}))
    w.add_node(osmium.osm.mutable.Node(id=2, location=(ll.x[1], ll.y[1]), tags={"amenity": "clinic", "name": "Κέντρο Υγείας Χ"}))
    w.close()
    ref = out.parent / "data" / "reference"
    ref.mkdir(parents=True, exist_ok=True)
    book = ref / "hc.xlsx"
    rows = [
        {"ype": "5", "name": "Κέντρο Υγείας Α", "address": "Οδός 1, Α", "lon": float(ll.x[2]), "lat": float(ll.y[2]), "placed_by": "address", "source_url": "https://t/ype", "retrieved": "2026-12-07"},
        {"ype": "5", "name": "Κέντρο Υγείας Β", "address": "Β", "lon": float(ll.x[3]), "lat": float(ll.y[3]), "placed_by": "health region map", "source_url": "https://t/ype", "retrieved": "2026-12-07"},
        {"ype": "5", "name": "Κέντρο Υγείας Νησιού", "address": "Γ", "lon": float(ll.x[4]), "lat": float(ll.y[4]), "placed_by": "town", "source_url": "https://t/ype", "retrieved": "2026-12-07"},
    ]
    pd.DataFrame(rows).to_excel(book, sheet_name="centres", index=False)
    digest = hashlib.sha256(book.read_bytes()).hexdigest()
    official = f"""
[primary.official]
name = "test official list"
copy = "data/reference/hc.xlsx"
sha256 = "{digest}"
snap_m = 1000
regions = ["EL61"]
sources = ["https://t/ype"]
"""
    cfgdir = out.parent / "cfg"
    cfgdir.mkdir(exist_ok=True)
    cfg = cfgdir / "config_official.toml"
    cfg.write_text((out.parent / "config.toml").read_text(encoding="utf-8") + PRIMARY + official, encoding="utf-8")
    files = {
        "https://t/lau.gpkg": out.parent / "lau.gpkg",
        "https://t/nuts.geojson": out.parent / "nuts.geojson",
        "https://t/grid.zip": out.parent / "grid.zip",
        "https://t/hosp.csv": out.parent / "hosp.csv",
        "https://t/schools.csv": out.parent / "schools.csv",
        "https://t/phase-c.xlsx": out.parent / "phase-c.xlsx",
        "https://t/cells.gpkg": out.parent / "cells.gpkg",
        "https://t/admin.xlsx": out.parent / "admin.xlsx",
    }
    os.environ["EGSUPF_OSM_PBF"] = str(pbf)
    try:
        s = run(cfg, tmp_path / "out6", LocalFetcher(files), osrm="http://osrm.test", http=fake_osrm)
    finally:
        os.environ.pop("EGSUPF_OSM_PBF", None)
    p = s["primary"]
    assert p["centres_official"] == 2 and p["centres_openstreetmap"] == 0
    assert p["official_left_out"] == ["Κέντρο Υγείας Νησιού (EL42)"]
    assert p["regions_accepted"] == ["EL61"] and p["official_regions"] == ["EL61"]
    assert p["placed_by"] == {"openstreetmap": 1, "health region map": 1}
    used = pd.read_excel(tmp_path / "out6" / "egsupf-data.xlsx", sheet_name="Health centres")
    snapped = used[used["name"] == "Κέντρο Υγείας Α"].iloc[0]
    assert abs(snapped["lon"] - ll.x[0]) < 1e-6 and snapped["osm"] == "n1"
    assert "Κέντρο Υγείας Χ" not in set(used["name"])
    src = json.loads((tmp_path / "out6" / "sources.json").read_text(encoding="utf-8"))
    hc = [i for i in src["retrieved"] if i["key"] == "health_centres"]
    assert len(hc) == 1 and hc[0]["sha256"] == digest and hc[0]["pages"] == ["https://t/ype"] and hc[0]["url"] == "data/reference/hc.xlsx"
    bad = tmp_path / "bad.xlsx"
    pd.DataFrame([dict(rows[0], lon=None)]).to_excel(bad, sheet_name="centres", index=False)
    with pytest.raises(RuntimeError, match="no valid place"):
        load_official(bad)
    cfg.write_text(cfg.read_text(encoding="utf-8").replace(digest, "0" * 64), encoding="utf-8")
    os.environ["EGSUPF_OSM_PBF"] = str(pbf)
    try:
        with pytest.raises(Exception, match="SHA-256"):
            run(cfg, tmp_path / "out7", LocalFetcher(files), osrm="http://osrm.test", http=fake_osrm)
    finally:
        os.environ.pop("EGSUPF_OSM_PBF", None)


def test_refine_never_moves_a_centre_onto_one_already_placed():
    from egsupf.primary import refine

    off = pd.DataFrame([
        {"ype": "1", "name": "Κέντρο Υγείας Χ 1ο", "address": "Α 1", "lon": 23.7500, "lat": 37.9800, "placed_by": "openstreetmap", "source_url": "u", "retrieved": "d"},
        {"ype": "1", "name": "Κέντρο Υγείας Χ 2ο", "address": "Β 7", "lon": 23.7560, "lat": 37.9800, "placed_by": "address", "source_url": "u", "retrieved": "d"},
        {"ype": "1", "name": "Κέντρο Υγείας Ψ", "address": "Γ 3", "lon": 23.8000, "lat": 37.9800, "placed_by": "town", "source_url": "u", "retrieved": "d"},
    ])
    osm = pd.DataFrame([
        {"osm": "n1", "name": "Κέντρο Υγείας Χ", "lon": 23.75001, "lat": 37.98001},
        {"osm": "n2", "name": "Κέντρο Υγείας Ψ", "lon": 23.8040, "lat": 37.9810},
    ])
    r = refine(off, osm)
    assert r.loc[1, "placed_by"] == "address" and r.loc[1, "osm"] == ""
    assert r.loc[2, "placed_by"] == "openstreetmap" and r.loc[2, "osm"] == "n2"
    assert r.loc[0, "lon"] == 23.75


def test_first_care_plan_counts_only_people_beyond_a_health_centre(routed, tmp_path):
    import shutil

    from egsupf.plan import run as run_plan

    summary, out = routed
    root = tmp_path / "results"
    shutil.copytree(out, root / "data")
    path = root / "data" / "cells.gpkg"
    cells = gpd.read_file(path)
    hosp = cells["drive_min_hospital"].astype(float)
    checked = cells["region_id"].str.startswith("EL61")
    near_centre = cells["x"] < X0 + 15000
    prim = np.where(near_centre, np.minimum(hosp.fillna(np.inf), 3.0), hosp.fillna(np.inf))
    cells["drive_min_primary"] = np.where(checked, prim, np.nan)
    cells["drive_min_primary"] = cells["drive_min_primary"].where(np.isfinite(cells["drive_min_primary"]))
    cells["primary_checked"] = checked
    cells["primary_nearest"] = np.where(checked & np.isfinite(prim), np.where(near_centre & (prim <= 3.0), "Κέντρο Υγείας Α", "ΓΕΝΙΚΟ Α"), "")
    cells["primary_nearest_kind"] = np.where(checked & np.isfinite(prim), np.where(near_centre & (prim <= 3.0), "health centre", "hospital"), "")
    cells.to_file(path, layer="cells", driver="GPKG")
    ps = run_plan(root / "data", root / "plan", {"minutes": 20, "units": 3, "min_population": 5, "radius_km": 40, "proxy_km": 40, "thresholds": [10, 20, 30], "first_care_minutes": 10}, service="http://osrm.test", get=fake_osrm)
    fc = ps["first_care"]
    p = cells["drive_min_primary"].astype(float).fillna(np.inf)
    far = checked & (p > 10) & (cells["vulnerable"] > 0)
    assert fc["demand_people"] == pytest.approx(cells.loc[far, "vulnerable"].sum())
    assert fc["demand_people"] < cells.loc[checked & (hosp.fillna(np.inf) > 10) & (cells["vulnerable"] > 0), "vulnerable"].sum()
    assert fc["outside_tested_squares"] == 0
    gains = [u["people"] for u in fc["units"]]
    assert gains == sorted(gains, reverse=True) and fc["reached_people"] == pytest.approx(sum(gains))
    assert fc["reached_people"] <= fc["demand_people"] + 1e-6 and len(gains) >= 1
    served = {c for c, u in fc["cells"] if u > 0}
    assert served <= set(np.flatnonzero(far.to_numpy()))
    assert "Plan first care" in pd.ExcelFile(root / "plan" / "egsupf-plan.xlsx").sheet_names
    rep = (root / "plan" / "report.md").read_text(encoding="utf-8")
    assert "First care within 10 minutes" in rep and chr(8211) not in rep and chr(8212) not in rep
    from egsupf.site import build_data, render

    data = build_data(root / "data")
    assert data["plan"]["fc"]["minutes"] == 10 and len(data["plan"]["fc"]["units"]) == len(fc["units"])
    assert data["plan"]["fc"]["demand"] == pytest.approx(fc["demand_people"])
    main = [d for d in data["dimoi"] if d["pChecked"] or d["pNear"]]
    assert main and all(sum(n[2] for n in d["pNear"]) <= d["vul"] + 1 for d in main)
    kinds = {n[1] for d in main for n in d["pNear"]}
    assert kinds <= {"c", "h"} and "c" in kinds
    page_demand = sum(c[5] for c in data["cells"] if c[8] == -1 or c[8] > 10)
    assert page_demand == pytest.approx(fc["demand_people"], abs=len(data["cells"]))
    html = render(data)
    assert 'id="planMode"' in html and 'id="wiMode"' in html


def test_boundaries_and_map_data(routed, tmp_path):
    import shutil

    import geopandas as gpd

    from egsupf.boundaries import FILE, build
    from egsupf.site import build_data, write

    summary, out = routed
    data_dir = tmp_path / "data"
    shutil.copytree(out, data_dir)
    cells = gpd.read_file(data_dir / "cells.gpkg")
    units = cells[["lau_id", "geometry"]].dissolve(by="lau_id").reset_index()
    dimoi = pd.read_excel(data_dir / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    geo = build(units, dimoi, 3035)
    kinds = [f["properties"]["kind"] for f in geo["features"]]
    assert kinds.count("dimos") == 2 and kinds.count("region") == 2 and geo["missing"] == []
    lon, lat = geo["features"][0]["geometry"]["coordinates"][0][0][0]
    assert 19 < lon < 30 and 34 < lat < 42
    (data_dir / FILE).write_text(json.dumps(geo), encoding="utf-8")
    data = build_data(data_dir)
    assert data["bounds"] is True and "_bounds" in data
    g = data["geo"]
    xs = sorted(cells["x"].round().astype(int).unique())
    assert g["m"] == 1000 and g["x0"] == min(xs)
    assert all(len(p) == 3 for p in data["hosp"]) and data["hosp"]
    page = write(data_dir, tmp_path / "docs" / "index.html")
    side = json.loads((page.parent / "boundaries.json").read_text(encoding="utf-8"))
    assert {f["properties"]["k"] for f in side["features"]} == {0, 1}
    assert {f["properties"]["d"] for f in side["features"] if f["properties"]["k"] == 0} == {0, 1}
    html = page.read_text(encoding="utf-8")
    assert "maplibre-gl@5.24.1" in html and 'integrity="sha384-' in html and "_bounds" not in html
    assert chr(8211) not in html and chr(8212) not in html
    (data_dir / FILE).unlink()
    write(data_dir, page)
    assert not (page.parent / "boundaries.json").exists()


def test_official_boundaries_of_elstat(routed, tmp_path):
    import shutil
    import zipfile

    import geopandas as gpd

    from egsupf import boundaries as bd
    from egsupf.download import LocalFetcher

    summary, out = routed
    data_dir = tmp_path / "results" / "data"
    shutil.copytree(out, data_dir)
    cells = gpd.read_file(data_dir / "cells.gpkg")
    units = cells[["lau_id", "geometry"]].assign(CODE=cells["lau_id"].astype(str).str[:4], NAME_GR="ΔΗΜΟΣ").dissolve(by="CODE").reset_index()[["CODE", "NAME_GR", "geometry"]].to_crs(2100)
    shp = tmp_path / "shp"
    shp.mkdir()
    units.to_file(shp / "Municipalities2021.shp", encoding="utf-8")
    archive = tmp_path / "DHMOI_2021.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for f in shp.iterdir():
            z.write(f, "\u0083\u0086\u008b/" + f.name)
    got = bd.elstat_units(archive, "CODE")
    assert sorted(got["code"]) == ["0101", "0201"] and got.crs.to_epsg() == 2100
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    (root / "data" / "reference").mkdir(parents=True)
    conf = (Path(__file__).resolve().parent.parent / "config" / "greece.toml").read_text(encoding="utf-8")
    conf = conf.replace("b16817eb6f1a2c2527a598c3d7e6c0a16a4bc017f756d64ceedcb963d96d1174", digest)
    (root / "config" / "greece.toml").write_text(conf, encoding="utf-8")
    shutil.copy(archive, root / "data" / "reference" / "DHMOI_2021.zip")
    path = bd.run(root / "config" / "greece.toml", data_dir, LocalFetcher({}))
    geo = json.loads(path.read_text(encoding="utf-8"))
    assert geo["missing"] == [] and "ELSTAT" in geo["source"]["name"] and geo["source"]["sha256"] == digest
    assert geo["source"]["how"].startswith("copy in the repository")
    from egsupf.site import build_data
    data = build_data(data_dir)
    assert any("ELSTAT" in s["name"] and "digital cartographic" in s["name"] for s in data["sources"])
    (root / "data" / "reference" / "DHMOI_2021.zip").write_bytes(b"changed")
    with pytest.raises(RuntimeError):
        bd.run(root / "config" / "greece.toml", data_dir, LocalFetcher({}))


def test_municipality_from_official_boundaries_not_from_community_code(result, tmp_path):
    summary, out = result
    b = unit_boxes()
    from shapely.ops import unary_union

    shp = tmp_path / "elstat"
    shp.mkdir()
    gpd.GeoDataFrame({"CODE": ["0201", "0101"], "NAME_GR": ["ΔΗΜΟΣ ΝΗΣΟΥ", "ΔΗΜΟΣ Α"]}, geometry=[unary_union([b["A"], b["B"]]), b["C"]], crs=3035).to_crs(2100).to_file(shp / "Municipalities2021.shp", encoding="utf-8")
    archive = tmp_path / "data" / "reference" / "DHMOI_2021.zip"
    archive.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive, "w") as z:
        for f in shp.iterdir():
            z.write(f, "x/" + f.name)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    extra = f'''
[boundaries]
name = "ELSTAT boundaries, test"
url = "https://t/dhmoi.zip"
copy = "data/reference/DHMOI_2021.zip"
sha256 = "{digest}"
code = "CODE"

[municipality_check]
name = "Municipalities within 25 % of the census"
each = 0.25
share = 0.95
source = "test"
'''
    cfgdir = tmp_path / "config"
    cfgdir.mkdir()
    cfg = cfgdir / "config.toml"
    cfg.write_text(CONFIG + extra, encoding="utf-8")
    files = {k: out.parent / v for k, v in {"https://t/lau.gpkg": "lau.gpkg", "https://t/nuts.geojson": "nuts.geojson", "https://t/grid.zip": "grid.zip", "https://t/hosp.csv": "hosp.csv", "https://t/schools.csv": "schools.csv", "https://t/phase-c.xlsx": "phase-c.xlsx", "https://t/cells.gpkg": "cells.gpkg", "https://t/admin.xlsx": "admin.xlsx"}.items()}
    s2 = run(cfg, tmp_path / "out2", LocalFetcher(files), osrm="")
    cells = gpd.read_file(tmp_path / "out2" / "cells.gpkg", ignore_geometry=True)
    big = cells["x"] < X0 + 50000
    assert set(cells.loc[big, "dimos_code"]) == {"0201"} and set(cells.loc[~big, "dimos_code"]) == {"0101"}
    assert set(cells.loc[big, "lau_id"].str[:4]) == {"0101"}
    dimoi = pd.read_excel(tmp_path / "out2" / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str}).set_index("dimos_code")
    assert dimoi.loc["0201", "grid_population"] == cells.loc[big, "population"].sum()
    comm = pd.read_excel(tmp_path / "out2" / "egsupf-data.xlsx", sheet_name="Communities", dtype={"lau_id": str, "dimos_code": str}).set_index("lau_id")
    assert comm.loc["01010101", "dimos_code"] == "0201" and comm.loc["02010101", "dimos_code"] == "0101"
    chk = pd.read_excel(tmp_path / "out2" / "egsupf-data.xlsx", sheet_name="Checks")
    mcheck = chk[chk["check"].str.startswith("Municipalities within")].iloc[0]
    assert mcheck["official"] == 2 and 0 <= mcheck["egsupf"] <= 2
    src = json.loads((tmp_path / "out2" / "sources.json").read_text(encoding="utf-8"))
    assert any(i["key"] == "boundaries" and i.get("copy_in_repository") for i in src["retrieved"])
    from egsupf.site import build_data
    data = build_data(tmp_path / "out2")
    i0201 = [d["code"] for d in data["dimoi"]].index("0201")
    assert sum(c[4] for c in data["cells"] if c[6] == i0201) == round(cells.loc[big, "population"].sum())


def test_regional_surgeries_bring_care_nearer(result, tmp_path):
    import hashlib

    summary, out = result
    ref = out.parent / "data" / "reference"
    ref.mkdir(parents=True, exist_ok=True)
    book = ref / "surgeries.xlsx"
    rows = [
        {"ype": 5, "name": "Π.Ι. Β", "regional_unit": "Χ", "municipality_listed": "Α", "dimos_code": "0101", "municipality": "ΔΗΜΟΣ Α", "community": "Β", "settlement": "Β", "matched_by": "community of ELSTAT", "placed": True, "note": ""},
        {"ype": 5, "name": "Π.Ι. Ζ", "regional_unit": "Χ", "municipality_listed": "Α", "dimos_code": "0101", "municipality": "ΔΗΜΟΣ Α", "community": "Ζωής", "settlement": "Ζωή", "matched_by": "community of ELSTAT", "placed": True, "note": ""},
        {"kind": "Π.Π.Ι.", "ype": 2, "name": "Π.Π.Ι. ΝΗΣΟΥ", "regional_unit": "Χ", "municipality_listed": "ΝΗΣΟΥ", "dimos_code": "0201", "municipality": "ΔΗΜΟΣ ΝΗΣΟΥ", "community": "", "settlement": "", "matched_by": "municipality of ELSTAT", "placed": True, "note": ""},
        {"ype": 5, "name": "Π.Ι. Ω", "regional_unit": "Χ", "municipality_listed": "Α", "dimos_code": "", "municipality": "", "community": "", "settlement": "", "matched_by": "", "placed": False, "note": "no ELSTAT settlement or community of this name in the regional unit"},
    ]
    pd.DataFrame(rows).to_excel(book, sheet_name="surgeries", index=False)
    digest = hashlib.sha256(book.read_bytes()).hexdigest()
    extra = f"""
[surgeries]
name = "test surgeries"
copy = "data/reference/surgeries.xlsx"
url = "https://t/moh"
sha256 = "{digest}"
minutes = 5
share = 0.3
"""
    cfgdir = out.parent / "cfg"
    cfgdir.mkdir(exist_ok=True)
    cfg = cfgdir / "config_surgeries.toml"
    cfg.write_text((out.parent / "config.toml").read_text(encoding="utf-8") + extra, encoding="utf-8")
    files = {
        "https://t/lau.gpkg": out.parent / "lau.gpkg",
        "https://t/nuts.geojson": out.parent / "nuts.geojson",
        "https://t/grid.zip": out.parent / "grid.zip",
        "https://t/hosp.csv": out.parent / "hosp.csv",
        "https://t/schools.csv": out.parent / "schools.csv",
        "https://t/phase-c.xlsx": out.parent / "phase-c.xlsx",
        "https://t/cells.gpkg": out.parent / "cells.gpkg",
        "https://t/admin.xlsx": out.parent / "admin.xlsx",
    }
    s = run(cfg, tmp_path / "out8", LocalFetcher(files), osrm="http://osrm.test", http=fake_osrm)
    c = s["care"]
    assert c["used"] and c["listed"] == 3 and c["placed"] == 1 and c["minutes"] == 5
    assert c["multi_listed"] == 1 and c["multi_placed"] == 1
    cells = gpd.read_file(tmp_path / "out8" / "cells.gpkg")
    fin = np.isfinite(cells["drive_min_hospital"].astype(float))
    assert (cells.loc[fin, "drive_min_care"] <= cells.loc[fin, "drive_min_hospital"] + 1e-6).all()
    b = cells["lau_id"].astype(str) == "01010102"
    top = cells[b].sort_values("drive_min_care").iloc[0]
    assert top["population"] == cells.loc[b, "population"].max()
    assert top["drive_min_care"] < 1e-6 and top["care_nearest"] == "Π.Ι. Β" and top["care_nearest_kind"] == "regional surgery"
    wb = pd.ExcelFile(tmp_path / "out8" / "egsupf-data.xlsx")
    assert {"Regional surgeries", "Regional surgeries check"} <= set(wb.sheet_names)
    placed = pd.read_excel(wb, sheet_name="Regional surgeries").set_index("name")
    assert bool(placed.loc["Π.Ι. Β", "placed"]) and not bool(placed.loc["Π.Ι. Ζ", "placed"])
    assert placed.loc["Π.Ι. Ζ", "note"] == "its community has no inhabited 1 km square of its own on the census grid"
    dim = pd.read_excel(wb, sheet_name="Municipalities", dtype={"dimos_code": str}).set_index("dimos_code")
    assert dim.loc["0101", "mean_minutes_to_care"] <= dim.loc["0101", "mean_km_to_hospital"] * 10
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("share = 0.3", "share = 0.9"), encoding="utf-8")
    s2 = run(cfg, tmp_path / "out9", LocalFetcher(files), osrm="http://osrm.test", http=fake_osrm)
    assert not s2["care"]["used"] and s2["care"]["placed"] == 1
    assert "drive_min_care" not in gpd.read_file(tmp_path / "out9" / "cells.gpkg").columns
    isl = cells["lau_id"].astype(str) == "02010101"
    top2 = cells[isl].sort_values("drive_min_care").iloc[0]
    assert top2["population"] == cells.loc[isl, "population"].max() and top2["care_nearest_kind"] == "multi-purpose regional surgery"


def test_surgery_names_match_across_spelling():
    from egsupf.surgeries import same_name

    assert same_name("Αναβύσσου", "Κοινότητα Αναβύσσου".split(" ", 1)[1])
    assert same_name("Άγ. Νικολάου", "Αγίου Νικολάου")
    assert same_name("Πτολεμαΐδος", "ΠΤΟΛΕΜΑΪΔΑΣ")
    assert not same_name("Λουτροπόλεως Μεθάνων", "Λουτροπόλεως Θερμής")
    assert not same_name("Αγίου Νικολάου", "Νικολάου")


def test_surgery_moves_to_its_village_on_the_map_only_when_unique():
    from egsupf.surgeries import refine

    base = {"kind": "Π.Ι.", "ype": 2, "regional_unit": "Χ", "municipality_listed": "Χ", "dimos_code": "6702", "municipality": "ΔΗΜΟΣ Χ", "matched_by": "community of ELSTAT", "placed": True, "note": "", "source": "", "lau_id": "", "cell": 0, "placed_by": "most populated square of its community"}
    pts = gpd.GeoSeries(gpd.points_from_xy([25.585, 25.585], [37.076, 37.20]), crs=4326).to_crs(3035)
    placed = pd.DataFrame([
        dict(base, name="Π.Ι. ΑΠΕΙΡΑΝΘΟΥ", community="Απεράθου", settlement="Απεράθου", x=pts.x[0], y=pts.y[0], lon=25.585, lat=37.076),
        dict(base, name="Π.Ι. ΚΟΡΩΝΟΥ", community="Κορώνου", settlement="Κορώνου", x=pts.x[1], y=pts.y[1], lon=25.585, lat=37.20),
    ])
    places = pd.DataFrame([
        {"osm": "n1", "names": ["Απείρανθος"], "lon": 25.520, "lat": 37.072},
        {"osm": "n2", "names": ["Κόρωνος"], "lon": 25.56, "lat": 37.17},
        {"osm": "n3", "names": ["Κόρωνος"], "lon": 25.55, "lat": 37.13},
        {"osm": "n4", "names": ["Απείρανθος"], "lon": 26.5, "lat": 37.07},
    ])
    r = refine(placed, places)
    assert r.loc[0, "osm"] == "n1" and r.loc[0, "lon"] == 25.520 and r.loc[0, "placed_by"] == "settlement on OpenStreetMap"
    assert r.loc[1, "osm"] == "" and r.loc[1, "lon"] == 25.585
    near = gpd.GeoSeries(gpd.points_from_xy([25.521], [37.071]), crs=4326).to_crs(3035)
    other = pd.DataFrame({"x": [near.x[0]], "y": [near.y[0]], "dimos_code": ["9999"]})
    assert refine(placed, places, cells=other).loc[0, "osm"] == ""
    same = other.assign(dimos_code="6702")
    assert refine(placed, places, cells=same).loc[0, "osm"] == "n1"


def test_square_on_a_border_is_shared_by_area():
    from egsupf.data import split_by_boundary, weighted_cells

    cells = gpd.GeoDataFrame({"population": [100.0, 40.0], "over65": [20.0, 8.0], "under15": [10.0, 4.0], "age15to64": [70.0, 28.0], "employed": [30.0, 10.0], "vulnerable": [30.0, 12.0], "underserved_45min": [30.0, 0.0], "drive_min_hospital": [50.0, 10.0], "lau_id": ["01010101", "01010102"], "dimos_code": ["0101", "0101"]}, geometry=[box(0, 0, 1000, 1000), box(5000, 0, 6000, 1000)], crs=3035)
    units = gpd.GeoDataFrame({"code": ["0101", "0102"]}, geometry=[box(-500, -500, 750, 1500), box(750, -500, 7000, 1500)], crs=3035)
    pieces = split_by_boundary(cells, units)
    first = pieces[pieces["cid"] == 0].set_index("code")["w"]
    assert first["0101"] == pytest.approx(0.75) and first["0102"] == pytest.approx(0.25)
    assert pieces[pieces["cid"] == 1]["code"].tolist() == ["0102"]
    w = weighted_cells(cells, pieces)
    tot = w.groupby("dimos_code")[["population", "vulnerable", "underserved_45min"]].sum()
    assert tot.loc["0101", "population"] == pytest.approx(75.0) and tot.loc["0102", "population"] == pytest.approx(65.0)
    assert tot["population"].sum() == pytest.approx(140.0) and tot.loc["0102", "underserved_45min"] == pytest.approx(7.5)
    assert w["drive_min_hospital"].tolist().count(50.0) == 2


def test_surgery_known_only_by_its_settlement_needs_the_map():
    from egsupf.surgeries import WAITING, refine, settle

    pts = gpd.GeoSeries(gpd.points_from_xy([26.98, 26.90], [36.95, 36.99]), crs=4326).to_crs(3035)
    base = {"kind": "Π.Ι.", "ype": 2, "regional_unit": "ΚΑΛΥΜΝΟΥ", "municipality_listed": "ΚΑΛΥΜΝΙΩΝ", "dimos_code": "6101", "municipality": "ΔΗΜΟΣ ΚΑΛΥΜΝΙΩΝ", "community": "", "matched_by": "settlement on OpenStreetMap", "placed": True, "note": "", "source": "", "lau_id": "", "cell": 0, "placed_by": WAITING, "x": pts.x[0], "y": pts.y[0], "lon": 26.98, "lat": 36.95}
    placed = pd.DataFrame([dict(base, name="Π.Ι. ΨΕΡΙΜΟΥ", settlement="Ψέριμος"), dict(base, name="Π.Ι. ΒΑΡΕΙΑΣ", settlement="Βαρειά")])
    places = pd.DataFrame([{"osm": "n9", "names": ["Ψέριμος"], "lon": 27.13, "lat": 36.93}])
    q = gpd.GeoSeries(gpd.points_from_xy([27.13], [36.93]), crs=4326).to_crs(3035)
    home = pd.DataFrame({"x": [q.x[0]], "y": [q.y[0]], "dimos_code": ["6101"]})
    assert refine(placed, places).loc[0, "placed_by"] == WAITING
    r = settle(refine(placed, places, cells=home))
    assert r.loc[0, "placed"] and r.loc[0, "osm"] == "n9" and r.loc[0, "lon"] == 27.13
    assert not r.loc[1, "placed"] and r.loc[1, "note"].startswith("its settlement is not found")
    other = home.assign(dimos_code="6106")
    assert not settle(refine(placed, places, cells=other)).loc[0, "placed"]


def test_square_snapped_to_a_road_on_another_island_has_no_road_route():
    from egsupf.data import offshore_snaps

    parts = gpd.GeoDataFrame({"landmass_id": [0, 1]}, geometry=[box(0, 0, 10000, 10000), box(20000, 0, 30000, 10000)], crs=3035)
    cells = pd.DataFrame({"landmass_id": [1, 1, 0, -1]})
    pts = gpd.GeoSeries(gpd.points_from_xy([5000, 25000, 5000, 5000], [5000, 5000, 5000, 5000]), crs=3035).to_crs(4326)
    where = np.column_stack([pts.x, pts.y])
    where[2] = [np.nan, np.nan]
    assert offshore_snaps(cells, where, parts, 3035).tolist() == [True, False, False, False]
    assert offshore_snaps(cells, where, parts, 3035, snap=[400.0, 9000.0, 9000.0, 9000.0]).tolist() == [False, False, False, False]
    assert offshore_snaps(cells, where, parts, 3035, snap=[7000.0, 9000.0, 9000.0, 9000.0]).tolist() == [True, False, False, False]


def test_island_without_routable_roads_is_timed_only_to_units_on_the_same_island():
    from egsupf.data import same_land_minutes

    cells = pd.DataFrame({"x": [5000.0, 25000.0], "y": [5000.0, 5000.0], "landmass_id": [0, 1]})
    d = gpd.GeoSeries(gpd.points_from_xy([8000.0, 60000.0], [5000.0, 5000.0]), crs=3035).to_crs(4326)
    m, j = same_land_minutes(cells, np.array([True, True]), np.column_stack([d.x, d.y]), np.array([0.0, 2.0]), 3035)
    assert m[0] == pytest.approx(6.0, abs=0.01) and j[0] == 0
    assert np.isinf(m[1]) and j[1] == -1


def test_land_reached_by_road_counts_its_straight_line_distance():
    from egsupf.data import road_joined_land

    cells = pd.DataFrame({"landmass_id": [0, 0, 1, 1, 2], "dist_hospital_km": [5.0, 6.0, np.nan, np.nan, np.nan]})
    assert road_joined_land(cells, [10.0, 12.0, 40.0, 45.0, np.inf]) == [1]


def test_mean_time_is_left_out_where_most_residents_have_no_road():
    from egsupf.data import aggregate

    cells = pd.DataFrame({
        "dimos": ["a", "a", "b", "b"],
        "population": [900.0, 100.0, 100.0, 900.0],
        "over65": [0.0] * 4, "under15": [0.0] * 4, "vulnerable": [0.0] * 4,
        "dist_hospital_km": [np.inf, 5.0, np.inf, 5.0],
        "drive_min_hospital": [np.inf, 30.0, np.inf, 20.0],
        "burnt_share_pct": [0.0] * 4, "flood_share": [0.0] * 4,
    })
    t = aggregate(cells, "dimos", {}, 0.1)
    assert np.isnan(t.loc["a", "mean_minutes_to_hospital"])
    assert t.loc["b", "mean_minutes_to_hospital"] == 20.0
    assert t.loc["a", "population_without_road_route"] == 900.0


def test_official_names_have_accents():
    from egsupf import names

    m = names.load()
    assert m["ΔΗΜΟΣ ΠΟΡΟΥ"] == "Δήμος Πόρου"
    assert m["ΔΗΜΟΣ ΑΓΙΑΣ"] == "Δήμος Αγιάς"
    assert m["ΠΕΡΙΦΕΡΕΙΑ ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ"] == "Περιφέρεια Νοτίου Αιγαίου"
    assert sum(1 for k in m if k.startswith("ΔΗΜΟΣ ")) >= 331
    assert all(not v.isupper() for v in m.values())
    assert names.apply({"a": ["ΔΗΜΟΣ ΥΔΡΑΣ", "Χ"]}, m) == {"a": ["Δήμος Ύδρας", "Χ"]}


def test_vacancies_keep_only_calls_and_read_the_pdf(tmp_path, monkeypatch):
    pytest.importorskip("pdfplumber")
    reportlab = pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas
    from egsupf import vacancies

    pdf = tmp_path / "doc.pdf"
    c = canvas.Canvas(str(pdf))
    c.drawString(72, 720, "A/A 1 3132 PI ORMYLIAS KENO")
    c.save()
    blob = pdf.read_bytes()
    found = [
        {"ada": "AAA-1", "issueDate": 1792713600000, "subject": "5η Πρόσκληση ενδιαφέροντος για την κάλυψη κενών θέσεων προσωπικών ιατρών", "decisionTypeId": "2.4.7.1"},
        {"ada": "AAA-2", "issueDate": 1792713600000, "subject": "Παράταση παραμονής του προσωπικού ιατρού στο Π.Ι.", "decisionTypeId": "2.4.7.1"},
    ]

    def fake(url, tries=4):
        if url.startswith(vacancies.API):
            return json.dumps({"decisions": found if "org=50185" in url else []}).encode()
        return blob

    monkeypatch.setattr(vacancies, "_get", fake)
    monkeypatch.setattr(vacancies.time, "sleep", lambda s: None)
    path = vacancies.run(tmp_path / "vac", "2026-01-01")
    t = pd.read_excel(path, dtype=str)
    assert list(t["ada"]) == ["AAA-1"] and t.iloc[0]["ype"] == "4" and t.iloc[0]["issue_date"] == "2026-10-23"
    assert "ORMYLIAS" in (tmp_path / "vac" / "raw" / "4" / "AAA-1.txt").read_text(encoding="utf-8")
    again = pd.read_excel(vacancies.run(tmp_path / "vac", "2026-01-01"), dtype=str)
    assert again.iloc[0]["sha256"] == t.iloc[0]["sha256"]


def test_vacancies_read_the_posts_and_place_them(tmp_path):
    from egsupf import vacancies

    out = tmp_path / "vac"
    (out / "raw" / "6").mkdir(parents=True)
    pd.DataFrame({"ype": ["6", "6", "6"], "ype_name": ["6η ΥΠΕ"] * 3, "ada": ["CALL-1", "RES-1", "OLD-1"],
                  "issue_date": ["2026-08-06", "2026-09-01", "2026-03-01"],
                  "subject": ["4η Πρόσκληση ενδιαφέροντος για την κάλυψη κενών και κενούμενων θέσεων υπόχρεων προσωπικών ιατρών",
                              "ΕΚΔΟΣΗ ΟΡΙΣΤΙΚΩΝ ΑΠΟΤΕΛΕΣΜΑΤΩΝ ΠΡΟΣΚΛΗΣΗΣ ΥΠΟΧΡΕΩΝ ΠΡΟΣΩΠΙΚΩΝ ΙΑΤΡΩΝ",
                              "ΠΑΡΑΤΑΣΗ ΠΑΡΑΜΟΝΗΣ ΠΡΟΣΩΠΙΚΟΥ ΙΑΤΡΟΥ"]}).to_excel(out / "decisions.xlsx", index=False)
    rows = [
        [5, "ΚΩΔΙΚΟΣ ΘΕΣΗΣ", "ΝΟΣΟΚΟΜΕΙΑ", "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ", "ΚΕΝΤΡΟ ΥΓΕΙΑΣ", "ΠΕΡΙΦΕΡΕΙΑΚΟ ΙΑΤΡΕΙΟ", "ΗΜΕΡΟΜΗΝΙΑ", ""],
        [5, "13.12", "Γ.Ν. ΤΡΙΠΟΛΗΣ", "ΑΡΚΑΔΙΑΣ", "Κ.Υ. ΔΗΜΗΤΣΑΝΑΣ", "Π.Ι. ΣΤΕΜΝΙΤΣΑ Β΄", "28/7/2026", "ΑΓΟΝΟ"],
        [5, "13.20", "Γ.Ν. ΤΡΙΠΟΛΗΣ", "ΑΡΚΑΔΙΑΣ", "Κ.Υ. ΔΗΜΗΤΣΑΝΑΣ", "# Π.Ι. ΒΥΤΙΝΑΣ", "ΚΕΝΗ", ""],
        [5, "13.30", "Γ.Ν. ΤΡΙΠΟΛΗΣ", "ΑΡΚΑΔΙΑΣ", "Κ.Υ. ΔΗΜΗΤΣΑΝΑΣ", "Π.Π.Ι. ΛΕΒΙΔΙΟΥ", "20/12/2026", ""],
        [5, "13.40", "Γ.Ν. ΤΡΙΠΟΛΗΣ", "ΑΡΚΑΔΙΑΣ", "Κ.Υ. ΔΗΜΗΤΣΑΝΑΣ", "Κ.Υ. ΔΗΜΗΤΣΑΝΑΣ Α΄", "ΚΕΝΗ", ""],
        [5, "13.50", "Γ.Ν. ΤΡΙΠΟΛΗΣ", "ΑΡΚΑΔΙΑΣ", "Κ.Υ. ΔΗΜΗΤΣΑΝΑΣ", "Π.Ι. ΠΡΟΦΗΤΗ ΗΛΙΑ ΠΛΟΙΑ", "ΚΕΝΗ", ""],
    ]
    pd.DataFrame(rows, columns=["page"] + [f"c{i}" for i in range(1, 8)]).to_excel(out / "raw" / "6" / "CALL-1.xlsx", index=False)
    pd.DataFrame([[2, "1/2026", "13.20", "Π.Ι. ΒΥΤΙΝΑΣ", "ΑΡΚΑΔΙΑΣ", "ΙΑΤΡΟΣ ΥΠΟΧΡΕΟΣ"], [2, "2/2026", "13.12", "Π.Ι. ΑΛΛΟΥ", "ΑΡΚΑΔΙΑΣ", ""]],
                 columns=["page"] + [f"c{i}" for i in range(1, 6)]).to_excel(out / "raw" / "6" / "RES-1.xlsx", index=False)
    ref = tmp_path / "ref"
    ref.mkdir()
    pd.DataFrame({"kind": ["Π.Ι.", "Π.Ι.", "Π.Ι."], "ype": [6, 6, 6], "name": ["Π.Ι. ΣΤΕΜΝΙΤΣΑΣ", "Π.Ι. ΒΥΤΙΝΑΣ", "Π.Ι. ΣΤΕΜΝΙΤΣΑΣ"],
                  "regional_unit": ["ΑΡΚΑΔΙΑΣ", "ΑΡΚΑΔΙΑΣ", "ΛΑΚΩΝΙΑΣ"], "dimos_code": ["5203", "5203", "6101"],
                  "municipality": ["ΔΗΜΟΣ ΓΟΡΤΥΝΙΑΣ", "ΔΗΜΟΣ ΓΟΡΤΥΝΙΑΣ", "ΔΗΜΟΣ ΑΛΛΟΣ"], "community": ["Στεμνίτσης", "Βυτίνης", "Στεμνίτσης"]}).to_excel(ref / "regional-surgeries-official.xlsx", sheet_name="surgeries", index=False)
    pd.DataFrame({"ype": [6], "name": ["Κέντρο Υγείας Δημητσάνας"]}).to_excel(ref / "health-centres-official.xlsx", sheet_name="centres", index=False)
    elstat = [["Α/Α", "Επίπεδο", "", "", "Κωδικός", "Περιγραφή", "Πληθυσμός"],
              [1, "4", "", "", "52", "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ ΑΡΚΑΔΙΑΣ", 1],
              [2, "5", "", "", "5204", "ΔΗΜΟΣ ΤΡΙΠΟΛΗΣ", 1],
              [3, "7", "", "", "52040101", "Τοπική Κοινότητα Λεβιδίου", 1],
              [4, "8", "", "", "5204010101", "Λεβίδιον,το", 1]]
    pd.DataFrame(elstat).to_excel(ref / "MON_PLI_DHM_OIKISN_2021.xlsx", index=False, header=False)
    path = vacancies.build(out, ref, today=__import__("datetime").date(2026, 12, 8))
    cur = pd.read_excel(path, sheet_name="current", dtype=str).fillna("")
    assert sorted(cur["code"]) == ["13.12", "13.30", "13.40"]
    st = cur.set_index("code")
    assert st.loc["13.12", "status"] == "κενή" and st.loc["13.12", "municipality"] == "ΔΗΜΟΣ ΓΟΡΤΥΝΙΑΣ" and st.loc["13.12", "label"] == "Περιφερειακό Ιατρείο Στεμνίτσης"
    assert st.loc["13.30", "status"] == "κενούμενη" and st.loc["13.30", "matched_by"] == "community of ELSTAT" and st.loc["13.30", "dimos_code"] == "5204"
    assert st.loc["13.40", "matched"] == "Κέντρο Υγείας Δημητσάνας"
    assert list(pd.read_excel(path, sheet_name="filled", dtype=str)["code"]) == ["13.20"]
    assert vacancies.kind_of("ΑΠΟΦΑΣΗ ΜΕΤΑΚΙΝΗΣΗΣ ΥΠΟΧΡΕΩΝ ΠΡΟΣΩΠΙΚΩΝ ΙΑΤΡΩΝ") == ""
    assert vacancies.kind_of("ΠΡΟΣΚΛΗΣΗ ΕΚΔΗΛΩΣΗΣ ΕΝΔΙΑΦΕΡΟΝΤΟΣ ΓΙΑ ΤΗΝ ΚΑΛΥΨΗ ΚΕΝΩΝ ΚΑΙ ΚΕΝΟΥΜΕΝΩΝ ΘΕΣΕΩΝ ΥΠΟΧΡΕΩΝ ΠΡΟΣΩΠΙΚΩΝ ΙΑΤΡΩΝ") == "call"


def test_summer_visitors_follow_the_elstat_tables(tmp_path):
    from openpyxl import Workbook

    from egsupf import summer

    folder = tmp_path / "summer" / "2024"
    folder.mkdir(parents=True)
    wb = Workbook()
    ws = wb.active
    ws.append(["ΕΤΟΣ", "ΠΕΡΙΦΕΡΕΙΑ", "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ", "ΔΗΜΟΣ", "ΔΙΑΝΥΚΤΕΡΕΥΣΕΙΣ ΗΜΕΔΑΠΟΙ", "ΔΙΑΝΥΚΤΕΡΕΥΣΕΙΣ ΑΛΛΟΔΑΠΟΙ", "ΔΙΑΝΥΚΤΕΡΕΥΣΕΙΣ ΣΥΝΟΛΟ"])
    ws.append(["2024", "", "ΠΕΡ. ΕΝΟΤ. ΘΑΣΟΥ", "ΔΗΜΟΣ ΘΑΣΟΥ", 100, 520, 620])
    ws.append(["2024", "", "ΠΕΡ. ΕΝΟΤ. ΡΟΔΟΠΗΣ", "ΔΗΜΟΙ ΚΟΜΟΤΗΝΗΣ &amp; ΙΑΣΜΟΥ", 50, 74, 124])
    ws.append(["2024", "", "ΠΕΡ. ΕΝΟΤ. ΡΟΔΟΠΗΣ", "ΣΥΝΟΛΟ", 0, 0, 744])
    wb.save(folder / summer.TABLES["15"])
    wb = Workbook()
    wb.remove(wb.active)
    for name, v in [("Ξενοδοχεία", 1000), ("Ενοικιαζόμενα", 400), ("Κάμπινγκ", 100)]:
        ws = wb.create_sheet(name)
        ws.append(["ΠΕΡΙΦΕΡΕΙΑ", "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ", "ΗΜΕΔΑΠΟΙ", "ΑΛΛΟΔΑΠΟΙ", "ΣΥΝΟΛΟ", "ΚΛΙΝΕΣ"])
        ws.append(["ΑΝΑΤΟΛΙΚΗ ΜΑΚΕΔΟΝΙΑ ΚΑΙ ΘΡΑΚΗ", "ΘΑΣΟΣ", 1, 1, 7, 1])
        ws.append(["ΑΝΑΤΟΛΙΚΗ ΜΑΚΕΔΟΝΙΑ ΚΑΙ ΘΡΑΚΗ", "TOTAL" if name == "Κάμπινγκ" else "ΣΥΝΟΛΟ", 0, 0, v, 0])
    wb.save(folder / summer.TABLES["04"])
    wb = Workbook()
    ws = wb.active
    ws.append(["ΠΕΡΙΦΕΡΕΙΑ", "Μεταβλητές", "Ιανουάριος", "Φεβρουάριος", "Μάρτιος", "Απρίλιος", "Μάιος", "Ιούνιος", "Ιούλιος", "Αύγουστος", "Σεπτέμβριος", "Οκτώβριος", "Νοέμβριος", "Δεκέμβριος"])
    ws.append(["ΑΝΑΤΟΛΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ ΚΑΙ ΘΡΑΚΗΣ", "Αφίξεις Σύνολο"] + [9] * 12)
    ws.append(["", "Διανυκτερεύσεις Σύνολο"] + [5] * 6 + [20, 20] + [5] * 4)
    wb.save(folder / summer.TABLES["13"])
    pd.DataFrame([{"table": "15", "file": "x", "url": "u", "page": "p", "year": 2024, "retrieved_at": "t"}]).to_excel(tmp_path / "summer" / "sources.xlsx", index=False)
    ref = tmp_path / "reference"
    ref.mkdir()
    rows = [["", "3", "", "", "", "ΠΕΡΙΦΕΡΕΙΑ ΑΝΑΤΟΛΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ ΚΑΙ ΘΡΑΚΗΣ", 0],
            ["", "4", "", "", "", "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ ΘΑΣΟΥ", 0],
            ["", "5", "", "", "401", "ΔΗΜΟΣ ΘΑΣΟΥ", 1000],
            ["", "4", "", "", "", "ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ ΡΟΔΟΠΗΣ", 0],
            ["", "5", "", "", "101", "ΔΗΜΟΣ ΚΟΜΟΤΗΝΗΣ", 3000],
            ["", "5", "", "", "103", "ΔΗΜΟΣ ΙΑΣΜΟΥ", 1000]]
    pd.DataFrame(rows).to_excel(ref / "MON_PLI_DHM_OIKISN_2021.xlsx", index=False, header=False)
    book = pd.read_excel(summer.build(tmp_path / "summer", ref), sheet_name=None)
    m = book["municipalities"].set_index("dimos_code")
    assert book["not matched"].empty
    assert m.loc[401, "all_to_hotel_factor"] == 1.5
    assert m.loc[401, "july_august_share"] == round(40 / 90, 4)
    assert m.loc[401, "visitors_per_night_july_august"] == round(620 * 1.5 * 40 / 90 / 62)
    assert m.loc[401, "visitors_per_100_residents"] == round(100 * 620 * 1.5 * 40 / 90 / 62 / 1000, 1)
    assert m.loc[101, "visitors_per_night_july_august"] == m.loc[103, "visitors_per_night_july_august"] == round(124 * 1.5 * 40 / 90 / 62)
    assert m.loc[101, "residents_2021"] == 4000
    assert m.loc[101, "together_with"] == "ΔΗΜΟΣ ΙΑΣΜΟΥ"


def test_official_centres_leave_out_the_prison_health_centre(tmp_path):
    from egsupf.primary import load_official

    rows = [
        {"ype": "2", "name": "Κέντρο Υγείας Νίκαιας", "address": "Α", "lon": 23.63, "lat": 37.96, "placed_by": "address", "source_url": "https://t", "retrieved": "2026-12-07"},
        {"ype": "2", "name": "Ειδικό Κέντρο Υγείας Κρατούμενων Κορυδαλλού", "address": "Β", "lon": 23.6495, "lat": 37.9844, "placed_by": "town", "source_url": "https://t", "retrieved": "2026-12-07"},
    ]
    book = tmp_path / "hc.xlsx"
    pd.DataFrame(rows).to_excel(book, sheet_name="centres", index=False)
    got = load_official(book)
    assert list(got["name"]) == ["Κέντρο Υγείας Νίκαιας"]



def test_official_names_replace_upper_case_names_in_string_columns():
    from egsupf import names

    df = pd.DataFrame({"Δήμος": pd.Series(["ΔΗΜΟΣ ΘΑΣΟΥ", "Άλλο"], dtype="string"), "n": [1, 2]})
    got = names.frame(df, {"ΔΗΜΟΣ ΘΑΣΟΥ": "Δήμος Θάσου"})
    assert list(got["Δήμος"]) == ["Δήμος Θάσου", "Άλλο"]
    assert list(got["n"]) == [1, 2]


def test_mount_athos_is_left_out_of_the_priority_ranking():
    from egsupf.data import aggregate

    cells = pd.DataFrame({
        "dimos_code": ["9901", "0101", "0102", "0103"],
        "population": [20.0, 100.0, 100.0, 100.0],
        "over65": [3.0, 30.0, 30.0, 30.0],
        "under15": [0.0, 10.0, 10.0, 10.0],
        "vulnerable": [3.0, 40.0, 40.0, 40.0],
        "dist_hospital_km": [50.0, 60.0, 10.0, 5.0],
        "burnt_share_pct": [0.0, 0.0, 0.0, 0.0],
        "flood_share": [0.0, 0.0, 0.0, 0.0],
        "underserved_30min": [3.0, 40.0, 0.0, 0.0],
    })
    t = aggregate(cells, "dimos_code", {"minutes": ["30min"]}, 0.25)
    assert not t.loc["9901", "robust_priority_minutes"]
    assert t.loc["0101", "robust_priority_minutes"]
    assert t.loc["9901", "share_underserved_30min"] == 1.0


def test_vacancy_labels_read_as_names_not_as_codes():
    from egsupf.vacancies import label, nicer, stem

    comms = pd.DataFrame([
        {"level": "community", "dimos_code": "0601", "community": "Νέας Βύσσης", "place": "Νέας Βύσσης", "stem": stem("ΝΕΑΣ ΒΥΣΣΗΣ")},
        {"level": "settlement", "dimos_code": "0601", "community": "Νέας Βύσσης", "place": "Κάψα", "stem": stem("ΚΑΨΑ")},
    ])
    assert label("Π.Ι.", "Π.Ι. (ΟΡΜΟΥ) ΚΟΡΘΙΟΥ", "Όρμου Κορθίου", "settlement of ELSTAT: Όρμος Κορθίου") == "Περιφερειακό Ιατρείο Όρμου Κορθίου"
    assert nicer("ΠΙ Ν. ΒΥΣΣΑΣ", "Π.Ι.", "ΠΙ Ν. ΒΥΣΣΑΣ", "0601", comms) == "Περιφερειακό Ιατρείο Νέας Βύσσης"
    assert nicer("Π.Ι. Καλλιθέας", "Π.Ι.", "Π.Ι. Καλλιθέας(Α)", "0601", comms) == "Περιφερειακό Ιατρείο Καλλιθέας"
    assert nicer("Περιφερειακό Ιατρείο Γαυρίου", "Π.Ι.", "Π.Ι. ΓΑΥΡΙΟΥ", "0601", comms) == "Περιφερειακό Ιατρείο Γαυρίου"


def test_upper_case_surgery_names_take_the_accents_of_elstat():
    from egsupf.vacancies import accent

    vocab = {"ΣΙΦΝΟΥ": "Σίφνου", "ΧΩΡΑΣ": "Χώρας", "ΚΥΘΝΟΥ": "Κύθνου", "ΜΑΡΑΘΟΚΑΜΠΟΥ": "Μαραθοκάμπου"}
    assert accent("ΣΙΦΝΟΥ", vocab) == "Σίφνου"
    assert accent("ΧΩΡΑΣ ΚΥΘΝΟΥ", vocab) == "Χώρας Κύθνου"
    assert accent("ΜΑΡΑΘΟΚΑΜΠ ΟΥ", vocab) == "Μαραθοκάμπου"
    assert accent("Β. ΧΙΟΣ", vocab) == "Β. ΧΙΟΣ"
    from egsupf.vacancies import nicer

    empty = pd.DataFrame(columns=["level", "dimos_code", "community", "place", "stem"])
    assert nicer("Πολυδύναμο Περιφερειακό Ιατρείο ΣΙΦΝΟΥ", "Π.Π.Ι.", "Π.Π.Ι. ΣΙΦΝΟΥ", "", empty, vocab) == "Πολυδύναμο Περιφερειακό Ιατρείο Σίφνου"


def test_surgery_names_follow_the_census_spelling_of_their_own_municipality():
    from egsupf.vacancies import accent, respell

    census = {"ΦΟΙΝΙΚΟΣ": "Φοίνικος", "ΔΡΥΟΠΙΔΟΣ": "Δρυοπίδος", "ΙΟΣ": "Ίος", "ΨΕΡΙΜΟΣ": "Ψέριμος", "ΓΡΑ": "Γρα", "ΛΥΓΙΑ": "Λυγιά", "ΑΥΛΩΝΑΣ": "Αύλωνας", "ΑΝΤΙΓΟΝΟΣ": "Αντίγονος", "ΚΟΝΙΣΚΟΣ": "Κονισκός", "ΤΡΙΦΥΛΛΙΑ": "Τριφύλλια"}
    assert respell("ΦΟΙΝΙΚΑ", census) == "Φοίνικα"
    assert respell("ΔΡΥΟΠΙΔΑΣ", census) == "Δρυοπίδας"
    assert respell("ΙΟΥ", census) == "Ίου"
    assert respell("ΨΕΡΙΜΟΥ", census) == "Ψερίμου"
    assert respell("ΑΝΤΙΓΟΝΟΥ", census) == "Αντιγόνου"
    assert respell("ΤΡΙΦΥΛΛΙΑΣ", census) is None
    assert accent("ΓΡΑ-ΛΥΓΙΑΣ", census) == "Γρα-Λυγιάς"
    assert accent("ΑΓ. ΚΟΥΜΑΝΙΟΥ", census, strict=True) is None
    assert accent("ΑΥΛΩΝΑΣ", [{"ΑΥΛΩΝΟΣ": "Αυλώνος"}, census]) == "Αυλώνας"
    assert accent("ΚΟΝΙΣΚΑΣ", [{"ΚΟΝΙΣΚΗΣ": "Κονίσκης"}, census]) == "Κονίσκας"
    assert accent("ΧΩΡΑΣ (ΙΟΥ)", [{"ΧΩΡΑΣ": "Χώρας"}, census]) == "Χώρας (Ίου)"


def test_map_keeps_the_official_name_when_a_word_is_not_in_the_census():
    from egsupf.site import surgery_name

    rs = pd.DataFrame({"name": ["Π.Ι. ΦΟΙΝΙΚΑ", "Π.Ι. ΚΟΥΜΑΝΙΟΥ"], "dimos_code": [6106.0, 6106.0], "community": ["Φοίνικος", None], "settlement": ["Φοίνικος", None]})
    assert surgery_name(rs.iloc[0], rs, None) == "Π.Ι. Φοίνικα"
    assert surgery_name(rs.iloc[1], rs, None) == "Π.Ι. ΚΟΥΜΑΝΙΟΥ"
