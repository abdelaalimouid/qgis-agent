# tellgis

[![tests](https://github.com/abdelaalimouid/tellgis/actions/workflows/tests.yml/badge.svg)](https://github.com/abdelaalimouid/tellgis/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/abdelaalimouid/tellgis)](https://github.com/abdelaalimouid/tellgis/releases/latest)
[![licence](https://img.shields.io/github/license/abdelaalimouid/tellgis)](LICENSE)

**Ask for the map. Get one you can trust.**

tellgis lets an AI agent do your QGIS work. You say what you need in plain words. It proposes the steps, runs them with QGIS's own tools, and checks the result for the mistakes that never show an error.

[![Two land cover maps of the same shore, marked A and B. Map A is speckled with red built-up land that map B does not have.](docs/social-preview.png)](https://abdelaalimouid.github.io/tellgis/#wrong)

Map A has 284 ha of built-up land. The real figure is 4 ha. The only difference is one setting, chosen when the data was put in another coordinate system. QGIS gives no warning. **[See how, and try four more](https://abdelaalimouid.github.io/tellgis/#wrong).**

## Install

You need QGIS 3 or 4, and an AI agent that can run commands on your computer, such as Claude Code or Codex. A chat in the browser can't do it.

```bash
npx skills add abdelaalimouid/tellgis
```

Then open your project folder and ask for something:

> Put wells.csv on a map with the communes, and tell me how many wells each one has.

<details>
<summary>As a Claude Code plugin, or by hand</summary>

**Plugin**, in Claude Code:

```text
/plugin marketplace add abdelaalimouid/tellgis
/plugin install tellgis@tellgis
```

**By hand:** download [tellgis.zip](https://github.com/abdelaalimouid/tellgis/releases/latest/download/tellgis.zip) and unzip it into `~/.claude/skills/` (Claude Code) or `~/.agents/skills/` (Codex), then start a new session.

</details>

<details>
<summary>Coming from qgis-agent</summary>

tellgis is the new name of qgis-agent, with everything it did before. If you installed the plugin, run these two commands. The second one replaces the old plugin.

```bash
claude plugin marketplace update qgis-agent
claude plugin install tellgis@qgis-agent
```

If you installed it by hand, delete the old `qgis-agent` folder from your skills folder and add the new one.

</details>

## What to ask

Each job ends with a check for the mistake people usually make there. If the result would be wrong, the agent stops and says why.

| You ask | It checks for |
|---|---|
| Put this Excel file on a map | swapped or missing coordinates |
| Add the population figures to the communes | codes that lost their leading zero, repeated rows |
| Everything within 500 m of the river | distances in degrees or in Web Mercator |
| How much of each land use is in each zone? | parts that don't add up to the whole |
| How many wells per commune? | points lost outside the zones |
| How far is each school from a road? | layers that don't cover the same place |
| Make a slope map | an elevation model in degrees |
| Draw the watershed of this point | a basin cut by the edge of the data |
| Average rainfall per zone | zones with too few pixels |
| Put these layers in the same system | classes blended into false ones |
| Colour the communes by density | a raw total shown as a shade, classes nobody can tell apart |
| Make a map I can print | a missing north arrow, an empty page |
| One map per commune | missing pages |
| Vegetation, water or burn scars from Sentinel-2 or Landsat | wrong formula, wrong bands, clouds averaged in |

Any other QGIS tool works too, with the general checks. The [40 mistakes it knows](docs/RULES.md) each say what happens, what it does to a map, and how to fix it.

## How it works

![Demo: a plain request for a vegetation map around Azrou, then the plan, the image, the classes and their areas, the checks and the finished map](docs/demo.gif)

1. **It plans, then waits.** You approve the steps before a long job runs.
2. **It uses QGIS's own tools.** Each step is a numbered script with the menu path beside it, so you can redo it by hand or on another area.
3. **It checks.** Units, coordinate systems, counts, areas, missing data, and the project reopened from scratch.
4. **It hands over.** The project opens in QGIS, with a short report: data, steps, results, checks and limits.

Drawing features by hand, knowing the ground and deciding what a map means stay with you. A clean report means none of the known mistakes was found, not that the map is right.

It finds and downloads Sentinel-2 images from an open catalogue, with no account. The [guide](docs/qgis-agent-guide.pdf) explains the method in ten pages (written under the earlier name, so its install commands are out of date).

<details>
<summary>Network access, for sandboxes and firewalls</summary>

Working on files you already have needs no network. Downloads use these hosts:

| Host | Used for |
|---|---|
| `earth-search.aws.element84.com` | Sentinel-2 catalogue |
| `e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com` | Sentinel-2 image files |
| `sentinel-cogs.s3.us-west-2.amazonaws.com` | Mirror of the image files, used with `--collection sentinel-2-l2a` |
| `overpass-api.de` | OpenStreetMap data |

</details>

## Only checking satellite images?

That part also runs on its own, with no QGIS and no AI agent. With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, this checks four real scenes and shows what each mistake would have cost:

```bash
uvx --from git+https://github.com/abdelaalimouid/tellgis tellgis demo
```

Then try a folder of your own Sentinel-2 (level 2A) or Landsat (4 to 9, Collection 2) bands:

```bash
uvx --from git+https://github.com/abdelaalimouid/tellgis tellgis check my_folder
```

It gives the formula that turns the values into reflectance, what to mask, and how far off the vegetation, water, moisture and burn indices would be without it. `--area zone.geojson` measures inside your study area, `--json` is for scripts, and the exit code is 1 when nothing should be computed yet.

## Add the mistake that got you

A check starts as a real case: a map that looked fine and wasn't. If one got past you, [tell us about it](https://github.com/abdelaalimouid/tellgis/issues/new/choose), even without code. [CONTRIBUTING.md](CONTRIBUTING.md) shows how a case becomes a check, the [roadmap](ROADMAP.md) shows what comes next, and [docs/TESTING.md](docs/TESTING.md) shows how everything is tested and what went wrong along the way.

## Cite

> Mouid, A. (2026). *tellgis: QGIS work by asking, with checked results* (version 2.0.0) [software]. https://github.com/abdelaalimouid/tellgis

Made by Abdelaali Mouid, Master 2 Data & AI, INPT, Rabat. MIT licence. An independent project, not affiliated with QGIS.org. Contains modified Copernicus Sentinel data (2021 to 2026), ESA WorldCover 2021 (CC BY 4.0) and Landsat imagery courtesy of the U.S. Geological Survey.
