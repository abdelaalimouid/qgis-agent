# -*- coding: utf-8 -*-
"""Reads and writes the few raster things check_imagery.py needs, with GDAL's Python bindings when they are there
(QGIS ships them) and with rasterio otherwise (pip can install it anywhere). Both give the same values."""
import json
import os

import numpy as np

try:
    from osgeo import gdal, ogr, osr
    BACKEND = "gdal"
except ImportError:
    try:
        import rasterio
        import rasterio.features
        import rasterio.warp
        BACKEND = "rasterio"
    except ImportError:
        BACKEND = None

NO_BACKEND = ("ERROR neither GDAL nor rasterio is available in this Python. Run the script with QGIS's Python "
              "(bash qgis_python.sh ..., or qgis_python.bat on Windows), or install rasterio (pip install rasterio).")


def need_backend():
    if BACKEND is None:
        raise SystemExit(NO_BACKEND)


def read(path, max_pixels):
    """First band as float64, geotransform, projection (WKT), nodata value, whether the file holds floats, and whether
    it was read decimated (every n-th pixel, for large files)."""
    need_backend()
    if BACKEND == "gdal":
        gdal.UseExceptions()
        ds = gdal.Open(path)
        b = ds.GetRasterBand(1)
        w, h, gt, wkt = ds.RasterXSize, ds.RasterYSize, list(ds.GetGeoTransform()), ds.GetProjection()
        nd, is_float = b.GetNoDataValue(), gdal.GetDataTypeName(b.DataType).startswith("Float")
        f = max(1, int(np.ceil(np.sqrt(w * h / max_pixels))))
        bw, bh = w // f, h // f
        a = b.ReadAsArray(buf_xsize=bw, buf_ysize=bh).astype("float64")
    else:
        with rasterio.open(path) as ds:
            w, h, gt = ds.width, ds.height, list(ds.transform.to_gdal())
            wkt = ds.crs.to_wkt() if ds.crs else ""
            nd, is_float = ds.nodata, ds.dtypes[0].startswith("float")
            f = max(1, int(np.ceil(np.sqrt(w * h / max_pixels))))
            bw, bh = w // f, h // f
            a = ds.read(1, out_shape=(bh, bw)).astype("float64")
    gt[1], gt[2], gt[4], gt[5] = gt[1] * w / bw, gt[2] * w / bw, gt[4] * h / bh, gt[5] * h / bh
    return a, tuple(gt), wkt, nd, is_float, f > 1


def burn(vector_path, gt, wkt, shape):
    """True inside the polygons of a vector file, on a raster grid (pixel centres)."""
    need_backend()
    if BACKEND == "gdal":
        return _burn_gdal(vector_path, gt, wkt, shape)
    if os.path.splitext(vector_path)[1].lower() not in (".geojson", ".json"):
        raise SystemExit(f"ERROR {os.path.basename(vector_path)}: without QGIS's Python, the study area must be a "
                         "GeoJSON file. Export it as GeoJSON, or run this script with QGIS's Python.")
    with open(vector_path, encoding="utf-8") as f:
        d = json.load(f)
    src = ((d.get("crs") or {}).get("properties") or {}).get("name") or "EPSG:4326"
    if src.upper().endswith("CRS84"):
        src = "EPSG:4326"
    geoms = [x.get("geometry") for x in d["features"]] if d.get("type") == "FeatureCollection" else \
        [d.get("geometry") if d.get("type") == "Feature" else d]
    geoms = [rasterio.warp.transform_geom(src, wkt, g) for g in geoms if g]
    if not geoms:
        return np.zeros(shape, bool)
    return rasterio.features.rasterize([(g, 1) for g in geoms], out_shape=shape,
                                       transform=rasterio.Affine.from_gdal(*gt), fill=0, dtype="uint8") == 1


def _burn_gdal(vector_path, gt, wkt, shape):
    gdal.UseExceptions()
    ogr.UseExceptions()
    dst = osr.SpatialReference(wkt=wkt)
    dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    drv = ogr.GetDriverByName("MEM") or ogr.GetDriverByName("Memory")
    mem = drv.CreateDataSource("area")
    out = mem.CreateLayer("area", dst, ogr.wkbMultiPolygon)
    src = ogr.Open(vector_path)
    for li in range(src.GetLayerCount()):
        lyr = src.GetLayerByIndex(li)
        sref = lyr.GetSpatialRef()
        tr = None
        if sref is not None:
            sref.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            if not sref.IsSame(dst):
                tr = osr.CoordinateTransformation(sref, dst)
        for feat in lyr:
            g = feat.GetGeometryRef()
            if g is None:
                continue
            g = g.Clone()
            if tr:
                g.Transform(tr)
            nf = ogr.Feature(out.GetLayerDefn())
            nf.SetGeometry(g)
            out.CreateFeature(nf)
    r = gdal.GetDriverByName("MEM").Create("", shape[1], shape[0], 1, gdal.GDT_Byte)
    r.SetGeoTransform(gt)
    r.SetProjection(wkt)
    gdal.RasterizeLayer(r, [1], out, burn_values=[1])
    return r.GetRasterBand(1).ReadAsArray() == 1


def write_byte(path, a, gt, wkt, nodata, description):
    need_backend()
    if BACKEND == "gdal":
        gdal.UseExceptions()
        ds = gdal.GetDriverByName("GTiff").Create(path, a.shape[1], a.shape[0], 1, gdal.GDT_Byte,
                                                  ["COMPRESS=DEFLATE", "TILED=YES"])
        ds.SetGeoTransform(gt)
        ds.SetProjection(wkt)
        b = ds.GetRasterBand(1)
        b.WriteArray(a)
        b.SetNoDataValue(nodata)
        b.SetDescription(description)
        ds = None
        return
    with rasterio.open(path, "w", driver="GTiff", width=a.shape[1], height=a.shape[0], count=1, dtype="uint8",
                       crs=wkt or None, transform=rasterio.Affine.from_gdal(*gt), nodata=nodata, compress="deflate",
                       tiled=True) as ds:
        ds.write(a, 1)
        ds.set_band_description(1, description)
