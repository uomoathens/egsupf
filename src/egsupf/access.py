import numpy as np
from scipy.signal import convolve2d, fftconvolve
from scipy.spatial import cKDTree


def nearest_km(points, facilities, point_groups=None, facility_groups=None) -> np.ndarray:
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    facilities = np.asarray(facilities, dtype=float).reshape(-1, 2)
    out = np.full(len(points), np.inf)
    if len(points) == 0 or len(facilities) == 0:
        return out
    if point_groups is None:
        dist, _ = cKDTree(facilities).query(points)
        return dist / 1000.0
    point_groups = np.asarray(point_groups)
    facility_groups = np.asarray(facility_groups)
    for group in np.unique(point_groups):
        pmask = point_groups == group
        fmask = facility_groups == group
        if not fmask.any():
            continue
        dist, _ = cKDTree(facilities[fmask]).query(points[pmask])
        out[pmask] = dist / 1000.0
    return out


def disc(radius_m: float, cell_m: float) -> np.ndarray:
    k = int(np.floor(radius_m / cell_m))
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
    return ((xx * cell_m) ** 2 + (yy * cell_m) ** 2 <= radius_m ** 2 + 1e-6).astype(float)


def lattice_sum(points, values, radius_m: float, cell_m: float) -> np.ndarray:
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    values = np.asarray(values, dtype=float)
    if len(points) == 0:
        return np.zeros(0)
    ix = np.rint((points[:, 0] - points[:, 0].min()) / cell_m).astype(int)
    iy = np.rint((points[:, 1] - points[:, 1].min()) / cell_m).astype(int)
    grid = np.zeros((iy.max() + 1, ix.max() + 1))
    np.add.at(grid, (iy, ix), values)
    kernel = disc(radius_m, cell_m)
    if grid.size * kernel.size <= 4_000_000:
        conv = convolve2d(grid, kernel, mode="same")
    else:
        conv = fftconvolve(grid, kernel, mode="same")
    return np.round(conv[iy, ix], 6)


def grouped_lattice_sum(points, values, groups, radius_m: float, cell_m: float) -> np.ndarray:
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    values = np.asarray(values, dtype=float)
    groups = np.asarray(groups)
    out = np.zeros(len(points))
    for group in np.unique(groups):
        mask = groups == group
        out[mask] = lattice_sum(points[mask], values[mask], radius_m, cell_m)
    return out


def underserved(vulnerable, distance_km, threshold_km: float) -> np.ndarray:
    vulnerable = np.asarray(vulnerable, dtype=float)
    distance_km = np.asarray(distance_km, dtype=float)
    return np.where(distance_km > threshold_km, vulnerable, 0.0)


def top_set(keys, values, share: float) -> set:
    keys = list(keys)
    values = np.asarray(values, dtype=float)
    positive = values > 0
    if not positive.any():
        return set()
    n = max(1, int(np.ceil(share * len(values))))
    cut = np.sort(values)[::-1][n - 1]
    return {keys[i] for i in range(len(values)) if values[i] > 0 and values[i] >= cut - 1e-12}


def saturated(values, share: float) -> bool:
    values = np.asarray(values, dtype=float)
    n = max(1, int(np.ceil(share * len(values))))
    return int((values >= 1 - 1e-12).sum()) > n


def robust_top(keys, values_by_threshold: dict, share: float) -> set:
    usable = [v for v in values_by_threshold.values() if not saturated(v, share)] or list(values_by_threshold.values())
    sets = [top_set(keys, v, share) for v in usable]
    if not sets:
        return set()
    out = sets[0]
    for s in sets[1:]:
        out = out & s
    return out
