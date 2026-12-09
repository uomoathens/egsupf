import json

from egsupf.teaser import FORBIDDEN, name_en, reduce, render


def full():
    d = {"code": "3002", "name": "Δήμος Αγράφων", "region": "Περιφέρεια Στερεάς Ελλάδας", "vul": 2779, "share": {"45min": 0.7988}, "count": {"45min": 2220}, "min": 72.2, "priority": True, "isl": False, "noHosp": 0, "topComm": [["Γρανίτσης", 1, 1, 1.0]], "pNear": [["Κέντρο Υγείας", "c", 1, 2.0]], "vac": [["Π.Ι.", "x", 1, 0, "", "ada", "5"]], "units": [[1, 2]]}
    s = {"code": "2501", "name": "Δήμος Σκιάθου", "region": "Περιφέρεια Θεσσαλίας", "vul": 1944, "share": {"45min": 1.0}, "count": {"45min": 1944}, "min": None, "priority": False, "isl": True, "noHosp": 5795}
    a = {"code": "1999", "name": "Άγιο Όρος (Αυτοδιοίκητο)", "region": "Άγιο Όρος (Αυτοδιοίκητο)", "vul": 0, "share": {}, "count": {}}
    return {"dimoi": [d, a, s], "under": {"45min": 318813.0, "60min": 163074.0}, "underShare": {"45min": 0.0841}, "noHosp": 178621.0, "hospitals": 117, "generated": "2026-12-09 09:26 UTC", "version": "0.16.6", "cells": [[1, 2, 3]], "communities": [["x"]], "plan": {"a": 1}, "disaster": {"b": 2}, "whatif": {"c": 3}}


def test_preview_keeps_only_three_figures_per_municipality():
    geom = {"type": "Polygon", "coordinates": [[[21.123456, 39.1], [21.2, 39.2], [21.3, 39.1], [21.123456, 39.1]]]}
    bounds = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"k": 0, "d": 0}, "geometry": geom}, {"type": "Feature", "properties": {"k": 0, "d": 1}, "geometry": geom}, {"type": "Feature", "properties": {"k": 1}, "geometry": geom}]}
    data, shape = reduce(full(), bounds)
    assert [r[0] for r in data["m"]] == ["Δήμος Αγράφων", "Δήμος Σκιάθου"]
    assert data["m"][0][4:10] == [2779, 2220, 79.9, 72, 1, 0]
    assert data["m"][1][7] is None and data["m"][1][10] == 5795
    assert data["prio"] == 1 and data["isl"] == 1 and data["n45"] == 318813
    assert [f["properties"] for f in shape["features"]] == [{"i": 0}]
    assert shape["features"][0]["geometry"]["coordinates"][0][0][0] == 21.1235
    html = render(data)
    for k in FORBIDDEN:
        assert f'"{k}"' not in html
    for word in ("Γρανίτσης", "Κέντρο Υγείας", "ada"):
        assert word not in html


def test_english_names_follow_elot_743():
    assert name_en("Δήμος Αγράφων") == "Municipality of Agrafon"
    assert name_en("Δήμος Σκιάθου") == "Municipality of Skiathou"
    assert name_en("Δήμος Αμπελοκήπων - Μενεμένης").startswith("Municipality of Ampelokipon")
