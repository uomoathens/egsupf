import datetime as dt
import html
import re
import time
import unicodedata
import urllib.request
from pathlib import Path

import pandas as pd

PAGE = "https://www.statistics.gr/el/statistics/-/publication/STO12/{year}"
TABLES = {"15": "hotels_by_municipality.xlsx", "04": "nights_by_regional_unit.xlsx", "13": "nights_by_region_month.xlsx"}
SUMMER = ("ΙΟΥΛΙΟΣ", "ΑΥΓΟΥΣΤΟΣ")
NIGHTS = 62


def norm(s) -> str:
    s = unicodedata.normalize("NFD", html.unescape("" if s is None else str(s)))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s.upper()).strip()


def _get(url: str, tries: int = 4) -> bytes:
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "egsupf (https://github.com/uomoathens/egsupf)"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def links(page: str) -> dict[str, str]:
    out = {}
    for href, text in re.findall(r'<a[^>]+href="([^"]*documentID=\d+[^"]*)"[^>]*>([\s\S]*?)</a>', page):
        label = re.sub(r"<[^>]+>", "", text).strip()
        m = re.match(r"^(\d{2})\s*\.", label)
        if m and m.group(1) in TABLES and m.group(1) not in out:
            out[m.group(1)] = html.unescape(href)
    return out


def fetch(out: Path, year: int | None = None) -> Path:
    out = Path(out)
    years = [year] if year else [dt.date.today().year - 1, dt.date.today().year - 2]
    for y in years:
        page = PAGE.format(year=y)
        found = links(_get(page).decode("utf-8", "replace"))
        if len(found) < len(TABLES):
            print(f"summer: {page} lists {sorted(found)}, not all of {sorted(TABLES)}")
            continue
        folder = out / str(y)
        folder.mkdir(parents=True, exist_ok=True)
        rows = []
        for key, url in sorted(found.items()):
            blob = _get(url)
            if not blob.startswith(b"PK"):
                raise RuntimeError(f"table {key} of {page} is not an Excel file")
            (folder / TABLES[key]).write_bytes(blob)
            rows.append({"table": key, "file": f"{y}/{TABLES[key]}", "url": url})
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
        pd.DataFrame(rows).assign(page=page, year=y, retrieved_at=now).to_excel(out / "sources.xlsx", index=False)
        print(f"summer: tables of {y} saved in {folder}")
        return folder
    raise RuntimeError("summer: no year of the ELSTAT publication STO12 has all the tables")


def _sheet(path: Path, sheet=0) -> pd.DataFrame:
    return pd.read_excel(path, sheet_name=sheet, header=None, dtype=str).fillna("")


def _col(t: pd.DataFrame, *words: str) -> tuple[int, dict]:
    for i in range(min(len(t), 40)):
        cells = [norm(c) for c in t.iloc[i]]
        if all(any(w in c for c in cells) for w in words):
            return i, {c: j for j, c in enumerate(cells) if c}
    raise RuntimeError(f"no header with {words}")


def _num(v) -> float:
    s = str(v).strip().replace(" ", "")
    try:
        return float(s)
    except ValueError:
        return float("nan")


def region_key(name: str) -> str:
    s = re.sub(r"\(.*?\)|^Π\.\s*|^ΠΕΡΙΦΕΡΕΙΑ\s+", "", norm(name)).strip()
    words = [w for w in re.split(r"[\s-]+", s) if w not in ("ΚΑΙ", "&")]
    return " ".join(w[:3] for w in words[:2])


def hotels(path: Path) -> pd.DataFrame:
    t = _sheet(path)
    h, cols = _col(t, "ΔΗΜΟΣ", "ΔΙΑΝΥΚΤΕΡΕΥΣΕΙΣ ΣΥΝΟΛΟ")
    c_pe = next(j for c, j in cols.items() if c.startswith("ΠΕΡΙΦΕΡΕΙΑΚΗ"))
    c_d = cols["ΔΗΜΟΣ"]
    c_n = cols["ΔΙΑΝΥΚΤΕΡΕΥΣΕΙΣ ΣΥΝΟΛΟ"]
    c_r = cols.get("ΠΕΡΙΦΕΡΕΙΑ")
    rows = []
    for _, r in t.iloc[h + 1:].iterrows():
        pe, d = norm(r.iloc[c_pe]), norm(r.iloc[c_d])
        if not d.startswith(("ΔΗΜΟΣ ", "ΔΗΜΟΙ ")):
            continue
        rows.append({"region": norm(r.iloc[c_r]) if c_r is not None else "", "unit": re.sub(r"^ΠΕΡ\.\s*ΕΝΟΤ\.\s*", "", pe), "label": d, "nights": _num(r.iloc[c_n])})
    return pd.DataFrame(rows)


def region_factor(path: Path) -> dict[str, float]:
    tot: dict[str, list] = {}
    book = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
    for k, (name, t) in enumerate(book.items()):
        t = t.fillna("")
        h, cols = _col(t, "ΣΥΝΟΛΟ")
        c_v = max(j for c, j in cols.items() if c == "ΣΥΝΟΛΟ")
        for _, r in t.iloc[h + 1:].iterrows():
            a, b = norm(r.iloc[0]), norm(r.iloc[1])
            if b in ("ΣΥΝΟΛΟ", "TOTAL") and a and a != "ΣΥΝΟΛΟ":
                v = _num(r.iloc[c_v])
                tot.setdefault(region_key(a), [0.0, 0.0, 0.0])[min(k, 2)] = 0.0 if v != v else v
    return {k: (sum(v) / v[0]) if v[0] > 0 else float("nan") for k, v in tot.items()}


def summer_share(path: Path) -> dict[str, float]:
    t = _sheet(path)
    h, cols = _col(t, "ΙΟΥΛΙΟΣ", "ΑΥΓΟΥΣΤΟΣ")
    months = [j for c, j in cols.items() if c in ("ΙΑΝΟΥΑΡΙΟΣ", "ΦΕΒΡΟΥΑΡΙΟΣ", "ΜΑΡΤΙΟΣ", "ΑΠΡΙΛΙΟΣ", "ΜΑΙΟΣ", "ΙΟΥΝΙΟΣ", "ΙΟΥΛΙΟΣ", "ΑΥΓΟΥΣΤΟΣ", "ΣΕΠΤΕΜΒΡΙΟΣ", "ΟΚΤΩΒΡΙΟΣ", "ΝΟΕΜΒΡΙΟΣ", "ΔΕΚΕΜΒΡΙΟΣ")]
    peak = [cols[m] for m in SUMMER]
    out, region = {}, ""
    for _, r in t.iloc[h + 1:].iterrows():
        if norm(r.iloc[0]):
            region = norm(r.iloc[0])
        if norm(r.iloc[1]) == "ΔΙΑΝΥΚΤΕΡΕΥΣΕΙΣ ΣΥΝΟΛΟ":
            year = sum(_num(r.iloc[j]) for j in months)
            out[region_key(region)] = sum(_num(r.iloc[j]) for j in peak) / year if year else float("nan")
    return out


def municipalities(path: Path) -> pd.DataFrame:
    x = pd.read_excel(path, header=None, dtype=str).fillna("")
    rows, region, unit = [], "", ""
    for r in x.itertuples(index=False):
        level, code, name, pop = str(r[1]).strip(), str(r[4]).strip(), str(r[5]).strip(), _num(r[6])
        if level == "3":
            region = norm(name)
        elif level == "4":
            unit = norm(name).replace("ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ ", "")
        elif level == "5":
            rows.append({"region": region, "unit": unit, "dimos_code": code, "elstat_name": name, "key": norm(name).replace("ΔΗΜΟΣ ", ""), "residents": pop})
    return pd.DataFrame(rows)


def _key(s: str) -> str:
    return re.sub(r"[^Α-Ω0-9]", "", norm(s))


def members(label: str, units: pd.DataFrame) -> list[int]:
    body = re.sub(r"^ΔΗΜΟ[ΙΣ]\s+", "", label)
    parts = [p.strip() for p in body.split("&")] if label.startswith("ΔΗΜΟΙ") else [body]
    hits = []
    for p in parts:
        k = _key(p)
        cand = units.index[units["key"].map(_key) == k].tolist()
        if not cand:
            cand = units.index[units["key"].map(_key).str.startswith(k) | units["key"].map(lambda v: k.startswith(_key(v)))].tolist()
        if len(cand) != 1:
            return []
        hits.append(cand[0])
    return hits


def build(out: Path, reference: Path = Path("data/reference")) -> Path:
    out = Path(out)
    src = pd.read_excel(out / "sources.xlsx", dtype=str)
    year = src["year"].iloc[0]
    folder = out / str(year)
    h = hotels(folder / TABLES["15"])
    factor = region_factor(folder / TABLES["04"])
    share = summer_share(folder / TABLES["13"])
    mun = municipalities(Path(reference) / "MON_PLI_DHM_OIKISN_2021.xlsx")
    rows, missing = [], []
    for r in h.itertuples():
        units = mun[mun["unit"].map(_key) == _key(r.unit)]
        if units.empty:
            units = mun[mun["unit"].map(lambda u: _key(u).startswith(_key(r.unit)))]
        idx = members(r.label, units)
        if not idx:
            missing.append({"label": r.label, "unit": r.unit, "reason": "municipality"})
            continue
        rk = region_key(mun.loc[idx[0], "region"])
        f, s = factor.get(rk, float("nan")), share.get(rk, float("nan"))
        if f != f or s != s or r.nights != r.nights:
            missing.append({"label": r.label, "unit": r.unit, "reason": "region " + rk})
            continue
        visitors = r.nights * f * s / NIGHTS
        res = float(mun.loc[idx, "residents"].sum())
        names = list(mun.loc[idx, "elstat_name"])
        for i in idx:
            rows.append({
                "dimos_code": mun.loc[i, "dimos_code"], "municipality": mun.loc[i, "elstat_name"], "published_as": r.label,
                "together_with": ", ".join(n for n in names if n != mun.loc[i, "elstat_name"]), "regional_unit": r.unit,
                "hotel_nights_year": int(r.nights), "all_to_hotel_factor": round(f, 4), "july_august_share": round(s, 4),
                "visitors_per_night_july_august": int(round(visitors)), "residents_2021": int(res),
                "visitors_per_100_residents": round(100 * visitors / res, 1) if res else None, "year": int(year),
            })
    table = pd.DataFrame(rows)
    path = out / "summer.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        table.to_excel(xw, sheet_name="municipalities", index=False)
        pd.DataFrame(missing, columns=["label", "unit", "reason"]).to_excel(xw, sheet_name="not matched", index=False)
        pd.DataFrame({"region": list(factor), "all_to_hotel_factor": [factor[k] for k in factor], "july_august_share": [share.get(k) for k in factor]}).to_excel(xw, sheet_name="regions", index=False)
        pd.DataFrame({"field": ["source", "year", "method"], "value": [
            "ELSTAT, STO12 Arrivals and nights in hotels, campings and short-stay accommodation, tables 15, 04 and 13",
            str(year),
            "visitors per night in July and August = hotel nights of the municipality in the year (table 15) x (all nights / hotel nights of its Region, table 04) x (July and August share of the nights of its Region, table 13) / 62; residents from the 2021 census; private short-term rentals are not covered by the survey",
        ]}).to_excel(xw, sheet_name="source", index=False)
    print(f"summer: {len(table)} municipalities, {len(missing)} labels not matched")
    return path
