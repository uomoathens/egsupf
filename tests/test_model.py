import numpy as np
import pytest

from egsupf.model import adjacency, forward, init, loss_and_grads, select_sites, shapley, softmax, train, weighted_r2


def small():
    ix = np.array([0, 1, 2, 0, 1, 5, 6])
    iy = np.array([0, 0, 0, 1, 1, 0, 0])
    groups = np.array([1, 1, 1, 1, 1, 2, 2])
    return ix, iy, groups


def test_adjacency_is_symmetric_normalised_with_self_loops():
    ix, iy, groups = small()
    A = adjacency(ix, iy, groups).toarray()
    assert np.allclose(A, A.T)
    assert np.all(np.diag(A) > 0)
    assert A[0, 5] == 0 and A[4, 5] == 0
    deg = np.array([4, 5, 3, 3, 4, 2, 2], dtype=float)
    assert A[0, 1] == pytest.approx(1 / np.sqrt(deg[0] * deg[1]))


def test_gradients_match_finite_differences():
    ix, iy, groups = small()
    A = adjacency(ix, iy, groups)
    rng = np.random.default_rng(0)
    X = rng.normal(size=(7, 3))
    y = rng.normal(size=7)
    w = rng.uniform(0.5, 2, 7)
    mask = np.array([1, 1, 0, 1, 1, 1, 1], dtype=bool)
    p = init(3, 4, 1)
    for k in p:
        p[k] = p[k] + rng.normal(scale=0.3, size=p[k].shape)
    total, _, g = loss_and_grads(p, A, X, y, w, mask, 1e-3)
    eps = 1e-6
    for k in p:
        flat = p[k].reshape(-1)
        for idx in range(flat.size):
            old = flat[idx]
            flat[idx] = old + eps
            up = loss_and_grads(p, A, X, y, w, mask, 1e-3)[0]
            flat[idx] = old - eps
            dn = loss_and_grads(p, A, X, y, w, mask, 1e-3)[0]
            flat[idx] = old
            assert (up - dn) / (2 * eps) == pytest.approx(g[k].reshape(-1)[idx], rel=1e-4, abs=1e-7)


def test_training_reduces_loss_and_learns_a_graph_signal():
    rng = np.random.default_rng(3)
    ix = np.repeat(np.arange(20), 20)
    iy = np.tile(np.arange(20), 20)
    A = adjacency(ix, iy, np.zeros(400))
    X = rng.normal(size=(400, 2))
    y = (A @ (A @ X[:, 0]))
    w = np.ones(400)
    p, hist = train(A, X, y, w, np.ones(400, dtype=bool), hidden=8, epochs=300, lr=0.02, lam=0.0, seed=1)
    assert hist[-1]["weighted_mse"] < hist[0]["weighted_mse"] * 0.2
    assert weighted_r2(y, forward(p, A, X)[0], w) > 0.8


def test_shapley_is_exact():
    ix, iy, groups = small()
    A = adjacency(ix, iy, groups)
    rng = np.random.default_rng(5)
    X = rng.normal(size=(7, 4))
    p = init(4, 5, 2)
    base, phi = shapley(p, A, X)
    pred = forward(p, A, X)[0]
    assert np.allclose(base + phi.sum(axis=1), pred, atol=1e-10)
    Xz = X.copy()
    Xz[:, 2] = 0.0
    _, phi_z = shapley(p, A, Xz)
    assert np.allclose(phi_z[:, 2], 0.0, atol=1e-12)
    b = np.median(X, axis=0)
    base_b, phi_b = shapley(p, A, X, b)
    assert np.allclose(base_b + phi_b.sum(axis=1), pred, atol=1e-10)
    Xb = X.copy()
    Xb[:, 1] = b[1]
    assert np.allclose(shapley(p, A, Xb, b)[1][:, 1], 0.0, atol=1e-12)


def test_softmax_and_sites():
    a = softmax([0.0, np.log(3.0)])
    assert np.allclose(a, [0.25, 0.75])
    x = np.array([0.0, 1000.0, 20000.0, 21000.0, 0.0])
    y = np.zeros(5)
    g = np.array([1, 1, 1, 1, 2])
    score = np.array([5.0, 4.0, 3.0, 6.0, 1.0])
    assert select_sites(x, y, g, score, 15000.0, 10) == [3, 0, 4]


def test_greedy_coverage():
    from egsupf.plan import greedy

    covers = [np.array([0, 1, 2]), np.array([2, 3]), np.array([3, 4, 5]), np.array([], dtype=int)]
    w = np.array([1, 1, 1, 5, 1, 1], dtype=float)
    plan = greedy(covers, w, 5)
    assert [p["candidate"] for p in plan] == [2, 0]
    assert [p["gain"] for p in plan] == [7.0, 3.0]
