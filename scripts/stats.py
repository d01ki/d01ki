"""Draw the languages and activity images (light and dark) from GitHub data.

Run by .github/workflows/stats.yml. Standard library only.
"""
import collections
import datetime as dt
import json
import os
import urllib.parse
import urllib.request
from html import escape

USER = "d01ki"
# Repositories left out of the language chart.
# CTF-Writeup mostly holds challenge files, not code written by the author.
EXCLUDE = {"CTF-Writeup"}
TOP = 5

API = "https://api.github.com"
THEMES = {
    "light": {"ink": "#1f2328", "muted": "#59636e", "line": "#d1d9e0", "accent": "#2f6bff",
              "scale": ["#2f6bff", "#1f2328", "#7d8894", "#a9b8f5", "#b4bec8", "#dde3e9"]},
    "dark": {"ink": "#f0f6fc", "muted": "#9198a1", "line": "#3d444d", "accent": "#7aa2ff",
             "scale": ["#7aa2ff", "#f0f6fc", "#8b949e", "#3f5ba8", "#59626d", "#343b44"]},
}
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"


def api(path, body=None):
    headers = {"User-Agent": "readme-stats", "Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    data = json.dumps(body).encode() if body else None
    request = urllib.request.Request(API + path, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_languages():
    total, page = collections.Counter(), 1
    while True:
        repos = api(f"/users/{USER}/repos?per_page=100&page={page}")
        for repo in repos:
            if not repo["fork"] and repo["name"] not in EXCLUDE:
                total.update(api(f"/repos/{repo['full_name']}/languages"))
        if len(repos) < 100:
            return total
        page += 1


def fetch_commits(today):
    since = today - dt.timedelta(days=364)
    query = urllib.parse.quote(f"author:{USER} author-date:>={since}")
    return api(f"/search/commits?q={query}&per_page=1")["total_count"]


def fetch_days():
    """Return [(date, contributions)] for the last year, oldest first."""
    query = """query($login:String!){user(login:$login){contributionsCollection{
      contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""
    result = api("/graphql", {"query": query, "variables": {"login": USER}})
    if result.get("errors"):
        raise RuntimeError(result["errors"])
    weeks = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return [(d["date"], d["contributionCount"]) for w in weeks for d in w["contributionDays"]]


def text(x, y, value, size, fill, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{escape(str(value))}</text>')


def svg(height, label, theme, body):
    label = escape(label, quote=True)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 {height}" width="840" height="{height}" role="img" aria-label="{label}">
<title>{label}</title>
<style>text{{font-family:{SANS};font-variant-numeric:tabular-nums}}</style>
<rect x=".75" y=".75" width="838.5" height="{height - 1.5}" rx="12" fill="none" stroke="{theme['line']}" stroke-width="1.5"/>
{body}
</svg>
'''


def draw_languages(total, theme):
    size = sum(total.values())
    if not size:
        raise RuntimeError("no language data")
    items = [(name, value / size) for name, value in total.most_common(TOP)]
    rest = 1 - sum(share for _, share in items)
    if rest > 0.0005:
        items.append(("Other", rest))
    body, x = [text(32, 50, "Languages", 22, theme["ink"], weight=600)], 32
    usable = 776 - 4 * (len(items) - 1)
    for i, (name, share) in enumerate(items):
        color, cx, cy = theme["scale"][i], 32 + i % 3 * 264, 138 + i // 3 * 42
        body.append(f'<rect x="{x:.1f}" y="78" width="{share * usable:.1f}" height="12" rx="3" fill="{color}"/>')
        x += share * usable + 4
        body.append(f'<circle cx="{cx + 6}" cy="{cy - 7}" r="6" fill="{color}"/>')
        body.append(f'<text x="{cx + 24}" y="{cy}" font-size="21" fill="{theme["ink"]}">{escape(name)}'
                    f'<tspan dx="10" fill="{theme["muted"]}">{share:.1%}</tspan></text>')
    label = "Languages: " + ", ".join(f"{name} {share:.1%}" for name, share in items)
    return svg(168 + (len(items) - 1) // 3 * 42, label, theme, "\n".join(body))


def draw_activity(days, commits, today, theme):
    total = sum(count for _, count in days)
    active = sum(count > 0 for _, count in days)
    weeks = [sum(c for _, c in days[i:i + 7]) for i in range(0, len(days), 7)]
    peak, step = max(weeks + [1]), 776 / len(weeks)
    body = []
    for x, value, name in ((32, commits, "Commits"), (296, total, "Contributions"),
                           (560, active, "Active days")):
        body += [text(x, 48, name, 21, theme["muted"]),
                 text(x, 102, f"{value:,}", 50, theme["ink"], weight=600)]
    for i, count in enumerate(weeks):
        height = max(3, count / peak * 110)
        color = theme["accent"] if count else theme["line"]
        body.append(f'<rect x="{32 + i * step:.1f}" y="{250 - height:.1f}" width="{step - 5:.1f}" '
                    f'height="{height:.1f}" rx="2" fill="{color}"/>')
    body += [text(32, 286, "Last 12 months, by week", 19, theme["muted"]),
             text(808, 286, f"Updated {today}", 19, theme["muted"], "end")]
    label = (f"Last 12 months: {commits:,} public commits, {total:,} contributions, "
             f"{active:,} active days. Updated {today}.")
    return svg(312, label, theme, "\n".join(body))


def save(languages, days, commits, today):
    # Draw everything before writing, so a failure keeps the previous images.
    images = {}
    for mode, theme in THEMES.items():
        images[f"languages-{mode}"] = draw_languages(languages, theme)
        images[f"activity-{mode}"] = draw_activity(days, commits, today, theme)
    for name, image in images.items():
        with open(f"assets/{name}.svg", "w", encoding="utf-8", newline="\n") as file:
            file.write(image)


if __name__ == "__main__":
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()  # Japan time
    save(fetch_languages(), fetch_days(), fetch_commits(now), now)
