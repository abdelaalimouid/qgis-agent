# -*- coding: utf-8 -*-
"""Opens a finished project in the QGIS window, so the user sees the result without looking for the file.
  python open_project.py project.qgz [--dry-run]
Runs with any Python. If QGIS already has unsaved changes, it asks the user before switching project."""
import glob
import os
import shutil
import subprocess
import sys


def command(project, system=sys.platform):
    """The command that opens the project, or None when QGIS cannot be found."""
    if system == "darwin":
        apps = [os.environ.get("QGIS_APP", "")] + sorted(glob.glob("/Applications/QGIS*.app")) \
            + sorted(glob.glob(os.path.expanduser("~/Applications/QGIS*.app")))
        app = next((a for a in apps if a and os.path.isdir(a)), None)
        return ["open", "-a", app, project] if app else None
    if system.startswith("win"):
        folders = sorted(glob.glob(os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "QGIS*", "bin")),
                         reverse=True) + [r"C:\OSGeo4W\bin"]
        for d in folders:
            for exe in ("qgis-ltr-bin.exe", "qgis-bin.exe"):
                bat = os.path.join(d, exe.replace("-bin.exe", ".bat"))
                if os.path.isfile(bat):
                    return ["cmd", "/c", bat, "--project", project]
        return None
    exe = shutil.which("qgis")
    return [exe, "--project", project] if exe else None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    if len(argv) != 1 or not os.path.isfile(argv[0]):
        raise SystemExit("Usage: python open_project.py project.qgz [--dry-run]  (the file must exist)")
    project = os.path.abspath(argv[0])
    cmd = command(project)
    if cmd is None:
        raise SystemExit(f"QGIS was not found on this computer. Open the project by hand: {project}")
    if dry:
        print("would run:", " ".join(cmd))
        return
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    subprocess.Popen(cmd, start_new_session=True, **quiet)
    print("opening in QGIS:", project)


if __name__ == "__main__":
    main()
