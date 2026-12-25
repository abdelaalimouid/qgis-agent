# -*- coding: utf-8 -*-
"""Checks for everyday GIS work: each one catches a mistake that gives a wrong result and no error message.
Import it in a step script (see references/everyday.md):

    sys.path.insert(0, "<skill>/scripts")
    import gis_checks as check
    check.metres(layer)            # stops if distances would be in degrees

A finding of level "error" raises WrongResult, so nothing is computed from a wrong basis. A "warning" is printed and
kept in FINDINGS: handle it, and report it with the result. The codes are explained in rules.json."""
import json
import math
import os

from qgis.core import (QgsCoordinateTransform, QgsFeatureRequest, QgsProject, QgsRasterLayer, QgsVectorLayer,
                       QgsWkbTypes)

FINDINGS = []
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json"), encoding="utf-8") as _f:
    RULES = json.load(_f)


class WrongResult(RuntimeError):
    """The result would be wrong: fix the cause before going on."""


def report(code, text):
    level = RULES[code]["level"]
    FINDINGS.append({"rule": code, "level": level, "text": text})
    line = f"{level.upper():7} {code}  {text}"
    if level == "error":
        raise WrongResult(f"{line}\n        What to do: {RULES[code]['fix']}")
    print(line)


def ok(text):
    print(f"ok      {text}")


def _layer(x):
    if not isinstance(x, (str, os.PathLike)):
        if not x.isValid():
            raise WrongResult(f"cannot read the layer {x.name()} ({x.source()})")
        return x
    name = os.path.splitext(os.path.basename(str(x).split("|")[0]))[0]
    lyr = QgsVectorLayer(str(x), name, "ogr")
    lyr = lyr if lyr.isValid() else QgsRasterLayer(str(x), name)
    if not lyr.isValid():
        raise WrongResult(f"cannot read {x}")
    return lyr


def _key(v):
    """A join key as QGIS prints it, without the text/number difference."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None or str(v) == "NULL" else str(v)


def metres(layer):
    """Distances, areas, buffers and slopes need a projected system in metres."""
    lyr = _layer(layer)
    crs = lyr.crs()
    if not crs.isValid():
        report("GIS103", f"{lyr.name()} has no coordinate system.")
    if crs.isGeographic():
        report("GIS101", f"{lyr.name()} is in {crs.authid() or crs.description()}, in degrees.")
    if "merc" in crs.toProj().split("+proj=")[-1].split()[0]:
        from qgis.core import QgsCoordinateReferenceSystem
        c = QgsCoordinateTransform(crs, QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance()) \
            .transform(lyr.extent().center())
        k = 1 / max(math.cos(math.radians(c.y())), 0.01)
        if k > 1.01 and "+proj=tmerc" not in crs.toProj():
            report("GIS102", f"{lyr.name()} is in {crs.authid()}: here, distances come out {k:.2f} times and areas "
                             f"{k * k:.2f} times too large.")
    ok(f"{lyr.name()} is in {crs.authid()}, in metres")


def meet(a, b, near=False):
    """The two layers cover the same place, once in the same system. Swapped coordinates and wrong systems fail here.
    near=True also accepts layers side by side (distances to the nearest thing)."""
    a, b = _layer(a), _layer(b)
    for lyr in (a, b):
        if not lyr.crs().isValid():
            report("GIS103", f"{lyr.name()} has no coordinate system.")
    box = QgsCoordinateTransform(b.crs(), a.crs(), QgsProject.instance()).transformBoundingBox(b.extent())
    around = a.extent()
    if near:
        around.grow(max(math.hypot(e.width(), e.height()) for e in (around, box)))
    if not around.intersects(box):
        report("GIS104", f"{a.name()} is at {a.extent().toString(2)}, {b.name()} at {box.toString(2)} "
                         f"in {a.crs().authid()}.")
    ok(f"{a.name()} and {b.name()} cover the same place")


def join_keys(layer, field, table, table_field):
    """Which rows of a layer find their match in a table, and why the others do not."""
    a = [f[field] for f in _layer(layer).getFeatures(QgsFeatureRequest().setFlags(QgsFeatureRequest.NoGeometry))]
    b = [f[table_field] for f in _layer(table).getFeatures(QgsFeatureRequest().setFlags(QgsFeatureRequest.NoGeometry))]
    ka, kb = [_key(v) for v in a], [_key(v) for v in b]
    missing = [k for k in ka if k not in set(kb)]
    if missing:
        loose = {k.strip().lstrip("0").casefold() for k in kb}
        almost = [k for k in missing if k.strip().lstrip("0").casefold() in loose]
        if almost:
            report("GIS201", f"{len(almost)} of {len(ka)} keys differ only by leading zeros, spaces or capitals, for "
                             f"example {almost[0]!r}.")
        report("GIS202", f"{len(missing)} of {len(ka)} rows have no match in the table, for example {missing[0]!r}. "
                         "They will be empty, not zero.")
    twice = sorted({k for k in kb if k and k in set(ka) and kb.count(k) > 1})
    if twice:
        report("GIS203", f"{len(twice)} keys appear more than once in the table, for example {twice[0]!r}: the join "
                         "keeps only the first row of each.")
    if not missing and not twice:
        ok(f"all {len(ka)} rows have exactly one match")
    return {"rows": len(ka), "missing": missing, "duplicates": twice}


def decimals(table, *fields):
    """The table with these columns as numbers. Reads "33,50" (French and other spreadsheets) like "33.50"."""
    import processing
    lyr = _layer(table)
    for name in fields:
        if lyr.fields().indexOf(name) < 0:
            raise WrongResult(f"no column {name!r} in the table: it has {', '.join(f.name() for f in lyr.fields())}")
        if any("," in str(f[name]) for f in lyr.getFeatures()):
            print(f"        {name}: decimal commas read as decimal points")
        lyr = processing.run("native:fieldcalculator", {
            "INPUT": lyr, "FIELD_NAME": name + "_number", "FIELD_TYPE": 0, "FIELD_LENGTH": 0, "FIELD_PRECISION": 0,
            "FORMULA": f"try(to_real(replace(trim(to_string(\"{name}\")), ',', '.')))",
            "OUTPUT": "memory:"})["OUTPUT"]
    return lyr


def table_points(table, layer):
    """Every row of the table became a point."""
    n, m = _layer(table).featureCount(), _layer(layer).featureCount()
    empty = sum(1 for f in _layer(layer).getFeatures() if f.geometry().isEmpty())
    if m == empty:
        raise WrongResult(f"none of the {n} rows has usable coordinates: look at the two columns.")
    if m - empty < n:
        report("GIS204", f"{n - m + empty} of {n} rows have no usable coordinates and are not on the map.")
    else:
        ok(f"all {n} rows are on the map")


def valid(layer):
    """Invalid polygons (a border that crosses itself) are dropped or measured wrong, depending on the tool."""
    lyr = _layer(layer)
    bad = [f.id() for f in lyr.getFeatures() if not f.geometry().isEmpty() and not f.geometry().isGeosValid()]
    if bad:
        report("GIS301", f"{len(bad)} of {lyr.featureCount()} shapes in {lyr.name()} are invalid (first id: {bad[0]}).")
    else:
        ok(f"all shapes in {lyr.name()} are valid")
    return bad


def area_of(layer):
    return sum(f.geometry().area() for f in _layer(layer).getFeatures())


def areas_add_up(parts, whole, tolerance=0.001):
    """Parts of an area add up to the whole. Both are layers, or areas in m2."""
    p = parts if isinstance(parts, (int, float)) else area_of(parts)
    w = whole if isinstance(whole, (int, float)) else area_of(whole)
    if w <= 0 or abs(p - w) > tolerance * w:
        report("GIS302", f"the parts make {p / 1e4:,.2f} ha and the whole {w / 1e4:,.2f} ha "
                         f"({100 * (p - w) / w if w > 0 else float('nan'):+.1f} %).")
    ok(f"the parts add up to the whole: {w / 1e4:,.2f} ha")


def all_counted(counts, field, points):
    """Every point fell in exactly one zone."""
    c = sum(f[field] or 0 for f in _layer(counts).getFeatures())
    n = _layer(points).featureCount()
    if c != n:
        report("GIS303", f"{n} points, but the zones count {c:.0f}: "
                         + ("some lie outside every zone, or on a border." if c < n else "some zones overlap."))
    else:
        ok(f"all {n} points are counted once")


def _values(raster, limit=4_000_000):
    import numpy as np
    from osgeo import gdal
    ds = gdal.Open(str(raster if isinstance(raster, (str, os.PathLike)) else raster.source()))
    b = ds.GetRasterBand(1)
    f = max(1, math.ceil(math.sqrt(ds.RasterXSize * ds.RasterYSize / limit)))
    a = b.ReadAsArray(buf_xsize=ds.RasterXSize // f, buf_ysize=ds.RasterYSize // f)
    nd = b.GetNoDataValue()
    return np.unique(a if nd is None else a[a != nd])


def same_classes(before, after):
    """A class raster keeps its classes: averaging 1 (water) and 3 (forest) must not create 2 (town)."""
    a, b = _values(before), _values(after)
    new = sorted(set(b.tolist()) - set(a.tolist()))
    if new:
        report("GIS401", f"{len(new)} values that were not in the classes, for example {new[0]:g}.")
    ok(f"the classes are unchanged ({len(b)})")


def zones_covered(layer, count_field, min_pixels=10):
    """Each zone holds enough pixels for its statistic to mean something."""
    few = [(f.id(), f[count_field]) for f in _layer(layer).getFeatures()
           if _key(f[count_field]) == "" or f[count_field] < min_pixels]
    if few:
        report("GIS404", f"{len(few)} zones hold fewer than {min_pixels} pixels (first id: {few[0][0]}).")
    else:
        ok(f"every zone holds at least {min_pixels} pixels")


def not_a_raw_count(layer, field, expression):
    """Shading zones by a total mostly shows which zones are large."""
    import numpy as np
    lyr = _layer(layer)
    if QgsWkbTypes.geometryType(lyr.wkbType()) != QgsWkbTypes.PolygonGeometry or expression.strip('" ') != field:
        ok(f"the map shows {expression}, not a raw total")
        return
    rows = [(f.geometry().area(), f[field]) for f in lyr.getFeatures() if _key(f[field]) != ""]
    a, v = np.array(rows, float).T
    whole = np.all(v == np.round(v)) and v.min() >= 0
    if whole and a.max() > 1.5 * a.min():
        report("GIS501", f"{field} looks like a count, and the largest zone is {a.max() / a.min():.1f} times the "
                         "smallest.")


def alike(layer):
    """What makes the classes of a layer impossible to tell apart, or an empty text."""
    r = layer.renderer()
    # "classes" must stay referenced: QGIS frees the symbols with it, and reading them would crash
    classes, looks, texts = [], set(), []
    if hasattr(r, "ranges") or hasattr(r, "categories"):
        classes = r.ranges() if hasattr(r, "ranges") else r.categories()
        for c in classes:
            s = c.symbol()
            looks.add((s.color().name(), *(getattr(s, m)() for m in ("size", "width") if hasattr(s, m))))
        texts = [c.label() for c in classes] if hasattr(r, "ranges") else []
    elif hasattr(r, "classes") and hasattr(r, "band"):               # a raster in classes
        classes = r.classes()
        looks = {c.color.name() for c in classes}
    if len(classes) > 1 and len(looks) == 1:
        return "every class is drawn the same way"
    twice = sorted({x for x in texts if x and texts.count(x) > 1})
    return f"several classes have the same text in the legend: {', '.join(twice)}" if twice else ""


def colours(layer):
    """The classes of a map can be told apart, on the map and in the legend."""
    problem = alike(layer)
    if problem:
        report("GIS502", f"{layer.name()}: {problem}.")
    ok(f"the classes of {layer.name()} can be told apart")


def legend_decimals(renderer, at_least=0):
    """The decimals a graduated legend needs for its class limits to stay different."""
    classes = renderer.ranges()
    limits = {c.lowerValue() for c in classes} | {c.upperValue() for c in classes}
    return next((d for d in range(at_least, 9) if len({round(v, d) for v in limits}) == len(limits)), at_least)


def missing_pictures(layout):
    """The pictures of a print layout (north arrow, logo) whose file is not there."""
    from qgis.core import QgsLayoutItemPicture
    paths = [i.picturePath() for i in layout.items() if isinstance(i, QgsLayoutItemPicture)]
    return [p for p in paths if not p.startswith(("http", "base64:")) and not os.path.exists(p)]


def printed(layout, *files):
    """The layout shows something, its pictures exist and the files were written."""
    from qgis.core import QgsLayoutItemMap
    maps = [i for i in layout.items() if isinstance(i, QgsLayoutItemMap)]
    if not any(m.layers() or m.followVisibilityPreset() or layout.project().mapLayers() for m in maps):
        raise WrongResult("the layout has no map, or its map has no layer.")
    for f in files:
        if not os.path.exists(f) or os.path.getsize(f) < 1000:
            raise WrongResult(f"{f} was not written.")
    lost = missing_pictures(layout)
    if lost:
        report("GIS503", f"{len(lost)} picture(s) of the layout {layout.name()} not found: {', '.join(p or 'no path' for p in lost)}")
    else:
        ok(f"the map is written: {', '.join(os.path.basename(f) for f in files)}")
