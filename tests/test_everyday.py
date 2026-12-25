"""The jobs of references/everyday.md. Each block runs exactly as printed, then its result is compared with a value
worked out independently. The second half feeds each job the mistake it is meant to catch."""
import os
import re

import numpy as np
import pytest

from conftest import ROOT, SCRIPTS, make_raster

DOC = (ROOT / "skills" / "tellgis" / "references" / "everyday.md").read_text(encoding="utf-8")
JOBS = {m.group(1): m.group(2) for m in re.finditer(r"```python\n# job: (\w+)\n(.*?)```", DOC, re.S)}
X0, Y0 = 300000.0, 3700000.0                   # top-left corner used by conftest


@pytest.fixture()
def job(qgs, tmp_path, monkeypatch):
    """Runs a block of the document in an empty folder, with some of its parameters replaced."""
    import sys
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import gis_checks
    import processing
    import qgis.core
    gis_checks.FINDINGS.clear()
    for d in ("data", "rasters", "styles", "maps"):
        (tmp_path / d).mkdir(exist_ok=True)
    monkeypatch.chdir(tmp_path)

    def run(name, **params):
        ns = {k: getattr(qgis.core, k) for k in dir(qgis.core) if k.startswith("Q")}
        ns.update(os=os, processing=processing, check=gis_checks)
        head, body = JOBS[name].split("\n\n", 1)
        exec(head, ns)
        unknown = set(params) - set(ns)
        assert not unknown, f"not parameters of this job: {unknown}"
        ns.update(params)
        exec(body, ns)
        return ns
    run.check, run.codes = gis_checks, lambda: [f["rule"] for f in gis_checks.FINDINGS]
    return run


def box(x, y, w, h):
    """A rectangle, in metres from the top-left corner."""
    x0, y0, x1, y1 = X0 + x, Y0 - y, X0 + x + w, Y0 - y - h
    return f"POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))"


def layer(path, geoms, epsg=32630, **fields):
    """A GeoPackage with one column per keyword (text or number)."""
    from osgeo import ogr, osr
    ogr.UseExceptions()
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(path))
    lyr = ds.CreateLayer(os.path.basename(str(path))[:-5], srs, ogr.CreateGeometryFromWkt(geoms[0]).GetGeometryType())
    for k, v in fields.items():
        lyr.CreateField(ogr.FieldDefn(k, ogr.OFTString if isinstance(v[0], str) else ogr.OFTReal))
    for i, g in enumerate(geoms):
        f = ogr.Feature(lyr.GetLayerDefn())
        for k, v in fields.items():
            if v[i] is not None:
                f.SetField(k, v[i])
        f.SetGeometry(ogr.CreateGeometryFromWkt(g))
        lyr.CreateFeature(f)
    ds = None
    return path


def table(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def rows(path):
    from qgis.core import QgsVectorLayer
    lyr = QgsVectorLayer(str(path), "r", "ogr")
    return [dict(zip([f.name() for f in lyr.fields()], f.attributes()), geom=f.geometry()) for f in lyr.getFeatures()]


COMMUNES = dict(geoms=[box(0, 0, 1000, 1000), box(1000, 0, 2000, 1000), box(0, 1000, 3000, 500)],
                name=["North", "East", "South"], code=["01", "02", "10"])


def test_the_document_links_its_thirteen_jobs():
    assert len(JOBS) == 13
    titles = {re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in re.findall(r"^## (.+)$", DOC, re.M)}
    for link in re.findall(r"\]\(#([^)]+)\)", DOC):
        assert link in titles, link


# ---------- done right: compared with values worked out by hand ----------

def test_points(job):
    layer("data/area.gpkg", ["POLYGON((-7 33,-5 33,-5 34,-7 34,-7 33))"], 4326)
    table("data/wells.csv", "id,lon,lat\n1,-6.10,33.50\n2,-6.20,33.60\n3,-5.90,33.40\n")
    job("points")
    got = [(round(r["geom"].asPoint().x(), 2), round(r["geom"].asPoint().y(), 2)) for r in rows("data/wells.gpkg")]
    assert got == [(-6.10, 33.50), (-6.20, 33.60), (-5.90, 33.40)] and job.codes() == []


def test_points_from_excel(job):
    from osgeo import ogr
    if ogr.GetDriverByName("XLSX") is None:
        pytest.skip("this GDAL cannot write Excel files")
    layer("data/area.gpkg", ["POLYGON((-7 33,-5 33,-5 34,-7 34,-7 33))"], 4326)
    ds = ogr.GetDriverByName("XLSX").CreateDataSource("data/wells.xlsx")
    sheet = ds.CreateLayer("Sheet1")
    sheet.CreateField(ogr.FieldDefn("lon", ogr.OFTReal))
    sheet.CreateField(ogr.FieldDefn("lat", ogr.OFTReal))
    for x, y in ((-6.10, 33.50), (-5.90, 33.40)):
        f = ogr.Feature(sheet.GetLayerDefn())
        f["lon"], f["lat"] = x, y
        sheet.CreateFeature(f)
    ds = sheet = None
    job("points", TABLE="data/wells.xlsx")
    assert [round(r["geom"].asPoint().x(), 2) for r in rows("data/wells.gpkg")] == [-6.10, -5.90] and job.codes() == []


def test_points_and_join_from_a_french_spreadsheet(job):
    layer("data/area.gpkg", ["POLYGON((-7 33,-5 33,-5 34,-7 34,-7 33))"], 4326)
    table("data/wells.csv", "id;lon;lat\n1;-6,10;33,50\n2;-5,90;33,40\n")
    job("points")
    assert [round(r["geom"].asPoint().y(), 2) for r in rows("data/wells.gpkg")] == [33.50, 33.40]
    layer("data/communes.gpkg", **COMMUNES)
    table("data/population.csv", "code;population\n01;10,5\n02;20\n10;30\n")
    job("join")
    assert {r["name"]: r["population"] for r in rows("data/communes_population.gpkg")}["North"] == 10.5


def test_no_usable_coordinate_at_all_stops(job):
    table("data/wells.csv", "id,lon,lat\n1,west,north\n")
    with pytest.raises(job.check.WrongResult, match="none of the 1 rows"):
        job("points")
    with pytest.raises(job.check.WrongResult, match="no column 'x'"):
        job("points", X="x")


def test_join(job):
    layer("data/communes.gpkg", **COMMUNES)
    table("data/population.csv", "code,population\n10,300\n01,1000\n02,2500\n")
    job("join")
    assert {r["name"]: r["population"] for r in rows("data/communes_population.gpkg")} == \
        {"North": 1000, "East": 2500, "South": 300}
    assert job.codes() == []


def test_buffer(job):
    layer("data/rivers.gpkg", [f"LINESTRING({X0} {Y0},{X0 + 4000} {Y0})", f"LINESTRING({X0} {Y0},{X0 + 4000} {Y0})"])
    job("buffer")
    exact = 2 * 500 * 4000 + np.pi * 500 ** 2           # two identical rivers count once
    assert job.check.area_of("data/rivers_500m.gpkg") == pytest.approx(exact, rel=0.002)


def test_areas(job):
    layer("data/communes.gpkg", **COMMUNES)
    layer("data/landuse.gpkg", [box(0, 0, 500, 1500), box(500, 0, 2500, 1500)], landuse=["forest", "crops"])
    ns = job("areas")
    assert {k: round(v, 6) for k, v in ns["hectares"].items()} == {
        ("North", "forest"): 50, ("North", "crops"): 50, ("East", "crops"): 200,
        ("South", "forest"): 25, ("South", "crops"): 125}


def test_count(job):
    layer("data/communes.gpkg", **COMMUNES)
    pts = [(100, 100), (900, 900), (1500, 500), (50, 1200)]
    layer("data/wells.gpkg", [f"POINT({X0 + x} {Y0 - y})" for x, y in pts])
    job("count")
    assert {r["name"]: r["count"] for r in rows("data/wells_by_commune.gpkg")} == {"North": 2, "East": 1, "South": 1}
    assert job.codes() == []


def test_nearest(job):
    layer("data/schools.gpkg", [f"POINT({X0} {Y0 - 300})", f"POINT({X0 + 5300} {Y0 - 400})"], name=["a", "b"])
    layer("data/roads.gpkg", [f"LINESTRING({X0 - 1000} {Y0},{X0 + 5000} {Y0})"])
    job("nearest")
    assert {r["name"]: round(r["distance"], 3) for r in rows("data/schools_to_road.gpkg")} == {"a": 300, "b": 500}


def test_slope(job):
    from osgeo import gdal
    y, x = np.mgrid[:60, :60] * 20.0
    make_raster("data/dem.tif", (1000 + 0.3 * x + 0.4 * y).astype("float32"), nodata=-9999)
    job("slope")
    s = gdal.Open("rasters/slope.tif").ReadAsArray()[2:-2, 2:-2]
    assert s == pytest.approx(np.degrees(np.arctan(0.5)), abs=0.01)        # a 3-4-5 plane


def valley(n=121, res=30.0):
    """A valley draining south, 50 columns wide between two ridges, with a hollow on the way. Its head is at row 8."""
    y, x = np.mgrid[:n, :n].astype(float)
    z = 500 + 6 * np.abs((x - 10) % 50 - 25) - 2 * np.abs(y - 8)
    z[40:44, 33:38] -= 30
    return z, res


def test_watershed(job):
    z, res = valley()
    make_raster("data/dem.tif", z.astype("float32"), res=res, nodata=-9999)
    job("watershed", OUTLET=(X0 + 36.5 * res, Y0 - 110.5 * res), SNAP=100)
    r = rows("data/basin.gpkg")[0]
    b = r["geom"].boundingBox()
    assert X0 + 10 * res <= b.xMinimum() and b.xMaximum() <= X0 + 61 * res   # stays between its ridges
    assert r["geom"].area() / 1e6 == pytest.approx(r["area_km2"], rel=1e-6)
    assert r["area_km2"] == pytest.approx(50 * 106 * res ** 2 / 1e6, rel=0.03)
    assert job.codes() == []


def test_watershed_agrees_with_a_slow_walk_downhill(job):
    """On a rough surface with its hollows filled, follow every cell downhill one by one and compare the basins."""
    import watershed as ws
    rng = np.random.default_rng(3)
    y, x = np.mgrid[:50, :50].astype(float)
    z = 300 - 3 * y + 2 * np.abs(x - 25) + rng.uniform(0, 4, (50, 50))
    basin, acc, (r, c), _ = ws.watershed(z, 10, 10, 44, 25, 60)
    to, order, edge, W = ws.drainage(z, 10, 10)
    target = (r + 1) * W + c + 1
    for i in range(50):
        for j in range(50):
            k = (i + 1) * W + j + 1
            for _ in range(5000):
                if k == target or to[k] < 0:
                    break
                k = to[k]
            assert (k == target) == basin[i, j]
    assert acc[r, c] == basin.sum()
    exits = np.array(to).reshape(edge.shape) == -1
    assert acc[(exits & edge)[1:-1, 1:-1]].sum() == 2500                    # all the water leaves the map


def test_zonal(job):
    layer("data/communes.gpkg", **COMMUNES)
    v = np.random.default_rng(1).uniform(200, 800, (75, 150)).astype("float32")
    make_raster("rasters/rainfall.tif", v)
    job("zonal")
    got = {r["name"]: (r["r_count"], r["r_mean"]) for r in rows("data/rainfall_by_commune.gpkg")}
    for name, part in (("North", v[:50, :50]), ("East", v[:50, 50:]), ("South", v[50:, :])):
        assert got[name][0] == part.size and got[name][1] == pytest.approx(part.astype(float).mean(), rel=1e-6)


def test_reproject_keeps_classes(job):
    from osgeo import gdal
    a = np.random.default_rng(2).choice([1, 3, 7], (60, 60)).astype("uint8")
    make_raster("data/landcover.tif", a, epsg=32629)
    job("reproject", PIXEL=20)
    got = set(np.unique(gdal.Open("data/landcover_utm.tif").ReadAsArray()).tolist())
    assert got == {1, 3, 7, 255}                                            # 255: the empty corners, no data


def test_choropleth(job):
    layer("data/communes_population.gpkg", population=[1000.0, 2500.0, 300.0], **COMMUNES)
    ns = job("choropleth", CLASSES=3)
    r = ns["renderer"].ranges()
    assert r[0].lowerValue() == pytest.approx(300 / 1.5, rel=0.01)
    assert r[-1].upperValue() == pytest.approx(2500 / 2.0, rel=0.01)
    assert os.path.exists("styles/density.qml") and job.codes() == []


def test_lost_zeros_are_put_back(job):
    layer("data/communes.gpkg", **COMMUNES)
    table("data/population.csv", "code,population\n1,10\n2,20\n10,30\n")
    job("join", KEY_VALUE="lpad(\"code\", 2, '0')")
    assert {r["code"]: r["population"] for r in rows("data/communes_population.gpkg")} == {"01": 10, "02": 20, "10": 30}


def test_print(job):
    from qgis.core import QgsApplication, QgsLayoutItemLegend, QgsLayoutItemPicture, QgsProject
    layer("data/communes_population.gpkg", population=[1000.0, 2500.0, 300.0], **COMMUNES)
    styled = job("choropleth", CLASSES=3)["layer"]
    classes = styled.renderer().ranges()
    assert len({r.symbol().color().name() for r in classes}) == 3
    project = QgsProject.instance()
    project.clear()
    project.setCrs(styled.crs())
    project.addMapLayer(styled)
    ns = job("print")
    assert job.codes() == [] and os.path.getsize("maps/density.pdf") > 1000
    from osgeo import gdal
    seen = gdal.Open("maps/density.png").ReadAsArray()[:3].reshape(3, -1)
    for r in classes:                                                          # each colour is really on the map
        c = r.symbol().color()
        assert (seen.T == [c.red(), c.green(), c.blue()]).all(axis=1).sum() > 5000
    legend = next(i for i in ns["layout"].items() if isinstance(i, QgsLayoutItemLegend))
    assert [n.name() for n in legend.model().rootGroup().findLayers()] == [styled.name()]
    assert os.path.isdir(os.path.join(QgsApplication.pkgDataPath(), "svg"))    # wrong on macOS before 2.0
    next(i for i in ns["layout"].items() if isinstance(i, QgsLayoutItemPicture)).setPicturePath("/nowhere/arrow.svg")
    job.check.printed(ns["layout"], "maps/density.png")
    assert job.codes() == ["GIS503"]
    project.clear()


def test_legend_of_small_values_can_be_read(job):
    layer("data/communes_population.gpkg", population=[0.301, 0.324, 0.339], **COMMUNES)
    ns = job("choropleth", CLASSES=3, VALUE='"population" * 1')                # keeps the layer alive
    styled = ns["layer"]
    classes = styled.renderer().ranges()
    labels = [c.label().replace(",", ".") for c in classes]
    assert labels == ["0.3 - 0.32", "0.32 - 0.33", "0.33 - 0.34"]              # one decimal would give 0.3 - 0.3
    for i in range(3):
        styled.renderer().updateRangeLabel(i, "0.3 - 0.3")
    with pytest.raises(job.check.WrongResult, match="same text in the legend"):
        job.check.colours(styled)


def test_one_colour_for_every_class_stops(job):
    layer("data/communes_population.gpkg", population=[1000.0, 2500.0, 300.0], **COMMUNES)
    styled = job("choropleth", CLASSES=3)["layer"]
    classes = styled.renderer().ranges()
    first = classes[0].symbol().clone()
    for i in range(3):
        styled.renderer().updateRangeSymbol(i, first.clone())
    with pytest.raises(job.check.WrongResult, match="drawn the same way"):
        job.check.colours(styled)


def test_atlas(job):
    from qgis.core import (QgsLayoutItemMap, QgsLayoutPoint, QgsLayoutSize, QgsPrintLayout, QgsProject, QgsVectorLayer)
    layer("data/communes.gpkg", **COMMUNES)
    project = QgsProject.instance()
    project.clear()
    zones = QgsVectorLayer("data/communes.gpkg", "Communes", "ogr")
    project.setCrs(zones.crs())
    project.addMapLayer(zones)
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("Map")
    m = QgsLayoutItemMap(layout)
    layout.addLayoutItem(m)
    m.attemptMove(QgsLayoutPoint(10, 10))
    m.attemptResize(QgsLayoutSize(150, 150))
    m.setExtent(zones.extent())
    project.layoutManager().addLayout(layout)
    job("atlas")
    names = sorted(os.listdir("maps/communes"))
    assert [n.split("_", 2)[2] for n in names if n.endswith(".png")] == ["North.png", "East.png", "South.png"]
    project.clear()


# ---------- the mistakes: each job has to notice its own ----------

def stops(job, code, name, **params):
    with pytest.raises(job.check.WrongResult, match=code):
        job(name, **params)


def test_swapped_coordinates_stop(job):
    layer("data/area.gpkg", ["POLYGON((-7 33,-5 33,-5 34,-7 34,-7 33))"], 4326)
    table("data/wells.csv", "id,lon,lat\n1,33.50,-6.10\n2,33.60,-6.20\n")
    stops(job, "GIS104", "points")


def test_rows_without_coordinates_are_counted(job):
    layer("data/area.gpkg", ["POLYGON((-7 33,-5 33,-5 34,-7 34,-7 33))"], 4326)
    table("data/wells.csv", "id,lon,lat\n1,-6.10,33.50\n2,,\n3,-5.90,33.40\n")
    job("points")
    assert job.codes() == ["GIS204"]


def test_lost_leading_zeros_stop(job):
    layer("data/communes.gpkg", **COMMUNES)
    table("data/population.csv", "code,population\n10,300\n1,1000\n2,2500\n")
    stops(job, "GIS201", "join")


def test_missing_and_repeated_keys_are_reported(job):
    layer("data/communes.gpkg", **COMMUNES)
    table("data/population.csv", "code,population\n01,1000\n01,500\n02,2500\n")
    job("join")
    assert sorted(job.codes()) == ["GIS202", "GIS203"]


@pytest.mark.parametrize("epsg,code", [(4326, "GIS101"), (3857, "GIS102")])
def test_measuring_in_the_wrong_system_stops(job, epsg, code):
    from osgeo import osr
    s, t = osr.SpatialReference(), osr.SpatialReference()
    s.ImportFromEPSG(4326)
    t.ImportFromEPSG(epsg)
    for x in (s, t):
        x.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    a, b = (osr.CoordinateTransformation(s, t).TransformPoint(*p)[:2] for p in ((-6.0, 33.5), (-5.9, 33.5)))
    layer("data/rivers.gpkg", [f"LINESTRING({a[0]} {a[1]},{b[0]} {b[1]})"], epsg)
    stops(job, code, "buffer")


def test_slope_on_a_dem_in_degrees_stops(job):
    make_raster("data/dem.tif", np.ones((20, 20), "float32"), epsg=4326, origin=(-6, 34), res=0.001)
    stops(job, "GIS101", "slope")


def test_overlapping_types_stop(job):
    layer("data/communes.gpkg", **COMMUNES)
    layer("data/landuse.gpkg", [box(0, 0, 700, 1500), box(500, 0, 2500, 1500)], landuse=["forest", "crops"])
    stops(job, "GIS302", "areas")


def test_points_outside_every_zone_are_reported(job):
    layer("data/communes.gpkg", **COMMUNES)
    layer("data/wells.gpkg", [f"POINT({X0 + 100} {Y0 - 100})", f"POINT({X0 + 2900} {Y0 + 50})"])
    job("count")
    assert job.codes() == ["GIS303"]


def test_averaged_classes_stop(job):
    make_raster("data/landcover.tif", np.random.default_rng(2).choice([1, 3, 7], (60, 60)).astype("uint8"), epsg=32629)
    job("reproject", PIXEL=20, METHOD="bilinear")
    with pytest.raises(job.check.WrongResult, match="GIS401"):
        job.check.same_classes("data/landcover.tif", "data/landcover_utm.tif")


def test_basin_cut_by_the_edge_is_reported(job):
    z, res = valley()
    make_raster("data/dem.tif", z[30:].astype("float32"), res=res, nodata=-9999)      # the head is off the map
    job("watershed", OUTLET=(X0 + 35.5 * res, Y0 - 80.5 * res), SNAP=100)
    assert job.codes() == ["GIS402"]


def test_outlet_beside_the_stream_is_reported(job):
    z, res = valley()
    make_raster("data/dem.tif", z.astype("float32"), res=res, nodata=-9999)
    job("watershed", OUTLET=(X0 + 20.5 * res, Y0 - 60.5 * res), SNAP=0)
    assert "GIS403" in job.codes()


def test_tiny_zones_are_reported(job):
    layer("data/communes.gpkg", [box(0, 0, 1000, 1000), box(1000, 0, 50, 50)], name=["big", "tiny"])
    make_raster("rasters/rainfall.tif", np.full((60, 60), 5, "float32"))
    job("zonal")
    assert job.codes() == ["GIS404"]


def test_a_raw_count_is_reported(job):
    layer("data/communes_population.gpkg", population=[1000.0, 2500.0, 300.0], **COMMUNES)
    job("choropleth", VALUE='"population"', CLASSES=3)
    assert job.codes() == ["GIS501"]


def test_invalid_shape_is_reported(job):
    layer("data/bow.gpkg", [f"POLYGON(({X0} {Y0},{X0 + 100} {Y0 - 100},{X0 + 100} {Y0},{X0} {Y0 - 100},{X0} {Y0}))"])
    assert len(job.check.valid("data/bow.gpkg")) == 1 and job.codes() == ["GIS301"]


def test_a_layer_without_a_system_stops(job):
    from qgis.core import QgsCoordinateReferenceSystem, QgsVectorLayer
    lost = QgsVectorLayer("Point", "no system", "memory")
    lost.setCrs(QgsCoordinateReferenceSystem())
    with pytest.raises(job.check.WrongResult, match="GIS103"):
        job.check.metres(lost)
