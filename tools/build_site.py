"""Builds everything on the site and in the docs that comes from the tool itself, so the figures cannot drift:
  site/img/spot/*.webp   NDVI maps of the demo scenes, done right and done wrong
  site/spot.js           the values under the maps, read from tellgis's own reports
  site/rules.html        the rule catalogue, from rules.json
  docs/RULES.md          the same, for GitHub
Usage: python tools/build_site.py   (needs numpy, rasterio and pillow)"""
import glob
import html
import json
import os
import sys

import numpy as np
import rasterio
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tellgis import cli   # noqa: E402

DEMO, SPOT = os.path.join(ROOT, "tellgis", "demo_data"), os.path.join(ROOT, "site", "img", "spot")
RAMP = np.array([[165, 110, 60], [214, 178, 120], [240, 226, 180], [190, 210, 130], [110, 165, 75], [35, 100, 45],
                 [10, 60, 30]], float)
TOP = 0.6           # NDVI at the green end of the colour scale, the same for every map


def band(folder, pattern):
    with rasterio.open(sorted(glob.glob(os.path.join(DEMO, folder, pattern)))[0]) as s:
        a = s.read(1).astype(float)
    return np.where(a > 0, a, np.nan)


def ndvi(red, nir):
    s = nir + red
    return np.clip(np.where(s != 0, (nir - red) / np.where(s == 0, 1, s), np.nan), -1, 1)


def save(name, v):
    n = min(v.shape)
    v = v[:n, :n]
    x = np.clip(np.nan_to_num(v) / TOP, 0, 1) * (len(RAMP) - 1)
    i = np.minimum(x.astype(int), len(RAMP) - 2)
    c = RAMP[i] * (1 - (x - i)[..., None]) + RAMP[i + 1] * (x - i)[..., None]
    c[~np.isfinite(v)] = 255
    Image.fromarray(c.astype("uint8")).resize((640, 640), Image.LANCZOS if np.isfinite(v).all() else Image.NEAREST) \
        .save(os.path.join(SPOT, name + ".webp"), quality=86, method=6)


CLASSES = {10: ("Trees", "#2f6b3a"), 20: ("Shrubs", "#c9a15a"), 30: ("Grass", "#dfe3a4"), 40: ("Crops", "#e9a9c4"),
           50: ("Built-up", "#d7301f"), 60: ("Bare ground", "#cfc6b8"), 80: ("Water", "#2b6cb0")}


def landcover():
    """A real land cover map reprojected twice: keeping the classes, and averaging their numbers. In the second one each
    pixel then takes the class with the closest number. Returns both maps and the pixel size."""
    from rasterio.warp import Resampling, calculate_default_transform, reproject
    with rasterio.open(os.path.join(ROOT, "tools", "data", "landcover_massira.tif")) as s:
        a, tr, crs, b = s.read(1), s.transform, s.crs, s.bounds
    to, w, h = calculate_default_transform(crs, "EPSG:32629", a.shape[1], a.shape[0], *b, resolution=20)
    out = {}
    for name, how in (("right", Resampling.nearest), ("wrong", Resampling.bilinear)):
        d = np.zeros((h, w), "uint8")
        reproject(a, d, src_transform=tr, src_crs=crs, dst_transform=to, dst_crs="EPSG:32629", resampling=how,
                  src_nodata=0, dst_nodata=0)
        out[name] = d
    codes = np.array(sorted(CLASSES))
    near = codes[np.abs(out["wrong"][..., None].astype(int) - codes).argmin(-1)]
    out["wrong"] = np.where(out["wrong"] == 0, 0, near)
    return out, 20


def save_classes(name, a):
    c = np.full(a.shape + (3,), 255, "uint8")
    for k, (_, colour) in CLASSES.items():
        c[a == k] = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    Image.fromarray(c).resize((640, 640), Image.NEAREST).save(os.path.join(SPOT, name + ".webp"), lossless=True)


WINDOW = (slice(180, 500), slice(160, 480))         # the shore, 6.4 km wide


def images():
    os.makedirs(SPOT, exist_ok=True)
    for k, a in landcover()[0].items():
        save_classes("landcover_" + k, a[WINDOW])
    s2 = lambda a, off: a * 0.0001 + off                       # noqa: E731
    ls = lambda a: a * 0.0000275 - 0.2                         # noqa: E731
    r, n = band("midelt_mirror", "*B04.tif"), band("midelt_mirror", "*B08.tif")
    save("midelt_right", ndvi(s2(r, 0), s2(n, 0)))
    save("midelt_wrong", ndvi(s2(r, -0.1), s2(n, -0.1)))
    r, n = band("forest_no_mask", "*B04*.tif"), band("forest_no_mask", "*B08*.tif")
    save("forest", ndvi(s2(r, -0.1), s2(n, -0.1)))
    g8, r8, n8 = (ls(band("draa_landsat", f"LC08*B{k}.TIF")) for k in (3, 4, 5))
    save("draa_right", ndvi(r8, n8))
    save("draa_wrong", ndvi(g8, r8))
    save("draa_2010", ndvi(ls(band("draa_landsat", "LE07*B3.TIF")), ls(band("draa_landsat", "LE07*B4.TIF"))))


def values():
    """The figures shown on the page, from the reports of the demo scenes."""
    ci, out = cli.checker(), {}
    rep = {n: cli.quiet_report(ci, os.path.join(DEMO, n))["scenes"] for n in
           ("midelt_mirror", "forest_no_mask", "draa_landsat")}

    def get(scene, rule):
        i = scene["impact"][0]
        return {"right": round(i["right"], 3), "wrong": round(next(m["value"] for m in i["mistakes"]
                                                                   if m["rule"] == rule), 3)}
    maps, px = landcover()
    out["landcover"] = {k: round(100 * (a[WINDOW] == 50).sum() / (a[WINDOW] > 0).sum(), 1) for k, a in maps.items()}
    out["landcover"].update({"ha_" + k: int(round((a[WINDOW] == 50).sum() * px * px / 1e4)) for k, a in maps.items()})
    out["classes"] = [list(v) for v in CLASSES.values()]
    out["midelt"] = get(rep["midelt_mirror"][0], "SAT101")
    out["forest"] = get(rep["forest_no_mask"][0], "SAT301")
    l7, l8 = rep["draa_landsat"]
    out["draa"], out["stripes"] = get(l8, "SAT201"), get(l7, "SAT204")
    out["stripes"]["missing"], out["stripes"]["later"] = round(l7["missing %"]), out["draa"]["right"]
    return out


def groups(rules):
    g = {}
    for code, r in rules.items():
        g.setdefault(r["group"], []).append((code, r))
    return g


LEVEL_TEXT = {"error": "Stop: nothing should be computed until it is settled.",
              "warning": "Handle it, and report it with the result.",
              "trap": "Easy to get wrong. tellgis says how to avoid it."}


def rules_md(rules):
    out = ["# The rules", "", "Each rule is a mistake that gives a wrong map and no error message. "
           "`tellgis explain SAT101` prints the same text.", "",
           *[f"- **{k}:** {v}" for k, v in LEVEL_TEXT.items()], "",
           "Know one that is missing? See [CONTRIBUTING.md](../CONTRIBUTING.md): a rule starts as a real case.", "",
           "<!-- Generated from skills/tellgis/scripts/rules.json by tools/build_site.py: edit that file instead. -->"]
    for g, rs in groups(rules).items():
        out += ["", f"## {g}"]
        for c, r in rs:
            out += ["", f"### {c}", "", f"**{r['title']}** ({r['level']})", "", f"- **What happens:** {r['what']}",
                    f"- **On your map:** {r['effect']}", f"- **What to do:** {r['fix']}"]
    return "\n".join(out) + "\n"


def rules_html(rules):
    e = html.escape
    toc = "".join(f'<li><a href="#{c}"><b>{c}</b> {e(r["title"])}</a></li>' for c, r in rules.items())
    body = ""
    for g, rs in groups(rules).items():
        body += f"<h2>{e(g)}</h2>\n"
        for c, r in rs:
            body += (f'<article class="rule" id="{c}"><h3><a href="#{c}">{c}</a> {e(r["title"])}</h3>'
                     f'<p class="level {r["level"]}">{r["level"].capitalize()}</p><dl><dt>What happens</dt><dd>{e(r["what"])}'
                     f'</dd><dt>On your map</dt><dd>{e(r["effect"])}</dd><dt>What to do</dt><dd>{e(r["fix"])}</dd></dl>'
                     "</article>\n")
    with open(os.path.join(ROOT, "tools", "rules_page.html"), encoding="utf-8") as f:
        return f.read().replace("{{toc}}", toc).replace("{{rules}}", body).replace("{{n}}", str(len(rules)))


def texts():
    """Every generated text file: {path from the root: content}."""
    rules = cli.rules()
    return {"site/spot.js": "// Generated by tools/build_site.py from tellgis's own reports on tellgis/demo_data.\n"
                            f"const VALUES = {json.dumps(values(), indent=1)};\n",
            "site/rules.html": rules_html(rules), "docs/RULES.md": rules_md(rules)}


if __name__ == "__main__":
    images()
    for path, text in texts().items():
        with open(os.path.join(ROOT, path), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("wrote", path)
