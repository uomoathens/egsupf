import numpy as np
import pytest

from egsupf.roads import available, drive_minutes


def test_drive_minutes_batches_and_unreachable():
    calls = []

    def get(url):
        calls.append(url)
        q = url.split("?", 1)[1]
        src = q.split("sources=")[1].split("&")[0].split(";")
        rows = [[600.0, None] if i == "0" else [None, None] for i in src]
        return {"code": "Ok", "durations": rows, "sources": [{"distance": 3.0} for _ in src]}

    m, s = drive_minutes([[23.7, 37.9], [23.8, 38.0], [23.9, 38.1]], [[23.0, 38.0], [22.0, 39.0]], "http://x/", batch=2, get=get)
    assert len(calls) == 2
    assert calls[0].startswith("http://x/table/v1/driving/")
    assert "destinations=2;3" in calls[0]
    assert m[0] == pytest.approx(10.0)
    assert np.isinf(m[1])
    assert m[2] == pytest.approx(10.0)
    assert np.allclose(s, 3.0)


def test_drive_minutes_error():
    with pytest.raises(RuntimeError):
        drive_minutes([[0, 0]], [[1, 1]], "http://x", get=lambda u: {"code": "TooBig", "message": "too many"})


def test_available():
    assert available("http://x", (1, 2), lambda u: {"code": "Ok"}) == (True, None)
    ok, err = available("http://x", (1, 2), lambda u: (_ for _ in ()).throw(OSError("down")))
    assert ok is False and "down" in err
