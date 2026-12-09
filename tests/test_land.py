import pytest

gpd = pytest.importorskip("geopandas")
from shapely.geometry import box

from egsupf.data import landmasses


def test_landmasses_join_narrow_channels_only():
    u = gpd.GeoDataFrame(geometry=[box(0, 0, 1000, 1000), box(1100, 0, 2000, 1000), box(5000, 0, 6000, 1000)], crs=3035)
    assert len(landmasses(u, 0)) == 3
    parts = landmasses(u, 250)
    assert len(parts) == 2
    assert sorted(parts["landmass_km2"].round(2)) == [1.0, 1.9]
