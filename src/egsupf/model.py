import json
from datetime import datetime, timezone
from itertools import combinations
from math import factorial
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp

from egsupf import __version__

NUTS2 = {
    "EL30": "Attiki", "EL41": "Voreio Aigaio", "EL42": "Notio Aigaio", "EL43": "Kriti",
    "EL51": "Anatoliki Makedonia, Thraki", "EL52": "Kentriki Makedonia", "EL53": "Dytiki Makedonia",
    "EL54": "Ipeiros", "EL61": "Thessalia", "EL62": "Ionia Nisia", "EL63": "Dytiki Ellada",
    "EL64": "Sterea Ellada", "EL65": "Peloponnisos",
}

FEATURES = [
    ("population", "Residents"),
    ("share65", "Share aged 65+"),
    ("share15", "Share under 15"),
    ("employment", "Employment rate"),
    ("minutes", "Minutes to hospital"),
    ("island", "Sea crossing needed to reach a hospital"),
    ("burnt", "Burnt share of its regional unit"),
    ("flood", "Share under water in Storm Daniel"),
]


def adjacency(ix, iy, groups) -> sp.csr_matrix:
    ix = np.asarray(ix, dtype=np.int64)
    iy = np.asarray(iy, dtype=np.int64)
    groups = np.asarray(groups)
    n = len(ix)
    index = {(a, b): k for k, (a, b) in enumerate(zip(ix.tolist(), iy.tolist()))}
    rows, cols = [], []
    for k in range(n):
        a, b = ix[k], iy[k]
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                j = index.get((a + dx, b + dy))
                if j is not None and groups[j] == groups[k]:
                    rows.append(k)
                    cols.append(j)
    a = sp.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
    deg = np.asarray(a.sum(axis=1)).ravel()
    inv = sp.diags(1.0 / np.sqrt(deg))
    return (inv @ a @ inv).tocsr()


def init(n_in: int, hidden: int, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    return {
        "W1": rng.normal(0, np.sqrt(2.0 / n_in), (n_in, hidden)),
        "b1": np.zeros(hidden),
        "W2": rng.normal(0, np.sqrt(2.0 / hidden), (hidden, hidden)),
        "b2": np.zeros(hidden),
        "Wo": rng.normal(0, np.sqrt(1.0 / hidden), (hidden, 1)),
        "bo": np.zeros(1),
    }


def forward(params: dict, A, X):
    AX = A @ X
    Z1 = AX @ params["W1"] + params["b1"]
    H1 = np.maximum(Z1, 0.0)
    AH1 = A @ H1
    Z2 = AH1 @ params["W2"] + params["b2"]
    H2 = np.maximum(Z2, 0.0)
    out = (H2 @ params["Wo"]).ravel() + params["bo"][0]
    return out, {"AX": AX, "Z1": Z1, "AH1": AH1, "Z2": Z2, "H2": H2}


def loss_and_grads(params: dict, A, X, y, w, mask, lam: float):
    out, c = forward(params, A, X)
    m = mask.astype(float)
    denom = float((w * m).sum())
    r = out - y
    loss = float((w * m * r * r).sum() / denom)
    reg = lam * sum(float((params[k] ** 2).sum()) for k in ("W1", "W2", "Wo"))
    g = (2.0 * w * m * r / denom)[:, None]
    grads = {"Wo": c["H2"].T @ g + 2 * lam * params["Wo"], "bo": g.sum(axis=0)}
    gH2 = g @ params["Wo"].T
    gZ2 = gH2 * (c["Z2"] > 0)
    grads["W2"] = c["AH1"].T @ gZ2 + 2 * lam * params["W2"]
    grads["b2"] = gZ2.sum(axis=0)
    gH1 = A.T @ (gZ2 @ params["W2"].T)
    gZ1 = gH1 * (c["Z1"] > 0)
    grads["W1"] = c["AX"].T @ gZ1 + 2 * lam * params["W1"]
    grads["b1"] = gZ1.sum(axis=0)
    return loss + reg, loss, grads


def train(A, X, y, w, mask, hidden=16, epochs=400, lr=0.01, lam=1e-4, seed=7):
    params = init(X.shape[1], hidden, seed)
    m = {k: np.zeros_like(v) for k, v in params.items()}
    v = {k: np.zeros_like(p) for k, p in params.items()}
    b1, b2, eps = 0.9, 0.999, 1e-8
    history = []
    for t in range(1, epochs + 1):
        total, data_loss, g = loss_and_grads(params, A, X, y, w, mask, lam)
        for k in params:
            m[k] = b1 * m[k] + (1 - b1) * g[k]
            v[k] = b2 * v[k] + (1 - b2) * g[k] ** 2
            mh = m[k] / (1 - b1 ** t)
            vh = v[k] / (1 - b2 ** t)
            params[k] = params[k] - lr * mh / (np.sqrt(vh) + eps)
        if t == 1 or t % 50 == 0 or t == epochs:
            history.append({"epoch": t, "loss": total, "weighted_mse": data_loss})
    return params, history


def weighted_r2(y, yhat, w) -> float:
    mu = float((w * y).sum() / w.sum())
    ss_res = float((w * (y - yhat) ** 2).sum())
    ss_tot = float((w * (y - mu) ** 2).sum())
    return 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")


def linear_baseline(X, y, w, train_mask, lam=1e-4):
    Xb = np.column_stack([X, np.ones(len(X))])
    Xt = Xb[train_mask]
    wt = w[train_mask][:, None]
    beta = np.linalg.solve(Xt.T @ (wt * Xt) + lam * np.eye(Xb.shape[1]), Xt.T @ (wt[:, 0] * y[train_mask]))
    return Xb @ beta


def softmax(z):
    z = np.asarray(z, dtype=float)
    e = np.exp(z - z.max())
    return e / e.sum()


def shapley(params: dict, A, X, baseline=None) -> tuple[np.ndarray, np.ndarray]:
    n, M = X.shape
    baseline = np.zeros(M) if baseline is None else np.asarray(baseline, dtype=float)
    cache = {}

    def f(S):
        key = tuple(sorted(S))
        if key not in cache:
            Xs = np.tile(baseline, (n, 1))
            for k in key:
                Xs[:, k] = X[:, k]
            cache[key] = forward(params, A, Xs)[0]
        return cache[key]

    phi = np.zeros((n, M))
    for k in range(M):
        others = [j for j in range(M) if j != k]
        for size in range(M):
            wgt = factorial(size) * factorial(M - size - 1) / factorial(M)
            for S in combinations(others, size):
                phi[:, k] += wgt * (f(S + (k,)) - f(S))
    return f(()), phi


def select_sites(x, y, groups, score, radius_m: float, count: int) -> list[int]:
    order = np.argsort(-score, kind="stable")
    chosen = []
    taken = np.zeros(len(score), dtype=bool)
    for i in order:
        if taken[i] or not np.isfinite(score[i]):
            continue
        chosen.append(int(i))
        near = (groups == groups[i]) & ((x - x[i]) ** 2 + (y - y[i]) ** 2 <= radius_m ** 2)
        taken |= near
        if len(chosen) >= count:
            break
    return chosen


def features_frame(cells: pd.DataFrame) -> pd.DataFrame:
    pop = cells["population"].clip(lower=1)
    hosp = np.isfinite(cells["dist_hospital_km"].fillna(np.inf))
    minutes = cells["drive_min_hospital"] if "drive_min_hospital" in cells else cells["dist_hospital_km"]
    minutes = minutes.where(hosp & np.isfinite(minutes), 180.0).clip(upper=180.0)
    emp = cells["employment_rate"].astype(float)
    emp = emp.fillna(emp.median())
    return pd.DataFrame({
        "population": np.log1p(cells["population"]),
        "share65": cells["over65"] / pop,
        "share15": cells["under15"] / pop,
        "employment": emp.clip(0, 1.5),
        "minutes": minutes,
        "island": (~hosp).astype(float),
        "burnt": cells["burnt_share_pct"].fillna(0.0),
        "flood": cells["flood_share"].fillna(0.0),
    })


def _fmt(x, digits=0):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n/a"
    return f"{x:,.{digits}f}"


def _feature_text(key: str, label: str, value) -> str:
    v = float(value)
    if key == "island":
        return label
    if key == "minutes":
        return f"{label} ({v:.0f})" if v < 180 else f"{label} (sea crossing)"
    if key == "population":
        return f"{label} ({np.expm1(v):,.0f})"
    if key in ("share65", "share15", "employment", "flood"):
        return f"{label} ({v * 100:.0f} %)"
    if key == "burnt":
        return f"{label} ({v:.1f} %)"
    return label


def _pct(x, digits=0):
    if x is None or not np.isfinite(x):
        return "n/a"
    return f"{x * 100:.{digits}f} %"


def report(summary: dict, sites: pd.DataFrame, validation: pd.DataFrame) -> str:
    lines = [
        "# EGSUPF model step: what makes older people and children live beyond reach, and where a new service would reach most of them",
        "",
        "Generated automatically by `egsupf model` from the results of the data step.",
        "",
        "## What the network learns",
        "",
        f"Each of the {summary['cells']:,} inhabited 1 km cells is a node of a graph, joined to the cells around it on the same piece of land. Following the framework of the book, two graph layers pass information between neighbours, h_i(l+1) = ReLU( sum over j in N(i) of W(l) h_j(l) / sqrt(d_i d_j) + b(l) ), with each cell counted among its own neighbours. For each cell the network learns the share of residents aged 65+ or under 15 within {summary['catchment_km']:.0f} km on the same land who live beyond {summary['target_label']} of a public general hospital. The loss weighs each cell by the number of older people and children around it, L = sum of w_i (prediction_i minus share_i)^2, plus an L2 penalty on the weights (lambda = {summary['lambda']}). The priority of each cell is Alloc_i = softmax(W_o h_i + b_o). Every prediction is split exactly into the part each of the {len(summary['features'])} features adds, with Shapley values; the largest gap between a prediction and the sum of its parts is {summary['shapley_efficiency_gap']:.1e}.",
        "",
        "## Check on regions the network has not seen",
        "",
        f"The network is trained again with each of the {len(validation)} regions of Greece held out in turn, and judged on the held-out region only. A weighted linear model on the same features, without the graph, is judged the same way.",
        "",
        "| Region held out | Cells | Network, weighted R2 | Linear model, weighted R2 |",
        "| --- | --- | --- | --- |",
    ]
    for _, r in validation.iterrows():
        lines.append(f"| {r['region']} | {_fmt(r['cells'])} | {r['r2_network']:.3f} | {r['r2_linear']:.3f} |")
    better = int((validation["r2_network"] > validation["r2_linear"]).sum())
    lines += [
        f"| All regions, pooled | {_fmt(summary['cells'])} | {summary['r2_network_pooled']:.3f} | {summary['r2_linear_pooled']:.3f} |",
        "",
        (f"The network predicts better than the linear model on regions it has not seen, pooled and in {better} of {len(validation)} regions, so passing information between neighbouring cells adds to what each cell knows about itself. A negative R2 means the model does worse on that region than its own average would; in Attiki almost no one lives beyond reach, so there is very little to predict and any error weighs heavily." if summary["network_better"] else f"The network does not predict better than the linear model on regions it has not seen (better in {better} of {len(validation)} regions); its explanations are shown, but the linear model is as good a guide."),
        "",
        "## What drives the share beyond reach",
        "",
        "Mean absolute Shapley value of each feature over all cells, in percentage points of the share:",
        "",
        "| Feature | Mean absolute contribution |",
        "| --- | --- |",
    ]
    for f, lab in zip(summary["features"], summary["feature_labels"]):
        lines.append(f"| {lab} | {summary['mean_abs_shapley'][f] * 100:.1f} points |")
    lines += [
        "",
        f"## The {len(sites)} places where a new service would reach the most older people and children",
        "",
        ("These are the units of the plan (`results/plan`), chosen with road times; the network explains each of them." if summary.get("sites_from_plan") else ""),
        "",
        f"The network learns a share; the number of people it applies to is counted. Places are therefore chosen by the counted number of residents aged 65+ or under 15 within {summary['catchment_km']:.0f} km who live beyond {summary['target_label']}, one at a time, and every cell within {summary['catchment_km']:.0f} km of a chosen place on the same land is then set aside, so that no two places serve the same people. For each place the network gives its share and the features that raise it most. Choosing places by the predicted share times the counted residents would reach {_pct(summary['network_choice_reach_ratio'])} as many people, because in large towns a small error in a share applies to many residents; this is why the count decides. This is an extension of the framework of the book, whose allocation Alloc_i is still computed and reported for every cell and municipality.",
        "",
        "| Rank | Community | Municipality | Aged 65+ or under 15 beyond reach | Share counted | Share predicted | Features that raise it most |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for _, r in sites.iterrows():
        lines.append(f"| {r['rank']} | {r['community']} | {r['municipality']} | {_fmt(r['need_counted'])} | {_pct(r['share_counted'])} | {_pct(r['share_predicted'])} | {r['top_features']} |")
    lines += [
        "",
        "## Limits",
        "",
        "The share and the count come from the census grid and road times, so the network can only be as right as they are. A place on this list is where a service would reach most people; whether a hospital, a health centre or a mobile unit fits there is a decision for the health authorities. Shapley values are computed by setting features to their national median, so they explain each prediction against a typical Greek place: for a place on the mainland, the feature for a sea crossing adds nothing.",
        "",
    ]
    return "\n".join(lines)


def run(results: Path, out_dir: Path, epochs: int = 400, hidden: int = 16, lam: float = 1e-4, sites: int = 20, seed: int = 7) -> dict:
    import geopandas as gpd

    from egsupf.access import grouped_lattice_sum
    from egsupf.site import clean

    results = Path(results)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data_summary = json.loads((results / "summary.json").read_text(encoding="utf-8"))
    fam = data_summary.get("families", {})
    lead = fam.get("minutes") or fam.get("km")
    target_key = lead[len(lead) // 2]
    catchment_km = float(data_summary.get("catchment_km", 15))
    cells = gpd.read_file(results / "cells.gpkg", ignore_geometry=True)
    cells["lau_id"] = cells["lau_id"].astype(str)
    from egsupf.data import dimos_of_cells

    cells["dimos_code"] = dimos_of_cells(cells)
    if f"catchment_need_{target_key}" not in cells:
        raise KeyError(f"the data step has no catchment_need_{target_key}; run egsupf data first")
    comm = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Communities", dtype={"lau_id": str, "dimos_code": str})
    dim = pd.read_excel(results / "egsupf-data.xlsx", sheet_name="Municipalities", dtype={"dimos_code": str})
    cname = dict(zip(comm["lau_id"], comm["lau_name"].map(clean)))
    dname = dict(zip(dim["dimos_code"], dim["largest_community"].map(clean)))

    F = features_frame(cells)
    mu = F.mean()
    sd = F.std().replace(0, 1.0)
    X = ((F - mu) / sd).to_numpy()
    xy = cells[["x", "y"]].to_numpy()
    land = cells["landmass_id"].to_numpy()
    need = cells[f"catchment_need_{target_key}"].to_numpy(dtype=float)
    exposure = grouped_lattice_sum(xy, cells["vulnerable"].to_numpy(dtype=float), land, catchment_km * 1000.0, 1000.0)
    y = np.where(exposure > 0, need / np.where(exposure > 0, exposure, 1.0), 0.0)
    w = exposure / max(exposure.mean(), 1e-9)
    xmin, ymax = cells["x"].min(), cells["y"].max()
    ix = np.rint((cells["x"] - xmin) / 1000).astype(int).to_numpy()
    iy = np.rint((ymax - cells["y"]) / 1000).astype(int).to_numpy()
    A = adjacency(ix, iy, land)
    print(f"graph: {len(cells)} nodes, {A.nnz} links", flush=True)

    region2 = cells["region_id"].astype(str).str[:4].to_numpy()
    rows = []
    pooled_net = np.zeros(len(y))
    pooled_lin = np.zeros(len(y))
    for reg in sorted(set(region2)):
        hold = region2 == reg
        p, _ = train(A, X, y, w, ~hold, hidden=hidden, epochs=epochs, lam=lam, seed=seed)
        yn = forward(p, A, X)[0]
        yl = linear_baseline(X, y, w, ~hold)
        pooled_net[hold] = yn[hold]
        pooled_lin[hold] = yl[hold]
        rows.append({"region_code": reg, "region": f"{NUTS2.get(reg, reg)} ({reg})", "cells": int(hold.sum()), "r2_network": weighted_r2(y[hold], yn[hold], w[hold]), "r2_linear": weighted_r2(y[hold], yl[hold], w[hold])})
        print(f"held out {reg}: network {rows[-1]['r2_network']:.3f}, linear {rows[-1]['r2_linear']:.3f}", flush=True)
    validation = pd.DataFrame(rows)
    r2n = weighted_r2(y, pooled_net, w)
    r2l = weighted_r2(y, pooled_lin, w)

    params, history = train(A, X, y, w, np.ones(len(y), dtype=bool), hidden=hidden, epochs=epochs, lam=lam, seed=seed)
    pred = forward(params, A, X)[0]
    alloc = softmax(pred)
    base, phi = shapley(params, A, X, np.median(X, axis=0))
    gap = float(np.abs(base + phi.sum(axis=1) - pred).max())
    print(f"Shapley efficiency gap: {gap:.2e}", flush=True)

    plan_path = results.parent / "plan" / "summary.json"
    from_plan = plan_path.exists()
    if from_plan:
        chosen = [int(u["cell"]) for u in json.loads(plan_path.read_text(encoding="utf-8")).get("units", [])]
    else:
        chosen = select_sites(cells["x"].to_numpy(), cells["y"].to_numpy(), land, need, catchment_km * 1000.0, sites)
    by_network = select_sites(cells["x"].to_numpy(), cells["y"].to_numpy(), land, np.clip(pred, 0, 1) * exposure, catchment_km * 1000.0, sites)
    reach_ratio = float(need[by_network].sum() / need[chosen].sum()) if need[chosen].sum() > 0 else float("nan")
    labels = [f[1] for f in FEATURES]
    site_rows = []
    for rank, i in enumerate(chosen, start=1):
        contrib = phi[i]
        raw = F.iloc[i]
        up = [j for j in np.argsort(-contrib) if contrib[j] > 0.005 and not (FEATURES[j][0] in ("island", "flood", "burnt") and raw[FEATURES[j][0]] <= 0)][:2]
        site_rows.append({
            "rank": rank,
            "cell": int(i),
            "community": cname.get(cells.at[i, "lau_id"], cells.at[i, "lau_id"]),
            "municipality": dname.get(cells.at[i, "dimos_code"], cells.at[i, "dimos_code"]),
            "dimos_code": cells.at[i, "dimos_code"],
            "region": cells.at[i, "region_name"],
            "x": float(cells.at[i, "x"]),
            "y": float(cells.at[i, "y"]),
            "need_counted": float(need[i]),
            "exposure": float(exposure[i]),
            "share_counted": float(y[i]),
            "share_predicted": float(np.clip(pred[i], 0, 1)),
            "alloc_share": float(alloc[i]),
            "top_features": ", ".join(_feature_text(FEATURES[j][0], labels[j], raw[FEATURES[j][0]]) for j in up) if up else "none above 0.5 points",
            **{f"shap_{FEATURES[j][0]}": float(contrib[j]) for j in range(len(FEATURES))},
            **{f"value_{FEATURES[j][0]}": float(raw[FEATURES[j][0]]) for j in range(len(FEATURES))},
        })
    sites_df = pd.DataFrame(site_rows)
    cells_out = pd.DataFrame({"dimos_code": cells["dimos_code"], "alloc": alloc, "share_predicted": pred, "share_counted": y, "need_counted": need, "exposure": exposure})
    by_dimos = cells_out.groupby("dimos_code").apply(lambda d: pd.Series({
        "alloc_share": d["alloc"].sum(),
        "share_predicted": float((d["share_predicted"] * d["exposure"]).sum() / d["exposure"].sum()) if d["exposure"].sum() > 0 else float("nan"),
        "share_counted": float((d["share_counted"] * d["exposure"]).sum() / d["exposure"].sum()) if d["exposure"].sum() > 0 else float("nan"),
        "max_need_counted": d["need_counted"].max(),
    }), include_groups=False).reset_index()
    by_dimos["municipality"] = by_dimos["dimos_code"].map(dname)
    by_dimos = by_dimos.sort_values("alloc_share", ascending=False).reset_index(drop=True)
    mean_abs = {FEATURES[j][0]: float(np.abs(phi[:, j]).mean()) for j in range(len(FEATURES))}

    summary = {
        "egsupf_version": __version__,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "cells": int(len(cells)),
        "links": int(A.nnz),
        "target": f"share of residents aged 65+ or under 15 within {catchment_km:.0f} km beyond {target_key}",
        "target_key": target_key,
        "target_label": target_key.replace("min", " minutes").replace("km", " km"),
        "catchment_km": catchment_km,
        "features": [f[0] for f in FEATURES],
        "feature_labels": labels,
        "hidden": hidden,
        "epochs": epochs,
        "lambda": lam,
        "seed": seed,
        "r2_network_pooled": r2n,
        "r2_linear_pooled": r2l,
        "network_better": bool(r2n > r2l),
        "regions_network_better": int((validation["r2_network"] > validation["r2_linear"]).sum()),
        "regions": int(len(validation)),
        "r2_network_fit": weighted_r2(y, pred, w),
        "network_choice_reach_ratio": reach_ratio,
        "sites_from_plan": from_plan,
        "shapley_base": float(base[0]),
        "shapley_efficiency_gap": gap,
        "mean_abs_shapley": mean_abs,
        "validation": rows,
        "sites": site_rows,
        "history": history,
    }
    with pd.ExcelWriter(out_dir / "egsupf-model.xlsx") as xw:
        sites_df.to_excel(xw, sheet_name="Sites", index=False)
        validation.to_excel(xw, sheet_name="Validation", index=False)
        by_dimos.to_excel(xw, sheet_name="Municipalities", index=False)
        pd.DataFrame(history).to_excel(xw, sheet_name="Training", index=False)
        pd.DataFrame({"feature": [f[0] for f in FEATURES], "label": labels, "mean": mu.to_numpy(), "std": sd.to_numpy(), "mean_abs_shapley": [mean_abs[f[0]] for f in FEATURES]}).to_excel(xw, sheet_name="Features", index=False)
    (out_dir / "model.json").write_text(json.dumps({k: v.tolist() for k, v in params.items()} | {"features": [f[0] for f in FEATURES], "mean": mu.tolist(), "std": sd.tolist()}, indent=1), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "report.md").write_text(report(summary, sites_df, validation), encoding="utf-8")
    print(f"done: pooled R2 network {r2n:.3f}, linear {r2l:.3f}; {len(site_rows)} places", flush=True)
    return summary
