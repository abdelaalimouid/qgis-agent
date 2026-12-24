# Contributing

Thanks for helping. The most useful thing you can bring is a map that looked fine and was wrong.

## From a mistake to a check

1. **Tell us the case** in an [issue](https://github.com/abdelaalimouid/tellgis/issues/new/choose): what was done, what the map showed, how you found out. You can stop here, no code needed.
2. **Add the rule** to `skills/tellgis/scripts/rules.json`: a number, what happens, what it does to a map, how to fix it.
3. **Add the check** to `gis_checks.py` (vectors, terrain, maps) or `check_imagery.py` (satellite bands). Use level *error* only when the result would be wrong.
4. **Add two tests:** the mistake is caught, and a correct dataset passes with no finding. A check that cries wolf is worse than none.
5. **Run** `python tools/build_site.py` (needs numpy, rasterio and pillow). It rewrites the rule pages.

## Other ways to help

- **Try it on Windows** and tell us what happens, good or bad.
- **Add an everyday job** to `skills/tellgis/references/everyday.md`. The tests run each block exactly as printed, so it needs a test with a result worked out another way.
- **Pick something** from the [roadmap](ROADMAP.md).

## Set up

You need QGIS (3 or 4) with its Python.

**Linux and macOS:** a conda-forge environment, or on macOS the QGIS app through the launcher:

```bash
mamba create -n qgis -c conda-forge qgis pytest
mamba activate qgis
# or, with the QGIS app on macOS:
bash skills/tellgis/scripts/qgis_python.sh -m pytest
```

**Windows:** the official QGIS installer, through its own Python launcher (this is what the Windows tests use):

```bat
"C:\Program Files\QGIS 3.44.15\bin\python-qgis-ltr.bat" -m pip install pytest
"C:\Program Files\QGIS 3.44.15\bin\python-qgis-ltr.bat" -m pytest
```

## Run the tests

```bash
python -m pytest                          # offline tests, less than a minute
TELLGIS_LIVE=1 python -m pytest        # also downloads real Sentinel-2 data
```

The same offline tests run automatically on Linux, macOS and Windows for every push and pull request.

The command on its own (`tellgis check`) needs no QGIS:

```bash
pip install . pytest pillow
python -m pytest tests/test_command.py tests/test_manifests.py
```

## Rules for changes

- **Prove it.** A new script or recipe comes with a test that compares its result with an independent calculation (numpy, a known value, a reference file). A result that only "looks right" is not enough: that is how silent errors get through.
- **Keep the method.** Plan before acting, QGIS's own tools where the user can redo the step by hand, checks before handing over, no figure the processing did not produce.
- **Plain English** in the docs: short sentences, concrete words, real examples.
- **Update [CHANGELOG.md](CHANGELOG.md)** under "Unreleased".
- Keep version numbers in `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `CITATION.cff`, `tellgis/__init__.py` and the README in sync; a test checks it.

## Adding a skill

A skill is a folder under `skills/` with a `SKILL.md` (front matter `name` and `description`, then the instructions), plus optional `scripts/`, `references/` and `assets/`. Keep `SKILL.md` short and put details in references. Describe in `description` when the skill should be used, since that is what makes Claude pick it.

## Pull requests

Small and focused is best. Describe what changed, how you tested it, and link the issue it closes.
