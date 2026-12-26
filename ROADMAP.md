# Roadmap

The goal: anyone who can describe the map they need gets it from QGIS, and can trust it.

Two things grow together: the jobs it can do, and the mistakes it can catch. Ideas and help are welcome on every line. Open an issue to discuss one before starting.

## Done

- [x] **1.0 to 1.3**, as `qgis-agent`: the method for working in QGIS, Sentinel-2 search and download, checks for satellite folders, Landsat, trends over years, tests on Linux, macOS and Windows
- [x] **2.0**, as `tellgis`: thirteen everyday jobs that check themselves, 40 numbered mistakes, a watershed without GRASS, a Windows launcher, the project opened in QGIS at the end, and a command that checks satellite data with no QGIS
- [x] **2.1**: the satellite checker on its own, for any Python user: `pip install tellgis`, as a command or from code

## Now

- [ ] **A public benchmark.** Do AI agents get GIS work right? About twelve tasks with verified answers, built around silent mistakes, graded automatically, with published scores and a DOI.
  **You can help:** [send a map that looked fine and was wrong](https://github.com/abdelaalimouid/tellgis/issues/new?template=silent_mistake.yml). No code needed. If your case is used, you are credited.

## Next

- [ ] **2.2, before and after:** what burned, what flooded, from two dates, with the area, an accuracy table, and checks for dates that cannot be compared.

## Later

- [ ] **More everyday jobs:** contour lines, profiles, shortest paths, cleaning a digitised layer, georeferencing a scanned map, maps in Arabic and French.
- [ ] **Working in the open QGIS window**, on the layers already loaded, through the existing QGIS MCP servers.
- [ ] **Urban growth** over several years.

## Checks we would like to add

Each one is a good first contribution. See [CONTRIBUTING.md](CONTRIBUTING.md).

- [ ] Heights in feet read as metres
- [ ] A mean of percentages that ignores the size of each zone
- [ ] Two dates of the same layer with different codes or borders
- [ ] Sentinel-1 averaged in decibels
- [ ] MODIS scale factors and fill values
- [ ] A numbered rule for rasters with no declared nodata value (today only a warning, and only when there are many zeros)

## Always

- Every new job and every new check comes with a test
- Issues answered within a few days
- Every commit and release tag signed
