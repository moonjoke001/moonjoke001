#!/usr/bin/env python3
"""Refresh the data-driven profile SVGs from public GitHub data.

Generated files:
  assets/stats.svg      public repos, followers, originals, stars, activity
  assets/languages.svg  language mix across public repositories
  assets/heatmap.svg    last-year contribution calendar

Requires a GitHub token in GH_TOKEN or GITHUB_TOKEN (public read is enough).
"""

from __future__ import annotations

import html
import json
import math
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
API_URL = "https://api.github.com/graphql"
LOGIN = (os.environ.get("PROFILE_USER") or "moonjoke001").strip()

FONT_SANS = (
    "'Inter','Segoe UI','Noto Sans CJK SC','PingFang SC','Microsoft YaHei',"
    "sans-serif"
)
FONT_MONO = (
    "'JetBrains Mono','SFMono-Regular','Noto Sans Mono CJK SC',Consolas,"
    "'Liberation Mono',monospace"
)

ACCENT_CYAN = "#38BDF8"
ACCENT_PINK = "#FF72C4"
ACCENT_GREEN = "#39D353"
ACCENT_PURPLE = "#A78BFA"

LANG_PALETTE = [
    "#38BDF8",
    "#FF72C4",
    "#39D353",
    "#A78BFA",
    "#FBBF24",
    "#FB7185",
    "#22D3EE",
    "#F97316",
    "#8B949E",
]

META_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    followers { totalCount }
    repositories(privacy: PUBLIC, ownerAffiliations: OWNER, first: 1) {
      totalCount
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays { date contributionCount weekday }
        }
      }
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
    }
  }
}
"""

REPOS_QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    repositories(
      first: 100
      after: $cursor
      privacy: PUBLIC
      ownerAffiliations: OWNER
      orderBy: {field: CREATED_AT, direction: DESC}
    ) {
      totalCount
      nodes {
        name
        isFork
        stargazerCount
        forkCount
        languages(first: 20) {
          edges { size node { name } }
        }
      }
      pageInfo { endCursor hasNextPage }
    }
  }
}
"""


def token() -> str:
    value = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not value:
        sys.exit("Missing GH_TOKEN or GITHUB_TOKEN")
    return value


def graphql(query: str, variables: dict) -> dict:
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Authorization": f"bearer {token()}",
            "Content-Type": "application/json",
            "User-Agent": f"{LOGIN}-profile-assets",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        sys.exit(f"GitHub API HTTP {exc.code}: {detail}")
    except urllib.error.URLError as exc:
        sys.exit(f"GitHub API request failed: {exc}")
    if payload.get("errors"):
        sys.exit(f"GitHub GraphQL error: {payload['errors']}")
    data = payload.get("data") or {}
    if not data.get("user"):
        sys.exit(f"GitHub user not found: {LOGIN}")
    return data


def fetch_profile(login: str) -> dict:
    meta = graphql(META_QUERY, {"login": login})["user"]

    repos: list[dict] = []
    cursor = None
    total_repos = meta["repositories"]["totalCount"]
    while True:
        data = graphql(REPOS_QUERY, {"login": login, "cursor": cursor})["user"][
            "repositories"
        ]
        repos.extend(data["nodes"])
        page = data["pageInfo"]
        if not page["hasNextPage"]:
            break
        cursor = page["endCursor"]

    languages: Counter[str] = Counter()
    forks = 0
    original_stars = 0
    for repo in repos:
        if repo["isFork"]:
            forks += 1
        else:
            original_stars += repo["stargazerCount"]
        for edge in repo["languages"]["edges"]:
            languages[edge["node"]["name"]] += edge["size"]

    calendar = meta["contributionsCollection"]["contributionCalendar"]
    weeks = calendar["weeks"]
    days = [
        {
            "date": day["date"],
            "count": day["contributionCount"],
            "weekday": day.get("weekday", idx % 7),
        }
        for week in weeks
        for idx, day in enumerate(week["contributionDays"])
    ]
    days_sorted = sorted(days, key=lambda item: item["date"])
    longest = current = 0
    for day in days_sorted:
        if day["count"] > 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0

    total_lang_bytes = sum(languages.values())
    lang_items = [
        (name, size, (size * 100.0 / total_lang_bytes) if total_lang_bytes else 0.0)
        for name, size in languages.most_common()
    ]

    return {
        "login": meta["login"],
        "followers": meta["followers"]["totalCount"],
        "total_repos": total_repos,
        "repos_scanned": len(repos),
        "forks": forks,
        "originals": total_repos - forks,
        "original_stars": original_stars,
        "languages": lang_items,
        "weeks": weeks,
        "days": days,
        "total_contributions": calendar["totalContributions"],
        "active_days": sum(1 for day in days if day["count"] > 0),
        "longest_streak": longest,
        "commits": meta["contributionsCollection"]["totalCommitContributions"],
        "prs": meta["contributionsCollection"]["totalPullRequestContributions"],
        "issues": meta["contributionsCollection"]["totalIssueContributions"],
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }


def svg_open(width: int, height: int, title: str, desc: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
  <title id="title">{html.escape(title)}</title>
  <desc id="desc">{html.escape(desc)}</desc>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#0D1117"/>
      <stop offset="1" stop-color="#0B1220"/>
    </linearGradient>
    <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="{ACCENT_CYAN}"/>
      <stop offset="0.5" stop-color="{ACCENT_GREEN}"/>
      <stop offset="1" stop-color="{ACCENT_PINK}"/>
    </linearGradient>
  </defs>
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="20" fill="url(#bg)" stroke="#30363D" stroke-width="1.5"/>
  <rect x="1" y="1" width="{width - 2}" height="4" rx="2" fill="url(#accent)"/>
"""


def stat_icon(kind: str, cx: float, cy: float, color: str) -> str:
    shapes = {
        "repos": '<rect x="-8" y="-8" width="16" height="16" rx="3"/><path d="M-4 -3h8M-4 1h8M-4 5h5"/>',
        "followers": '<circle cx="0" cy="-4" r="3.6"/><path d="M-7 8c.8-4 3.6-6.2 7-6.2S6.2 4 7 8"/>',
        "originals": '<circle cx="-5" cy="-5" r="2.3"/><circle cx="-5" cy="6" r="2.3"/><circle cx="6" cy="-1" r="2.3"/><path d="M-5 -2.7v6.4M-5 0c4 0 7-.4 10-.8"/>',
        "star": '<path d="M0 -8.2 2.4 -2.8 8.2 -2.1 3.9 1.9 5.1 7.6 0 4.6 -5.1 7.6 -3.9 1.9 -8.2 -2.1 -2.4 -2.8Z"/>',
    }
    if kind == "star":
        inner = f'<g transform="translate({cx} {cy})" fill="{color}">{shapes[kind]}</g>'
    else:
        inner = (
            f'<g transform="translate({cx} {cy})" fill="none" stroke="{color}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            f"{shapes[kind]}</g>"
        )
    return (
        f'<circle cx="{cx}" cy="{cy}" r="17" fill="{color}" opacity="0.14"/>{inner}'
    )


def render_stats(profile: dict) -> str:
    width, height = 560, 260
    login = html.escape(profile["login"])
    cards = [
        ("PUBLIC REPOS", profile["total_repos"], ACCENT_CYAN, "repos"),
        ("FOLLOWERS", profile["followers"], ACCENT_PINK, "followers"),
        ("ORIGINAL REPOS", profile["originals"], ACCENT_GREEN, "originals"),
        ("STARS ON ORIGINALS", profile["original_stars"], ACCENT_PURPLE, "star"),
    ]
    parts = [
        svg_open(
            width,
            height,
            f"{profile['login']}'s GitHub stats",
            (
                f"{profile['total_repos']} public repositories, "
                f"{profile['followers']} followers, {profile['originals']} original repositories, "
                f"{profile['original_stars']} stars on originals."
            ),
        )
    ]
    parts.append(
        f'  <text x="28" y="38" font-family="{FONT_SANS}" font-size="20" font-weight="700" fill="#E6EDF3">{login}\'s GitHub Stats</text>\n'
    )
    parts.append(
        f'  <text x="28" y="57" font-family="{FONT_SANS}" font-size="11.5" fill="#8B949E">Public data · auto-refreshed</text>\n'
    )
    parts.append(
        f'  <text x="532" y="57" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="#8B949E">{profile["updated"]}</text>\n'
    )

    for idx, (label, value, color, icon) in enumerate(cards):
        x = 24 if idx % 2 == 0 else 288
        y = 70 if idx < 2 else 148
        parts.append(
            f'  <rect x="{x}" y="{y}" width="248" height="70" rx="14" fill="#111827" stroke="#21262D" stroke-width="1"/>\n'
        )
        parts.append(
            f'  <text x="{x + 18}" y="{y + 42}" font-family="{FONT_SANS}" font-size="30" font-weight="800" fill="#F0F6FC">{value:,}</text>\n'
        )
        parts.append(
            f'  <text x="{x + 18}" y="{y + 60}" font-family="{FONT_SANS}" font-size="10.5" font-weight="600" letter-spacing="1.15" fill="#8B949E">{label}</text>\n'
        )
        parts.append(f"  {stat_icon(icon, x + 214, y + 35, color)}\n")

    footer = (
        f'{profile["forks"]:,} forks explored  ·  '
        f'{profile["total_contributions"]:,} contributions  ·  '
        f'{profile["commits"]:,} commits  ·  {profile["prs"]:,} PRs'
    )
    parts.append(
        f'  <circle cx="32" cy="240" r="3.5" fill="{ACCENT_GREEN}"/>\n'
    )
    parts.append(
        f'  <text x="42" y="244" font-family="{FONT_SANS}" font-size="11.5" fill="#8B949E">{html.escape(footer)}</text>\n'
    )
    parts.append("</svg>\n")
    return "".join(parts)


def render_languages(profile: dict) -> str:
    width, height = 560, 260
    items = profile["languages"]
    top = items[:8]
    other_bytes = sum(size for _, size, _ in items[8:])
    total = sum(size for _, size, _ in items)
    top = list(top)
    if other_bytes > 0 and total > 0:
        top_pct = sum(pct for _, _, pct in top)
        top.append(("Other", other_bytes, max(0.0, 100.0 - top_pct)))
    if not top:
        top = [("No language data", 0, 0.0)]

    max_pct = max((pct for _, _, pct in top), default=1.0) or 1.0
    desc = ", ".join(f"{name} {pct:.1f}%" for name, _, pct in top[:5])
    parts = [
        svg_open(width, height, f"{profile['login']}'s most used languages", desc),
        f'  <text x="28" y="38" font-family="{FONT_SANS}" font-size="20" font-weight="700" fill="#E6EDF3">Most Used Languages</text>\n',
        f'  <text x="28" y="57" font-family="{FONT_SANS}" font-size="11.5" fill="#8B949E">Public repo code mix · by language bytes</text>\n',
    ]
    for idx, (name, _size, pct) in enumerate(top[:9]):
        y = 84 + idx * 19
        color = LANG_PALETTE[idx % len(LANG_PALETTE)]
        bar_w = max(4.0, 330.0 * pct / max_pct) if pct > 0 else 0
        parts.append(
            f'  <text x="28" y="{y}" font-family="{FONT_SANS}" font-size="12.5" fill="#E6EDF3">{html.escape(name)}</text>\n'
        )
        parts.append(
            f'  <rect x="140" y="{y - 9}" width="330" height="7" rx="3.5" fill="#21262D"/>\n'
        )
        if bar_w:
            parts.append(
                f'  <rect x="140" y="{y - 9}" width="{bar_w:.1f}" height="7" rx="3.5" fill="{color}"/>\n'
            )
        parts.append(
            f'  <text x="536" y="{y}" text-anchor="end" font-family="{FONT_MONO}" font-size="11.5" fill="#8B949E">{pct:.1f}%</text>\n'
        )
    parts.append("</svg>\n")
    return "".join(parts)


def heat_level(count: int, thresholds: list[int]) -> int:
    if count <= 0:
        return 0
    if count <= thresholds[0]:
        return 1
    if count <= thresholds[1]:
        return 2
    if count <= thresholds[2]:
        return 3
    return 4


def month_labels(weeks: list[dict], start_x: float, pitch: float) -> list[tuple[float, str]]:
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    labels: list[tuple[float, str]] = []
    last_month: int | None = None
    for week_index, week in enumerate(weeks):
        parsed = [date.fromisoformat(day["date"]) for day in week["contributionDays"]]
        candidate = None
        for day in parsed:
            if 1 <= day.day <= 7 and day.month != last_month:
                candidate = day.month
                break
        if candidate is not None and candidate != last_month:
            labels.append((start_x + week_index * pitch, names[candidate - 1]))
            last_month = candidate
    return labels


def render_heatmap(profile: dict) -> str:
    width, height = 1120, 224
    weeks = profile["weeks"]
    days = profile["days"]
    counts = [day["count"] for day in days]
    max_count = max(counts, default=0)
    if max_count > 0:
        thresholds = [
            max(1, math.ceil(max_count * 0.25)),
            max(2, math.ceil(max_count * 0.50)),
            max(3, math.ceil(max_count * 0.75)),
        ]
    else:
        thresholds = [1, 2, 3]
    thresholds[1] = max(thresholds[1], thresholds[0] + 1)
    thresholds[2] = max(thresholds[2], thresholds[1] + 1)
    colors = ["#161B22", "#0E4429", "#006D32", "#26A641", "#39D353"]

    start_x, top, pitch, cell = 62.0, 70.0, 15.2, 12.4
    grid_end = start_x + len(weeks) * pitch - (pitch - cell)
    desc = (
        f"{profile['total_contributions']} contributions in the last year, "
        f"{profile['active_days']} active days, longest streak {profile['longest_streak']} days."
    )
    parts = [
        svg_open(width, height, f"{profile['login']}'s contribution calendar", desc),
        f'  <text x="28" y="38" font-family="{FONT_SANS}" font-size="20" font-weight="700" fill="#E6EDF3">Contribution Calendar</text>\n',
        f'  <text x="256" y="38" font-family="{FONT_SANS}" font-size="12" fill="#8B949E">last year · public contributions</text>\n',
    ]
    for x, label in month_labels(weeks, start_x, pitch):
        if x > grid_end - 24:
            continue
        parts.append(
            f'  <text x="{x:.1f}" y="62" font-family="{FONT_SANS}" font-size="11" fill="#8B949E">{label}</text>\n'
        )

    for row, label in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        y = top + row * pitch + 10
        parts.append(
            f'  <text x="52" y="{y:.1f}" text-anchor="end" font-family="{FONT_SANS}" font-size="10.5" fill="#8B949E">{label}</text>\n'
        )

    for week_index, week in enumerate(weeks):
        for day_index, day in enumerate(week["contributionDays"]):
            row = int(day.get("weekday", day_index))
            x = start_x + week_index * pitch
            y = top + row * pitch
            level = heat_level(day["contributionCount"], thresholds)
            stroke = ' stroke="#21262D" stroke-width="0.8"' if level == 0 else ""
            parts.append(
                f'  <rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="3" fill="{colors[level]}"{stroke}/>\n'
            )

    # Legend
    parts.append(
        f'  <text x="62" y="203" font-family="{FONT_SANS}" font-size="11" fill="#8B949E">Less</text>\n'
    )
    legend_x = 94.0
    for level, color in enumerate(colors):
        x = legend_x + level * 15.2
        stroke = ' stroke="#30363D" stroke-width="0.8"' if level == 0 else ""
        parts.append(
            f'  <rect x="{x:.1f}" y="193" width="11" height="11" rx="2.5" fill="{color}"{stroke}/>\n'
        )
    more_x = legend_x + 5 * 15.2 + 5
    parts.append(
        f'  <text x="{more_x:.1f}" y="203" font-family="{FONT_SANS}" font-size="11" fill="#8B949E">More</text>\n'
    )
    parts.append(
        f'  <text x="{grid_end:.1f}" y="203" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="#8B949E">Updated {profile["updated"]}</text>\n'
    )

    # Summary panel
    divider_x = 890
    panel_x = 910
    parts.append(
        f'  <line x1="{divider_x}" y1="66" x2="{divider_x}" y2="206" stroke="#21262D" stroke-width="1"/>\n'
    )
    parts.append(
        f'  <text x="{panel_x}" y="79" font-family="{FONT_SANS}" font-size="10.5" font-weight="600" letter-spacing="1.2" fill="#8B949E">CONTRIBUTIONS</text>\n'
    )
    parts.append(
        f'  <text x="{panel_x}" y="114" font-family="{FONT_SANS}" font-size="38" font-weight="800" fill="{ACCENT_GREEN}">{profile["total_contributions"]:,}</text>\n'
    )
    parts.append(
        f'  <text x="{panel_x}" y="132" font-family="{FONT_SANS}" font-size="12" fill="#8B949E">in the last year</text>\n'
    )
    parts.append(
        f'  <text x="{panel_x}" y="155" font-family="{FONT_SANS}" font-size="10" font-weight="600" letter-spacing="0.9" fill="#8B949E">ACTIVE DAYS</text>\n'
    )
    parts.append(
        f'  <text x="{panel_x + 84}" y="155" font-family="{FONT_SANS}" font-size="10" font-weight="600" letter-spacing="0.9" fill="#8B949E">BEST STREAK</text>\n'
    )
    parts.append(
        f'  <text x="{panel_x}" y="175" font-family="{FONT_SANS}" font-size="18" font-weight="700" fill="#E6EDF3">{profile["active_days"]}</text>\n'
    )
    parts.append(
        f'  <text x="{panel_x + 84}" y="175" font-family="{FONT_SANS}" font-size="18" font-weight="700" fill="#E6EDF3">{profile["longest_streak"]}d</text>\n'
    )
    activity = (
        f'{profile["commits"]:,} commits · {profile["prs"]:,} PRs · '
        f'{profile["issues"]:,} issues'
    )
    parts.append(
        f'  <text x="{panel_x}" y="199" font-family="{FONT_SANS}" font-size="10.8" fill="#8B949E">{html.escape(activity)}</text>\n'
    )
    parts.append("</svg>\n")
    return "".join(parts)


def main() -> None:
    if not LOGIN:
        sys.exit("PROFILE_USER is empty")
    profile = fetch_profile(LOGIN)
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "stats.svg").write_text(render_stats(profile), encoding="utf-8")
    (ASSETS / "languages.svg").write_text(render_languages(profile), encoding="utf-8")
    (ASSETS / "heatmap.svg").write_text(render_heatmap(profile), encoding="utf-8")
    print(
        f"Updated {LOGIN}: {profile['total_repos']} public repos, "
        f"{profile['followers']} followers, {profile['originals']} originals, "
        f"{profile['total_contributions']} contributions ({profile['updated']})"
    )


if __name__ == "__main__":
    main()
