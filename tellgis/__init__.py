"""tellgis: a linter for satellite data."""
__version__ = "2.1.0"
__all__ = ["check"]


def check(folder, area=None):
    """Check the satellite bands in a folder before using them, and return the report as a dictionary.

    folder: a folder of Sentinel-2 level 2A or Landsat Collection 2 bands, with their metadata if you have it.
    area: optional file of polygons; figures are then measured inside them.

    report["findings"] lists what was found (rule, level, title, message, fix). A level is "error", "warning" or
    "trap". report["scenes"] gives, for each date, the formula from stored values to reflectance and what each
    mistake would do to the usual indices.
    """
    import os
    from tellgis import cli
    folder, area = os.fspath(folder), os.fspath(area) if area is not None else None
    if not os.path.isdir(folder):
        raise NotADirectoryError(folder)
    if area is not None and not os.path.exists(area):
        raise FileNotFoundError(area)
    return {"folder": folder, "area": area, **cli.quiet_report(cli.checker(), folder, area)}
