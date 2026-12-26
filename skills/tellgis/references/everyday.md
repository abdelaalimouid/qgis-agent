# Everyday QGIS jobs, each with its check

Thirteen jobs people do with menus, as code that runs in a step script (start from `scripts/pyqgis_template.py`). The menu path is given so the user can redo each one by hand. The parameters come first in each block, and the last lines are the check that catches the job's silent mistake. The project's tests run these blocks exactly as printed.

Every block uses:

```python
import os, sys
from qgis.core import *
import processing
sys.path.insert(0, SKILL_SCRIPTS)      # the skill's scripts folder
import gis_checks as check             # an "error" stops the script, a "warning" goes in the report
```

These are all the checks. A layer is a path or a loaded layer; you do not need to open `gis_checks.py`.

| Call | It makes sure that |
|---|---|
| `check.metres(layer)` | distances and areas come out in metres |
| `check.meet(a, b, near=False)` | the two layers cover the same place |
| `check.decimals(table, "x", "y")` | decimal commas are read; returns the table with `x_number` and `y_number` |
| `check.table_points(table, layer)` | every row of the table became a point |
| `check.join_keys(layer, field, table, field)` | the codes match, with their leading zeros |
| `check.valid(layer)` | no polygon is broken |
| `check.areas_add_up(parts, whole)` | the parts add up to the whole (layers, or areas in m²) |
| `check.all_counted(counts, field, points)` | every point fell in exactly one zone |
| `check.zones_covered(layer, count_field)` | each zone holds enough pixels |
| `check.same_classes(before, after)` | no class was invented by resampling |
| `check.not_a_raw_count(layer, field, expression)` | zones are not shaded by a raw total |
| `check.colours(layer)` | the classes can be told apart |
| `check.printed(layout, *files)` | the page is not empty and the files exist |
| `check.ok(text)`, `check.WrongResult(text)` | print a check of your own, or raise it to stop |

| The user says | Job |
|---|---|
| "put this Excel or CSV on a map" | [1](#1-a-table-with-coordinates-on-the-map) |
| "add these figures to the communes" | [2](#2-figures-from-a-table-added-to-a-layer) |
| "everything within 500 m of the river" | [3](#3-what-lies-within-a-distance) |
| "how much of each land use in each zone" | [4](#4-area-of-each-type-in-each-zone) |
| "how many wells per commune" | [5](#5-how-many-points-in-each-zone) |
| "how far is each school from a road" | [6](#6-distance-to-the-nearest-thing) |
| "slope map" | [7](#7-slope-from-an-elevation-model) |
| "the watershed of this point" | [8](#8-watershed-of-a-point) |
| "average rainfall, altitude or NDVI per zone" | [9](#9-average-of-a-raster-in-each-zone) |
| "put these rasters in the same system" | [10](#10-a-raster-in-another-coordinate-system) |
| "colour the communes by density" | [11](#11-zones-coloured-by-a-value) |
| "a map to print", "a PDF for my report" | [12](#12-a-map-to-print) |
| "one map per commune" | [13](#13-one-map-per-zone) |

An Excel file opens like a layer: `QgsVectorLayer("table.xlsx|layername=Sheet1", "table", "ogr")`. When a spreadsheet has touched the codes, look for lost leading zeros before anything else.

## 1. A table with coordinates on the map

Processing > Vector creation > Create points layer from table

```python
# job: points
TABLE = "data/wells.csv"
X, Y = "lon", "lat"                    # X is longitude or easting, Y is latitude or northing
TABLE_CRS = "EPSG:4326"                # the system the coordinates are written in
AREA = "data/area.gpkg"                # any layer of the study area, to check the points land in it
OUT = "data/wells.gpkg"

table = check.decimals(TABLE, X, Y)    # also reads the decimal commas of French spreadsheets
processing.run("native:createpointslayerfromtable", {"INPUT": table, "XFIELD": X + "_number", "YFIELD": Y + "_number",
               "TARGET_CRS": QgsCoordinateReferenceSystem(TABLE_CRS), "OUTPUT": OUT})
check.table_points(table, OUT)
check.meet(AREA, OUT)                  # latitude and longitude swapped would land far away
```

## 2. Figures from a table added to a layer

Processing > Vector general > Join attributes by field value

```python
# job: join
LAYER, KEY = "data/communes.gpkg", "code"
TABLE, TABLE_KEY = "data/population.csv", "code"
KEY_VALUE = f'"{TABLE_KEY}"'           # if the check finds lost zeros: f'lpad("{TABLE_KEY}", 2, \'0\')'
FIELDS = ["population"]                # columns to bring in, [] for all
OUT = "data/communes_population.gpkg"

table = processing.run("native:fieldcalculator", {"INPUT": QgsVectorLayer(TABLE, "table", "ogr"), "FIELD_NAME": "join_key",
                       "FIELD_TYPE": 2, "FIELD_LENGTH": 0, "FIELD_PRECISION": 0, "FORMULA": KEY_VALUE,
                       "OUTPUT": "memory:"})["OUTPUT"]                      # the key as text, so 01 stays 01
check.join_keys(LAYER, KEY, table, "join_key")
typed = processing.run("native:refactorfields", {"INPUT": table, "FIELDS_MAPPING": [
    {"name": f, "expression": f'"{f}"' if f == "join_key" else f"to_real(replace(\"{f}\", ',', '.'))",
     "type": 10 if f == "join_key" else 6, "length": 0, "precision": 0} for f in ["join_key"] + FIELDS],
    "OUTPUT": "memory:"})["OUTPUT"] if FIELDS else table
processing.run("native:joinattributestable", {"INPUT": LAYER, "FIELD": KEY, "INPUT_2": typed, "FIELD_2": "join_key",
               "FIELDS_TO_COPY": FIELDS, "METHOD": 1, "DISCARD_NONMATCHING": False, "OUTPUT": OUT})
```

`to_real` turns the listed columns into numbers. Leave a text column out of it.

## 3. What lies within a distance

Vector > Geoprocessing Tools > Buffer

```python
# job: buffer
LAYER = "data/rivers.gpkg"
DISTANCE = 500                         # metres
OUT = "data/rivers_500m.gpkg"

check.metres(LAYER)                    # in degrees or in Web Mercator, 500 would not be 500 m
processing.run("native:buffer", {"INPUT": LAYER, "DISTANCE": DISTANCE, "SEGMENTS": 25, "END_CAP_STYLE": 0,
               "JOIN_STYLE": 0, "DISSOLVE": True, "OUTPUT": OUT})   # dissolved: overlaps are not counted twice
print(f"area within {DISTANCE} m: {check.area_of(OUT) / 1e4:,.1f} ha")
```

## 4. Area of each type in each zone

Vector > Geoprocessing Tools > Intersection, then Statistics by categories

```python
# job: areas
ZONES, ZONE_NAME = "data/communes.gpkg", "name"
TYPES, TYPE_NAME = "data/landuse.gpkg", "landuse"
COVERS_EVERYTHING = True               # False when the types do not cover the zones completely
OUT = "data/landuse_by_commune.gpkg"

check.metres(ZONES)
check.meet(ZONES, TYPES)
zones, types = (processing.run("native:fixgeometries", {"INPUT": p, "OUTPUT": "memory:"})["OUTPUT"]
                for p in (ZONES, TYPES) if check.valid(p) is not None)
types = processing.run("native:reprojectlayer", {"INPUT": types, "TARGET_CRS": zones.crs(),
                                                 "OUTPUT": "memory:"})["OUTPUT"]
processing.run("native:intersection", {"INPUT": zones, "OVERLAY": types, "INPUT_FIELDS": [ZONE_NAME],
               "OVERLAY_FIELDS": [TYPE_NAME], "OUTPUT": OUT})
hectares = {}
for f in QgsVectorLayer(OUT, "parts", "ogr").getFeatures():
    k = (f[ZONE_NAME], f[TYPE_NAME])
    hectares[k] = hectares.get(k, 0) + f.geometry().area() / 1e4
for (zone, kind), ha in sorted(hectares.items()):
    print(f"{zone:20} {kind:20} {ha:12,.2f} ha")
if COVERS_EVERYTHING:
    check.areas_add_up(OUT, zones)
```

## 5. How many points in each zone

Vector > Analysis Tools > Count Points in Polygon

```python
# job: count
ZONES = "data/communes.gpkg"
POINTS = "data/wells.gpkg"
OUT = "data/wells_by_commune.gpkg"

check.meet(ZONES, POINTS)
processing.run("native:countpointsinpolygon", {"POLYGONS": ZONES, "POINTS": POINTS, "FIELD": "count", "OUTPUT": OUT})
check.all_counted(OUT, "count", POINTS)
```

## 6. Distance to the nearest thing

Processing > Vector general > Join attributes by nearest

```python
# job: nearest
LAYER = "data/schools.gpkg"
TARGET = "data/roads.gpkg"
OUT = "data/schools_to_road.gpkg"      # the distance is in the field "distance", in metres

check.metres(LAYER)
check.meet(LAYER, TARGET, near=True)
processing.run("native:joinbynearest", {"INPUT": LAYER, "INPUT_2": TARGET, "FIELDS_TO_COPY": [], "NEIGHBORS": 1,
               "DISCARD_NONMATCHING": False, "PREFIX": "near_", "OUTPUT": OUT})
```

This is a straight line, not a distance by road. When two targets are equally near, the feature appears twice: count the rows.

## 7. Slope from an elevation model

Raster > Analysis > Slope

```python
# job: slope
DEM = "data/dem.tif"                   # elevations in metres
OUT = "rasters/slope.tif"              # degrees

check.metres(DEM)                      # on a DEM in degrees, every slope comes out close to 90
processing.run("native:slope", {"INPUT": DEM, "Z_FACTOR": 1, "OUTPUT": OUT})
```

A DEM downloaded in degrees (SRTM, Copernicus) goes through job 10 first, with `METHOD = "bilinear"`.

## 8. Watershed of a point

GRASS r.watershed then r.water.outlet, when QGIS has GRASS. This script needs neither.

```python
# job: watershed
DEM = "data/dem.tif"
OUTLET = (412350.0, 3705120.0)         # X, Y in the DEM's system
SNAP = 300                             # metres to look for the stream around the point
OUT = "data/basin.gpkg"

import watershed
watershed.main([DEM, "--outlet", str(OUTLET[0]), str(OUTLET[1]), "--snap", str(SNAP), "--out", OUT])
```

It warns when the basin touches the edge of the elevation model (its area is then too small) and when the point is beside the stream.

## 9. Average of a raster in each zone

Raster > Zonal statistics

```python
# job: zonal
ZONES = "data/communes.gpkg"
RASTER = "rasters/rainfall.tif"
OUT = "data/rainfall_by_commune.gpkg"  # fields r_count and r_mean

check.meet(ZONES, RASTER)
processing.run("native:zonalstatisticsfb", {"INPUT": ZONES, "INPUT_RASTER": RASTER, "RASTER_BAND": 1,
               "COLUMN_PREFIX": "r_", "STATISTICS": [0, 2], "OUTPUT": OUT})
check.zones_covered(OUT, "r_count")
```

If the raster has no declared nodata value, −9999 or 0 is averaged in: check it with `scripts/check_data.py` first. For classes, use the zonal histogram, never the mean.

## 10. A raster in another coordinate system

Raster > Projections > Warp (Reproject)

```python
# job: reproject
RASTER = "data/landcover.tif"
CRS, PIXEL = "EPSG:32630", 30          # target system, pixel size in metres
METHOD = "near"                        # "near" for classes, "bilinear" for measurements (elevation, reflectance)
EMPTY = 255                            # marks the empty corners: a value that is not in the data (-9999 for decimals)
OUT = "data/landcover_utm.tif"

processing.run("gdal:warpreproject", {"INPUT": RASTER, "TARGET_CRS": CRS, "TARGET_RESOLUTION": PIXEL,
               "RESAMPLING": {"near": 0, "bilinear": 1}[METHOD], "NODATA": EMPTY, "OUTPUT": OUT})
if METHOD == "near":
    check.same_classes(RASTER, OUT)
```

When unsure whether a raster holds classes: whole numbers with few distinct values are classes.

## 11. Zones coloured by a value

Layer Properties > Symbology > Graduated

```python
# job: choropleth
LAYER = "data/communes_population.gpkg"
VALUE = '"population" / ($area / 1e6)' # people per km2, not the raw total
FIELD = "population"
CLASSES = 5
DECIMALS = 1                           # in the legend, more if its numbers would look the same
STYLE = "styles/density.qml"

layer = QgsVectorLayer(LAYER, "People per km2", "ogr")
check.not_a_raw_count(layer, FIELD, VALUE)
renderer = QgsGraduatedSymbolRenderer(VALUE)
method = QgsClassificationQuantile()
renderer.setClassificationMethod(method)
renderer.setSourceSymbol(QgsSymbol.defaultSymbol(layer.geometryType()))
renderer.setSourceColorRamp(QgsColorBrewerColorRamp("YlGnBu", max(CLASSES, 3)))   # needs no style file, unlike QgsStyle
renderer.updateClasses(layer, CLASSES)
method.setLabelPrecision(check.legend_decimals(renderer, DECIMALS))
renderer.updateRangeLabels()
renderer.updateColorRamp()
layer.setRenderer(renderer)
check.colours(layer)
layer.saveNamedStyle(STYLE)
```

Quantile puts as many zones in each class. If the values have clear gaps, use `QgsClassificationJenks()`, and say which one in the report. Zones with no data get no colour: add a grey layer underneath and name it in the legend.

## 12. A map to print

Project > New Print Layout, then Add Item

```python
# job: print
TITLE = "Population density by commune"
SOURCE = "Source: communes layer, 2024 census"      # where the data comes from, and its date
NAME, OUT = "Map", "maps/density"                   # layout name, and the files without .pdf and .png

project = QgsProject.instance()                     # with its layers loaded and styled
layout = QgsPrintLayout(project)                    # A4, landscape
layout.initializeDefaults()
layout.setName(NAME)


def put(item, x, y, w, h):
    layout.addLayoutItem(item)
    item.attemptMove(QgsLayoutPoint(x, y))
    item.attemptResize(QgsLayoutSize(w, h))
    return item


def write(text, size, *box):
    label = put(QgsLayoutItemLabel(layout), *box)
    style = QgsTextFormat()
    style.setSize(size)
    label.setTextFormat(style)
    label.setText(text)


write(TITLE, 18, 10, 8, 277, 11)
view = put(QgsLayoutItemMap(layout), 10, 22, 205, 178)
extent = QgsRectangle(project.viewSettings().fullExtent())
extent.scale(1.08)
view.zoomToExtent(extent)
view.setFrameEnabled(True)
legend = put(QgsLayoutItemLegend(layout), 220, 22, 67, 90)
legend.setLinkedMap(view)
legend.setAutoUpdateModel(False)                    # layers added later stay out of it
bar = put(QgsLayoutItemScaleBar(layout), 220, 145, 67, 12)
bar.setLinkedMap(view)
bar.setStyle("Single Box")
half = float(f"{view.scale() * 0.025:.0e}")          # metres in 25 mm of paper, as a round number
km = half >= 1000
bar.setUnits(Qgis.DistanceUnit.Kilometers if km else Qgis.DistanceUnit.Meters)
bar.setUnitLabel("km" if km else "m")
bar.setUnitsPerSegment(half / 1000 if km else half)
bar.setNumberOfSegments(2)
bar.setNumberOfSegmentsLeft(0)
bar.update()
arrow = put(QgsLayoutItemPicture(layout), 222, 162, 14, 14)
arrow.setPicturePath(os.path.join(QgsApplication.pkgDataPath(), "svg", "arrows", "NorthArrow_02.svg"))
arrow.setLinkedMap(view)
write(f"{SOURCE}\nProjection: {project.crs().description()}", 8, 220, 180, 67, 20)

project.layoutManager().addLayout(layout)
os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
export = QgsLayoutExporter(layout)
export.exportToPdf(OUT + ".pdf", QgsLayoutExporter.PdfExportSettings())
export.exportToImage(OUT + ".png", QgsLayoutExporter.ImageExportSettings())
check.printed(layout, OUT + ".pdf", OUT + ".png")
```

Look at the image before handing it over. If labels cover points or the legend is cut, move them and export again.

## 13. One map per zone

Project > New Print Layout, then Atlas > Generate Atlas

```python
# job: atlas
ZONES, ZONE_NAME = "data/communes.gpkg", "name"
LAYOUT = "Map"                         # an existing layout of the project, with a map item
FOLDER = "maps/communes"

project = QgsProject.instance()
layout = project.layoutManager().layoutByName(LAYOUT)
zones = next(l for l in project.mapLayers().values() if l.source().split("|")[0].endswith(os.path.basename(ZONES)))
atlas = layout.atlas()
atlas.setEnabled(True)
atlas.setCoverageLayer(zones)
atlas.setPageNameExpression(f'"{ZONE_NAME}"')
atlas.setFilenameExpression(f"'{os.path.basename(FOLDER)}_' || @atlas_featurenumber || '_' || \"{ZONE_NAME}\"")
frame = next(i for i in layout.items() if isinstance(i, QgsLayoutItemMap))
frame.setAtlasDriven(True)
frame.setAtlasScalingMode(QgsLayoutItemMap.Auto)
frame.setAtlasMargin(0.1)
os.makedirs(FOLDER, exist_ok=True)
settings = QgsLayoutExporter.ImageExportSettings()
settings.dpi = 150
result, error = QgsLayoutExporter.exportToImage(atlas, os.path.join(FOLDER, "map"), "png", settings)
made = len([f for f in os.listdir(FOLDER) if f.endswith(".png")])
if result != QgsLayoutExporter.Success or made != zones.featureCount():
    raise check.WrongResult(f"{made} maps for {zones.featureCount()} zones. {error}")
check.ok(f"{made} maps, one per zone")
```

Put `[% @atlas_pagename %]` in the title label to print the zone's name on its map. Look at two or three of the images before handing them over.

## When the job is not in this list

`processing.algorithmHelp("native:...")` gives the parameters of any tool, and `qgis_process list` names them all. Whatever the job, ask the same four questions before trusting the result:

1. Are the distances in metres?
2. Do the layers cover the same place?
3. Do the counts or the areas add up to what went in?
4. What happened to the rows, zones or pixels with no data?
