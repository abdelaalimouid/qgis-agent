"""The six maps of "Pick a request" on the website, made by running tellgis's own jobs on real data.

Usage: bash skills/tellgis/scripts/qgis_python.sh tools/make_ask_maps.py DATA_FOLDER WORK_FOLDER
Writes site/img/ask/*.webp and site/ask.js (the maps, the results and the exact lines the checks printed).
DATA_FOLDER holds sentinel2/ (B02, B03, B04, B08, SCL), park.gpkg, forest.gpkg, dem.tif and streams.geojson. The data is too
large for the repository: Sentinel-2 of 6 June 2026, Copernicus DEM, park and forests from OpenStreetMap.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "tellgis")
DATA, WORK = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
OUT = os.path.join(ROOT, "site", "img", "ask")
sys.path.insert(0, os.path.join(SKILL, "scripts"))
os.makedirs(OUT, exist_ok=True)
os.makedirs(os.path.join(WORK, "styles"), exist_ok=True)
os.chdir(WORK)

from qgis.core import *   # noqa: E402,F403
from qgis.PyQt.QtCore import QSize   # noqa: E402
from qgis.PyQt.QtGui import QColor, QPainter   # noqa: E402

app = QgsApplication([], False)
app.initQgis()
from processing.core.Processing import Processing   # noqa: E402

Processing.initialize()
import gis_checks as check   # noqa: E402
import numpy as np   # noqa: E402
import processing   # noqa: E402
from osgeo import gdal   # noqa: E402

gdal.UseExceptions()
UTM = QgsCoordinateReferenceSystem("EPSG:32630")
with open(os.path.join(SKILL, "references", "everyday.md"), encoding="utf-8") as doc:
    JOBS = dict(re.findall(r"```python\n# job: (\w+)\n(.*?)```", doc.read(), re.S))
ASKS = []


def job(name, layer_name=None, **params):
    """Runs a job as printed in the document. Returns its variables and the lines it printed."""
    ns = dict(globals())
    head, body = JOBS[name].split("\n\n", 1)
    exec(head, ns)
    ns.update(params)
    if layer_name:
        body = body.replace('"People per km2"', repr(layer_name))
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        exec(body, ns)
    return ns, [line.rstrip() for line in said.getvalue().splitlines() if line.strip()]


def vector(path, fill=None, line=None, width=0.0, blend=None):
    lyr = QgsVectorLayer(path, os.path.basename(path), "ogr")
    if lyr.geometryType() == QgsWkbTypes.LineGeometry:
        lyr.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
            {"line_color": line, "line_width": str(width), "capstyle": "round", "joinstyle": "round"})))
    else:
        lyr.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
            {"color": fill or "0,0,0,0", "style": "solid" if fill else "no", "outline_color": line or "0,0,0,0",
             "outline_width": str(width), "outline_style": "solid" if line else "no"})))
    if blend is not None:
        lyr.setBlendMode(blend)
    return lyr


def classes(path, steps):
    """A raster in classes: [(upper limit, colour), ...]."""
    lyr = QgsRasterLayer(path, "classes")
    ramp = QgsColorRampShader()
    ramp.setColorRampType(QgsColorRampShader.Discrete)
    ramp.setColorRampItemList([QgsColorRampShader.ColorRampItem(v, QColor(c)) for v, c in steps])
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(ramp)
    lyr.setRenderer(QgsSingleBandPseudoColorRenderer(lyr.dataProvider(), 1, shader))
    return lyr


def hills(blend=True, strength=1.0):
    path = "hills.tif"
    if not os.path.exists(path):
        processing.run("native:hillshade", {"INPUT": f"{DATA}/dem.tif", "Z_FACTOR": 1.6, "AZIMUTH": 315, "V_ANGLE": 42,
                                            "OUTPUT": path})
    lyr = QgsRasterLayer(path, "hills")
    grey = QgsSingleBandGrayRenderer(lyr.dataProvider(), 1)
    stretch = QgsContrastEnhancement(lyr.dataProvider().dataType(1))
    stretch.setContrastEnhancementAlgorithm(QgsContrastEnhancement.StretchToMinimumMaximum)
    stretch.setMinimumValue(60)
    stretch.setMaximumValue(205)
    grey.setContrastEnhancement(stretch)
    lyr.setRenderer(grey)
    lyr.resampleFilter().setZoomedInResampler(QgsBilinearRasterResampler())
    lyr.setOpacity(strength)
    if blend:
        lyr.setBlendMode(QPainter.CompositionMode_Multiply)
    return lyr


def natural(strength=1.0):
    path = "natural.tif"
    if not os.path.exists(path):
        parts, ref = [], None
        for b, lo, hi in (("B04", .03, .34), ("B03", .04, .27), ("B02", .02, .2)):
            ref = gdal.Open(f"{DATA}/sentinel2/{b}.tif")
            parts.append((np.clip((ref.ReadAsArray() - lo) / (hi - lo), 0, 1) ** .8 * 255).astype("uint8"))
        out = gdal.GetDriverByName("GTiff").Create(path, ref.RasterXSize, ref.RasterYSize, 3, gdal.GDT_Byte)
        out.SetGeoTransform(ref.GetGeoTransform())
        out.SetProjection(ref.GetProjection())
        for i, a in enumerate(parts, 1):
            out.GetRasterBand(i).WriteArray(a)
        out = None
    lyr = QgsRasterLayer(path, "natural")
    lyr.setOpacity(strength)
    return lyr


def picture(name, layers, centre, width_km):
    """A 6:7 map, 1080 pixels wide."""
    w = width_km * 1000
    m = QgsMapSettings()
    m.setLayers(layers)
    m.setDestinationCrs(UTM)
    m.setOutputSize(QSize(1080, 1260))
    m.setExtent(QgsRectangle(centre[0] - w / 2, centre[1] - w * 7 / 12, centre[0] + w / 2, centre[1] + w * 7 / 12))
    m.setBackgroundColor(QColor("#ffffff"))
    m.setFlag(QgsMapSettings.Antialiasing, True)
    r = QgsMapRendererSequentialJob(m)
    r.start()
    r.waitForFinished()
    r.renderedImage().save(os.path.join(OUT, name + ".webp"), "webp", 82)


def ask(name, words, result, said, where, legend=()):
    ASKS.append({"id": name, "ask": words, "result": result, "said": said, "where": where, "legend": list(legend)})


# ---- the data, prepared as an agent would
processing.run("native:fieldcalculator", {"INPUT": f"{DATA}/park.gpkg", "FIELD_NAME": "name", "FIELD_TYPE": 2, "FIELD_LENGTH": 0,
               "FIELD_PRECISION": 0, "FORMULA": "'Ifrane park'", "OUTPUT": "park.gpkg"})
fixed = processing.run("native:fixgeometries", {"INPUT": f"{DATA}/forest.gpkg", "OUTPUT": "memory:"})["OUTPUT"]
one = processing.run("native:dissolve", {"INPUT": fixed, "OUTPUT": "memory:"})["OUTPUT"]
processing.run("native:fieldcalculator", {"INPUT": one, "FIELD_NAME": "landuse", "FIELD_TYPE": 2, "FIELD_LENGTH": 0,
               "FIELD_PRECISION": 0, "FORMULA": "'forest'", "OUTPUT": "forest.gpkg"})
processing.run("native:reprojectlayer", {"INPUT": f"{DATA}/streams.geojson", "TARGET_CRS": UTM, "OUTPUT": "streams.gpkg"})
box = QgsVectorLayer("park.gpkg", "park", "ogr").extent()
PARK, SIZE = (301130, box.center().y()), 42.6         # as wide as the satellite image
total = check.area_of("park.gpkg") / 1e4
outline = vector("park.gpkg", line="#ffffff", width=0.9)

# 1. areas
ns, said = job("areas", ZONES="park.gpkg", TYPES="forest.gpkg", COVERS_EVERYTHING=False, OUT="parts.gpkg")
ha = sum(ns["hectares"].values())
picture("forest", [outline, vector("parts.gpkg", fill="#1f8a4c"), natural(.55)], PARK, SIZE)
ask("forest", "How much of the Ifrane park is forest?", f"{ha:,.0f} ha, {100 * ha / total:.0f} % of the park.", said,
    "Forests and park limits from OpenStreetMap", [["#1f8a4c", "Forest in the park"]])

# 2. vegetation
report = subprocess.run([sys.executable, os.path.join(SKILL, "scripts", "check_imagery.py"), f"{DATA}/sentinel2"],
                        capture_output=True, text=True).stdout.splitlines()
keep = [re.sub(r"\s{2,}", "  ", x.strip()) for x in report if re.match(r"\s*(formula|clouds|Summary)", x)]
red, nir = (gdal.Open(f"{DATA}/sentinel2/{b}.tif") for b in ("B04", "B08"))
r, n = red.ReadAsArray(), nir.ReadAsArray()
v = np.where((r > 0) & (n > 0), (n - r) / np.maximum(n + r, 1e-6), -9).astype("float32")
t = gdal.GetDriverByName("GTiff").Create("ndvi_all.tif", red.RasterXSize, red.RasterYSize, 1, gdal.GDT_Float32)
t.SetGeoTransform(red.GetGeoTransform())
t.SetProjection(red.GetProjection())
t.GetRasterBand(1).SetNoDataValue(-9)
t.GetRasterBand(1).WriteArray(v)
t = None
gdal.Warp("ndvi.tif", "ndvi_all.tif", cutlineDSName="park.gpkg", cutlineLayer="park", dstNodata=-9)
a = gdal.Open("ndvi.tif").ReadAsArray()
steps = [(.15, "#c9a26b", "Bare, under 0.15"), (.25, "#e9d9a6", "0.15 to 0.25"), (.35, "#bcd67c", "0.25 to 0.35"),
         (.5, "#5fa64a", "0.35 to 0.50"), (9, "#14613a", "Dense, over 0.50")]
inside = a[a > -9]
dense = (inside > .5).sum() * 400 / 1e4
picture("vegetation", [vector("park.gpkg", line="#33413c", width=0.5), classes("ndvi.tif", [s[:2] for s in steps]), natural(.3)], PARK, SIZE)
ask("vegetation", "Map the vegetation of the park in five classes.", f"Mean NDVI {inside.mean():.2f}. Dense vegetation covers {dense:,.0f} ha.",
    keep, "Copernicus Sentinel-2, 6 June 2026", [s[1:] for s in steps])

# 3. average per square
grid = processing.run("native:creategrid", {"TYPE": 2, "EXTENT": box, "HSPACING": 4000, "VSPACING": 4000, "CRS": UTM,
                                            "OUTPUT": "memory:"})["OUTPUT"]
processing.run("native:clip", {"INPUT": grid, "OVERLAY": "park.gpkg", "OUTPUT": "squares.gpkg"})
_, said = job("zonal", ZONES="squares.gpkg", RASTER="ndvi.tif", OUT="mean.gpkg")
ns, more = job("choropleth", LAYER="mean.gpkg", FIELD="r_mean", VALUE='"r_mean"', STYLE="styles/mean.qml",
               layer_name="mean vegetation")
shown = ns["renderer"].ranges()
legend = [[c.symbol().color().name(), c.label().replace(",", ".").replace(" - ", " to ")] for c in shown]
picture("squares", [vector("park.gpkg", line="#33413c", width=0.5), ns["layer"], natural(.3)], PARK, SIZE)
ask("squares", "Average it for each 4 km square.", f"{ns['layer'].featureCount()} squares, from {shown[0].lowerValue():.2f} to {shown[-1].upperValue():.2f}.",
    said + more, "Copernicus Sentinel-2, 6 June 2026", legend)

# 4. slope
_, said = job("slope", DEM=f"{DATA}/dem.tif", OUT="slope.tif")
s = gdal.Open("slope.tif").ReadAsArray()
steep = 100 * (s[s >= 0] > 20).mean()
steps = [(5, "#f4f1de", "Under 5°"), (10, "#f0cf8e", "5 to 10°"), (20, "#e39a57", "10 to 20°"), (30, "#b8503a", "20 to 30°"), (90, "#5e2233", "Over 30°")]
MASSIF, WIDE = (255500, 3711500), 24
picture("slope", [hills(strength=.6), classes("slope.tif", [x[:2] for x in steps])], MASSIF, WIDE)
ask("slope", "Make a slope map of the hills near Azrou.", f"{steep:.0f} % of the land is steeper than 20 degrees.", said,
    "Copernicus DEM, 30 m, over a 45 km square of which the map shows a part", [x[1:] for x in steps])

# 5. watershed
_, said = job("watershed", DEM=f"{DATA}/dem.tif", OUTLET=(256415.0, 3727155.0), OUT="basin.gpkg")
streams = vector("streams.gpkg", line="#2a78b8", width=0.7)
picture("watershed", [streams, vector("basin.gpkg", fill="63,143,202,105", line="#0f3f66", width=0.8), hills(False)], (255400, 3718800), 27)
ask("watershed", "Draw the watershed of this stream.", f"{check.area_of('basin.gpkg') / 1e6:,.1f} km² drain to that point.", said,
    "Copernicus DEM, 30 m", [["#8fbfe0", "Watershed"], ["#2a78b8", "Streams"]])

# 6. distance
ns, said = job("buffer", LAYER="streams.gpkg", OUT="near.gpkg")
picture("near", [streams, vector("near.gpkg", fill="231,169,60,150"), hills(False)], MASSIF, WIDE)
ask("near", "Show everything within 500 m of a stream.", f"{check.area_of('near.gpkg') / 1e4:,.0f} ha lie within 500 m of a stream.", said,
    "Copernicus DEM, 30 m, over a 45 km square of which the map shows a part", [["#edc16f", "Within 500 m"], ["#2a78b8", "Streams"]])

with open(os.path.join(ROOT, "site", "ask.js"), "w", encoding="utf-8") as f:
    f.write("// Generated by tools/make_ask_maps.py: real data, real results, and the lines the checks printed.\n"
            f"const ASKS = {json.dumps(ASKS, indent=1, ensure_ascii=False)};\n")
print(json.dumps(ASKS, indent=1, ensure_ascii=False))
sys.stdout.flush()
os._exit(0)
