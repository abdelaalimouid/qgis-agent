"""The tellgis command, the rules behind it, and everything generated from them. Runs with GDAL or rasterio."""
import contextlib
import importlib.util
import io
import json
import re
import shutil
import sys

import numpy as np
import pytest

from conftest import ROOT, SCRIPTS

sys.path.insert(0, str(ROOT))
from tellgis import cli   # noqa: E402

DEMO = ROOT / "tellgis" / "demo_data"
RULES = json.loads((SCRIPTS / "rules.json").read_text(encoding="utf-8"))


def run(*args):
    """Exit code and printed text of a command."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = cli.main([str(a) for a in args])
        except SystemExit as e:
            code = e.code
    return code, out.getvalue()


def report(folder, *args):
    code, text = run("check", folder, "--json", *args)
    return code, json.loads(text)


def impact(scene, index="NDVI"):
    r = next(i for i in scene["impact"] if i["index"] == index)
    return r["right"], {m["rule"]: m["value"] for m in r["mistakes"]}


def band(folder, pattern):
    """A demo band read without tellgis's own reader."""
    path = str(sorted((DEMO / folder).glob(pattern))[0])
    try:
        from osgeo import gdal
        gdal.UseExceptions()
        a = gdal.Open(path).ReadAsArray()
    except ImportError:
        import rasterio
        with rasterio.open(path) as s:
            a = s.read(1)
    a = a.astype(float)
    a[a <= 0] = np.nan
    return a


def nd(a, b):
    return float(np.nanmean(np.clip((a - b) / (a + b), -1, 1)))


# ---------- the figures, worked out again here ----------

def test_offset_applied_already():
    _, r = report(DEMO / "midelt_mirror")
    red, nir = band("midelt_mirror", "*B04.tif") / 1e4, band("midelt_mirror", "*B08.tif") / 1e4
    right, wrong = impact(r["scenes"][0])
    assert right == pytest.approx(nd(nir, red), abs=1e-4)
    assert wrong == {"SAT101": pytest.approx(nd(nir - .1, red - .1), abs=1e-4)}


def test_landsat_8_in_every_index():
    _, r = report(DEMO / "draa_landsat")
    b = {n: band("draa_landsat", f"LC08*SR_B{n}.TIF") * 0.0000275 - 0.2 for n in (2, 3, 4, 5, 6)}
    scene = next(s for s in r["scenes"] if "Landsat 8" in s["scene"])
    pairs = {"NDVI": ((5, 4), (4, 3)), "NDWI": ((3, 5), (2, 4)), "MNDWI": ((3, 6), (2, 5)), "NDMI": ((5, 6), (4, 5))}
    assert {i["index"] for i in scene["impact"]} == set(pairs)
    for name, ((a, c), (oa, oc)) in pairs.items():
        right, wrong = impact(scene, name)
        assert right == pytest.approx(nd(b[a], b[c]), abs=2e-3), name            # a few cloudy pixels are masked
        assert wrong["SAT201"] == pytest.approx(nd(b[oa], b[oc]), abs=2e-3), name


def test_stripes_as_zeros():
    _, r = report(DEMO / "draa_landsat")
    scene = next(s for s in r["scenes"] if "Landsat 7" in s["scene"])
    right, wrong = impact(scene)
    assert wrong["SAT204"] == pytest.approx(right * (1 - scene["missing %"] / 100), abs=1e-3)


def test_a_20_m_band_is_compared_on_its_own_grid(monkeypatch):
    ci = cli.checker()
    fine = np.arange(16, dtype=float).reshape(4, 4) + 1
    g10, g20 = {"gt": (0, 10, 0, 40, 0, -10), "shape": (4, 4)}, {"gt": (0, 20, 0, 40, 0, -20), "shape": (2, 2)}
    half = np.full((2, 2), 3.0)
    means = np.array([[3.5, 5.5], [11.5, 13.5]])
    assert ci.mean_index((fine, g10), (half, g20)) == pytest.approx(float(((means - 3) / (means + 3)).mean()))
    keep = np.ones((4, 4), bool)
    keep[0, 0] = False                                                         # one cloudy pixel removes its block
    assert ci.mean_index((fine, g10), (half, g20), keep) == pytest.approx(
        float(((means - 3) / (means + 3)).ravel()[1:].mean()))
    shifted = dict(g20, gt=(5, 20, 0, 40, 0, -20))
    assert ci.mean_index((fine, g10), (half, shifted)) is None


def test_a_mask_on_another_grid_is_matched_by_position(monkeypatch):
    """The mask was once skipped when its size was not exactly half: an unmasked mean was printed as right."""
    ci = cli.checker()
    codes = np.full((3, 3), 4.0)
    codes[0, 0] = 9
    monkeypatch.setattr(ci, "read_band", lambda p, area=None: (codes, {"gt": (0, 20, 0, 60, 0, -20), "wkt": "x",
                                                                       "shape": (3, 3)}, False))
    keep = ci.scl_clear("scl", {"gt": (0, 10, 0, 60, 0, -10), "wkt": "x", "shape": (5, 5)})
    assert keep.shape == (5, 5) and not keep[:2, :2].any() and keep.sum() == 21
    assert ci.scl_clear("scl", {"gt": (0, 10, 0, 60, 0, -10), "wkt": "other", "shape": (5, 5)}) is None


def test_no_right_value_when_a_mask_was_not_applied(tmp_path):
    for f in (DEMO / "forest_no_mask").iterdir():
        shutil.copy(f, tmp_path)
    shutil.copy(next(tmp_path.glob("*B02*.tif")), tmp_path / "T30STC_20240522T105621_MSK_CLDPRB_20m.tif")
    _, r = report(tmp_path)
    assert all("impact" not in s for s in r["scenes"])


def test_landsat_7_stripes_inside_an_area(tmp_path):
    """The share of missing data is measured inside the study area, with either raster library."""
    _, r = report(DEMO / "draa_landsat")
    whole = next(s for s in r["scenes"] if "Landsat 7" in s["scene"])["missing %"]
    assert whole == pytest.approx(100 * np.isnan(band("draa_landsat", "LE07*SR_B3.TIF")).mean(), abs=0.1)
    try:
        import rasterio
        from rasterio.warp import transform_bounds
        with rasterio.open(next((DEMO / "draa_landsat").glob("LE07*SR_B3.TIF"))) as s:
            w, so, e, n = transform_bounds(s.crs, "EPSG:4326", *s.bounds)
    except ImportError:
        from osgeo import gdal
        i = gdal.Info(str(next((DEMO / "draa_landsat").glob("LE07*SR_B3.TIF"))), format="json")["wgs84Extent"]
        x, y = zip(*i["coordinates"][0])
        w, so, e, n = min(x), min(y), max(x), max(y)
    mx = (w + e) / 2
    zone = tmp_path / "zone.geojson"
    zone.write_text(json.dumps({"type": "Polygon", "coordinates": [[[w, so], [mx, so], [mx, n], [w, n], [w, so]]]}))
    _, r = report(DEMO / "draa_landsat", "--area", zone)
    part = next(s for s in r["scenes"] if "Landsat 7" in s["scene"])["missing %"]
    a = band("draa_landsat", "LE07*SR_B3.TIF")
    assert part == pytest.approx(100 * np.isnan(a[:, :a.shape[1] // 2]).mean(), abs=2.5)


# ---------- the command ----------

def test_exit_codes(tmp_path):
    assert run("check", DEMO / "midelt_mirror")[0] == 0
    assert run(DEMO / "midelt_mirror")[0] == 0                                   # "check" may be left out
    assert run("check", DEMO / "midelt_mirror", "--strict")[0] == 1
    assert run("check", tmp_path / "nowhere")[0] == 2
    assert run()[0] == 2 and run("--help")[0] == 0
    assert run("explain", "SAT999")[0] == 2


def test_from_python(tmp_path):
    """tellgis.check() gives the same report as the command, prints nothing, and refuses a wrong path."""
    import tellgis
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        report = tellgis.check(DEMO / "midelt_mirror")
    assert out.getvalue() == ""
    assert report == json.loads(run("check", DEMO / "midelt_mirror", "--json")[1])
    assert "SAT101" in [f["rule"] for f in report["findings"]]
    with pytest.raises(NotADirectoryError):
        tellgis.check(tmp_path / "nothing")
    with pytest.raises(FileNotFoundError):
        tellgis.check(DEMO / "midelt_mirror", area=tmp_path / "nothing.geojson")


def test_the_pypi_page():
    """It is shown outside GitHub, so every link is complete, and the example is what the demo prints."""
    page = (ROOT / "docs" / "pypi.md").read_text(encoding="utf-8")
    assert all(u.startswith("https://") for u in re.findall(r"\]\(([^)]+)\)", page))
    example = re.search(r"```text\n(.*?)```", page, re.S).group(1)
    assert example.strip() in run("demo")[1]
    for option in re.findall(r"`(--[a-z-]+)", page):
        assert option in run("check", "--help")[1], option


def test_explain_version_rules_and_demo(tmp_path):
    code, text = run("explain", "gis401")
    assert code == 0 and RULES["GIS401"]["fix"] in text
    assert run("--version")[1].strip() == f"tellgis {cli.__version__}"
    assert all(c in run("rules")[1] for c in RULES)
    code, text = run("demo", "--keep", tmp_path / "scenes")
    assert code == 0 and "0.260" in text and (tmp_path / "scenes" / "midelt_mirror" / "item.json").exists()
    assert "a lower bound" in text                                              # the estimate is never called right


# ---------- the rules ----------

def test_every_rule_is_used_and_every_code_is_a_rule():
    used = set()
    for name in ("check_imagery.py", "gis_checks.py", "watershed.py"):
        used |= set(re.findall(r"\b(?:SAT|GIS)\d{3}\b", (SCRIPTS / name).read_text(encoding="utf-8")))
    assert used == set(RULES)
    for code, r in RULES.items():
        assert set(r) == {"level", "group", "title", "what", "effect", "fix"}, code
        assert r["level"] in ("error", "warning", "trap") and all(r.values()), code


def test_generated_pages_are_up_to_date():
    pytest.importorskip("PIL")
    pytest.importorskip("rasterio")
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "tools" / "build_site.py")
    site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(site)
    values = lambda s: json.loads(re.search(r"const VALUES = (.*);", s, re.S).group(1))   # noqa: E731
    for path, text in site.texts().items():
        now = (ROOT / path).read_text(encoding="utf-8")
        if path.endswith("spot.js"):                    # averaging differs in the last digit between GDAL versions
            for scene, v in values(text).items():
                assert values(now)[scene] == (pytest.approx(v, rel=0.03) if isinstance(v, dict) else v), scene
        else:
            assert now == text, f"run python tools/build_site.py ({path})"


def test_figures_quoted_in_the_readme_match_the_site():
    values = json.loads(re.search(r"const VALUES = (.*);", (ROOT / "site" / "spot.js").read_text(encoding="utf-8"),
                                  re.S).group(1))
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"Map A has {values['landcover']['ha_wrong']} ha" in text
    assert f"The real figure is {values['landcover']['ha_right']} ha" in text
    assert f"[{len(RULES)} mistakes it knows]" in text


def test_the_page_only_links_to_rules_and_images_that_exist():
    game = (ROOT / "site" / "game.js").read_text(encoding="utf-8")
    page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    assert set(re.findall(r'rule: "(\w+)"', game)) <= set(RULES)
    for name in re.findall(r'\["(\w+)", ', game):
        assert (ROOT / "site" / "img" / "spot" / f"{name}.webp").exists(), name
    for src in re.findall(r'(?:src|href)="((?!https?:|#)[^"]+\.\w+)"', page):
        assert (ROOT / "site" / src).exists(), src


def test_the_requests_shown_on_the_page_are_complete():
    asks = json.loads(re.search(r"const ASKS = (.*);", (ROOT / "site" / "ask.js").read_text(encoding="utf-8"), re.S)[1])
    page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    assert len(asks) == 6
    for a in asks:
        assert (ROOT / "site" / "img" / "ask" / f"{a['id']}.webp").exists(), a["id"]
        assert a["result"] and a["legend"] and a["said"], a["id"]
        assert not re.search(r"^(error|warning|stop)", "\n".join(a["said"]), re.M | re.I), a["id"]
    assert asks[0]["ask"] in page and asks[0]["result"] in page          # what people see without JavaScript


def test_opening_a_project_picks_the_right_program(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("open_project", SCRIPTS / "open_project.py")
    op = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(op)
    monkeypatch.setenv("QGIS_APP", str(tmp_path))
    assert op.command("a.qgz", "darwin") == ["open", "-a", str(tmp_path), "a.qgz"]
    for v in ("3.34", "3.44"):
        (tmp_path / f"QGIS {v}" / "bin").mkdir(parents=True)
        (tmp_path / f"QGIS {v}" / "bin" / "qgis-ltr.bat").write_text("")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert "3.44" in op.command("a.qgz", "win32")[2]
    monkeypatch.setattr(op.shutil, "which", lambda n: None)
    assert op.command("a.qgz", "linux") is None
    with pytest.raises(SystemExit, match="must exist"):
        op.main([str(tmp_path / "missing.qgz")])


@pytest.mark.skipif(sys.platform != "win32", reason="Windows launcher")
def test_windows_launcher_passes_arguments_and_exit_code(tmp_path):
    import os
    import subprocess
    if "QGIS_PYTHON_BAT" not in os.environ:
        pytest.skip("QGIS is not installed here")
    s = tmp_path / "a script.py"
    s.write_text("import sys, qgis.core; print(sys.argv[1:]); sys.exit(3)")
    r = subprocess.run(["cmd", "/c", str(SCRIPTS / "qgis_python.bat"), str(s), "two words", "x"], capture_output=True, text=True)
    assert r.returncode == 3 and "['two words', 'x']" in r.stdout, r.stdout + r.stderr
