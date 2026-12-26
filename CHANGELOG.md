# Changelog

All notable changes to this project are listed here. Versions follow [semantic versioning](https://semver.org/).

## [Unreleased]

### Changed
- The README and the website give the short install command, `pip install tellgis`.

## [2.1.0] - 2026-12-26

### Added
- The satellite checker can be called from Python: `tellgis.check("my_folder")` returns the report as a dictionary.
- The satellite checker is on PyPI: `pip install tellgis`, with no QGIS and no AI agent. Each version is published from GitHub, with no stored password.

## [2.0.1] - 2026-12-26

### Changed
- The skill is lighter. `SKILL.md`, which an agent reads for every request, is less than half as long. Most satellite details are now in `references/remote_sensing.md`, read when a request needs them, and `references/everyday.md` lists every check with its arguments, so the agent no longer reads their code. No rule or check was removed.

## [2.0.0] - 2026-12-24

qgis-agent becomes **tellgis**. It does everyday QGIS work from a plain request, and each job checks itself for the mistake people usually make there.

If you have the qgis-agent plugin: `claude plugin marketplace update qgis-agent`, then `claude plugin install tellgis@qgis-agent`. If you installed it by hand, delete the old `qgis-agent` folder from your skills folder.

### Added
- `references/everyday.md`: thirteen everyday jobs ready to run (points from a table, join, buffer, areas by zone, counts, nearest distance, slope, watershed, zonal statistics, reprojection, choropleth, a map to print, one map per zone). The tests run each block exactly as printed.
- `scripts/gis_checks.py`: checks to call in a step script. It stops on distances in degrees or in Web Mercator, layers that do not meet, keys that lost their leading zeros, areas that do not add up and blended classes. It reports lost rows and points, invalid shapes, small zones and raw totals on a map.
- `scripts/watershed.py`: the watershed upstream of a point, without GRASS.
- `scripts/open_project.py`: opens the finished project in QGIS.
- `scripts/qgis_python.bat`: finds QGIS's Python on Windows, like `qgis_python.sh` on macOS and Linux.
- Numbered rules (`scripts/rules.json`, [docs/RULES.md](docs/RULES.md)): 40 mistakes with what happens, what it does to a map and how to fix it.
- `check_imagery.py` shows how far off the vegetation, water, moisture and burn indices would be with each mistake the folder invites, ends with a summary, and has a `--json` report.
- The `tellgis` command checks satellite data with no QGIS and no AI agent: `tellgis check`, `tellgis demo` (four real scenes), `tellgis rules`, `tellgis explain`.
- The website opens with a game: find the wrong map.

### Changed
- The skill, the plugin and the repository are called tellgis. The version 1 method, scripts and options still work.
- `check_imagery.py` reads rasters with GDAL or with rasterio.

### Fixed
- macOS: the launcher now puts QGIS's own folder on the path. Without it, every `gdal:` tool of Processing failed with "gdalwarp failed to start".
- macOS: the launcher gave QGIS a folder where it finds neither its north arrows nor its colour ramps. Maps came out without the arrow, and a layer in classes could be drawn in a single colour, with no error message.
- Scripts made from the template could end with exit code 139 after saving everything, so a finished job looked like a failure.
- The guide (`qgis-agent-guide.pdf`) was missing from the releases since 1.2.0, so the website's download link was broken. The release workflow now attaches it, and a test checks that every file the website links to is attached. It was added to the 1.3.0 release by hand.

## [1.3.0] - 2026-12-04

Time series and Landsat. An agent can now measure a trend over years with its significance and a rainfall check, and check a Landsat folder before computing anything.

### Added
- `scripts/trend.py`: the trend of an index over years (Theil–Sen slope, Mann–Kendall test, in float64), one value per year from any number of dates, an optional season, and a check against rainfall (RESTREND: residual trend, R², share of the trend that rainfall predicts). It warns about partial years, values outside the index's range and mixed grids.
- Rules for time series (like with like, partial years, rainfall before "recovery", sensor drift) and for Landsat Collection 2 level 2 (reflectance and surface-temperature scaling, QA_PIXEL mask) in `SKILL.md` and `references/remote_sensing.md`.
- `check_imagery.py` checks Landsat folders (Collection 2, level 2 or level 1). It reads the `_MTL` file (`.txt`, `.json` or `.xml`) or a STAC item, and takes the level 2 factors, not the level 1 factors that the same `_MTL` file also lists. It says which band is red and which is near infrared on that satellite (B4 and B5 on Landsat 8/9, B3 and B4 on Landsat 4–7) and warns when a folder mixes them or when the satellite is unknown. It tests the formula on clear pixels (a value scaled by 0.0001 under Collection 2 names, or a formula applied twice), gives surface temperature in °C, reads `QA_PIXEL` bit by bit, estimates clouds when it is missing, and measures the stripes of Landsat 7 after May 2003.

### Changed
- Pushing the same version tag twice no longer fails the release workflow: the second run waits for the first and stops when the release exists.

## [1.2.1] - 2026-12-04

### Added
- A release workflow: pushing a version tag builds `qgis-agent.zip` and publishes the GitHub release, with its notes taken from this changelog.

### Changed
- The roadmap lists the next releases: time series and Landsat (1.3), change detection (1.4), checks of AI segmentation output (1.5), and a benchmark for GIS agents (2.0).
- Every commit and release tag is now signed and shows as verified on GitHub. The history was re-signed on 3 December 2026, so commit IDs changed; files and release downloads did not.

## [1.2.0] - 2026-11-11

Imagery that is already in the folder (sent by someone, downloaded by hand or with another tool) skipped the download scripts and their protections. With the skill installed, an agent could still subtract the Earth Search mirror's offset a second time, and average a cloudy scene that came without a mask band.

### Added
- `scripts/check_imagery.py` checks a folder of Sentinel-2 level 2A bands before any calculation. It reads the STAC item (`earthsearch:boa_offset_applied` before `raster:bands`) or ESA's `MTD_MSIL2A.xml`, falls back on the file names and the acquisition date, and prints the reflectance formula with its evidence. It tests the formula on the pixels, says when they cannot decide (bright ground), and estimates the cloud share when there is no mask band (Fmask haze test on B02 and B04, a lower bound), optionally inside a study area (`--area`) and as a mask (`--mask-out`).
- Imagery rules in `SKILL.md` and `references/remote_sensing.md` for imagery already in the folder: metadata first, a stated assumption when there is none (offset −1000 after 25 January 2022), and no average of a scene without a mask band before its cloud share is measured and reported.
- Tests for these rules, on synthetic rasters and offline.

### Changed
- The sanity check before computing indices: almost no pixel of a visible band should be negative with the chosen formula. The median check (below 0.03) stays, but over bright ground neither check can see a double offset: the rules now say so, and that only the metadata decides there.
- The reflectance rule mentions ESA's reprocessed archive (baseline 05.00 and later), which has the offset even before 2022.

## [1.1.1] - 2026-11-09

### Added
- Codex support. The same skill installs into `~/.agents/skills/` (or `.agents/skills/` in a project), and the README, website and guide explain how. The skill reads `AGENTS.md` (Codex) as well as `CLAUDE.md` (Claude Code), and asks the user to approve network access when its commands run in a sandbox.

### Changed
- The project rules template is now `assets/project_rules_template.md`, for any agent.

## [1.1.0] - 2026-11-06

### Added
- Automated tests (pytest) for the Sentinel-2 reflectance rules, the data and project checkers, the step template and the PyQGIS recipes taught in `references/pyqgis.md`. They run on every push: Linux and macOS with QGIS 4.2 from conda-forge, Windows with the official QGIS 3.44 installer.
- A weekly live check that downloads real Sentinel-2 data from both Earth Search collections and confirms they give the same reflectance.
- `qgis_python.sh` now uses `QGIS_PYTHON`, or any Python on the PATH that imports QGIS (conda-forge, OSGeo4W, Linux packages), before looking for the macOS app.
- Contributor guide, roadmap, code of conduct, issue and pull request templates.

### Fixed
- On Windows, `python-qgis-ltr.bat` leaves the Processing plugin off the Python path, so the step template failed there. The template, the recipe in `references/pyqgis.md` and the test setup now add it from `QgsApplication.pkgDataPath()`.

### Changed
- `s2_download.py` and `s2_search.py` are split into small functions that tests can check offline. Command-line use and outputs are unchanged.

## [1.0.2] - 2026-11-06

### Changed
- The skill writes up results when asked (interpretation, report, paper draft), built only from the processing results and with limits kept visible. The factual work report stays the default ending.
- Wording no longer assumes the user is a student.

## [1.0.1] - 2026-11-05

### Fixed
- Sentinel-2 downloads when the default image host is blocked: both scripts take `--collection sentinel-2-l2a` to use the mirror, and the download script no longer subtracts that mirror's offset twice (its values already include it, while its metadata still declares it).

### Added
- Clear errors on network failure or ids from the wrong collection, and a warning when visible reflectance is implausibly low.

## [1.0.0] - 2026-11-05

### Added
- First public release: the `qgis-agent` skill (method, references, templates), helper scripts for QGIS, Sentinel-2 search and download, data and project checks, the method guide and an example map.

[Unreleased]: https://github.com/abdelaalimouid/tellgis/compare/v2.1.0...HEAD
[2.1.0]: https://github.com/abdelaalimouid/tellgis/compare/v2.0.1...v2.1.0
[2.0.1]: https://github.com/abdelaalimouid/tellgis/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/abdelaalimouid/tellgis/compare/v1.3.0...v2.0.0
[1.3.0]: https://github.com/abdelaalimouid/tellgis/compare/v1.2.1...v1.3.0
[1.2.1]: https://github.com/abdelaalimouid/tellgis/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/abdelaalimouid/qgis-agent/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/abdelaalimouid/qgis-agent/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/abdelaalimouid/qgis-agent/compare/v1.0.2...v1.1.0
[1.0.2]: https://github.com/abdelaalimouid/qgis-agent/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/abdelaalimouid/qgis-agent/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/abdelaalimouid/qgis-agent/releases/tag/v1.0.0
