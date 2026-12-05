import numpy as np

from egsupf.access import disc, grouped_lattice_sum, lattice_sum, nearest_km, robust_top, top_set, underserved


def test_nearest_km_plain():
    d = nearest_km([[0, 0], [3000, 4000]], [[0, 0]])
    assert np.allclose(d, [0.0, 5.0])


def test_nearest_km_respects_landmass():
    d = nearest_km([[0, 0], [1000, 0]], [[0, 500]], point_groups=[1, 2], facility_groups=[1])
    assert d[0] == 0.5
    assert np.isinf(d[1])


def test_nearest_km_no_facilities():
    assert np.isinf(nearest_km([[0, 0]], np.zeros((0, 2)))).all()


def test_disc_counts_cells_within_radius():
    assert disc(1000, 1000).sum() == 5
    assert disc(1500, 1000).sum() == 9
    assert disc(2000, 1000).sum() == 13


def test_lattice_sum_matches_brute_force():
    rng = np.random.default_rng(1)
    pts = np.array([[1000 * i, 1000 * j] for i in range(12) for j in range(9)], dtype=float) + 500
    vals = rng.integers(0, 50, len(pts)).astype(float)
    got = lattice_sum(pts, vals, 2500, 1000)
    d = np.hypot(pts[:, None, 0] - pts[None, :, 0], pts[:, None, 1] - pts[None, :, 1])
    want = ((d <= 2500 + 1e-6) * vals[None, :]).sum(axis=1)
    assert np.allclose(got, want)


def test_grouped_lattice_sum_keeps_islands_apart():
    pts = [[0, 0], [1000, 0], [2000, 0]]
    got = grouped_lattice_sum(pts, [10, 20, 30], [1, 1, 2], 1000, 1000)
    assert np.allclose(got, [30, 30, 30])


def test_underserved_counts_beyond_threshold_and_no_hospital():
    got = underserved([10, 20, 30], [5, 50, np.inf], 30)
    assert np.allclose(got, [0, 20, 30])


def test_top_set_and_robust_top():
    keys = ["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"]
    v1 = np.array([9, 8, 1, 1, 1, 1, 1, 1, 1, 0], dtype=float)
    v2 = np.array([7, 1, 9, 1, 1, 1, 1, 1, 1, 0], dtype=float)
    assert top_set(keys, v1, 0.2) == {"a", "b"}
    assert robust_top(keys, {20: v1, 30: v2}, 0.2) == {"a"}


def test_top_set_ignores_zero():
    assert top_set(["a", "b"], [0, 0], 0.5) == set()
