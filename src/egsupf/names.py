from pathlib import Path

import pandas as pd

BOOK = Path(__file__).resolve().parents[2] / "data" / "reference" / "official-names.xlsx"


def load(path: Path | None = None) -> dict:
    p = Path(path) if path else BOOK
    if not p.exists():
        return {}
    t = pd.read_excel(p, sheet_name="names", dtype=str).dropna(subset=["elstat_name", "name"])
    return {a.strip(): b.strip() for a, b in zip(t["elstat_name"], t["name"])}


def apply(obj, m: dict):
    if not m:
        return obj
    if isinstance(obj, str):
        return m.get(obj.strip(), obj)
    if isinstance(obj, list):
        return [apply(x, m) for x in obj]
    if isinstance(obj, tuple):
        return tuple(apply(x, m) for x in obj)
    if isinstance(obj, dict):
        return {k: apply(v, m) for k, v in obj.items()}
    return obj


def frame(df: pd.DataFrame, m: dict) -> pd.DataFrame:
    if not m:
        return df
    out = df.copy()
    for c in out.columns:
        if not pd.api.types.is_numeric_dtype(out[c]) and not pd.api.types.is_bool_dtype(out[c]):
            out[c] = out[c].map(lambda v: m.get(v.strip(), v) if isinstance(v, str) else v)
    return out
