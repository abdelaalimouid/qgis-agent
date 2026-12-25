Real satellite scenes, cut to a few kilometres and otherwise untouched. `tellgis demo` copies and checks them.

| Folder | What it is | The trap |
|---|---|---|
| `midelt_mirror` | Sentinel-2, 30 August 2024, Midelt, Morocco, from the Earth Search mirror, with its STAC item | the offset is already applied, and still declared |
| `errachidia_no_metadata` | Sentinel-2, 2023, Errachidia, Morocco, renamed by hand | no metadata: the offset has to be found out |
| `forest_no_mask` | Sentinel-2, 22 May 2024, Middle Atlas forest, Morocco, with ESA's metadata | clouds, and no mask band |
| `draa_landsat` | Landsat 7 (3 September 2010) and Landsat 8 (16 August 2024), Draa valley, Morocco | band numbers differ, and Landsat 7 has stripes |

Contains modified Copernicus Sentinel data 2023 and 2024. Landsat imagery courtesy of the U.S. Geological Survey.
Cut with `tools/make_demo_data.py`.
