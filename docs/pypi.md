# tellgis

**A linter for satellite data.** It reads a folder of Sentinel-2 or Landsat bands and tells you about the mistakes that never show an error: an offset nobody removed, or removed twice, clouds left in, band numbers from another satellite, stripes counted as zeros.

No QGIS and no AI needed: it runs with numpy and rasterio.

```bash
pip install tellgis
tellgis demo
```

`tellgis demo` checks four real scenes that come with the package. In one of them, near Errachidia in Morocco, the metadata is missing and the offset is easy to forget:

```text
errachidia_no_metadata
  Sentinel-2 2023
      NDVI    0.124  done right
              0.091  with the offset ignored  (SAT102)
```

Both values look normal on a map. Only one is right.

## Check your own images

```bash
tellgis check my_folder
```

The folder holds Sentinel-2 level 2A or Landsat 4 to 9 (Collection 2, level 2) bands, with their metadata files if you have them. You get:

- the formula from stored values to reflectance, and the evidence for it
- what to mask, and how much cloud there is
- how far off the usual vegetation, water, moisture and burn indices would be with each mistake

| Option | What it does |
|---|---|
| `--area zone.geojson` | measures inside your study area |
| `--mask-out clouds.tif` | writes a cloud estimate when there is no mask band |
| `--json` | prints the report for a script |
| `--strict` | exit code 1 on warnings too, not only on errors |

`tellgis rules` lists the rules, and `tellgis explain SAT101` explains one of them.

## From Python

```python
import tellgis

report = tellgis.check("my_folder")
for f in report["findings"]:
    print(f["level"], f["rule"], f["title"])
```

## Good to know

- The checker finds known mistakes. A folder with no findings is not a proof that the data is right.
- The rules cover Sentinel-2 level 2A and Landsat Collection 2 level 2, and nothing else yet.
- It reads your files and sends nothing anywhere.

The same rules are used by [tellgis for QGIS](https://abdelaalimouid.github.io/tellgis/), where an AI agent does the map work and checks itself. A mistake got past the checker? [Tell us about it](https://github.com/abdelaalimouid/tellgis/issues/new/choose).

MIT licence.
