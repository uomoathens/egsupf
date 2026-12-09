import json
import urllib.error
import urllib.request

import numpy as np


def http_json(url: str, timeout: int = 300) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "egsupf-research"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def osrm_json(url: str, timeout: int = 300) -> dict:
    try:
        return http_json(url, timeout)
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
        try:
            body = json.loads(e.read().decode("utf-8"))
        except ValueError:
            raise e
        if body.get("code") in {"NoRoute", "NoSegment"}:
            return body
        raise


def _coords(points) -> str:
    return ";".join(f"{x:.6f},{y:.6f}" for x, y in points)


def available(service: str, probe, get=http_json) -> tuple[bool, str | None]:
    try:
        r = get(f"{service.rstrip('/')}/nearest/v1/driving/{probe[0]:.6f},{probe[1]:.6f}")
        return (r.get("code") == "Ok", None if r.get("code") == "Ok" else str(r.get("message") or r.get("code")))
    except Exception as exc:
        return False, str(exc)


def drive_minutes(origins, destinations, service: str, batch: int = 100, get=http_json, exclude: str | None = None, nearest: bool = False, where: bool = False):
    origins = np.asarray(origins, dtype=float).reshape(-1, 2)
    destinations = np.asarray(destinations, dtype=float).reshape(-1, 2)
    minutes = np.full(len(origins), np.inf)
    snapped = np.full(len(origins), np.nan)
    near = np.full(len(origins), -1, dtype=np.int64)
    located = np.full((len(origins), 2), np.nan)
    if len(origins) == 0 or len(destinations) == 0:
        return _out(minutes, near, snapped, located, nearest, where)
    dest = _coords(destinations)
    m = len(destinations)
    base = service.rstrip("/")
    for start in range(0, len(origins), batch):
        chunk = origins[start:start + batch]
        k = len(chunk)
        url = (
            f"{base}/table/v1/driving/{_coords(chunk)};{dest}"
            f"?sources={';'.join(str(i) for i in range(k))}"
            f"&destinations={';'.join(str(i) for i in range(k, k + m))}"
            "&annotations=duration"
            + (f"&exclude={exclude}" if exclude else "")
        )
        r = get(url)
        if r.get("code") != "Ok":
            raise RuntimeError(f"routing service answered {r.get('code')}: {r.get('message')}")
        d = np.array([[np.inf if v is None else float(v) for v in row] for row in r["durations"]], dtype=float)
        minutes[start:start + k] = d.min(axis=1) / 60.0
        near[start:start + k] = np.where(np.isfinite(d).any(axis=1), d.argmin(axis=1), -1)
        snapped[start:start + k] = [float(w.get("distance", np.nan)) for w in r.get("sources", [{}] * k)]
        located[start:start + k] = [w.get("location", [np.nan, np.nan]) for w in r.get("sources", [{}] * k)]
    return _out(minutes, near, snapped, located, nearest, where)


def _out(minutes, near, snapped, located, nearest, where):
    head = (minutes, near, snapped) if nearest else (minutes, snapped)
    return head + (located,) if where else head
