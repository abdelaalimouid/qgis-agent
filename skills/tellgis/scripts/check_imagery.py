# -*- coding: utf-8 -*-
"""Checks Sentinel-2 level 2A and Landsat bands that are already in a folder (sent by someone, downloaded by hand or
with another tool) before any calculation: the reflectance formula to use and the evidence for it, what the pixels
say about it, and how cloudy the scene is when the folder has no mask band.
Run:  bash qgis_python.sh check_imagery.py <folder> [--area zone.geojson] [--mask-out cloud_estimate.tif]
--area      polygons of the study area (any vector format): pixel and cloud figures are measured inside them
--mask-out  when there is no mask band, also write the cloud estimate as a raster on the bands' grid
            (1 = likely cloud, 0 = clear, 255 = no data); with several dates, the date is added to the name
Sentinel-2: metadata read when present is a STAC item (item.json, or any .json with "assets") and the ESA product
metadata (MTD_MSIL2A.xml). Bands are recognised by name (B04, B8A, red, nir...) and grouped by the date in the file
name. The formula comes from the metadata when there is some. The pixels can rule an offset out, but over bright
ground (no value below 1000) they cannot tell the two formulas apart: then only the metadata decides.
Landsat: files are recognised by the product id (LC08_L2SP_...) or the band names of Collection 2 (SR_B4, ST_B10,
QA_PIXEL). The script reads the _MTL file (.txt, .json or .xml) or a STAC item, says which band is red and which is
near infrared on that satellite, checks the formula against the pixels, gives surface temperature in degrees C,
reads QA_PIXEL, and measures the missing stripes of Landsat 7 after May 2003.
Lines starting with "WARNING" need an answer before computing anything.
Every known trap has a number, like [SAT101]: rules.json says what it is, what it does to a map and how to handle it.
The report ends with an "impact" line per scene (the mean of each index done right, and what each mistake the folder invites would
have given) and a summary: errors (stop), warnings (handle and report) and traps (the printed formula avoids them).
--json      print the whole report as JSON instead of text"""
import argparse
import datetime
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import raster_io   # noqa: E402
from s2_download import KEYS, offset_already_applied   # noqa: E402  same rule as the download script

RASTERS = {".tif", ".tiff", ".jp2", ".vrt"}
MTD_BANDS = ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B10", "B11", "B12"]
NAMES = {v: k for k, v in KEYS.items()}            # catalogue key (red, nir...) -> band (B04, B08...)
VISIBLE = ("B01", "B02", "B03", "B04")
BASELINE_04 = datetime.date(2022, 1, 25)           # processing baseline 04.00: the -1000 offset starts
SCALE = 0.0001
OFFSET = -0.1
DARK_SHARE = 1.0      # % of values below 1000 (reflectance 0.1) needed to test the offset
LOW_VISIBLE = 0.03    # over land, median visible reflectance is rarely lower
CLOUD_SHARE = 1.0     # % of the area: above it, the scene must not be averaged as it is
MAX_PIXELS = 25_000_000

BAND_RE = re.compile(r"(?<![A-Za-z0-9])(B8A|B0?[1-9]|B1[0-2])(?![A-Za-z0-9])", re.I)
KEY_RE = re.compile(r"(?<![A-Za-z0-9])(coastal|blue|green|rededge[123]|red|nir0[89]|nir|swir16|swir22)(?![A-Za-z0-9])",
                    re.I)
MASK_RE = re.compile(r"(?<![A-Za-z0-9])(SCL|QA_PIXEL|CLM|FMASK|MSK_CLD\w*|CLD\w*|cloud\w*|mask\w*)(?![A-Za-z0-9])",
                     re.I)
DATE_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)")
YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
MIRROR_ID = re.compile(r"S2[A-D]_\d{1,2}[A-Z]{3}_\d{8}_\d+_L2A", re.I)   # Earth Search sentinel-2-l2a item ids
BASELINE_RE = re.compile(r"_N(\d{2})(\d{2})(?![0-9])")                   # ESA product names: ..._N0510_...


# ---------- report ----------

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json"), encoding="utf-8") as _f:
    RULES = json.load(_f)
LEVELS = ("error", "warning", "trap")
UNMASKED = object()
TAG_RE = re.compile(r"\[(SAT\d{3})\]")
REPORT = {"scenes": [], "findings": []}
STATE = {"quiet": False}


def say(text=""):
    """Prints a line. A rule number in it, like [SAT101], also records a finding for the current scene."""
    for code in TAG_RE.findall(text):
        scene = REPORT["scenes"][-1]["scene"] if REPORT["scenes"] else None
        if not any(f["rule"] == code and f["scene"] == scene for f in REPORT["findings"]):
            msg = re.sub(r"\s+", " ", TAG_RE.sub("", text)).strip(" -")
            REPORT["findings"].append({"rule": code, "level": RULES[code]["level"], "scene": scene,
                                       "title": RULES[code]["title"], "message": re.sub(r"^WARNING ", "", msg),
                                       "fix": RULES[code]["fix"]})
    if not STATE["quiet"]:
        print(text)


def start_scene(name, **info):
    REPORT["scenes"].append({"scene": name, **info})


def note(**info):
    REPORT["scenes"][-1].update(info)


def summary():
    """The findings of the whole folder, the most serious first."""
    fs = REPORT["findings"]
    n = {lv: sum(f["level"] == lv for f in fs) for lv in LEVELS}
    plural = lambda k, w: f"{k} {w}{'' if k == 1 else 's'}"   # noqa: E731
    say("\nSummary: " + ", ".join(plural(n[lv], lv) for lv in LEVELS)
        + (". Do not compute anything until the errors are settled." if n["error"] else "."))
    for lv in LEVELS:
        for f in (f for f in fs if f["level"] == lv):
            say(f"  {lv:8} {f['rule']}  {f['title']}" + (f"  ({f['scene']})" if f["scene"] else ""))
            say(f"  {'':16} {f['fix']}")


# ---------- names, dates, metadata ----------

def band_of(name):
    """Band id (B04, B8A...), 'SCL' or another mask name, or None, from a file name."""
    stem = os.path.splitext(os.path.basename(name))[0]
    m = MASK_RE.search(stem)
    if m and m.group(1).upper() == "SCL":
        return "SCL"
    b = BAND_RE.search(stem)
    if b:
        b = b.group(1).upper()
        return b if b == "B8A" else f"B{int(b[1:]):02d}"
    if m:
        return "mask:" + m.group(1)
    k = KEY_RE.search(stem)
    return NAMES.get(k.group(1).lower()) if k else None


def date_of(name):
    """Acquisition date (YYYY-MM-DD) or year (YYYY) found in a file name, else None."""
    m = DATE_RE.search(name)
    if m:
        return "-".join(m.groups())
    m = YEAR_RE.search(name)
    return m.group(1) if m else None


def same_date(a, b):
    """True when two dates agree as far as both are known (a year matches any day of that year)."""
    if not a or not b:
        return False
    return a[:len(b)] == b[:len(a)]


def read_item(path):
    """A STAC item (dict) from a .json file, or None."""
    try:
        with open(path, encoding="utf-8") as f:
            it = json.load(f)
    except (ValueError, OSError):
        return None
    if not (isinstance(it, dict) and "assets" in it and "properties" in it):
        return None
    it["file"] = os.path.basename(path)
    return it


def read_mtd(path):
    """The fields of an ESA MTD_MSIL2A.xml (or MTD_MSIL1C.xml) that decide the reflectance formula."""
    out = {"path": path, "offsets": {}, "date": None, "baseline": None, "quantification": None, "cloud": None,
           "level": "1C" if "1C" in os.path.basename(path).upper() else "2A", "uri": None}
    for el in ET.parse(path).iter():
        tag, text = el.tag.split("}")[-1], (el.text or "").strip()
        if tag == "PRODUCT_START_TIME" and text:
            out["date"] = text[:10]
        elif tag == "PROCESSING_BASELINE" and text:
            out["baseline"] = text
        elif tag in ("BOA_QUANTIFICATION_VALUE", "QUANTIFICATION_VALUE") and text:
            out["quantification"] = float(text)
        elif tag in ("BOA_ADD_OFFSET", "RADIO_ADD_OFFSET") and text:
            i = int(el.get("band_id", -1))
            if 0 <= i < len(MTD_BANDS):
                out["offsets"][MTD_BANDS[i]] = float(text)
        elif tag == "Cloud_Coverage_Assessment" and text:
            out["cloud"] = float(text)
        elif tag == "PRODUCT_URI" and text:
            out["uri"] = text
    return out


def baseline_of(names):
    """Processing baseline (as a float, 5.1 for N0510) found in ESA product names, else None."""
    for n in names:
        m = BASELINE_RE.search(n)
        if m:
            return int(m.group(1)) + int(m.group(2)) / 100
    return None


def after_baseline_04(date):
    """True if acquired on or after 25 January 2022, False if before, None if the date cannot tell."""
    if not date:
        return None
    if len(date) == 4:
        return True if int(date) >= 2023 else (False if int(date) <= 2021 else None)
    try:
        return datetime.date.fromisoformat(date) >= BASELINE_04
    except ValueError:                     # a number that looks like a date but is not one
        return None


# ---------- the formula ----------

def rule(scale, offset, status, evidence):
    return {"scale": scale, "offset": offset, "status": status, "evidence": evidence}


def formula_text(scale, offset):
    if offset == 0:
        return f"reflectance = value x {scale:g}"
    return f"reflectance = value x {scale:g} {'-' if offset < 0 else '+'} {abs(offset):g}"


def rule_from_item(item, bands):
    """Scale and offset for the bands of a STAC item, reading earthsearch:boa_offset_applied before raster:bands."""
    props = item["properties"]
    declared = None
    for b in sorted(bands) + ["B04"]:
        a = item["assets"].get(KEYS.get(b, b)) or item["assets"].get(b) or {}
        rb = (a.get("raster:bands") or [{}])[0]
        if "scale" in rb or "offset" in rb:
            declared = (rb.get("scale", SCALE), rb.get("offset", 0.0))
            break
    scale, offset = declared or (SCALE, 0.0)
    base = f"{item['file']} ({item.get('id', 'STAC item')}"
    base += f", processing baseline {props['s2:processing_baseline']})" if props.get("s2:processing_baseline") else ")"
    if offset_already_applied([item]):
        ev = [f"{base} says earthsearch:boa_offset_applied = true: the values already include the offset.",
              f"Its raster:bands still declares offset {offset:g}. Do not subtract it again: every band would be "
              f"{abs(offset):g} too low and every index skewed. [SAT101]"]
        return rule(scale, 0.0, "documented", ev)
    if declared:
        ev = [f"{base}: raster:bands declares scale {scale:g} and offset {offset:g}, and the item does not say the "
              "offset is already applied." + (" [SAT102]" if offset else "")]
        return rule(scale, offset, "documented", ev)
    return None


def rule_from_mtd(mtd, bands):
    """Scale and offset from ESA's product metadata (BOA_ADD_OFFSET, BOA_QUANTIFICATION_VALUE)."""
    q = mtd["quantification"] or 10000.0
    name = os.path.basename(mtd["path"])
    base = f"{name} (processing baseline {mtd['baseline'] or 'not given'})"
    offs = {mtd["offsets"].get(b) for b in bands if b in mtd["offsets"]}
    ev = []
    if mtd["level"] == "1C":
        ev.append(f"{name} describes a level 1C product: top-of-atmosphere reflectance, not surface reflectance.")
    if not mtd["offsets"]:
        ev.insert(0, f"{base} gives no BOA_ADD_OFFSET: reflectance = value / {q:g}.")
        return rule(1 / q, 0.0, "documented", ev)
    if len(offs) > 1:
        ev.insert(0, f"{base} gives different offsets per band: {mtd['offsets']}.")
    off = sorted(offs)[0] if offs else sorted(set(mtd["offsets"].values()))[0]
    ev.insert(0, f"{base} gives BOA_ADD_OFFSET {off:g} and quantification {q:g}: "
                 f"reflectance = (value {'-' if off < 0 else '+'} {abs(off):g}) / {q:g}." + (" [SAT102]" if off else ""))
    return rule(1 / q, off / q, "documented", ev)


def rule_from_names(names, date):
    """Best guess when the folder has no metadata: Earth Search mirror ids, baseline in the name, then the date."""
    if any(MIRROR_ID.search(n) for n in names):
        return rule(SCALE, 0.0, "likely", [
            "No metadata, but the file names follow the item ids of Earth Search's sentinel-2-l2a mirror "
            "(like S2A_30SUB_20240830_0_L2A), whose values already include the offset. Get the item (item.json) "
            "to confirm."])
    pb = baseline_of(names)
    if pb is not None:
        if pb >= 4:
            return rule(SCALE, OFFSET, "likely", [
                f"No metadata, but the product name gives processing baseline {pb:05.2f}: baselines 04.00 and later "
                "store reflectance + 0.1 (offset -1000). [SAT102]"])
        return rule(SCALE, 0.0, "likely", [
            f"No metadata, but the product name gives processing baseline {pb:05.2f}: before 04.00 there is no "
            "offset."])
    after = after_baseline_04(date)
    if after:
        return rule(SCALE, OFFSET, "assumed", [
            f"No metadata in the folder. Acquired {date}, after 25 January 2022: every level 2A product processed "
            "by ESA since then (baseline 04.00 or later) stores reflectance + 0.1, so offset -1000 is assumed.",
            "This is an assumption: if the files went through another tool or the Earth Search mirror, the offset "
            "may already be applied. Ask where they come from, and tell the user which rule you used. [SAT103]"])
    when = f"Acquired {date}" if date else "No date in the file names"
    why = (", before 25 January 2022: the original products have no offset, but the reprocessed archive "
           "(baseline 05.00 and later) has one." if after is False else ": the date cannot tell whether there is an "
           "offset.")
    return rule(SCALE, None, "unknown", [f"No metadata in the folder. {when}{why}"])


# ---------- pixels ----------

def read_band(path, area=None):
    """Values of the first band as float64 with invalid pixels as NaN (0 counts as no data for integer bands),
    the grid (geotransform, projection, shape) and whether the values are floats. Large rasters are read
    decimated: the statistics stay valid, but no mask can be written."""
    a, gt, wkt, nd, is_float, decimated = raster_io.read(path, MAX_PIXELS)
    bad = ~np.isfinite(a)
    if nd is not None:
        bad |= a == nd
    if not is_float:
        bad |= a <= 0
    if area:
        bad |= ~raster_io.burn(area, gt, wkt, a.shape)
    a[bad] = np.nan
    return a, {"gt": gt, "wkt": wkt, "shape": a.shape, "decimated": decimated}, is_float


def band_stats(values, scale, offset, already):
    """For one band: share of values below reflectance 0.1 before any offset (the pixels that a -0.1 offset turns
    negative), and the median and negative share with the formula (offset None = undecided, taken as 0)."""
    v = values[np.isfinite(values)]
    if not already:
        v = v[v > 0]                         # 0 is no data in Sentinel-2 files
    if v.size == 0:
        return None
    if already:
        r = v
        dark = 100.0 * (r < -OFFSET).mean()
        neg = 100.0 * (r <= 0).mean()        # a writer that clamps to [0, 1] turns negative values into 0
    else:
        r0 = v * scale
        dark = 100.0 * (r0 < -OFFSET).mean()
        r = r0 + (offset or 0.0)
        neg = 100.0 * (r < 0).mean()
    return {"n": int(v.size), "dark %": dark, "negative %": neg, "median": float(np.median(r))}


def judge_offset(stats, offset, status):
    """What the pixels say about the offset: (status after the pixels, lines to print)."""
    vis = {b: s for b, s in stats.items() if b in VISIBLE} or stats
    dark_band = max(vis, key=lambda b: vis[b]["dark %"])
    dark = vis[dark_band]["dark %"]
    lines = []
    if dark <= DARK_SHARE:
        lines.append(f"Almost no value below 1000 (highest share: {dark_band}, {dark:.1f} %), so the pixels cannot "
                     "tell \"value x 0.0001\" from \"value x 0.0001 - 0.1\" here: raw values with the offset never "
                     "go below 1000, and ground with no dark pixel looks the same without it.")
        if status == "unknown":
            lines.append("WARNING no metadata and the pixels cannot decide: ask where the files come from (STAC item, "
                         "MTD_MSIL2A.xml or the product name) before computing anything. [SAT104]")
        elif status in ("assumed", "likely"):
            lines.append("The formula rests on the assumption above: say so in the plan and the report.")
        else:
            lines.append("The formula rests on the metadata above. A plausible-looking result is not a check.")
        return status, lines
    detail = f"{dark:.1f} % of {dark_band} is below 1000"
    if offset is None:
        lines.append(f"{detail}: an offset of -0.1 would make those pixels negative, so the values do not include "
                     "it. Use value x 0.0001.")
        return "from the pixels", lines
    if offset < 0:
        lines.append(f"WARNING {detail}: with this formula those pixels are negative reflectance. The offset seems "
                     "to be already in the values (Earth Search mirror, or an export that applied it). Check where "
                     "the files come from before computing anything. [SAT105]")
        return "contradicted", lines
    lines.append(f"{detail}: an offset of -0.1 would make those pixels negative, which agrees with this formula.")
    return status, lines


def hot_clouds(blue, red):
    """Bright, bluish pixels: the haze test of Fmask (Zhu and Woodcock 2012), blue - 0.5 x red - 0.08 > 0, on
    surface reflectance. It finds thick cloud with few false alarms, misses thin cloud and every shadow, and also
    counts snow, salt flats and white roofs."""
    return (blue - 0.5 * red - 0.08) > 0


def scl_shares(path, area):
    a = read_band(path, area)[0]
    v = a[np.isfinite(a)]
    if v.size == 0:
        return None
    pc = lambda codes: 100.0 * np.isin(v, codes).mean()   # noqa: E731
    return {"clouds %": pc([8, 9, 10]), "shadows %": pc([3]), "snow %": pc([11])}


def scl_clear(path, grid):
    """Clear pixels of an SCL band (codes 0, 1, 3, 8, 9, 10 and 11 out) on another grid, by nearest neighbour: each
    pixel takes the SCL code under its centre, and pixels outside the SCL band are not clear. None when the two are in
    different projections."""
    a, g, _ = read_band(path)
    if g["wkt"] != grid["wkt"] or any(x[2] or x[4] for x in (g["gt"], grid["gt"])):
        return None
    ok = np.isfinite(a) & ~np.isin(a, [1, 3, 8, 9, 10, 11])
    (h, w), t, s = grid["shape"], grid["gt"], g["gt"]
    col = np.floor((t[0] + (np.arange(w) + 0.5) * t[1] - s[0]) / s[1]).astype(int)
    row = np.floor((t[3] + (np.arange(h) + 0.5) * t[5] - s[3]) / s[5]).astype(int)
    out = np.zeros((h, w), bool)
    cs, rs = (col >= 0) & (col < a.shape[1]), (row >= 0) & (row < a.shape[0])
    out[np.ix_(rs, cs)] = ok[np.ix_(row[rs], col[cs])]
    return out


def write_mask(path, cloud, valid, grid):
    out = np.where(valid, cloud.astype("uint8"), 255).astype("uint8")
    raster_io.write_byte(path, out, grid["gt"], grid["wkt"], 255,
                         "cloud estimate (Fmask haze test): 1 likely cloud, 0 clear")


# ---------- what a mistake would have cost ----------

INDICES = (("NDVI", "vegetation", "nir08", "red"), ("NDWI", "open water", "green", "nir08"),
           ("MNDWI", "open water", "green", "swir16"), ("NDMI", "moisture", "nir08", "swir16"),
           ("NBR", "burn scars", "nir08", "swir22"))


def coarser(a, ga, keep, target):
    """A band and its mask averaged onto a coarser grid that starts at the same corner (10 m to 20 m). None when the two
    grids do not fit together."""
    if a.shape == target["shape"]:
        return a, keep
    f = int(round(target["gt"][1] / ga["gt"][1]))
    h, w = target["shape"]
    if f < 2 or a.shape != (h * f, w * f) or abs(ga["gt"][0] - target["gt"][0]) + abs(ga["gt"][3] - target["gt"][3]) > 1:
        return None, None
    blocks = lambda x: x.reshape(h, f, w, f)          # noqa: E731
    return blocks(a).mean(axis=(1, 3)), None if keep is None else blocks(keep).all(axis=(1, 3))


def mean_index(one, two, keep=None):
    """Mean of (one - two) / (one + two), each pixel clipped to [-1, 1]. Each band is (reflectance, grid); keep is the
    clear pixels on the finer of the two grids, or on the common one."""
    if one is None or two is None:
        return None
    big = max((one[1], two[1]), key=lambda g: abs(g["gt"][1]))
    parts = []
    for v, g in (one, two):
        v, k = coarser(v, g, keep if keep is not None and keep.shape == v.shape else None, big)
        if v is None:
            return None
        parts.append((v, k))
    (a, ka), (b, kb) = parts
    ok = np.isfinite(a) & np.isfinite(b)
    if keep is not None:
        masks = [k for k in (ka, kb, keep) if k is not None and k.shape == ok.shape]
        if not masks:
            return None
        ok &= masks[0]
    a, b = a[ok], b[ok]
    s = a + b
    a, b, s = a[s != 0], b[s != 0], s[s != 0]
    return float(np.clip((a - b) / s, -1, 1).mean()) if s.size else None


def impact(right, mistakes, how=""):
    """Prints and records what each mistake does to the mean of every index the bands allow. right is (bands, keep), with
    bands a function from a role (red, nir08...) to (reflectance, grid) or None. Each mistake is (rule, text, bands, keep,
    factor)."""
    rows = []
    for name, use, one, two in INDICES:
        v = mean_index(right[0](one), right[0](two), right[1])
        if v is None:
            continue
        bad = [(c, txt, mean_index(b(one), b(two), k), x) for c, txt, b, k, x in mistakes]
        rows.append({"index": name, "for": use, "right": round(v, 4), "mistakes": [
            {"rule": c, "mistake": txt, "value": round(w * x, 4)} for c, txt, w, x in bad
            if w is not None and abs(w * x - v) >= 0.005]})
    if not rows:
        return
    note(impact=rows)
    first = rows[0]
    say(f"  impact    mean {first['index']} {first['right']:.3f}{how}"
        + (", and what the mistakes this folder invites would give:" if first["mistakes"] else
           ": none of the usual mistakes would move it by 0.005 or more."))
    for m in first["mistakes"]:
        d = m["value"] - first["right"]
        say(f"  {'':9} {m['value']:.3f} ({'+' if d > 0 else '-'}{abs(d):.3f})  {m['mistake']} ({m['rule']})")
    for r in rows[1:]:
        if r["mistakes"]:
            say(f"  {'':9} {r['index']} ({r['for']}): {r['right']:.3f} done right, "
                + ", ".join(f"{m['value']:.3f} with {m['rule']}" for m in r["mistakes"]))


# ---------- one scene ----------

def check_scene(date, files, items, mtds, other_masks, area, mask_out, s2_meta):
    bands = {b: p for p, b in files.items() if b and not b.startswith("mask:") and b != "SCL"}
    scl = [p for p, b in files.items() if b == "SCL"]
    names = [os.path.basename(p) for p in files]
    start_scene(f"Sentinel-2 {date or 'without a date'}", sensor="Sentinel-2", date=date,
                files=sorted(os.path.basename(p) for p in files))
    say(f"\n== Scene {date or '(no date in the names)'}: {', '.join(sorted(bands)) or 'no band'}"
        f"{' + SCL' if scl else ''}")
    for p in sorted(files):
        say(f"  file      {os.path.basename(p)}")
    if not bands:
        say("  no spectral band recognised in the file names (B02, B04, red, nir...)")
        return

    data = {b: read_band(p, area) for b, p in sorted(bands.items())}
    floats = [b for b, (_, _, f) in data.items() if f]
    reflectance_already = bool(floats) and all(
        np.nanpercentile(data[b][0], 99) <= 2 for b in floats if np.isfinite(data[b][0]).any())

    item = next((it for it in items if same_date(it["properties"].get("datetime", "")[:10], date)
                 or any(it.get("id", "\0") in n for n in names)), None)
    if item is None and len(items) == 1 and date is None:
        item = items[0]
    mtd = next((m for m in mtds if same_date(m["date"], date)), None)
    if mtd is None and len(mtds) == 1 and date is None:
        mtd = mtds[0]
    if items and item is None:
        say("  note      the STAC item(s) in the folder are for other dates: "
            + ", ".join(it["properties"].get("datetime", "?")[:10] for it in items))
    if mtds and mtd is None:
        say("  note      the MTD file(s) in the folder are for other dates: "
            + ", ".join(m["date"] or "?" for m in mtds))

    if reflectance_already:
        ev = ["The values are floats between 0 and 1: already reflectance, no scale or offset to apply."]
        if s2_meta:
            ev.append(f"{os.path.basename(s2_meta)}: written by s2_download.py, which handles the offset.")
        r = rule(1.0, 0.0, "already reflectance", ev)
    else:
        r = (rule_from_item(item, bands) if item else None) or (rule_from_mtd(mtd, bands) if mtd else None) \
            or rule_from_names(names, date)
        if item and mtd and r["evidence"][0].startswith(item["file"]):
            r["evidence"].append(f"{os.path.basename(mtd['path'])} describes ESA's original product; the item "
                                 "describes these files, so the item wins.")

    stats = {b: band_stats(a, r["scale"], r["offset"], reflectance_already) for b, (a, _, _) in data.items()}
    stats = {b: s for b, s in stats.items() if s}
    if not stats:
        say("  WARNING no valid pixel (inside the area) [SAT401]")
        return
    status, pixel_lines = judge_offset(stats, r["offset"], r["status"]) if not reflectance_already else (
        r["status"], [])
    if status == "from the pixels":
        r["offset"] = 0.0
        stats = {b: band_stats(data[b][0], r["scale"], 0.0, False) for b in stats}
    if status == "contradicted" and r["status"] == "assumed":
        status = "undecided"

    if status in ("unknown", "undecided"):
        say(f"  formula   UNDECIDED: {formula_text(SCALE, 0.0)}  or  {formula_text(SCALE, OFFSET)}")
    else:
        say(f"  formula   {formula_text(r['scale'], r['offset'])}   ({status})")
    settled = status not in ("unknown", "undecided", "contradicted")
    note(formula=formula_text(r["scale"], r["offset"]) if settled else None, status=status,
         scale=r["scale"] if settled else None, offset=r["offset"] if settled else None)
    for i, e in enumerate(r["evidence"]):
        say(f"  {'evidence' if i == 0 else '':9} - {e}")

    say(f"  pixels    {'band':5} {'<1000':>7} {'median':>7} {'negative':>9}   (median and negative share with "
        f"{'the formula above' if status not in ('unknown', 'undecided') else 'no offset'})")
    for b, s in stats.items():
        dark = f"{s['dark %']:.1f} %" if not reflectance_already else "-"
        say(f"            {b:5} {dark:>7} {s['median']:7.3f} {s['negative %']:7.1f} %")
    for line in pixel_lines:
        say(f"  {'':9} {line}")
    if reflectance_already:
        vis = {b: s for b, s in stats.items() if b in VISIBLE} or stats
        worst = max(vis, key=lambda b: vis[b]["negative %"])
        if vis[worst]["negative %"] > DARK_SHARE:
            say(f"  WARNING {vis[worst]['negative %']:.1f} % of {worst} is zero or negative: an offset may have "
                "been subtracted twice before these files were written. [SAT106]")
    low = [b for b in ("B02", "B03", "B04") if b in stats and stats[b]["median"] < LOW_VISIBLE]
    if low and status not in ("unknown", "undecided"):
        say(f"  WARNING median reflectance of {', '.join(low)} below {LOW_VISIBLE}: unless the area is mostly "
            "water, the offset may have been applied twice. [SAT106]")

    keep, cloud_rule = s2_clouds(data, r, scl, other_masks, area, mask_out, item, mtd, reflectance_already)
    if not settled or keep is UNMASKED:
        return                               # never call a mean "right" when known clouds are still in it
    role = {"green": "B03", "red": "B04", "swir16": "B11", "swir22": "B12",
            "nir08": "B08" if "B08" in data else "B8A"}

    def bands(off):
        return lambda x: (data[role[x]][0] * r["scale"] + off, data[role[x]][1]) if role[x] in data else None
    text = " ".join(r["evidence"])
    wrong = []
    if "SAT101" in text or (r["offset"] == 0 and status in ("likely", "from the pixels") and date
                            and after_baseline_04(date)):
        wrong.append(("SAT101", "the offset subtracted a second time", bands(OFFSET), keep, 1))
    if r["offset"]:
        wrong.append(("SAT102", "the offset ignored", bands(0.0), keep, 1))
    if keep is not None:
        wrong.append((cloud_rule, "clouds averaged in" if cloud_rule == "SAT301" else
                      "clouds and shadows averaged in", bands(r["offset"]), None, 1))
    impact((bands(r["offset"]), keep), wrong, "" if keep is None else
           " (clouds masked with the estimate, a lower bound)" if cloud_rule == "SAT301" else " (clear pixels)")


def s2_clouds(data, r, scl, other_masks, area, mask_out, item, mtd, reflectance_already):
    """Cloud lines of a Sentinel-2 scene. Returns the clear pixels on the red band's grid (None if there is nothing to
    mask, UNMASKED if there is but the mask could not be applied) and the rule that applies."""
    tile = []
    if item and item["properties"].get("eo:cloud_cover") is not None:
        tile.append(f"{item['file']} gives {item['properties']['eo:cloud_cover']:.1f} %")
    if mtd and mtd["cloud"] is not None:
        tile.append(f"{os.path.basename(mtd['path'])} gives {mtd['cloud']:.1f} %")
    tile_txt = (" and ".join(tile) + " cloud for the whole tile (about 110 km across), not for this area.") \
        if tile else ""
    if scl:
        s = scl_shares(scl[0], area)
        if s:
            cloudy = s["clouds %"] + s["shadows %"]
            say(f"  clouds    SCL band: clouds (8, 9, 10) {s['clouds %']:.1f} %, shadows (3) {s['shadows %']:.1f} %, "
                f"snow (11) {s['snow %']:.1f} %{' inside the area' if area else ''}. Mask these codes (and 0, 1) "
                "before averaging." + (" [SAT304]" if cloudy >= 50 else " [SAT303]" if cloudy > CLOUD_SHARE else ""))
            note(clouds={"source": "SCL", "cloud %": round(s["clouds %"], 1), "shadow %": round(s["shadows %"], 1)})
            if "B04" in data and cloudy > CLOUD_SHARE:
                keep = scl_clear(scl[0], data["B04"][1])
                return (UNMASKED if keep is None else keep), "SAT304" if cloudy >= 50 else "SAT303"
        return None, None
    if other_masks:
        say(f"  clouds    mask band found: {', '.join(os.path.basename(p) for p in other_masks)}. Use it to exclude "
            "clouds before averaging (codes in its product guide).")
        return UNMASKED, None
    if "B02" not in data or "B04" not in data or data["B02"][1]["shape"] != data["B04"][1]["shape"]:
        say("  clouds    No mask band (SCL or similar), and no blue band (B02) on the red band's grid (B04): no "
            "cloud estimate from these bands.")
        if tile_txt:
            say(f"  {'':9} {tile_txt}")
        say(f"  {'':9} Look at the scene, or get the SCL band, before averaging; report what you did. [SAT302]")
        return None, None
    off = 0.0 if r["offset"] is None or reflectance_already else r["offset"]
    scale = 1.0 if reflectance_already else r["scale"]
    blue, red = data["B02"][0] * scale + off, data["B04"][0] * scale + off
    valid = np.isfinite(blue) & np.isfinite(red)
    cloud = np.zeros(blue.shape, bool)
    cloud[valid] = hot_clouds(blue[valid], red[valid])
    share = 100.0 * cloud[valid].mean() if valid.any() else 0.0
    where = "of the area" if area else "of the scene"
    if share > CLOUD_SHARE:
        say(f"  WARNING no mask band (SCL or similar), and {share:.1f} % {where} looks like cloud (Fmask haze test "
            "on B02 and B04).")
        say(f"  {'':9} This is a lower bound: thin cloud and cloud shadows are mostly missed. Do not average this "
            "scene as it is: mask it (with the SCL band if you can get it, or this estimate, saying so) and report "
            "the cloud share with the result. [SAT301]")
    else:
        say(f"  clouds    no mask band; {share:.1f} % {where} looks like cloud (Fmask haze test on B02 and B04). "
            "Thin cloud and shadows are not detected: look at a natural colour composite before averaging. [SAT302]")
    if tile_txt:
        say(f"  {'':9} {tile_txt}")
    if mask_out:
        if data["B02"][1]["decimated"]:
            say("  mask      not written: the bands are too large; clip them to the area first, then rerun.")
        else:
            write_mask(mask_out, cloud, valid, data["B02"][1])
            say(f"  mask      {mask_out} (1 = likely cloud, 0 = clear, 255 = no data)")
    note(clouds={"source": "haze test on B02 and B04", "cloud %": round(share, 1)})
    return (~cloud, "SAT301") if share > CLOUD_SHARE else (None, None)


# ---------- Landsat ----------

LS_ID = re.compile(r"(?<![A-Za-z0-9])L([CEOT])(0[4-9])_(L1TP|L1GT|L1GS|L2SP|L2SR)_(\d{3})(\d{3})_(\d{8})_\d{8}_"
                   r"(0[12])_(T1|T2|RT)", re.I)
LS_BAND = re.compile(r"(?<![A-Za-z0-9])(SR_B[1-7]|ST_B(?:6|10)|QA_PIXEL|sr_band[1-7]|pixel_qa)(?![A-Za-z0-9])", re.I)
LS_AUX = re.compile(r"(?<![A-Za-z0-9])(QA_RADSAT|SR_QA_AEROSOL|SR_CLOUD_QA|SR_ATMOS_OPACITY|ST_(?:QA|TRAD|URAD|DRAD|"
                    r"ATRAN|EMIS|EMSD|CDIST)|ANG|VAA|VZA|SAA|SZA)(?![A-Za-z0-9])", re.I)
LS_L1 = re.compile(r"_(B(?:[1-9]|1[01])|B6_VCID_[12])$", re.I)
LS_MTL = re.compile(r"_MTL\.(txt|json|xml)$", re.I)
LS_SAT = re.compile(r"(?<![A-Za-z0-9])(?:landsat[-_ ]?0?|L[CEOT]0?)([4-9])(?![0-9])", re.I)
LS_SCALE, LS_OFFSET = 0.0000275, -0.2            # Collection 2 level 2 surface reflectance
ST_SCALE, ST_OFFSET = 0.00341802, 149.0          # Collection 2 level 2 surface temperature, kelvin
C1_SCALE = 0.0001                                # Collection 1 surface reflectance (retired at the end of 2022)
LS_BAD = 10.0                                    # % of negative reflectance in a visible band that rules a formula out
SLC_OFF = datetime.date(2003, 5, 31)             # Landsat 7 scan line corrector failure
ROLES = {"oli": {1: "coastal", 2: "blue", 3: "green", 4: "red", 5: "nir08", 6: "swir16", 7: "swir22"},
         "tm": {1: "blue", 2: "green", 3: "red", 4: "nir08", 5: "swir16", 7: "swir22"}}
FAMILY = {4: "tm", 5: "tm", 7: "tm", 8: "oli", 9: "oli"}
SENSOR = {4: "Landsat 4 TM", 5: "Landsat 5 TM", 7: "Landsat 7 ETM+", 8: "Landsat 8 OLI", 9: "Landsat 9 OLI-2"}
ROLE_TXT = {"coastal": "coastal", "blue": "blue", "green": "green", "red": "red", "nir08": "near infrared",
            "swir16": "SWIR 1.6", "swir22": "SWIR 2.2"}


def is_landsat(name):
    return bool(LS_ID.search(name) or LS_BAND.search(os.path.splitext(name)[0]) or LS_MTL.search(name))


def landsat_part(name):
    """What a Landsat file holds: ('sr', 4), ('st', 10), ('qa', None), ('l1', 4), ('aux', name) or None."""
    stem = os.path.splitext(os.path.basename(name))[0]
    m = LS_BAND.search(stem)
    if m:
        t = m.group(1).upper()
        if t.startswith("SR_B") or t.startswith("SR_BAND"):
            return ("sr", int(t[-1]))
        if t.startswith("ST_B"):
            return ("st", int(t[4:]))
        return ("qa", t)
    m = LS_AUX.search(stem)
    if m:
        return ("aux", m.group(1).upper())
    i = LS_ID.search(stem)
    m = LS_L1.search(stem)
    if i and i.group(3).upper().startswith("L1") and m:
        t = m.group(1).upper()
        return ("l1", 6 if t.startswith("B6_") else int(t[1:]))
    return None


def landsat_id(name):
    """Satellite, level, path, row, date and collection from a Landsat product id in a name, else {}."""
    m = LS_ID.search(name)
    if not m:
        return {}
    d = m.group(6)
    return {"sat": int(m.group(2)), "level": m.group(3).upper(), "path": m.group(4), "row": m.group(5),
            "date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "collection": int(m.group(7)), "id": m.group(0)}


def read_mtl(path):
    """A Landsat _MTL file (.txt, .json or .xml) as {group: {key: value}}, plus 'file'."""
    groups = {}
    ext = os.path.splitext(path)[1].lower()
    if ext == ".txt":
        stack = []
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                k, _, v = line.partition("=")
                k, v = k.strip(), v.strip().strip('"')
                if k == "GROUP":
                    stack.append(v)
                    groups.setdefault(v, {})
                elif k == "END_GROUP":
                    stack = stack[:-1]
                elif k and stack:
                    groups[stack[-1]][k] = v
    elif ext == ".json":
        with open(path, encoding="utf-8") as f:
            def walk(d, name):
                for k, v in d.items():
                    if isinstance(v, dict):
                        walk(v, k)
                    else:
                        groups.setdefault(name, {})[k] = str(v)
            walk(json.load(f), "")
    else:
        def walk(el):
            for c in el:
                tag = c.tag.split("}")[-1]
                if len(c):
                    walk(c)
                else:
                    groups.setdefault(el.tag.split("}")[-1], {})[tag] = (c.text or "").strip()
        walk(ET.parse(path).getroot())
    groups["file"] = os.path.basename(path)
    return groups


def mtl_get(mtl, key, group=None):
    """A value of an MTL, from one group or from the first group that has the key."""
    if not mtl:
        return None
    for g, kv in mtl.items():
        if g != "file" and (group is None or g == group) and key in kv:
            return kv[key]
    return None


def mtl_float(mtl, key, group=None):
    v = mtl_get(mtl, key, group)
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def is_landsat_item(it):
    p = it.get("properties", {})
    return "landsat" in str(p.get("platform", "")).lower() or any(k.startswith("landsat:") for k in p)


def item_asset(item, path):
    """The asset of a STAC item whose file name is this file's, else None."""
    base = os.path.basename(path).lower()
    for a in item.get("assets", {}).values():
        href = str(a.get("href", "")).split("?")[0]
        if os.path.basename(href).lower() == base:
            return a
    return None


def item_scale(item, path, key):
    a = item_asset(item, path) or item["assets"].get(key) or {}
    rb = (a.get("raster:bands") or [{}])[0]
    if "scale" in rb or "offset" in rb:
        return rb.get("scale", 1.0), rb.get("offset", 0.0)
    return None


def landsat_sr_rule(scene, sr):
    """Scale and offset of the surface reflectance bands, with the evidence: STAC item, MTL, then the names."""
    item, mtl, info = scene["item"], scene["mtl"], scene["info"]
    fam = scene["family"]
    if item:
        n, p = sorted(sr.items())[0]
        key = ROLES.get(fam or "oli", {}).get(n, f"SR_B{n}")
        got = item_scale(item, p, key)
        if got:
            return rule(got[0], got[1], "documented", [
                f"{item['file']} ({item.get('id', 'STAC item')}): raster:bands declares scale {got[0]:g} and offset "
                f"{got[1]:g} for {os.path.basename(p)}."])
    if mtl:
        n = sorted(sr)[0]
        g2 = "LEVEL2_SURFACE_REFLECTANCE_PARAMETERS"
        m, a = mtl_float(mtl, f"REFLECTANCE_MULT_BAND_{n}", g2), mtl_float(mtl, f"REFLECTANCE_ADD_BAND_{n}", g2)
        if m is not None and a is not None:
            ev = [f"{mtl['file']}, group {g2}: REFLECTANCE_MULT_BAND_{n} = {m:g}, REFLECTANCE_ADD_BAND_{n} = {a:g}."]
            g1 = "LEVEL1_RADIOMETRIC_RESCALING"
            m1, a1 = mtl_float(mtl, f"REFLECTANCE_MULT_BAND_{n}", g1), mtl_float(mtl, f"REFLECTANCE_ADD_BAND_{n}", g1)
            if m1 is not None and (m1, a1) != (m, a):
                ev.append(f"The same file also gives {m1:g} and {a1:g} under {g1}: those are for the Level 1 "
                          "product (top of atmosphere), not for these SR_ files. Do not use them here. [SAT205]")
            return rule(m, a, "documented", ev)
    c1 = info.get("collection") == 1 or any("SR_BAND" in os.path.basename(p).upper() for p in sr.values())
    if c1:
        return rule(C1_SCALE, 0.0, "likely", [
            "No metadata, but the names are those of Collection 1 (sr_band, or _01_ in the product id): reflectance "
            "= value x 0.0001. Collection 1 was retired at the end of 2022; do not mix it with Collection 2 in one "
            "series without converting it."])
    how = "the product id says Collection 2 level 2" if info.get("collection") == 2 else \
        "the band names (SR_B...) are those of Collection 2 level 2"
    return rule(LS_SCALE, LS_OFFSET, "likely", [
        f"No metadata, but {how}: reflectance = value x 0.0000275 - 0.2 for every SR_ band. Get the _MTL file to "
        "confirm."])


def ls_stats(values, scale, offset, already):
    v = values[np.isfinite(values)]
    if v.size == 0:
        return None
    r = v if already else v * scale + offset
    return {"n": int(v.size), "raw median": float(np.median(v)), "median": float(np.median(r)),
            "negative %": 100.0 * (r < 0).mean(), "above 1 %": 100.0 * (r > 1).mean()}


def judge_landsat(stats, r, roles, already):
    """(status after the pixels, lines) for the surface reflectance bands. A wrong scale moves the medians of every
    band; haze, cloud and dark ground only make some pixels negative, so the medians decide."""
    vis = {b: s for b, s in stats.items() if roles.get(b) in ("blue", "green", "red")} or stats
    worst = max(vis, key=lambda b: vis[b]["negative %"])
    neg, med = vis[worst]["negative %"], max(s["median"] for s in vis.values())
    low = min(vis, key=lambda b: vis[b]["median"])
    if already and vis[low]["median"] < -0.1:
        return "contradicted", [
            f"WARNING the values are floats near -0.2 (median of {low} {vis[low]['median']:.3f}): the formula "
            "value x 0.0000275 - 0.2 seems to have been applied twice. Go back to the raw values or to the "
            "reflectance file, and check before computing anything. [SAT208]"]
    if vis[low]["median"] >= 0 and med <= 0.8:
        lines = [f"The pixels agree: with this formula the visible medians are {vis[low]['median']:.3f} to {med:.3f}."]
        if neg > LS_BAD:
            lines.append(f"{neg:.1f} % of {worst} is still negative: haze, cloud or very dark ground, not the formula. "
                         "Mask them (QA_PIXEL) rather than clamping them to 0.")
        return r["status"], lines
    raw = vis[low]["raw median"]
    if already:
        hint = "the values do not behave like surface reflectance"
    elif r["scale"] > 0.00005 and raw > 7273:
        hint = (f"raw values this high (median {raw:.0f}) look like Collection 2 level 2, where 7273 is "
                "reflectance 0: use value x 0.0000275 - 0.2")
    elif r["scale"] < 0.00005 and raw < 7273:
        hint = (f"raw values this low (median {raw:.0f}) are below 7273, the Collection 2 value of reflectance 0: "
                "they look like a product scaled by 0.0001 (Collection 1, or another tool's export)")
    else:
        hint = "the values do not match this formula"
    return "contradicted", [
        f"WARNING with this formula the median of {low} is {vis[low]['median']:.3f} and the highest visible median "
        f"{med:.3f} ({neg:.1f} % of {worst} negative): {hint}. Find out where the files come from before computing "
        "anything. [SAT208]"]


def qa_pixel_shares(path, area):
    """Shares of the Collection 2 QA_PIXEL bits over the pixels that are not fill."""
    a = read_band(path, area)[0]
    v = a[np.isfinite(a)].astype("int64")
    v = v[(v & 1) == 0]                                   # bit 0: fill
    if v.size == 0:
        return None
    bit = lambda k: 100.0 * ((v >> k) & 1).mean()          # noqa: E731
    masked = 100.0 * (((v >> 1) | (v >> 3) | (v >> 4)) & 1).mean()
    return {"dilated": bit(1), "cirrus": bit(2), "cloud": bit(3), "shadow": bit(4), "snow": bit(5),
            "water": bit(7), "masked": masked}


def missing_share(path, area):
    """% of the area (or the scene) with no data in a band, and whether an area was used."""
    a, grid, _ = read_band(path)
    inside = raster_io.burn(area, grid["gt"], grid["wkt"], grid["shape"]) if area else np.ones(grid["shape"], bool)
    if not inside.any():
        return None
    return 100.0 * (~np.isfinite(a[inside])).mean()


def landsat_scenes(files, mtls, items):
    """Groups Landsat files into scenes (product id, else date) and attaches each scene's MTL and STAC item."""
    scenes = {}
    for p in files:
        name = os.path.basename(p)
        info = landsat_id(name)
        key = (info.get("sat"), info.get("path"), info.get("row"), info.get("date") or date_of(name))
        sc = scenes.setdefault(key, {"files": {}, "info": info, "date": key[3], "mtl": None, "item": None})
        sc["files"][p] = landsat_part(name)
    for m in mtls:
        mi = landsat_id(mtl_get(m, "LANDSAT_PRODUCT_ID") or m["file"])
        md = mi.get("date") or mtl_get(m, "DATE_ACQUIRED")
        for key, sc in scenes.items():
            if (mi and sc["info"] and (mi["sat"], mi["path"], mi["row"], mi["date"]) == key) or \
                    (not sc["info"] and same_date(md, sc["date"])) or (len(scenes) == 1 and len(mtls) == 1):
                sc["mtl"] = sc["mtl"] or m
    for it in items:
        idate = str(it["properties"].get("datetime", ""))[:10]
        for sc in scenes.values():
            names = [os.path.basename(p) for p in sc["files"]]
            if any(it.get("id", "\0") in n for n in names) or any(item_asset(it, p) for p in sc["files"]) or \
                    same_date(idate, sc["date"]) or (len(scenes) == 1 and len(items) == 1):
                sc["item"] = sc["item"] or it
    for sc in scenes.values():
        sat, how = sc["info"].get("sat"), "product id"
        if sat is None and sc["mtl"]:
            m = LS_SAT.search(mtl_get(sc["mtl"], "SPACECRAFT_ID") or "")
            sat, how = (int(m.group(1)), sc["mtl"]["file"]) if m else (None, how)
        if sat is None and sc["item"]:
            m = LS_SAT.search(str(sc["item"]["properties"].get("platform", "")))
            sat, how = (int(m.group(1)), sc["item"]["file"]) if m else (None, how)
        if sat is None:
            m = next((LS_SAT.search(os.path.basename(p)) for p in sc["files"] if LS_SAT.search(os.path.basename(p))),
                     None)
            sat, how = (int(m.group(1)), "file names") if m else (None, how)
        parts = [v for v in sc["files"].values() if v]
        if sat is None and any(v in (("sr", 6), ("st", 10)) for v in parts):
            sc["family"], sc["how"] = "oli", "bands (SR_B6 or ST_B10 exist only on Landsat 8 and 9)"
        elif sat is None and ("st", 6) in parts:
            sc["family"], sc["how"] = "tm", "bands (ST_B6 exists only on Landsat 4 to 7)"
        else:
            sc["family"], sc["how"] = FAMILY.get(sat), how
        sc["sat"] = sat
        sc["date"] = sc["date"] or (mtl_get(sc["mtl"], "DATE_ACQUIRED") if sc["mtl"] else None)
    return scenes


def check_landsat_scene(sc, area, mask_out):
    info, fam, sat, mtl, item = sc["info"], sc["family"], sc["sat"], sc["mtl"], sc["item"]
    sr = {v[1]: p for p, v in sc["files"].items() if v and v[0] == "sr"}
    st = {v[1]: p for p, v in sc["files"].items() if v and v[0] == "st"}
    qa = [p for p, v in sc["files"].items() if v and v[0] == "qa"]
    l1 = {v[1]: p for p, v in sc["files"].items() if v and v[0] == "l1"}
    level = info.get("level") or (mtl_get(mtl, "PROCESSING_LEVEL") if mtl else None) or "L1"
    coll = info.get("collection") or (int(float(mtl_get(mtl, "COLLECTION_NUMBER"))) if mtl and
                                      mtl_get(mtl, "COLLECTION_NUMBER") else None)
    what = SENSOR.get(sat) or {"oli": "Landsat 8 or 9", "tm": "Landsat 4 to 7"}.get(fam, "satellite unknown")
    where = f", path {info['path']} row {info['row']}" if info else ""
    start_scene(f"{what} {sc['date'] or 'without a date'}", sensor=what, date=sc["date"],
                files=sorted(os.path.basename(p) for p in sc["files"]))
    say(f"\n== Landsat scene {sc['date'] or '(no date in the names)'}{where}: {what}, "
        f"{'Collection ' + str(coll) + ' ' if coll else ''}{'level 1 (' + level + ')' if l1 and not sr else 'level 2'}")
    for p in sorted(sc["files"]):
        say(f"  file      {os.path.basename(p)}")
    for src, label in ((mtl, "metadata"), (item, "STAC item")):
        if src:
            say(f"  {label:9} {src['file']}")

    # which band is which
    roles = ROLES.get(fam, {})
    nums = sorted(set(sr) | set(l1))
    pre = "SR_B" if sr else "B"
    if nums and roles:
        say(f"  bands     {', '.join(f'{pre}{n} ' + ROLE_TXT.get(roles.get(n), '(none)') for n in nums)} "
            f"({'Landsat 8/9' if fam == 'oli' else 'Landsat 4-7'} numbering, from the {sc['how']})")
        red, nir = (4, 5) if fam == "oli" else (3, 4)
        other = "(SR_B4 - SR_B3) / (SR_B4 + SR_B3) on Landsat 4-7" if fam == "oli" else \
            "(SR_B5 - SR_B4) / (SR_B5 + SR_B4) on Landsat 8/9"
        say(f"  {'':9} NDVI here = ({pre}{nir} - {pre}{red}) / ({pre}{nir} + {pre}{red}); the same index is "
            f"{other.replace('SR_B', pre)}. [SAT201]")
        note(bands={roles[n]: f"{pre}{n}" for n in nums if n in roles})
    elif nums:
        say("  WARNING the satellite is not in the names, the metadata or the bands: on Landsat 8/9 B4 is red and B5 "
            "near infrared, on Landsat 4-7 B3 is red and B4 near infrared. Find out which before computing an index. "
            "[SAT202]")

    def stripes():
        if sat == 7 and sc["date"] and len(sc["date"]) == 10 and datetime.date.fromisoformat(sc["date"]) >= SLC_OFF:
            ref = sr.get(3) or l1.get(3) or (sorted(sr.values()) or sorted(l1.values()) or [None])[0]
            miss = missing_share(ref, area) if ref else None
            txt = f": {miss:.1f} % of {'the area' if area else 'the scene'} has no data in {os.path.basename(ref)}" \
                if miss is not None else ""
            say(f"  stripes   Landsat 7 after 31 May 2003 (scan line corrector off){txt}. Those stripes are nodata: "
                "keep them out of every mean and share, and report how much of the area was missing. [SAT204]")
            note(**{"missing %": None if miss is None else round(miss, 1)})
            return True
        return False

    # level 1
    if l1 and not sr:
        sun = mtl_float(mtl, "SUN_ELEVATION")
        n = sorted(l1)[0]
        g1 = "LEVEL1_RADIOMETRIC_RESCALING"
        m, a = mtl_float(mtl, f"REFLECTANCE_MULT_BAND_{n}", g1), mtl_float(mtl, f"REFLECTANCE_ADD_BAND_{n}", g1)
        if m is not None and a is not None and sun is not None:
            say(f"  formula   top-of-atmosphere reflectance = (value x {m:g} {'-' if a < 0 else '+'} {abs(a):g}) / "
                f"sin({sun:.2f} deg)   (documented: {mtl['file']}, {g1} and SUN_ELEVATION)")
        else:
            say("  formula   top-of-atmosphere reflectance = (value x REFLECTANCE_MULT_BAND_n + REFLECTANCE_ADD_BAND_n)"
                " / sin(SUN_ELEVATION), all from the _MTL file, which is not here: get it.")
        say(f"  {'':9} Level 1 is top of atmosphere, not surface reflectance: fine for one map, but values compared "
            "across dates or sensors need Level 2 (L2SP). Thermal bands of Level 1 are radiance, not temperature. "
            "[SAT206]")
        stripes()
        return

    # surface reflectance
    status = None
    if sr:
        data = {f"SR_B{n}": read_band(p, area) for n, p in sorted(sr.items())}
        named = {f"SR_B{n}": roles.get(n) for n in sr}
        floats = [b for b, (_, _, f) in data.items() if f]
        already = bool(floats) and all(np.nanpercentile(data[b][0], 99) <= 2
                                       for b in floats if np.isfinite(data[b][0]).any())
        if already:
            r = rule(1.0, 0.0, "already reflectance", ["The values are floats below 2: already reflectance, no scale "
                                                       "or offset to apply."])
        else:
            r = landsat_sr_rule(sc, sr)
        clear, basis, r_ls = None, "all valid pixels", r
        if qa and coll != 1 and "PIXEL_QA" not in os.path.basename(qa[0]).upper():
            q, qgrid, _ = read_band(qa[0], area)
            if all(d[1]["shape"] == qgrid["shape"] for d in data.values()):
                ok = np.isfinite(q)
                c = ok & ((np.where(ok, q, 1).astype("int64") & 0b11011) == 0)     # bits 0, 1, 3 and 4 all 0
                if c.sum() >= 100:
                    clear, basis = c, f"clear pixels only ({100.0 * c.sum() / max(ok.sum(), 1):.1f} %, by QA_PIXEL)"
                else:
                    basis = "all valid pixels: QA_PIXEL leaves fewer than 100 clear ones"
        stats = {b: ls_stats(a if clear is None else np.where(clear, a, np.nan), r["scale"], r["offset"], already)
                 for b, (a, _, _) in data.items()}
        stats = {b: s for b, s in stats.items() if s}
        if not stats:
            say("  WARNING no valid pixel (inside the area) [SAT401]")
            return
        status, lines = judge_landsat(stats, r, named, already)
        say(f"  formula   {formula_text(r['scale'], r['offset']) if not already else 'values are reflectance'}"
            f"   ({status})")
        for i, e in enumerate(r["evidence"]):
            say(f"  {'evidence' if i == 0 else '':9} - {e}")
        say(f"  pixels    {'band':6} {'median':>7} {'negative':>9}   (with the formula above, {basis})")
        for b, s in stats.items():
            say(f"            {b:6} {s['median']:7.3f} {s['negative %']:7.1f} %")
        for line in lines:
            say(f"  {'':9} {line}")
        settled = status != "contradicted"
        note(formula=("values are reflectance" if already else formula_text(r["scale"], r["offset"])) if settled else None,
             status=status, scale=r["scale"] if settled else None, offset=r["offset"] if settled else None)

    # surface temperature
    for n, p in sorted(st.items()):
        a = read_band(p, area)
        v = a[0][np.isfinite(a[0])]
        if v.size == 0:
            continue
        if a[2] and np.median(v) < 400:
            med = float(np.median(v))
            if 200 < med < 350:
                say(f"  temp      ST_B{n}: floats with median {med:.1f}: kelvin. Subtract 273.15 for degrees C "
                    f"(median {med - 273.15:.1f} C). [SAT209]")
            elif -60 < med < 80:
                say(f"  temp      ST_B{n}: floats with median {med:.1f}: already degrees C. Do not subtract 273.15 "
                    "again.")
            else:
                say(f"  WARNING ST_B{n}: floats with median {med:.1f}, neither kelvin nor degrees C: check how the "
                    "file was made. [SAT210]")
            continue
        g = "LEVEL2_SURFACE_TEMPERATURE_PARAMETERS"
        got = item_scale(item, p, "lwir11" if n == 10 else "lwir") if item else None
        m = got or ((mtl_float(mtl, f"TEMPERATURE_MULT_BAND_ST_B{n}", g),
                     mtl_float(mtl, f"TEMPERATURE_ADD_BAND_ST_B{n}", g)) if mtl else (None, None))
        src = item["file"] if got else (mtl["file"] if m[0] is not None else "the Collection 2 standard")
        sc_, off = (m if m[0] is not None else (ST_SCALE, ST_OFFSET))
        k = float(np.median(v)) * sc_ + off
        say(f"  temp      ST_B{n}: kelvin = value x {sc_:g} + {off:g} ({src}); median {k:.1f} K = {k - 273.15:.1f} C. "
            "Report degrees C, and mask clouds first: cloud tops read far too cold. [SAT209]")
        note(**{"temperature C": round(k - 273.15, 1)})
        if not 220 < k < 345:
            say(f"  WARNING a median surface temperature of {k:.1f} K is not plausible: check the formula and the "
                "file. [SAT210]")

    # clouds
    tile = []
    if item and item["properties"].get("eo:cloud_cover") is not None:
        tile.append(f"{item['file']} gives {float(item['properties']['eo:cloud_cover']):.1f} %")
    cc = mtl_float(mtl, "CLOUD_COVER") if mtl else None
    if cc is not None:
        land = mtl_float(mtl, "CLOUD_COVER_LAND")
        tile.append(f"{mtl['file']} gives {cc:.1f} %" + (f" ({land:.1f} % over land)" if land is not None else ""))
    tile_txt = (" and ".join(tile) + " cloud for the whole scene (about 185 km across), not for this area.") \
        if tile else ""
    tile_figs = [cc] if cc is not None else []
    if item and item["properties"].get("eo:cloud_cover") is not None:
        tile_figs.append(float(item["properties"]["eo:cloud_cover"]))
    tile_max = max(tile_figs, default=None)
    within = " inside the area" if area else ""
    if qa and (coll == 1 or "PIXEL_QA" in os.path.basename(qa[0]).upper()):
        say(f"  clouds    {os.path.basename(qa[0])} is the Collection 1 mask: its bits are not those of Collection 2 "
            "(cloud is bit 5 there). Read its own guide before masking. [SAT207]")
    elif qa:
        s = qa_pixel_shares(qa[0], area)
        if s:
            say(f"  clouds    QA_PIXEL{within}: cloud (bit 3) {s['cloud']:.1f} %, dilated cloud (bit 1) "
                f"{s['dilated']:.1f} %, shadow (bit 4) {s['shadow']:.1f} %, snow (bit 5) {s['snow']:.1f} %"
                + (f", cirrus (bit 2) {s['cirrus']:.1f} %" if fam == "oli" else "") + ".")
            say(f"  {'':9} Keep pixels where bits 0, 1, 3 and 4 are all 0 (test the bits, not whole values): that "
                f"removes {s['masked']:.1f} % here." + (" [SAT303]" if CLOUD_SHARE < s["masked"] < 50 else ""))
            note(clouds={"source": "QA_PIXEL", "masked %": round(s["masked"], 1)})
            if s["masked"] >= 50:
                say(f"  WARNING QA_PIXEL flags {s['masked']:.1f} % {'of the area' if area else 'of the scene'}: this "
                    "date is mostly unusable. Take another date, or report how few pixels the result rests on. [SAT304]")
    elif sr and status == "contradicted":
        say("  clouds    no QA_PIXEL band, and no cloud estimate while the formula is in doubt: settle it first.")
    else:
        blue, red = (2, 4) if fam == "oli" else (1, 3)
        if sr and blue in sr and red in sr and fam:
            b_, r_ = data[f"SR_B{blue}"], data[f"SR_B{red}"]
            if b_[1]["shape"] == r_[1]["shape"]:
                k = (1.0, 0.0) if already else (r["scale"], r["offset"])
                bl, rd = b_[0] * k[0] + k[1], r_[0] * k[0] + k[1]
                valid = np.isfinite(bl) & np.isfinite(rd)
                cloud = np.zeros(bl.shape, bool)
                cloud[valid] = hot_clouds(bl[valid], rd[valid])
                share = 100.0 * cloud[valid].mean() if valid.any() else 0.0
                test = f"Fmask haze test on SR_B{blue} and SR_B{red}"
                if share > CLOUD_SHARE:
                    say(f"  WARNING no QA_PIXEL band, and {share:.1f} % {'of the area' if area else 'of the scene'} "
                        f"looks like cloud ({test}). A lower bound: get QA_PIXEL, or mask with this estimate and say "
                        "so. [SAT301]")
                elif tile_max is not None and tile_max >= 20:
                    say(f"  WARNING no QA_PIXEL band; the haze test finds {share:.1f} % cloud here, but the metadata "
                        f"gives {tile_max:.1f} % for the scene. Thin cloud and cirrus pass this test: get QA_PIXEL "
                        "before averaging this date. [SAT302]")
                else:
                    say(f"  clouds    no QA_PIXEL band; {share:.1f} % {'of the area' if area else 'of the scene'} "
                        f"looks like cloud ({test}). Thin cloud and shadows are missed: look at the scene too. [SAT302]")
                if mask_out:
                    if b_[1]["decimated"]:
                        say("  mask      not written: the bands are too large; clip them to the area first, then "
                            "rerun.")
                    else:
                        write_mask(mask_out, cloud, valid, b_[1])
                        say(f"  mask      {mask_out} (1 = likely cloud, 0 = clear, 255 = no data)")
            else:
                say("  clouds    no QA_PIXEL band, and the blue and red bands are on different grids: no estimate. [SAT302]")
        elif sr and not fam:
            say("  clouds    no QA_PIXEL band, and with the satellite unknown the blue and red bands cannot be picked "
                "for a cloud estimate: get QA_PIXEL before averaging. [SAT302]")
        else:
            say("  clouds    no QA_PIXEL band and no blue and red band to estimate clouds from: get QA_PIXEL "
                "before averaging. [SAT302]")
    if tile_txt:
        say(f"  {'':9} {tile_txt}")

    gaps = stripes()
    if not sr or status == "contradicted" or not fam or (qa and clear is None):
        return                               # never call a mean "right" when a mask exists and was not applied
    k = (1.0, 0.0) if already else (r_ls["scale"], r_ls["offset"])

    def bands(family):
        number = {v: n for n, v in ROLES[family].items()}
        return lambda x: (data[f"SR_B{number[x]}"][0] * k[0] + k[1], data[f"SR_B{number[x]}"][1]) \
            if number[x] in sr else None
    right, wrong = (bands(fam), clear), []
    wrong.append(("SAT201", f"the band numbers of Landsat {'4-7' if fam == 'oli' else '8/9'}",
                  bands("tm" if fam == "oli" else "oli"), clear, 1))
    if gaps and not area:
        miss = np.isnan(next(iter(data.values()))[0]).mean()
        wrong.append(("SAT204", "the stripes counted as zeros", bands(fam), clear, 1 - miss))
    if clear is not None:
        wrong.append(("SAT303", "clouds and shadows averaged in", bands(fam), None, 1))
    impact(right, wrong, " (clear pixels)" if clear is not None else "")


def check_landsat(files, mtls, items, area, mask_out):
    scenes = landsat_scenes(files, mtls, items)
    if not scenes:
        if mtls:
            say("\nLandsat metadata found (" + ", ".join(m["file"] for m in mtls) + ") but no Landsat band.")
        return
    fams = {sc["family"] for sc in scenes.values() if sc["family"]}
    colls = {sc["info"].get("collection") for sc in scenes.values() if sc["info"].get("collection")}
    if fams == {"oli", "tm"}:
        say("\nWARNING the folder mixes Landsat 8/9 and Landsat 4-7 scenes: band numbers differ (red is SR_B4 on "
              "8/9 and SR_B3 on 4-7), and the sensors' reflectances differ slightly. Map the bands scene by scene, "
              "and for a trend across sensors harmonise them (Roy et al. 2016) or show the trend on each sensor alone. "
              "[SAT203]")
    if colls == {1, 2}:
        say("\nWARNING the folder mixes Collection 1 and Collection 2: their scale factors differ (0.0001 against "
              "0.0000275 - 0.2). Convert both to reflectance before comparing them. [SAT207]")
    for key in sorted(scenes, key=lambda k: (k[3] or "", str(k[0]))):
        sc = scenes[key]
        out = mask_out
        if out and len(scenes) > 1:
            stem, ext = os.path.splitext(out)
            out = f"{stem}_{sc['date'] or 'nodate'}{'_L' + str(sc['sat']) if sc['sat'] else ''}{ext or '.tif'}"
        check_landsat_scene(sc, area, out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder")
    ap.add_argument("--area", help="polygons of the study area (any vector format)")
    ap.add_argument("--mask-out", help="write the cloud estimate here when there is no mask band")
    ap.add_argument("--json", action="store_true", help="print the report as JSON instead of text")
    a = ap.parse_args(argv)
    REPORT["scenes"], REPORT["findings"], STATE["quiet"] = [], [], a.json
    raster_io.need_backend()
    if not os.path.isdir(a.folder):
        sys.exit(f"ERROR not a folder: {a.folder}")

    files, items, mtds, s2_meta = {}, [], [], None
    ls_files, ls_mtls, ls_items = [], [], []
    for d, _, fs in sorted(os.walk(a.folder)):
        for fn in sorted(fs):
            p = os.path.join(d, fn)
            ext = os.path.splitext(fn)[1].lower()
            if LS_MTL.search(fn):
                ls_mtls.append(read_mtl(p))
            elif ext in RASTERS and is_landsat(fn):
                ls_files.append(p)
            elif ext in RASTERS:
                files[p] = band_of(fn)
            elif fn == "s2_metadata.json":
                s2_meta = p
            elif ext == ".json":
                it = read_item(p)
                if it:
                    (ls_items if is_landsat_item(it) else items).append(it)
            elif ext == ".xml" and fn.upper().startswith(("MTD_MSIL2A", "MTD_MSIL1C")):
                mtds.append(read_mtd(p))

    say(f"Imagery check: {a.folder}")
    if a.area:
        say(f"Area: {a.area} (pixel and cloud figures are measured inside it)")
    unknown = [p for p, b in files.items() if b is None]
    if unknown:
        say("\nNot recognised as a band (ignored): " + ", ".join(os.path.basename(p) for p in unknown))
    aux = [p for p in ls_files if (landsat_part(p) or ("aux",))[0] == "aux"]
    if aux:
        say("\nLandsat files not checked (auxiliary, or not a band): " + ", ".join(os.path.basename(p) for p in aux))
    if ls_files or ls_mtls:
        check_landsat([p for p in ls_files if p not in aux], ls_mtls, ls_items, a.area, a.mask_out)

    groups = {}
    for p, b in files.items():
        if b is not None:
            groups.setdefault(date_of(os.path.basename(p)), {})[p] = b
    if not groups:
        if not ls_files:
            say("\nNo Sentinel-2 or Landsat band found.")
        return finish(a)
    if len(groups) > 1 and None in groups:
        say("\nWARNING some files have a date in their name and others do not: check that they belong together. [SAT402]")
    for date in sorted(groups, key=lambda d: d or ""):
        files_d = groups[date]
        masks = [p for p, b in files_d.items() if b and b.startswith("mask:")]
        out = a.mask_out
        if out and len(groups) > 1:
            stem, ext = os.path.splitext(out)
            out = f"{stem}_{date or 'nodate'}{ext or '.tif'}"
        check_scene(date, files_d, items, mtds, masks, a.area, out, s2_meta)
    return finish(a)


def finish(a):
    if REPORT["scenes"]:
        summary()
        say("\nWrite the formula, its evidence and the cloud figure into the plan and the work report.")
    if a.json:
        print(json.dumps({"folder": a.folder, "area": a.area, **REPORT}, indent=1))
    return REPORT


if __name__ == "__main__":
    main()
