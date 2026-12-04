"""trend.py: a known trend is found and tested, rainfall-driven change is told apart from water brought
in from elsewhere, and the warnings fire on the usual traps (partial years, unscaled values, mixed grids)."""
import csv
import json
import math

import numpy as np

from conftest import load_script, make_raster, run_script

tr = load_script("trend.py")
YEARS = list(range(2001, 2021))
SHAPE = (20, 30)


def test_theil_sen_and_mann_kendall_on_known_series():
    t = np.arange(2001, 2021, dtype=float)
    y = np.column_stack([0.5 + 0.02 * (t - 2001), np.r_[[0.3] * 19, 0.31], np.sin(t)])
    slope, p = tr.theil_sen_mk(y, t)
    assert abs(slope[0] - 0.02) < 1e-12 and p[0] < 1e-6
    assert p[2] > 0.05


def test_erfc_matches_math():
    for x in (0.0, 0.3, 1.0, 2.5, 5.0):
        assert abs(tr.erfc(x) - math.erfc(x)) < 2e-7


def test_parse_date():
    assert tr.parse_date("ndvi_2019-07-28.tif") == (2019, 7, 28)
    assert tr.parse_date("S2_20230727_NDVI.tif") == (2023, 7, 27)
    assert tr.parse_date("rain_2015.tif") == (2015, None, None)
    assert tr.parse_date("ndvi.tif") is None


def stack(tmp_path, fn, name="ndvi_{}.tif", years=YEARS):
    d = tmp_path / "ndvi"
    d.mkdir(exist_ok=True)
    for i, y in enumerate(years):
        make_raster(d / name.format(y), fn(i, y).astype("float32"))
    return d


def test_detects_a_known_trend(tmp_path):
    rng = np.random.default_rng(1)

    def fn(i, y):
        a = 0.3 + rng.normal(0, 0.005, SHAPE)
        a[:, :15] += 0.01 * i          # left half greens by 0.01 a year
        return a
    d = stack(tmp_path, fn)
    out = tmp_path / "t"
    r = run_script("trend.py", d, "--out", out, "--valid-range", "-1", "1")
    assert r.returncode == 0, r.stderr
    from osgeo import gdal
    slope = gdal.Open(f"{out}_slope.tif").ReadAsArray()
    signif = gdal.Open(f"{out}_signif.tif").ReadAsArray()
    assert abs(np.median(slope[:, :15]) - 0.01) < 0.001
    assert (signif[:, :15] == 1).mean() > 0.95
    assert (signif[:, 15:] == 0).mean() > 0.8


def rain_csv(tmp_path, values):
    p = tmp_path / "rain.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["year", "value"])
        w.writerows(zip(YEARS, values))
    return p


def test_rainfall_explains_a_rain_driven_trend(tmp_path):
    rng = np.random.default_rng(2)
    rain = np.linspace(400, 150, len(YEARS)) + rng.normal(0, 30, len(YEARS))   # a drying climate
    d = stack(tmp_path, lambda i, y: 0.08 + 0.0004 * rain[i] + rng.normal(0, 0.004, SHAPE))
    out = tmp_path / "t"
    r = run_script("trend.py", d, "--out", out, "--rain", rain_csv(tmp_path, rain))
    assert r.returncode == 0, r.stderr
    s = json.load(open(f"{out}_summary.json"))
    assert s["share_significant_decrease"] > 0.9          # the index falls with the rain
    assert s["rain"]["median_r2"] > 0.8
    from osgeo import gdal
    rp = gdal.Open(f"{out}_residual_p.tif").ReadAsArray()
    assert (rp < 0.05).mean() < 0.2                        # nothing left once rainfall is removed


def test_irrigated_greening_is_decoupled_from_rain(tmp_path):
    rng = np.random.default_rng(3)
    rain = 250 + rng.normal(0, 60, len(YEARS))
    d = stack(tmp_path, lambda i, y: 0.15 + 0.012 * i + rng.normal(0, 0.005, SHAPE))
    out = tmp_path / "t"
    r = run_script("trend.py", d, "--out", out, "--rain", rain_csv(tmp_path, rain))
    assert r.returncode == 0, r.stderr
    s = json.load(open(f"{out}_summary.json"))["rain"]
    assert abs(s["increasing_pixels_median_share_predicted_by_rain"]) < 0.2
    assert s["increasing_pixels_keeping_significant_residual_increase"] > 0.95
    assert "Increasing pixels: rainfall predicts" in r.stdout


def test_warns_on_partial_years_and_unscaled_values(tmp_path):
    d = tmp_path / "ndvi"
    d.mkdir()
    rng = np.random.default_rng(4)
    for y in YEARS:
        for m in (["03", "07"] if y != 2005 else ["03"]):          # 2005 has one date, the others two
            make_raster(d / f"ndvi_{y}-{m}-15.tif", (3000 + rng.normal(0, 50, SHAPE)).astype("float32"))
    r = run_script("trend.py", d, "--out", tmp_path / "t")
    assert r.returncode == 0, r.stderr
    assert "fewer dates than usual" in r.stdout and "2005" in r.stdout
    assert "scaled integers" in r.stdout


def test_season_keeps_only_those_months(tmp_path):
    d = tmp_path / "ndvi"
    d.mkdir()
    for i, y in enumerate(YEARS):
        make_raster(d / f"ndvi_{y}-01-15.tif", np.full(SHAPE, 0.9, "float32"))          # winter, no trend
        make_raster(d / f"ndvi_{y}-07-15.tif", np.full(SHAPE, 0.2 + 0.01 * i, "float32"))  # summer trend
    r = run_script("trend.py", d, "--out", tmp_path / "t", "--season", "06-09")
    assert r.returncode == 0, r.stderr
    s = json.load(open(f"{tmp_path / 't'}_summary.json"))
    assert abs(s["median_slope_per_decade"] - 0.1) < 1e-6


def test_refuses_mixed_grids(tmp_path):
    d = stack(tmp_path, lambda i, y: np.full(SHAPE, 0.3))
    make_raster(d / "ndvi_2021.tif", np.full((10, 10), 0.3, "float32"))
    r = run_script("trend.py", d, "--out", tmp_path / "t")
    assert r.returncode != 0
    assert "same grid" in (r.stderr + r.stdout)


def test_refuses_too_few_years(tmp_path):
    d = stack(tmp_path, lambda i, y: np.full(SHAPE, 0.3), years=YEARS[:5])
    r = run_script("trend.py", d, "--out", tmp_path / "t")
    assert r.returncode != 0 and "at least 8" in (r.stderr + r.stdout)
