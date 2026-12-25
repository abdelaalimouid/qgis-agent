"""The star plot of tools/make_stars.py, drawn without the network."""
import importlib.util
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import pytest

spec = importlib.util.spec_from_file_location("make_stars", os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "make_stars.py"))
make_stars = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_stars)


@pytest.mark.parametrize("theme", make_stars.THEMES)
@pytest.mark.parametrize("size", make_stars.SIZES)
@pytest.mark.parametrize("days, count", [(1, 1), (50, 71), (400, 1234), (2000, 56789)])
def test_plot_is_valid_and_shows_the_total(theme, size, days, count):
    start = datetime(2026, 11, 5, tzinfo=timezone.utc)
    now = start + timedelta(days=days)
    totals = [[f"{start:%Y-%m-%d}", 1], [f"{now:%Y-%m-%d}", count]] if count > 1 else [[f"{start:%Y-%m-%d}", 1]]
    svg = make_stars.draw(theme, size, start, totals, {"v2.0.0": start + timedelta(days=days / 2)}, now)
    width, height = make_stars.SIZES[size]
    root = ET.fromstring(svg)
    texts = [t for t in root.iter("{http://www.w3.org/2000/svg}text")]
    assert f"{count:,}" in [t.text for t in texts]
    assert all(0 <= float(t.get("x")) <= width and 0 <= float(t.get("y")) <= height for t in texts)
