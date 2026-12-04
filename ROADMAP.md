# Roadmap

The goal: an open toolkit for AI agents doing GIS and Earth observation, with a benchmark that measures whether their results are right, not just whether they run.

One promise runs through every release: the agent checks its result before handing it over. Each release adds one capability, with tests and an end-to-end agent run.

Ideas and help are welcome on every line below. Open an issue to discuss one before starting.

## Done

- [x] 1.0: the `qgis-agent` skill, with an approved plan, numbered PyQGIS scripts, checks, a factual work report, and a write-up on request
- [x] 1.0.1: Sentinel-2 search and download, with a safe fallback when the image host is blocked
- [x] 1.1: automated tests on Linux, macOS and Windows; Codex support
- [x] 1.2: `check_imagery.py`, for imagery that is already in the folder: reflectance formula from the metadata, cloud share when there is no mask band
- [x] 1.2.1: automatic releases from a version tag

## Next releases

- [ ] **1.3, time series and Landsat**
  - Landsat Collection 2 rules: reflectance scale, surface temperature in °C, QA cloud mask.
  - One index over many dates: trend, significance, and a check against rainfall.
- [ ] **1.4, change detection:** burn scars (dNBR), floods (MNDWI) and urban growth, each with a before/after check and an accuracy table from sample points.
- [ ] **1.5, check the AI:** drive segmentation models (GeoAI, Segment Anything) from QGIS, then compare their output with an index-based mask and flag disagreements.
- [ ] **2.0, a benchmark for GIS agents**
  - Tasks with verified answers, built around silent errors: double offsets, missing metadata, wrong UTM zone, clouds averaged in.
  - Automatic grading, published scores for several agents, and a citable dataset (DOI).

## Help wanted

- [ ] A first hands-on report from a Windows user
- [ ] Reproducible case studies from your own area, each runnable with one command
- [ ] Documentation in French and Arabic
- [ ] Working alongside the QGIS MCP servers for live control of the QGIS window

## Always

- A small release about every month, with a changelog
- Issues answered within a few days
- Every commit and release tag signed
