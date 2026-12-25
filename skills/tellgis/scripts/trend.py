#!/usr/bin/env python3
"""Trend of one index over many dates, its significance, and an optional check against rainfall.

Usage:
  trend.py <folder or files> [--out prefix] [--per-year mean|median|max] [--season 06-09]
           [--min-years 8] [--valid-range -1 1] [--rain rain.csv | --rain <folder of rasters>]

Input: one single-band GeoTIFF per date, all on the same grid, with the date in each file name
(2019, 2019-07 or 2019-07-28, separators optional), for example ndvi_2019-07-28.tif.
Several files in one year are combined into one value per year (mean by default).

Per pixel, in float64:
  - Theil-Sen slope (units per year) and two-sided Mann-Kendall p-value;
  - with --rain: the index regressed on rainfall (ordinary least squares), then the trend of the residuals
    (RESTREND), the R2 of the regression, and the share of the trend that rainfall predicts
    (slope on rainfall x rainfall trend / index trend).

Rainfall is a CSV with columns year,value (one regional series), or a folder of rasters with a year in
each name, on the same grid as the index. Rainfall and index years must match: for a hydrological year,
label the rainfall with the year it ends in.

Outputs (GeoTIFF, same grid): <prefix>_slope.tif, <prefix>_p.tif, <prefix>_signif.tif (1 significant
increase, -1 significant decrease, 0 none), and with --rain <prefix>_residual_slope.tif,
<prefix>_residual_p.tif, <prefix>_rain_r2.tif. A summary is printed and saved as <prefix>_summary.json.

Read the warnings: a trend over a partial year, a season mixed with full years, or values outside the
index's range is a silent error waiting to happen.
"""
import argparse
import csv
import json
import math
import os
import re
import sys

import numpy as np

DATE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?:[-_]?(0[1-9]|1[0-2]))?(?:[-_]?(0[1-9]|[12]\d|3[01]))?(?!\d)")


def parse_date(name):
    """(year, month or None, day or None) from a file name, or None when it holds no date."""
    m = DATE.search(os.path.basename(name))
    if not m:
        return None
    y, mo, d = m.groups()
    return int(y), int(mo) if mo else None, int(d) if d else None


def erfc(x):
    """Complementary error function for x >= 0, vectorised (Abramowitz and Stegun 7.1.26, error < 1.5e-7),
    so the scripts need numpy only."""
    x = np.asarray(x, dtype=np.float64)
    t = 1.0 / (1.0 + 0.3275911 * x)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    return poly * np.exp(-x * x)


def theil_sen_mk(y, t, chunk=50000):
    """Theil-Sen slope and two-sided Mann-Kendall p-value for each column of y (time x pixels), in float64.
    NaN is a missing year. Columns with fewer than 3 valid years get NaN."""
    y = np.asarray(y, dtype=np.float64)
    t = np.asarray(t, dtype=np.float64)
    n_t, n = y.shape
    i, j = np.triu_indices(n_t, 1)
    dt = t[j] - t[i]
    slope = np.full(n, np.nan)
    p = np.full(n, np.nan)
    for s in range(0, n, chunk):
        yy = y[:, s:s + chunk]
        d = yy[j] - yy[i]
        with np.errstate(all="ignore"):
            slope[s:s + chunk] = np.nanmedian(d / dt[:, None], axis=0)
            nv = np.isfinite(yy).sum(0).astype(np.float64)
            S = np.nansum(np.sign(d), axis=0)
            var = nv * (nv - 1) * (2 * nv + 5) / 18.0
            z = (S - np.sign(S)) / np.sqrt(var)
            pp = erfc(np.abs(z) / math.sqrt(2))
        pp[nv < 3] = np.nan
        slope[s:s + chunk][nv < 3] = np.nan
        p[s:s + chunk] = pp
    return slope, p


def restrend(y, rain, t):
    """Per column: OLS of y on rain, then Theil-Sen and Mann-Kendall on the residuals.
    Returns slope on rain, R2, residual slope, residual p, rain slope over time."""
    y = np.asarray(y, dtype=np.float64)
    rain = np.asarray(rain, dtype=np.float64)
    ok = np.isfinite(y) & np.isfinite(rain)
    n = ok.sum(0)
    with np.errstate(all="ignore"):
        rm = np.where(ok, rain, 0).sum(0) / n
        ym = np.where(ok, y, 0).sum(0) / n
        cov = np.where(ok, (rain - rm) * (y - ym), 0).sum(0)
        vr = np.where(ok, (rain - rm) ** 2, 0).sum(0)
        vy = np.where(ok, (y - ym) ** 2, 0).sum(0)
        b = cov / vr
        r2 = cov ** 2 / (vr * vy)
        resid = np.where(ok, y - (ym + b * (rain - rm)), np.nan)
    rs, rp = theil_sen_mk(resid, t)
    rain_slope, _ = theil_sen_mk(rain, t)
    return b, r2, rs, rp, rain_slope


def read_stack(files):
    """Reads single-band rasters that must share one grid; returns (array t x rows x cols, grid, warnings)."""
    from osgeo import gdal
    gdal.UseExceptions()
    arrays, grid = [], None
    for f in files:
        ds = gdal.Open(f)
        b = ds.GetRasterBand(1)
        g = (ds.RasterXSize, ds.RasterYSize, tuple(round(v, 6) for v in ds.GetGeoTransform()), ds.GetProjection())
        if grid is None:
            grid = g
        elif g[:3] != grid[:3] or (g[3] and grid[3] and g[3] != grid[3]):
            raise SystemExit(f"Not on the same grid as the first file: {f}. Resample all dates onto one grid "
                             f"(same size, pixel and projection) before computing a trend.")
        a = b.ReadAsArray().astype(np.float64)
        nd = b.GetNoDataValue()
        if nd is not None:
            a[a == nd] = np.nan
        arrays.append(a)
    return np.array(arrays), grid


def write(path, array, grid, dtype="float32", nodata=-9999.0):
    from osgeo import gdal
    gdal.UseExceptions()
    gtype = {"float32": gdal.GDT_Float32, "int8": gdal.GDT_Int16}[dtype]
    w, h, gt, wkt = grid
    ds = gdal.GetDriverByName("GTiff").Create(path, w, h, 1, gtype, ["COMPRESS=DEFLATE"])
    ds.SetGeoTransform(gt)
    if wkt:
        ds.SetProjection(wkt)
    a = np.where(np.isfinite(array), array, nodata).astype(np.float32 if dtype == "float32" else np.int16)
    ds.GetRasterBand(1).WriteArray(a)
    ds.GetRasterBand(1).SetNoDataValue(nodata)
    ds = None


def collect(inputs):
    files = []
    for x in inputs:
        if os.path.isdir(x):
            files += [os.path.join(x, f) for f in sorted(os.listdir(x)) if f.lower().endswith((".tif", ".tiff"))]
        else:
            files.append(x)
    return files


def rain_series(spec, years, grid):
    """Rainfall per year: CSV year,value (broadcast to every pixel) or rasters on the index grid."""
    if os.path.isfile(spec) and spec.lower().endswith(".csv"):
        vals = {}
        with open(spec, newline="") as f:
            for row in csv.reader(f):
                try:
                    vals[int(float(row[0]))] = float(row[1])
                except (ValueError, IndexError):
                    continue  # header or blank line
        missing = [y for y in years if y not in vals]
        if missing:
            raise SystemExit(f"The rainfall CSV has no value for {missing}.")
        return np.array([vals[y] for y in years])[:, None, None] * np.ones((1, grid[1], grid[0]))
    files = collect([spec])
    by_year = {}
    for f in files:
        d = parse_date(f)
        if d:
            by_year.setdefault(d[0], []).append(f)
    missing = [y for y in years if y not in by_year]
    if missing:
        raise SystemExit(f"No rainfall raster for {missing}.")
    out = []
    for y in years:
        a, g = read_stack(by_year[y])
        if g[:3] != grid[:3]:
            raise SystemExit("Rainfall rasters are not on the index grid. Use a CSV of regional values, "
                             "or resample the rainfall onto the index grid (nearest neighbour).")
        out.append(np.nansum(a, axis=0) if len(by_year[y]) > 1 else a[0])
    return np.array(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("inputs", nargs="+", help="a folder of GeoTIFFs or the files themselves")
    ap.add_argument("--out", default="trend", help="output prefix (default: trend)")
    ap.add_argument("--per-year", choices=["mean", "median", "max"], default="mean")
    ap.add_argument("--season", help="keep only dates in these months, e.g. 06-09 (needs the month in the names)")
    ap.add_argument("--min-years", type=int, default=8)
    ap.add_argument("--valid-range", nargs=2, type=float, metavar=("MIN", "MAX"),
                    help="mask values outside this range (e.g. -1 1 for a normalised index)")
    ap.add_argument("--rain", help="rainfall CSV (year,value) or folder of rasters on the same grid")
    ap.add_argument("--alpha", type=float, default=0.05)
    a = ap.parse_args(argv)

    files = collect(a.inputs)
    if not files:
        raise SystemExit("No GeoTIFF found.")
    dated = [(parse_date(f), f) for f in files]
    nodate = [f for d, f in dated if d is None]
    if nodate:
        raise SystemExit("No date in these file names: " + ", ".join(os.path.basename(f) for f in nodate))
    warnings = []
    if a.season:
        m0, m1 = (int(x) for x in a.season.split("-"))
        if any(d[1] is None for d, _ in dated):
            raise SystemExit("--season needs the month in every file name.")
        inside = (lambda m: m0 <= m <= m1) if m0 <= m1 else (lambda m: m >= m0 or m <= m1)
        dated = [(d, f) for d, f in dated if inside(d[1])]
    by_year = {}
    for d, f in sorted(dated):
        by_year.setdefault(d[0], []).append(f)
    years = sorted(by_year)
    counts = {y: len(by_year[y]) for y in years}
    typical = int(np.median(list(counts.values())))
    partial = [y for y in years if counts[y] < typical]
    if partial:
        warnings.append(f"Years with fewer dates than usual ({typical}): {partial}. Their {a.per_year} may be "
                        f"biased by the season; check them or leave them out.")
    if len(years) < a.min_years:
        raise SystemExit(f"Only {len(years)} years ({years}); at least {a.min_years} are needed for a trend "
                         f"(--min-years).")

    stack, grid = read_stack([f for y in years for f in by_year[y]])
    if a.valid_range:
        lo, hi = a.valid_range
        out_of_range = np.nanmean((stack < lo) | (stack > hi))
        if out_of_range > 0:
            warnings.append(f"{out_of_range:.2%} of values fall outside {lo}..{hi} and were masked. A large share "
                            f"points to raw values not scaled to the index (for example x 10000).")
        stack[(stack < lo) | (stack > hi)] = np.nan
    else:
        if np.nanmax(np.abs(stack)) > 1.5:
            warnings.append("Values exceed 1.5: if this is a normalised index (NDVI, NDWI...), the files may hold "
                            "scaled integers. Use --valid-range or rescale first.")
    agg = {"mean": np.nanmean, "median": np.nanmedian, "max": np.nanmax}[a.per_year]
    yearly, k = [], 0
    with np.errstate(all="ignore"):
        import warnings as _w
        with _w.catch_warnings():
            _w.simplefilter("ignore", RuntimeWarning)
            for y in years:
                n = counts[y]
                yearly.append(agg(stack[k:k + n], axis=0))
                k += n
    yearly = np.array(yearly)
    t = np.array(years, dtype=np.float64)
    rows, cols = yearly.shape[1:]
    Y = yearly.reshape(len(years), -1)
    enough = np.isfinite(Y).sum(0) >= a.min_years
    slope, p = theil_sen_mk(Y, t)
    slope[~enough] = np.nan
    p[~enough] = np.nan
    signif = np.where(np.isfinite(p), np.where(p < a.alpha, np.sign(slope), 0), np.nan)
    write(f"{a.out}_slope.tif", slope.reshape(rows, cols), grid)
    write(f"{a.out}_p.tif", p.reshape(rows, cols), grid)
    write(f"{a.out}_signif.tif", signif.reshape(rows, cols), grid, dtype="int8", nodata=-128)

    valid = np.isfinite(slope)
    summary = {"years": years, "dates_per_year": counts, "pixels_with_trend": int(valid.sum()),
               "median_slope_per_decade": float(np.nanmedian(slope) * 10) if valid.any() else None,
               "share_significant_increase": float(np.mean(signif[valid] == 1)) if valid.any() else None,
               "share_significant_decrease": float(np.mean(signif[valid] == -1)) if valid.any() else None}
    if a.rain:
        R = rain_series(a.rain, years, grid).reshape(len(years), -1)
        b, r2, rs, rp, rain_slope = restrend(Y, R, t)
        for arr in (rs, rp, r2):
            arr[~enough] = np.nan
        write(f"{a.out}_residual_slope.tif", rs.reshape(rows, cols), grid)
        write(f"{a.out}_residual_p.tif", rp.reshape(rows, cols), grid)
        write(f"{a.out}_rain_r2.tif", r2.reshape(rows, cols), grid)
        up = valid & (signif == 1)
        with np.errstate(all="ignore"):
            share = b * rain_slope / slope
        summary["rain"] = {
            "median_r2": float(np.nanmedian(r2[valid])) if valid.any() else None,
            "median_rain_trend_per_decade": float(np.nanmedian(rain_slope[valid]) * 10) if valid.any() else None,
            "increasing_pixels_median_share_predicted_by_rain": float(np.nanmedian(share[up])) if up.any() else None,
            "increasing_pixels_keeping_significant_residual_increase":
                float(np.mean((rp[up] < a.alpha) & (rs[up] > 0))) if up.any() else None}
    summary["warnings"] = warnings
    json.dump(summary, open(f"{a.out}_summary.json", "w"), indent=1)

    print(f"Years: {years[0]}-{years[-1]} ({len(years)}), {a.per_year} of {typical} date(s) per year")
    print(f"Pixels with a trend: {summary['pixels_with_trend']:,}")
    if valid.any():
        print(f"Median slope: {summary['median_slope_per_decade']:+.4f} per decade; significant increase "
              f"{summary['share_significant_increase']:.1%}, decrease {summary['share_significant_decrease']:.1%} "
              f"(Mann-Kendall p < {a.alpha})")
    if a.rain and "rain" in summary:
        r = summary["rain"]
        print(f"Rainfall: median R2 {r['median_r2']:.2f}, rainfall trend {r['median_rain_trend_per_decade']:+.1f} "
              f"per decade")
        if r["increasing_pixels_median_share_predicted_by_rain"] is not None:
            print(f"Increasing pixels: rainfall predicts {r['increasing_pixels_median_share_predicted_by_rain']:.0%} "
                  f"of their trend (median); {r['increasing_pixels_keeping_significant_residual_increase']:.0%} keep a "
                  f"significant increase once rainfall is removed")
    for w in warnings:
        print("WARNING " + w)
    print(f"Written: {a.out}_slope.tif, {a.out}_p.tif, {a.out}_signif.tif"
          + (f", {a.out}_residual_slope.tif, {a.out}_residual_p.tif, {a.out}_rain_r2.tif" if a.rain else "")
          + f", {a.out}_summary.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
