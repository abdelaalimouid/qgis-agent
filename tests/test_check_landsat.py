"""check_imagery.py on Landsat folders: the formula comes from the _MTL file's level 2 group (not its level 1 group)
or a STAC item, the pixels can contradict it, the band numbers follow the satellite, QA_PIXEL is read bit by bit,
surface temperature is given in degrees C, and the stripes of Landsat 7 are measured."""
import json

import numpy as np
import pytest

from conftest import load_script, make_raster, run_script

ci = load_script("check_imagery.py")
SHAPE = (40, 50)
CLEAR = 21824                      # QA_PIXEL of a clear land pixel on Landsat 8 (bits 6, 8, 10, 12, 14)


def pid(sat=8, date="20240830", level="L2SP", coll="02", sensor="C"):
    return f"L{sensor}0{sat}_{level}_201039_{date}_{date[:6]}15_{coll}_T1"


def dn(refl):
    """Collection 2 level 2 value for a reflectance."""
    return np.round((np.asarray(refl) + 0.2) / 0.0000275).astype("uint16")


def plain(lo, hi, seed=0):
    """Reflectance of a dry plain between lo and hi."""
    return np.random.default_rng(seed).uniform(lo, hi, SHAPE)


def l8_bands(folder, p, refl=None):
    refl = refl or {2: plain(0.08, 0.12), 3: plain(0.11, 0.16, 1), 4: plain(0.15, 0.22, 2), 5: plain(0.22, 0.30, 3)}
    for n, r in refl.items():
        make_raster(folder / f"{p}_SR_B{n}.TIF", dn(r), res=30.0, nodata=0)


def mtl_txt(folder, p, sat=8, date="2024-08-30", cloud=12.3, land=10.1, level2=True, sun=54.32):
    g = lambda name, kv: (f"  GROUP = {name}\n" + "".join(f"    {k} = {v}\n" for k, v in kv.items())   # noqa: E731
                          + f"  END_GROUP = {name}\n")
    txt = "GROUP = LANDSAT_METADATA_FILE\n"
    txt += g("PRODUCT_CONTENTS", {"LANDSAT_PRODUCT_ID": f'"{p}"', "COLLECTION_NUMBER": "02",
                                  "PROCESSING_LEVEL": '"L2SP"' if level2 else '"L1TP"'})
    txt += g("IMAGE_ATTRIBUTES", {"SPACECRAFT_ID": f'"LANDSAT_{sat}"', "DATE_ACQUIRED": date, "CLOUD_COVER": cloud,
                                  "CLOUD_COVER_LAND": land, "SUN_ELEVATION": sun})
    if level2:
        txt += g("LEVEL2_SURFACE_REFLECTANCE_PARAMETERS",
                 {**{f"REFLECTANCE_MULT_BAND_{n}": "2.75E-05" for n in range(1, 8)},
                  **{f"REFLECTANCE_ADD_BAND_{n}": "-0.200000" for n in range(1, 8)}})
        txt += g("LEVEL2_SURFACE_TEMPERATURE_PARAMETERS",
                 {"TEMPERATURE_MULT_BAND_ST_B10": "3.41802E-03", "TEMPERATURE_ADD_BAND_ST_B10": "149.0"})
    txt += g("LEVEL1_RADIOMETRIC_RESCALING", {**{f"REFLECTANCE_MULT_BAND_{n}": "2.0000E-05" for n in range(1, 10)},
                                              **{f"REFLECTANCE_ADD_BAND_{n}": "-0.100000" for n in range(1, 10)}})
    txt += "END_GROUP = LANDSAT_METADATA_FILE\nEND\n"
    (folder / f"{p}_MTL.txt").write_text(txt, encoding="utf-8")


def check(folder, *args):
    r = run_script("check_imagery.py", folder, *args)
    assert r.returncode == 0, r.stderr
    return r.stdout


# ---------- the formula ----------

def test_landsat8_with_mtl_full_check(tmp_path):
    p = pid()
    l8_bands(tmp_path, p)
    mtl_txt(tmp_path, p)
    qa = np.full(SHAPE, CLEAR, "uint16")
    qa[:8] = CLEAR | (1 << 3) | (1 << 1)           # 20 % cloud (dilated too)
    qa[8:10] = CLEAR | (1 << 4)                    # 5 % shadow
    make_raster(tmp_path / f"{p}_QA_PIXEL.TIF", qa, res=30.0)
    st = 48566                                     # 315.0 K
    make_raster(tmp_path / f"{p}_ST_B10.TIF", np.full(SHAPE, st, "uint16"), res=30.0, nodata=0)
    out = check(tmp_path)
    assert "Landsat 8 OLI, Collection 2 level 2" in out
    assert "SR_B4 red, SR_B5 near infrared" in out
    assert "NDVI here = (SR_B5 - SR_B4) / (SR_B5 + SR_B4)" in out
    assert "reflectance = value x 2.75e-05 - 0.2   (documented)" in out
    assert "LEVEL1_RADIOMETRIC_RESCALING" in out and "Do not use them here" in out
    assert "The pixels agree" in out
    k = st * 0.00341802 + 149.0
    assert f"median {k:.1f} K = {k - 273.15:.1f} C" in out
    assert "cloud (bit 3) 20.0 %" in out and "shadow (bit 4) 5.0 %" in out and "removes 25.0 % here" in out
    assert "12.3 % (10.1 % over land) cloud for the whole scene" in out
    assert "WARNING" not in out
    assert "== Scene" not in out                   # not read as Sentinel-2


def test_mtl_json_and_xml_give_the_level2_factors(tmp_path):
    js = {"LANDSAT_METADATA_FILE": {
        "LEVEL2_SURFACE_REFLECTANCE_PARAMETERS": {"REFLECTANCE_MULT_BAND_4": "2.75E-05",
                                                  "REFLECTANCE_ADD_BAND_4": "-0.2"},
        "LEVEL1_RADIOMETRIC_RESCALING": {"REFLECTANCE_MULT_BAND_4": "2.0E-05", "REFLECTANCE_ADD_BAND_4": "-0.1"}}}
    (tmp_path / "x_MTL.json").write_text(json.dumps(js), encoding="utf-8")
    (tmp_path / "x_MTL.xml").write_text(
        "<LANDSAT_METADATA_FILE><LEVEL1_RADIOMETRIC_RESCALING>"
        "<REFLECTANCE_MULT_BAND_4>2.0E-05</REFLECTANCE_MULT_BAND_4></LEVEL1_RADIOMETRIC_RESCALING>"
        "<LEVEL2_SURFACE_REFLECTANCE_PARAMETERS><REFLECTANCE_MULT_BAND_4>2.75E-05</REFLECTANCE_MULT_BAND_4>"
        "</LEVEL2_SURFACE_REFLECTANCE_PARAMETERS></LANDSAT_METADATA_FILE>", encoding="utf-8")
    for f in ("x_MTL.json", "x_MTL.xml"):
        m = ci.read_mtl(str(tmp_path / f))
        assert ci.mtl_float(m, "REFLECTANCE_MULT_BAND_4", "LEVEL2_SURFACE_REFLECTANCE_PARAMETERS") == 2.75e-05
        assert ci.mtl_float(m, "REFLECTANCE_MULT_BAND_4", "LEVEL1_RADIOMETRIC_RESCALING") == 2.0e-05


def test_values_scaled_by_0_0001_contradict_collection2_names(tmp_path):
    """Values written by another tool with x 10000 (or Collection 1) under Collection 2 names."""
    for n, (lo, hi) in {2: (0.08, 0.12), 3: (0.11, 0.16), 4: (0.15, 0.22), 5: (0.22, 0.3)}.items():
        make_raster(tmp_path / f"{pid()}_SR_B{n}.TIF", (plain(lo, hi, n) * 10000).astype("uint16"), nodata=0)
    out = check(tmp_path)
    assert "(contradicted)" in out
    assert "WARNING with this formula the median of SR_B2 is -0.17" in out
    assert "below 7273" in out and "scaled by 0.0001" in out
    assert "no cloud estimate while the formula is in doubt" in out


def test_collection2_values_under_collection1_names(tmp_path):
    p = pid(date="20190830", level="L1TP", coll="01")
    for n, (lo, hi) in {3: (0.11, 0.16), 4: (0.15, 0.22), 5: (0.22, 0.3)}.items():
        make_raster(tmp_path / f"{p}_sr_band{n}.tif", dn(plain(lo, hi, n)), nodata=0)
    out = check(tmp_path)
    assert "Collection 1 level 2" in out
    assert "reflectance = value x 0.0001   (contradicted)" in out
    assert "look like Collection 2 level 2" in out


def test_floats_already_reflectance_and_scaled_twice(tmp_path):
    ok, twice = tmp_path / "ok", tmp_path / "twice"
    ok.mkdir(), twice.mkdir()
    for n, (lo, hi) in {2: (0.08, 0.12), 4: (0.15, 0.22), 5: (0.22, 0.3)}.items():
        r = plain(lo, hi, n).astype("float32")
        make_raster(ok / f"{pid()}_SR_B{n}.tif", r, nodata=-9999)
        make_raster(twice / f"{pid()}_SR_B{n}.tif", (r * 0.0000275 - 0.2).astype("float32"), nodata=-9999)
    out = check(ok)
    assert "values are reflectance   (already reflectance)" in out and "WARNING" not in out
    out = check(twice)
    assert "applied twice" in out and "WARNING" in out


def test_stac_item_gives_the_formula(tmp_path):
    p = pid()
    l8_bands(tmp_path, p)
    band = {"scale": 0.0000275, "offset": -0.2, "nodata": 0}
    item = {"type": "Feature", "id": p, "properties": {"datetime": "2024-08-30T10:50:00Z", "platform": "landsat-8",
                                                       "eo:cloud_cover": 4.2, "landsat:collection_number": "02"},
            "assets": {k: {"href": f"https://example.org/{p}_SR_B{n}.TIF", "raster:bands": [band]}
                       for k, n in (("blue", 2), ("green", 3), ("red", 4), ("nir08", 5))}}
    (tmp_path / "item.json").write_text(json.dumps(item), encoding="utf-8")
    out = check(tmp_path)
    assert "raster:bands declares scale 2.75e-05 and offset -0.2" in out and "(documented)" in out
    assert "4.2 % cloud for the whole scene" in out
    assert "== Scene" not in out                   # the Landsat item is not taken for a Sentinel-2 item


# ---------- which band is which ----------

def test_names_without_product_id_and_unknown_satellite(tmp_path):
    """Files exported by another tool, named after the bands only: not Sentinel-2, and the satellite is unknown."""
    for n, (lo, hi) in {3: (0.11, 0.16), 4: (0.15, 0.22), 5: (0.22, 0.3)}.items():
        make_raster(tmp_path / f"SR_B{n}.tif", dn(plain(lo, hi, n)), nodata=0)
    out = check(tmp_path)
    assert "WARNING the satellite is not in the names" in out
    assert "with the satellite unknown the blue and red bands cannot be picked" in out
    assert "reflectance = value x 2.75e-05 - 0.2   (likely)" in out
    assert "== Scene" not in out and "No Sentinel-2" not in out


def test_satellite_inferred_from_the_bands(tmp_path):
    for n, (lo, hi) in {4: (0.15, 0.22), 5: (0.22, 0.3), 6: (0.3, 0.4)}.items():
        make_raster(tmp_path / f"SR_B{n}.tif", dn(plain(lo, hi, n)), nodata=0)
    out = check(tmp_path)
    assert "Landsat 8/9 numbering, from the bands (SR_B6 or ST_B10 exist only on Landsat 8 and 9)" in out
    assert "WARNING the satellite" not in out


def test_mixed_landsat8_and_landsat7(tmp_path):
    l8_bands(tmp_path, pid(sat=8, date="20240830"))
    p7 = pid(sat=7, date="20000815", sensor="E")
    for n, (lo, hi) in {1: (0.08, 0.12), 3: (0.15, 0.22), 4: (0.22, 0.3)}.items():
        make_raster(tmp_path / f"{p7}_SR_B{n}.TIF", dn(plain(lo, hi, n)), nodata=0)
    out = check(tmp_path)
    assert "WARNING the folder mixes Landsat 8/9 and Landsat 4-7 scenes" in out
    assert "SR_B3 red, SR_B4 near infrared" in out and "NDVI here = (SR_B4 - SR_B3) / (SR_B4 + SR_B3)" in out
    assert "NDVI here = (SR_B5 - SR_B4) / (SR_B5 + SR_B4)" in out
    assert "stripes" not in out                    # 2000: before the scan line corrector failed


def test_landsat7_stripes_are_measured(tmp_path):
    p7 = pid(sat=7, date="20100815", sensor="E")
    for n, (lo, hi) in {1: (0.08, 0.12), 3: (0.15, 0.22), 4: (0.22, 0.3)}.items():
        a = dn(plain(lo, hi, n))
        a[:, ::5] = 0                              # 20 % of the columns missing
        make_raster(tmp_path / f"{p7}_SR_B{n}.TIF", a, nodata=0)
    out = check(tmp_path)
    assert "Landsat 7 after 31 May 2003" in out
    assert f"20.0 % of the scene has no data in {p7}_SR_B3.TIF" in out


# ---------- level 1, temperature, clouds ----------

def test_level1_gives_the_top_of_atmosphere_formula(tmp_path):
    p = pid(level="L1TP")
    for n in (4, 5):
        make_raster(tmp_path / f"{p}_B{n}.TIF", np.full(SHAPE, 12000, "uint16"), nodata=0)
    mtl_txt(tmp_path, p, level2=False)
    out = check(tmp_path)
    assert "level 1 (L1TP)" in out
    assert "top-of-atmosphere reflectance = (value x 2e-05 - 0.1) / sin(54.32 deg)   (documented" in out
    assert "B4 red, B5 near infrared" in out


def test_temperature_floats(tmp_path):
    p = pid()
    make_raster(tmp_path / f"{p}_ST_B10.tif", np.full(SHAPE, 310.5, "float32"))
    assert "kelvin. Subtract 273.15" in check(tmp_path)
    make_raster(tmp_path / f"{p}_ST_B10.tif", np.full(SHAPE, 37.4, "float32"))
    assert "already degrees C" in check(tmp_path)


def test_no_qa_pixel_band_gets_a_cloud_estimate(tmp_path):
    p = pid()
    blue, red = plain(0.04, 0.06), plain(0.05, 0.08, 1)
    blue[:12], red[:12] = 0.45, 0.42               # thick cloud on 30 % of the scene
    l8_bands(tmp_path, p, {2: blue, 4: red, 5: plain(0.3, 0.4, 2)})
    out = check(tmp_path, "--mask-out", tmp_path / "clouds.tif")
    assert "WARNING no QA_PIXEL band, and 30.0 % of the scene looks like cloud" in out
    from osgeo import gdal
    assert (gdal.Open(str(tmp_path / "clouds.tif")).ReadAsArray() == 1).mean() == pytest.approx(0.3)


def test_sentinel2_and_landsat_in_one_folder(tmp_path):
    l8_bands(tmp_path, pid())
    for b in ("B04", "B08"):
        make_raster(tmp_path / f"S2A_T30SUB_20240830T105621_L2A_{b}.tif",
                    np.random.default_rng(0).integers(1150, 4800, SHAPE).astype("uint16"))
    out = check(tmp_path)
    assert "== Landsat scene 2024-08-30" in out and "== Scene 2024-08-30: B04, B08" in out


def test_hazy_blue_is_not_a_wrong_formula(tmp_path):
    """Real Landsat 9 scene, January 2024: under haze a third of the blue band is negative, with the right formula."""
    p = pid(sat=9)
    blue = plain(0.0, 0.09)
    blue[:13] = -0.05                              # 32.5 % negative blue, median still positive
    l8_bands(tmp_path, p, {2: blue, 3: plain(0.12, 0.18, 1), 4: plain(0.2, 0.28, 2), 5: plain(0.28, 0.36, 3)})
    mtl_txt(tmp_path, p, sat=9)
    out = check(tmp_path)
    assert "(documented)" in out and "The pixels agree" in out
    assert "32.5 % of SR_B2 is still negative: haze, cloud or very dark ground, not the formula" in out
    assert "WARNING" not in out


def test_formula_is_tested_on_clear_pixels_only(tmp_path):
    p = pid()
    refl = {2: plain(0.08, 0.12), 3: plain(0.11, 0.16, 1), 4: plain(0.15, 0.22, 2), 5: plain(0.22, 0.3, 3)}
    for r in refl.values():
        r[:30] = -0.19                             # 75 % garbage under cloud
    l8_bands(tmp_path, p, refl)
    mtl_txt(tmp_path, p)
    qa = np.full(SHAPE, CLEAR, "uint16")
    qa[:30] = CLEAR | (1 << 3)
    make_raster(tmp_path / f"{p}_QA_PIXEL.TIF", qa, res=30.0)
    out = check(tmp_path)
    assert "clear pixels only (25.0 %, by QA_PIXEL)" in out
    assert "(documented)" in out and "(contradicted)" not in out
    assert "WARNING QA_PIXEL flags 75.0 %" in out


def test_thin_cloud_without_qa_pixel_is_flagged_from_the_metadata(tmp_path):
    """Real Landsat 9 scene, January 2024: QA_PIXEL flags every pixel (cirrus), the haze test finds none."""
    p = pid(sat=9)
    l8_bands(tmp_path, p)
    mtl_txt(tmp_path, p, sat=9, cloud=61.9, land=61.9)
    out = check(tmp_path)
    assert "WARNING no QA_PIXEL band; the haze test finds 0.0 % cloud here, but the metadata gives 61.9 %" in out


def test_mostly_flagged_scene(tmp_path):
    p = pid()
    l8_bands(tmp_path, p)
    qa = np.full(SHAPE, CLEAR | (1 << 3), "uint16")
    qa[:4] = CLEAR
    make_raster(tmp_path / f"{p}_QA_PIXEL.TIF", qa, res=30.0)
    out = check(tmp_path)
    assert "WARNING QA_PIXEL flags 90.0 % of the scene: this date is mostly unusable" in out
