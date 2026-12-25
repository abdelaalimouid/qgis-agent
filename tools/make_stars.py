"""Draw the stars of tellgis over time, for the profile page of its owner.

Usage: GITHUB_TOKEN=... python tools/make_stars.py <folder>      writes the pictures there
       GITHUB_TOKEN=... python tools/make_stars.py --publish     puts them in the branch "stars", alone
Standard library only. .github/workflows/stars.yml publishes them each time someone stars the repository.
The branch keeps a single commit, made through GitHub's API, so the history does not grow and the commit is signed.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

REPO = "abdelaalimouid/tellgis"
NOTES = {"v1.3.0": "1.3", "v2.0.0": "2.0, renamed tellgis"}      # releases to name on the plot
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
THEMES = {"light": {"fg": "#1f2328", "muted": "#59636e", "grid": "#d8dee4", "line": "#008a7a", "back": "#ffffff"},
          "dark": {"fg": "#f0f6fc", "muted": "#9198a1", "grid": "#30363d", "line": "#1aa58f", "back": "#0d1117"}}
SIZES = {"": (846, 250), "-small": (400, 250)}
TOP, BOTTOM = 62, 34
BRANCH = "stars"


def when(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def api(path, body=None, method=None):
    head = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "make_stars"}
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f"https://api.github.com{path}", data, head, method=method)
    return json.load(urllib.request.urlopen(request, timeout=30))


def history():
    """[[day, total at the end of it], ...] from the date of every star."""
    owner, name = REPO.split("/")
    total, after = {}, None
    while True:
        answer = api("/graphql", {"query": """query($o:String!,$n:String!,$a:String){repository(owner:$o,name:$n){
            stargazers(first:100,after:$a,orderBy:{field:STARRED_AT,direction:ASC}){
            edges{starredAt} pageInfo{hasNextPage endCursor}}}}""", "variables": {"o": owner, "n": name, "a": after}})
        if "errors" in answer:
            raise SystemExit(answer["errors"])
        page = answer["data"]["repository"]["stargazers"]
        for star in page["edges"]:
            day = star["starredAt"][:10]
            total[day] = total.get(day, max(total.values(), default=0)) + 1
        after = page["pageInfo"]["endCursor"]
        if not page["pageInfo"]["hasNextPage"]:
            return [list(x) for x in total.items()]


def ticks(top):
    step = next(m * 10 ** k for k in range(9) for m in (1, 2, 5) if m * 10 ** k >= max(5, top / 4.5))
    return list(range(0, top + 1, step))


def days(start, end, most):
    """At most this many round dates."""
    span = (end - start).days
    step = next(s for s in (7, 14, 28, 61, 91, 183, 365, 730, 1825) if span / s <= most)
    first = datetime(start.year, start.month, start.day, tzinfo=timezone.utc) + timedelta(days=1)
    if step >= 28:                                                 # month starts
        months = [datetime(y, m, 1, tzinfo=timezone.utc) for y in range(first.year, end.year + 1) for m in range(1, 13)]
        return [d for d in months if first <= d <= end][::max(1, round(step / 30))]
    first += timedelta(days=(7 - first.weekday()) % 7)             # Mondays
    return [first + timedelta(days=i) for i in range(0, (end - first).days + 1, step)]


def draw(theme, size, start, totals, releases, now):
    c, (W, H) = THEMES[theme], SIZES[size]
    count = totals[-1][1]
    top = max(10, max(n for _, n in totals) * 1.08)
    LEFT = 14 + 8 * len(f"{ticks(int(top))[-1]:,}")                              # room for the numbers
    RIGHT = 24 + 14 * len(f"{count:,}")
    x = lambda d: LEFT + (W - LEFT - RIGHT) * ((d - start) / (now - start))      # noqa: E731
    y = lambda n: H - BOTTOM - (H - TOP - BOTTOM) * n / top                      # noqa: E731
    text = lambda px, py, s, size, fill, more="": (f'<text x="{px:.1f}" y="{py:.1f}" font-family="{FONT}" '   # noqa: E731
                                                   f'font-size="{size}" fill="{fill}" {more}>{s}</text>')
    out = []
    for n in ticks(int(top)):
        out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y(n):.1f}" y2="{y(n):.1f}" stroke="{c["grid"]}"/>')
        out.append(text(LEFT - 8, y(n) + 4, f"{n:,}", 12, c["muted"], 'text-anchor="end"'))
    year = start.year != now.year
    for d in days(start, now, 4 if size else 6):
        out.append(text(x(d), H - 12, f"{d.day} {d:%b}" + (f" {d:%Y}" if year and d.month == 1 else ""), 12, c["muted"],
                        'text-anchor="middle"'))
    last = -99
    for tag, words in NOTES.items():
        words = words.split(",")[0] if size else words
        if tag in releases:
            px, right = x(releases[tag]), x(releases[tag]) > W * .75
            if px - last < 40:
                continue
            last = px
            out.append(f'<line x1="{px:.1f}" x2="{px:.1f}" y1="{TOP - 8}" y2="{y(0):.1f}" stroke="{c["muted"]}" '
                       'stroke-opacity=".55"/>')
            out.append(text(px - 6 if right else px + 6, TOP - 2, words, 12, c["muted"],
                            'text-anchor="end"' if right else ""))
    path = f"M{x(start):.1f} {y(0):.1f}"
    for day, n in totals:
        d = min(now, max(start, when(day + "T12:00:00Z")))
        path += f"H{x(d):.1f}V{y(n):.1f}"
    path += f"H{x(now):.1f}"
    out.append(f'<path d="{path}V{y(0):.1f}Z" fill="{c["line"]}" fill-opacity=".1"/>')
    out.append(f'<path d="{path}" fill="none" stroke="{c["line"]}" stroke-width="2" stroke-linejoin="round" '
               'stroke-linecap="round"/>')
    out.append(f'<circle cx="{x(now):.1f}" cy="{y(count):.1f}" r="5" fill="{c["line"]}" stroke="{c["back"]}" '
               'stroke-width="2"/>')
    out.append(text(x(now) + 12, y(count) + 7, f"{count:,}", 22, c["fg"], 'font-weight="600"'))
    title = f"{count:,} " + ("stars" if size else "people have starred tellgis") + f" since {start:%B %Y}"
    out.append(text(0, 20, title, 17, c["fg"], 'font-weight="600"'))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="{title}." data-stars="{count}" data-day="{now:%Y-%m-%d}">\n  ' + "\n  ".join(out) + "\n</svg>\n")


def publish(files, message):
    tree = api(f"/repos/{REPO}/git/trees", {"tree": [{"path": p, "mode": "100644", "type": "blob", "content": s}
                                                     for p, s in files.items()]})["sha"]
    sha = api(f"/repos/{REPO}/git/commits", {"message": message, "tree": tree, "parents": []})["sha"]
    try:
        api(f"/repos/{REPO}/git/refs/heads/{BRANCH}", {"sha": sha, "force": True}, "PATCH")
    except urllib.error.HTTPError as e:
        if e.code not in (404, 422):
            raise
        api(f"/repos/{REPO}/git/refs", {"ref": f"refs/heads/{BRANCH}", "sha": sha})      # the first time


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    now, totals = datetime.now(timezone.utc), history()
    start = when(api(f"/repos/{REPO}")["created_at"])
    releases = {r["tag_name"]: when(r["published_at"]) for r in api(f"/repos/{REPO}/releases?per_page=100")}
    files = {f"stars{s}-{t}.svg": draw(t, s, start, totals, releases, now) for t in THEMES for s in SIZES}
    if sys.argv[1] == "--publish":
        files["README.md"] = "The star plot of tellgis, redrawn by `.github/workflows/stars.yml` on the main branch.\n"
        publish(files, f"{totals[-1][1]} stars")
    else:
        for name, text in files.items():
            with open(os.path.join(sys.argv[1], name), "w", encoding="utf-8") as f:
                f.write(text)
    print(totals[-1][1], "stars")
