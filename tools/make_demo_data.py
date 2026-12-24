"""Cuts the demo scenes in tellgis/demo_data from full-size bands: same values, no resampling.
Usage: python tools/make_demo_data.py <out folder> <col> <row> <size> <band files...>"""
import os
import sys

import rasterio
from rasterio.windows import Window

out, col, row, size, files = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5:]
os.makedirs(out, exist_ok=True)
for f in files:
    with rasterio.open(f) as s:
        w = Window(col, row, min(size, s.width - col), min(size, s.height - row))
        p = {"driver": "GTiff", "count": 1, "dtype": s.dtypes[0], "crs": s.crs, "nodata": s.nodata, "width": w.width,
             "height": w.height, "transform": s.window_transform(w), "compress": "deflate", "predictor": 2, "zlevel": 9}
        with rasterio.open(os.path.join(out, os.path.basename(f)), "w", **p) as d:
            d.write(s.read(1, window=w), 1)
    print(out, os.path.basename(f), w.width, w.height)
