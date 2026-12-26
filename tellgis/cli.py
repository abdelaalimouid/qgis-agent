"""The tellgis command: checks a folder of satellite bands, with no QGIS and no AI agent.
The checks live in the agent skill (skills/tellgis/scripts): one copy, two doors.

  tellgis check FOLDER [--area zone.geojson] [--mask-out clouds.tif] [--json] [--strict]
  tellgis demo                 check four real scenes, each with a trap in it
  tellgis rules                list the rules
  tellgis explain SAT101       what a rule means, what it does to a map, how to fix it

Exit code: 0 nothing blocks the calculation, 1 an error was found (or a warning, with --strict), 2 wrong usage."""
import argparse
import contextlib
import importlib
import io
import json
import os
import shutil
import sys

from tellgis import __version__

HERE = os.path.dirname(os.path.abspath(__file__))


def scripts_dir():
    """The bundled scripts when installed, the skill's own folder when run from the repository."""
    for d in (os.path.join(HERE, "_scripts"), os.path.join(HERE, "..", "skills", "tellgis", "scripts")):
        if os.path.exists(os.path.join(d, "check_imagery.py")):
            return os.path.abspath(d)
    raise SystemExit("ERROR the check scripts are missing from this installation: reinstall tellgis.")


def checker():
    d = scripts_dir()
    if d not in sys.path:
        sys.path.insert(0, d)
    return importlib.import_module("check_imagery")


def rules():
    with open(os.path.join(scripts_dir(), "rules.json"), encoding="utf-8") as f:
        return json.load(f)


def cmd_check(argv, prog="tellgis"):
    ap = argparse.ArgumentParser(prog=prog, description="Check the satellite bands in a folder before using them.")
    ap.add_argument("folder")
    ap.add_argument("--area", help="polygons of the study area: figures are measured inside them")
    ap.add_argument("--mask-out", help="write the cloud estimate here when there is no mask band")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--strict", action="store_true", help="exit with 1 on warnings too")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.folder):
        ap.error(f"not a folder: {a.folder}")
    args = [a.folder] + (["--area", a.area] if a.area else []) + (["--mask-out", a.mask_out] if a.mask_out else []) \
        + (["--json"] if a.json else [])
    levels = {f["level"] for f in checker().main(args)["findings"]}
    return int("error" in levels or (a.strict and "warning" in levels))


def cmd_demo(argv):
    ap = argparse.ArgumentParser(prog="tellgis demo", description="Check four real scenes, each with a trap in it.")
    ap.add_argument("--keep", metavar="FOLDER", help="also copy the scenes here, to try them yourself")
    a = ap.parse_args(argv)
    src = os.path.join(HERE, "demo_data")
    if a.keep:
        shutil.copytree(src, a.keep, dirs_exist_ok=True)
    ci = checker()
    names = sorted(d for d in os.listdir(src) if os.path.isdir(os.path.join(src, d)))
    print("Four real scenes. Every wrong value below is a map that would have looked fine.\n")
    for n in names:
        rep = quiet_report(ci, os.path.join(src, n))
        print(n)
        for s in rep["scenes"]:
            i = s.get("impact")
            if not i:
                continue
            how = "clouds masked with an estimate, a lower bound" \
                if any(m["rule"] == "SAT301" for m in i[0]["mistakes"]) else "done right"
            print(f"  {s['scene']}")
            for r in i:
                if r["mistakes"]:
                    print(f"      {r['index']:6} {r['right']:6.3f}  {how}")
                    for m in r["mistakes"]:
                        print(f"      {'':6} {m['value']:6.3f}  with {m['mistake']}  ({m['rule']})")
        print()
    print(f"Next:\n  tellgis check {os.path.join(a.keep, 'midelt_mirror') if a.keep else 'FOLDER'}\n      the full report, with "
          "the evidence\n  tellgis explain SAT101\n      what a rule means and how to fix it")
    return 0


def quiet_report(ci, folder, area=None):
    """The report of a folder as a dictionary, with nothing printed."""
    with contextlib.redirect_stdout(io.StringIO()):
        return json.loads(json.dumps(ci.main([folder, "--json"] + (["--area", os.fspath(area)] if area else []))))


def cmd_rules(argv):
    group = None
    for code, r in rules().items():
        if r["group"] != group:
            group = r["group"]
            print(f"\n{group}")
        print(f"  {code}  {r['level']:8} {r['title']}")
    print("\nerror: stop. warning: handle it and report it. trap: easy to get wrong, the printed formula avoids it.")
    return 0


def cmd_explain(argv):
    rl = rules()
    code = argv[0].upper() if argv else ""
    if code not in rl:
        print(f"Unknown rule {code or '(none given)'}. See: tellgis rules", file=sys.stderr)
        return 2
    r = rl[code]
    print(f"{code}  {r['title']}  ({r['level']})\n\nWhat happens  {r['what']}\n\nOn your map   {r['effect']}\n\n"
          f"What to do    {r['fix']}")
    return 0


COMMANDS = {"check": cmd_check, "demo": cmd_demo, "rules": cmd_rules, "explain": cmd_explain}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    if argv[0] in ("-V", "--version"):
        print(f"tellgis {__version__}")
        return 0
    if argv[0] in COMMANDS:
        return COMMANDS[argv[0]](argv[1:])
    return cmd_check(argv)


if __name__ == "__main__":
    raise SystemExit(main())
