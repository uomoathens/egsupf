import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = ["ype", "name", "regional_unit", "municipality_listed", "dimos_code", "municipality", "community", "settlement", "matched_by", "placed", "note"]
STOP = {"ΠΕΡΙΦΕΡΕΙΑΚΗ", "ΕΝΟΤΗΤΑ", "ΔΗΜΟΣ", "ΔΗΜΟΤΙΚΗ", "ΤΟΠΙΚΗ", "ΚΟΙΝΟΤΗΤΑ", "ΚΑΙ", "ΤΟ", "Η", "Ο", "ΟΙ", "ΤΑ", "ΤΟΥ", "ΤΗΣ", "ΤΩΝ"}


def upper(text) -> str:
    t = unicodedata.normalize("NFD", str(text))
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn").upper()
    return re.sub(r"\s+", " ", t).strip()


def tokens(text) -> list:
    t = re.sub(r"[-\u2013,/&()]", " ", upper(text))
    return [w for w in t.split(" ") if w and w not in STOP]


def same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    if a.endswith(".") or b.endswith("."):
        x, y = (a[:-1], b) if a.endswith(".") else (b[:-1], a)
        return len(x) >= 2 and y.startswith(x)
    p = 0
    for x, y in zip(a, b):
        if x != y:
            break
        p += 1
    return p >= 3 and p >= max(len(a), len(b)) - 3


def same_name(a, b) -> bool:
    x, y = tokens(a), tokens(b)
    return bool(x) and len(x) == len(y) and all(same_word(p, q) for p, q in zip(x, y))


def load(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name="surgeries", dtype={"dimos_code": str})
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise RuntimeError(f"the official list of regional surgeries lacks the columns {missing}")
    df = df[COLUMNS + [c for c in ("kind", "source") if c in df.columns]].copy()
    if "kind" not in df.columns:
        df["kind"] = "Π.Ι."
    if "source" not in df.columns:
        df["source"] = ""
    for c in ("dimos_code", "community", "settlement", "municipality", "note", "matched_by", "kind", "source"):
        df[c] = df[c].fillna("").astype(str)
    df["dimos_code"] = df["dimos_code"].str.replace(r"\.0$", "", regex=True).str.zfill(4).where(df["dimos_code"] != "", "")
    df["kind"] = df["kind"].where(df["kind"] != "", "Π.Ι.")
    df["placed"] = df["placed"].fillna(False).astype(bool)
    return df.reset_index(drop=True)


def _plain(name) -> str:
    return re.sub(r"^.*?(Κοινότητα|ΚΟΙΝΟΤΗΤΑ|Κοιν\.)\s+", "", str(name)).strip()


def place(listed: pd.DataFrame, cells: pd.DataFrame, names: dict) -> pd.DataFrame:
    out = listed.copy()
    out["lau_id"] = ""
    out["cell"] = -1
    out["x"] = np.nan
    out["y"] = np.nan
    out["placed_by"] = ""
    by_dimos = {str(d): g for d, g in cells.groupby(cells["dimos_code"].astype(str))}
    for i in out.index[out["placed"]]:
        r = out.loc[i]
        g = by_dimos.get(r["dimos_code"])
        if g is None or g.empty:
            out.at[i, "placed"] = False
            out.at[i, "note"] = "no inhabited 1 km square in its municipality"
            continue
        laus = list(dict.fromkeys(g["lau_id"].astype(str)))
        if r["matched_by"] == "municipality of ELSTAT":
            label = g["population"].astype(float).idxmax()
            out.at[i, "lau_id"] = str(g.loc[label, "lau_id"])
            out.at[i, "cell"] = int(cells.index.get_loc(label))
            out.at[i, "x"] = float(g.loc[label, "x"])
            out.at[i, "y"] = float(g.loc[label, "y"])
            out.at[i, "placed_by"] = "most populated square of its municipality"
            continue
        hit = [l for l in laus if same_name(r["community"], _plain(names.get(l, "")))]
        if len(hit) > 1:
            hit = [l for l in hit if tokens(r["community"]) == tokens(_plain(names.get(l, "")))] or hit
        how = "community"
        if len(hit) != 1:
            hit = [l for l in laus if same_name(r["settlement"], _plain(names.get(l, "")))]
            how = "settlement"
        if len(hit) != 1 and len(laus) == 1 and r["matched_by"] == "community of ELSTAT" and same_name(r["community"], r["municipality"].replace("ΔΗΜΟΣ", "")):
            hit, how = laus, "municipality"
        if len(hit) != 1:
            out.at[i, "placed"] = False
            out.at[i, "note"] = "its community has no inhabited 1 km square of its own on the census grid" if not hit else "several communities of the grid carry its name"
            continue
        sq = g[g["lau_id"].astype(str) == hit[0]]
        label = sq["population"].astype(float).idxmax()
        best = sq.loc[label]
        out.at[i, "lau_id"] = hit[0]
        out.at[i, "cell"] = int(cells.index.get_loc(label))
        out.at[i, "x"] = float(best["x"])
        out.at[i, "y"] = float(best["y"])
        out.at[i, "placed_by"] = f"most populated square of its {how}"
    return out


def coverage(placed: pd.DataFrame) -> pd.DataFrame:
    g = placed.groupby(["kind", "ype"])
    t = pd.DataFrame({"listed": g.size(), "placed": g["placed"].sum()}).reset_index()
    t["share"] = t["placed"] / t["listed"]
    return t
