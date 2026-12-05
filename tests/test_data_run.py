import json
import zipfile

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
        "LAU_ID": ["0001", "0002", "0003", "9999"],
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
    }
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
    summary = run(cfg, out, LocalFetcher(files))
    return summary, out


def test_totals_and_foreign_cells(result):
    summary, out = result
    assert summary["cells"] == 416
    assert summary["foreign_cells_dropped"] == 20
    assert summary["checks_passed"]
    assert summary["grid_label"] == "test version"
    assert summary["units"] == 3
    assert summary["landmasses"] == 2


def test_hospital_filter_and_island(result):
    summary, out = result
    assert summary["hospitals_used"] == 1
    assert summary["no_hospital_on_landmass"] == 160
    cells = gpd.read_file(out / "cells.gpkg")
    island = cells[cells["lau_id"] == "0003"]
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
        assert summary["underserved"][str(t)] == pytest.approx(cells.loc[d > t, "vulnerable"].sum())


def test_thrive_hazards_joined(result):
    summary, out = result
    assert summary["wildfire_years"] == [2021, 2022]
    assert summary["flood_cells"] == 3
    cells = gpd.read_file(out / "cells.gpkg")
    assert cells.loc[cells["lau_id"] == "0001", "burnt_share_pct"].iloc[0] == pytest.approx(1.0)
    assert cells.loc[cells["lau_id"] == "0003", "burnt_share_pct"].iloc[0] == pytest.approx(1.0)
    assert cells["flood_share"].max() == pytest.approx(0.5)


def test_robust_priority_is_the_island(result):
    summary, out = result
    units = pd.read_excel(out / "egsupf-data.xlsx", sheet_name="Units", dtype={"lau_id": str})
    top = units[units["robust_priority"]]
    assert list(top["lau_id"]) == ["0003"]
    assert units.loc[units["lau_id"] == "0001", "lau_population"].iloc[0] == 1000


def test_outputs_written(result):
    summary, out = result
    for name in ("cells.gpkg", "egsupf-data.xlsx", "summary.json", "sources.json", "preflight.json", "report.md"):
        assert (out / name).exists()
    sources = json.loads((out / "sources.json").read_text(encoding="utf-8"))
    assert {s["key"] for s in sources["retrieved"]} == {"municipalities", "regions", "grid", "hospitals", "schools", "thrive_wildfire", "thrive_flood"}
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "within tolerance" in report
    assert chr(8211) not in report and chr(8212) not in report
