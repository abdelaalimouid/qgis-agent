"""Release hygiene: manifests parse, the skill's front matter is valid, and every version number agrees."""
import json
import re

from conftest import ROOT

PLUGIN = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
MARKET = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))


def test_skill_front_matter():
    text = (ROOT / "skills" / "tellgis" / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"---\nname: ([a-z0-9-]+)\ndescription: (.+?)\n---\n", text, re.S)
    assert m, "SKILL.md must start with name and description front matter"
    assert m.group(1) == "tellgis"
    assert 50 < len(m.group(2)) <= 1024


def test_skill_name_follows_the_agent_skills_format():
    """Claude Code and Codex both read skills in the open Agent Skills format: the name must match the folder,
    use lowercase letters, digits and hyphens, and stay within 64 characters."""
    folder = ROOT / "skills" / "tellgis"
    name = re.search(r"^name: (.+)$", (folder / "SKILL.md").read_text(encoding="utf-8"), re.M).group(1).strip()
    assert name == folder.name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64


def test_versions_agree():
    version = PLUGIN["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert [p["version"] for p in MARKET["plugins"] if p["name"] == PLUGIN["name"] == "tellgis"] == [version]
    assert f"version: {version}" in (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert f"(version {version})" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert f'__version__ = "{version}"' in (ROOT / "tellgis" / "__init__.py").read_text(encoding="utf-8")
    assert f"## [{version}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_skill_files_referenced_in_skill_md_exist():
    text = (ROOT / "skills" / "tellgis" / "SKILL.md").read_text(encoding="utf-8")
    for rel in set(re.findall(r"`((?:scripts|references|assets)/[\w.\-]+)`", text)):
        assert (ROOT / "skills" / "tellgis" / rel).exists(), rel


def test_files_linked_as_latest_downloads_are_attached_to_releases():
    """The website and README link to releases/latest/download/<file>: the release workflow must attach each of
    those files, or the link breaks with the next release (the guide was missing from 1.2.0 to 1.3.0)."""
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    create = next(line for line in workflow.splitlines() if "gh release create" in line)
    attached = {p.split("/")[-1] for p in create.split() if "." in p and not p.startswith(("-", '"', "$"))}
    linked = set()
    for page in ("site/index.html", "README.md"):
        linked |= set(re.findall(r"releases/latest/download/([\w.-]+)", (ROOT / page).read_text(encoding="utf-8")))
    assert linked, "no latest-download link found: update this test"
    assert linked <= attached, f"linked but not attached by release.yml: {sorted(linked - attached)}"
    for p in create.split():
        if p.startswith("docs/"):
            assert (ROOT / p).is_file(), f"release.yml attaches {p}, which is not in the repository"


def test_people_who_have_the_old_plugin_are_pointed_to_the_new_one():
    assert MARKET["renames"] == {"qgis-agent": PLUGIN["name"]}


def test_the_old_name_only_appears_where_it_explains_the_change():
    allowed = {"CHANGELOG.md", "README.md", "ROADMAP.md", "docs/TESTING.md", "site/index.html",
               ".github/workflows/release.yml", ".claude-plugin/marketplace.json", "tests/test_manifests.py"}
    found = set()
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT).as_posix()
        if p.is_file() and not rel.startswith(".git/") and p.suffix in (".md", ".py", ".json", ".yml", ".html", ".js", ".cff",
                                                                         ".toml", ".sh", ".bat"):
            if "qgis-agent" in p.read_text(encoding="utf-8"):
                found.add(rel)
    assert found <= allowed, sorted(found - allowed)


def test_the_skill_stays_light():
    """An agent reads SKILL.md for every request, even a small one. Details belong in references/, read when needed."""
    text = (ROOT / "skills" / "tellgis" / "SKILL.md").read_text(encoding="utf-8")
    assert len(text) < 10_000, f"SKILL.md has {len(text)} characters: move details to a reference file"


def test_the_list_of_checks_matches_the_code():
    """everyday.md lists every check, so that an agent can call them without reading gis_checks.py."""
    code = (ROOT / "skills" / "tellgis" / "scripts" / "gis_checks.py").read_text(encoding="utf-8")
    doc = (ROOT / "skills" / "tellgis" / "references" / "everyday.md").read_text(encoding="utf-8")
    helpers = {"report", "area_of", "alike", "legend_decimals", "missing_pictures"}      # used by the checks and recipes
    written = set(re.findall(r"^def ([a-z]\w*)\(", code, re.M)) - helpers | {"WrongResult"}
    listed = set(re.findall(r"`check\.(\w+)\(", doc.split("## 1. ")[0]))
    assert listed == written
