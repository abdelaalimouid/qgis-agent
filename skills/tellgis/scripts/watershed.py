# -*- coding: utf-8 -*-
"""Draws the watershed upstream of a point, from an elevation model.
  bash qgis_python.sh watershed.py dem.tif --outlet X Y --out basin.gpkg [--snap 300] [--acc flow.tif]
The DEM must be in metres (project it first). X and Y are in the DEM's coordinate system.

Method: depressions are filled by priority flood (Barnes et al., 2014), each cell drains to its steepest lower
neighbour (D8), and the basin is every cell that drains to the outlet. The outlet moves to the largest stream within
--snap metres, because a click is never exactly on the stream.
In the menus, the same job is GRASS r.watershed then r.water.outlet, when QGIS is installed with GRASS."""
import argparse
import heapq
import os
import sys

import numpy as np
from osgeo import gdal, ogr, osr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
MAX_CELLS = 9_000_000
AROUND = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def drainage(z, dx, dy):
    """Where each cell drains (index of the receiving cell, -1 off the map) and the cells from low to high.
    z is 2D, with NaN where there is no data."""
    h, w = z.shape
    pad = np.full((h + 2, w + 2), np.nan)
    pad[1:-1, 1:-1] = z
    W = w + 2
    flat = pad.ravel()
    done = np.isnan(flat).tolist()
    level = flat.tolist()
    to = [-1] * flat.size
    steps = [(r * W + c, float(np.hypot(r * dy, c * dx))) for r, c in AROUND]
    inside = ~np.isnan(pad)
    edge = np.zeros_like(inside)
    for r, c in AROUND:
        edge |= inside & np.roll(~inside, (r, c), (0, 1))
    heap = [(level[i], i) for i in np.flatnonzero(edge.ravel()).tolist()]
    heapq.heapify(heap)
    for _, i in heap:
        done[i] = True
    order = []
    while heap:
        e, i = heapq.heappop(heap)
        order.append(i)
        for s, _ in steps:
            n = i + s
            if not done[n]:
                done[n] = True
                if level[n] < e:
                    level[n] = e                    # a hollow fills up to its spill point
                to[n] = i
                heapq.heappush(heap, (level[n], n))
    outside = np.isnan(flat).tolist()
    for i in order:                                 # steepest way down; flats and hollows keep the flood's way out
        best = 0.0
        for s, d in steps:
            n = i + s
            if not outside[n]:
                g = (level[i] - level[n]) / d
                if g > best:
                    best, to[i] = g, n
    return to, order, edge, W


def watershed(z, dx, dy, row, col, snap):
    """Basin (boolean), flow accumulation in cells, and the outlet after snapping."""
    to, order, edge, W = drainage(z, dx, dy)
    acc = [1] * len(to)
    for i in reversed(order):
        if to[i] >= 0:
            acc[to[i]] += acc[i]
    A = np.array(acc).reshape(edge.shape)[1:-1, 1:-1]
    A = np.where(np.isfinite(z), A, 0)
    rr, cc = np.ogrid[:z.shape[0], :z.shape[1]]
    near = np.hypot((rr - row) * dy, (cc - col) * dx) <= max(snap, 0)
    near[row, col] = True
    r, c = np.unravel_index(np.argmax(np.where(near, A, -1)), A.shape)
    out = (r + 1) * W + c + 1
    basin = [False] * len(to)
    basin[out] = True
    for i in order:                                 # low to high: the receiving cell is always known already
        if to[i] >= 0 and basin[to[i]]:
            basin[i] = True
    B = np.array(basin).reshape(edge.shape)
    cut = B & edge
    cut.ravel()[out] = False
    return B[1:-1, 1:-1], A, (int(r), int(c)), int(cut.sum())


def main(argv=None):
    ap = argparse.ArgumentParser(description="Watershed upstream of a point, from a DEM in metres.")
    ap.add_argument("dem")
    ap.add_argument("--outlet", nargs=2, type=float, metavar=("X", "Y"), required=True)
    ap.add_argument("--out", required=True, help="GeoPackage to write")
    ap.add_argument("--snap", type=float, default=300.0, help="metres to look for the largest stream (default 300)")
    ap.add_argument("--acc", help="also write the flow accumulation (cells) here")
    a = ap.parse_args(argv)
    from qgis.core import QgsApplication
    app = QgsApplication.instance()
    if app is None:                                 # run on its own, not from a step script
        app = QgsApplication([], False)
        app.initQgis()
    import gis_checks as check
    gdal.UseExceptions()
    ogr.UseExceptions()
    try:
        check.metres(a.dem)
    except check.WrongResult as e:
        raise SystemExit(str(e))
    ds = gdal.Open(a.dem)
    gt, band = ds.GetGeoTransform(), ds.GetRasterBand(1)
    if ds.RasterXSize * ds.RasterYSize > MAX_CELLS:
        raise SystemExit(f"ERROR {ds.RasterXSize} x {ds.RasterYSize} cells is too many for this script: clip the DEM "
                         "around the basin, or use a coarser one.")
    z = band.ReadAsArray().astype("float64")
    if band.GetNoDataValue() is not None:
        z[z == band.GetNoDataValue()] = np.nan
    col, row = int((a.outlet[0] - gt[0]) // gt[1]), int((a.outlet[1] - gt[3]) // gt[5])
    if not (0 <= row < z.shape[0] and 0 <= col < z.shape[1]) or np.isnan(z[row, col]):
        check.FINDINGS.append({"rule": "GIS104", "level": "error"})
        raise SystemExit("ERROR   GIS104  the outlet is not on the DEM. Give X then Y, in the DEM's coordinate system.")
    dx, dy = abs(gt[1]), abs(gt[5])
    basin, acc, (r, c), cut = watershed(z, dx, dy, row, col, a.snap)
    km2 = basin.sum() * dx * dy / 1e6
    x, y = gt[0] + (c + 0.5) * gt[1], gt[3] + (r + 0.5) * gt[5]
    print(f"outlet  {x:.1f}, {y:.1f} ({np.hypot(x - a.outlet[0], y - a.outlet[1]):.0f} m from the point given)")
    print(f"basin   {km2:,.3f} km2 ({int(basin.sum()):,} cells)")
    if basin.sum() < 100:
        check.report("GIS403", f"only {int(basin.sum())} cells drain to the outlet.")
    if cut:
        check.report("GIS402", f"the basin touches the edge of the DEM along {cut} cells.")
    else:
        check.ok("the basin lies entirely inside the DEM")

    srs = osr.SpatialReference(wkt=ds.GetProjection())
    mem = gdal.GetDriverByName("MEM").Create("", z.shape[1], z.shape[0], 1, gdal.GDT_Byte)
    mem.SetGeoTransform(gt)
    mem.SetProjection(ds.GetProjection())
    mem.GetRasterBand(1).WriteArray(basin.astype("uint8"))
    drv = ogr.GetDriverByName("GPKG")
    if os.path.exists(a.out):
        drv.DeleteDataSource(a.out)
    vec = drv.CreateDataSource(a.out)
    tmp = ogr.GetDriverByName("MEM" if int(gdal.VersionInfo()) >= 3110000 else "Memory").CreateDataSource("t")
    parts = tmp.CreateLayer("p", srs, ogr.wkbPolygon)
    parts.CreateField(ogr.FieldDefn("v", ogr.OFTInteger))
    gdal.Polygonize(mem.GetRasterBand(1), mem.GetRasterBand(1), parts, 0)
    geom = ogr.Geometry(ogr.wkbMultiPolygon)
    for f in parts:
        geom.AddGeometry(f.GetGeometryRef())
    lyr = vec.CreateLayer("basin", srs, ogr.wkbMultiPolygon)
    lyr.CreateField(ogr.FieldDefn("area_km2", ogr.OFTReal))
    f = ogr.Feature(lyr.GetLayerDefn())
    f.SetField("area_km2", float(km2))
    f.SetGeometry(ogr.ForceToMultiPolygon(geom.UnionCascaded()))
    lyr.CreateFeature(f)
    vec = None
    print("wrote   " + a.out)
    if a.acc:
        out = gdal.GetDriverByName("GTiff").Create(a.acc, z.shape[1], z.shape[0], 1, gdal.GDT_Float32,
                                                   ["COMPRESS=DEFLATE"])
        out.SetGeoTransform(gt)
        out.SetProjection(ds.GetProjection())
        out.GetRasterBand(1).WriteArray(acc.astype("float32"))
        out.GetRasterBand(1).SetNoDataValue(0)
        out = None
        print("wrote   " + a.acc)


if __name__ == "__main__":
    main()
