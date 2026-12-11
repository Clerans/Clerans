#!/usr/bin/env python3
"""Generate local GitHub profile graphics from the GitHub API."""
from __future__ import annotations

import argparse
import html
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont

API = "https://api.github.com"
GRAPHQL = "https://api.github.com/graphql"
BACKGROUND = (13, 17, 23)
FOREGROUND = (240, 246, 252)
MUTED = (139, 148, 158)
ACCENT = (88, 166, 255)
DIVIDER = (48, 54, 61)
WIDTH, HEIGHT = 1200, 190


def api_headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Clerans-GitHub-Profile-Stats",
        "Authorization": f"Bearer {token}",
    }


def request_json(
    url: str,
    *,
    token: str,
    params: dict[str, Any] | None = None,
) -> tuple[Any, requests.Response]:
    response = requests.get(url, headers=api_headers(token), params=params, timeout=30)
    response.raise_for_status()
    return response.json(), response


def get_profile_repositories(username: str, token: str) -> tuple[int, int, list[dict[str, Any]]]:
    profile, _ = request_json(f"{API}/users/{username}", token=token)
    public_repos = int(profile["public_repos"])

    repos: list[dict[str, Any]] = []
    url: str | None = f"{API}/users/{username}/repos"
    params: dict[str, Any] | None = {"type": "owner", "per_page": 100, "sort": "updated"}
    while url:
        batch, response = request_json(url, token=token, params=params)
        if not isinstance(batch, list):
            raise RuntimeError("GitHub repositories endpoint returned an unexpected response.")
        repos.extend(batch)
        url = response.links.get("next", {}).get("url")
        params = None

    if len(repos) < public_repos:
        raise RuntimeError(
            f"GitHub reported {public_repos} public repositories, but only {len(repos)} were retrieved. "
            "Refusing to publish incomplete repository totals."
        )

    original_repos = [repo for repo in repos if not repo.get("fork", False)]
    stars_earned = sum(int(repo.get("stargazers_count", 0)) for repo in original_repos)
    return public_repos, stars_earned, original_repos


def get_contributions(username: str, token: str) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    try:
        start = now.replace(year=now.year - 1)
    except ValueError:
        start = now.replace(year=now.year - 1, day=28)

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
          }
          totalCommitContributions
          totalPullRequestContributions
        }
      }
    }
    """
    response = requests.post(
        GRAPHQL,
        headers=api_headers(token),
        json={
            "query": query,
            "variables": {
                "login": username,
                "from": start.isoformat().replace("+00:00", "Z"),
                "to": now.isoformat().replace("+00:00", "Z"),
            },
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        messages = "; ".join(error.get("message", "GraphQL error") for error in payload["errors"])
        raise RuntimeError(f"GitHub GraphQL query failed: {messages}")

    user = payload.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user @{username} was not found by the GraphQL API.")
    collection = user["contributionsCollection"]
    calendar = collection["contributionCalendar"]
    return {
        "contributions": int(calendar["totalContributions"]),
        "commits": int(collection["totalCommitContributions"]),
        "pull_requests": int(collection["totalPullRequestContributions"]),
        "generated_at": now,
    }


def get_language_totals(repositories: list[dict[str, Any]], token: str) -> dict[str, int]:
    totals: dict[str, int] = {}
    for repo in repositories:
        languages_url = repo.get("languages_url")
        if not languages_url:
            continue
        language_data, _ = request_json(languages_url, token=token)
        if not isinstance(language_data, dict):
            continue
        for language, byte_count in language_data.items():
            totals[language] = totals.get(language, 0) + int(byte_count)
    return {language: amount for language, amount in totals.items() if amount > 0}


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def make_frame(values: list[int], labels: list[str], subtitles: list[str], progress: float) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    number_font = load_font(44, bold=True)
    label_font = load_font(15, bold=True)
    subtitle_font = load_font(13)
    micro_font = load_font(10, bold=True)

    draw.text((28, 13), "GITHUB PROFILE  /  @CLERANS", font=micro_font, fill=ACCENT)
    draw.text((WIDTH - 28, 13), "LIVE PUBLIC METRICS", font=micro_font, fill=MUTED, anchor="ra")

    cell_width = WIDTH / 5
    for index, (value, label, subtitle) in enumerate(zip(values, labels, subtitles)):
        center_x = int(cell_width * index + cell_width / 2)
        if index:
            x = int(cell_width * index)
            draw.line((x, 41, x, HEIGHT - 22), fill=DIVIDER, width=1)
        draw.text((center_x, 83), f"{value:,}", font=number_font, fill=FOREGROUND, anchor="mm")
        draw.text((center_x, 128), label, font=label_font, fill=FOREGROUND, anchor="mm")
        draw.text((center_x, 151), subtitle, font=subtitle_font, fill=MUTED, anchor="mm")

    bar_left, bar_right = 28, WIDTH - 28
    draw.line((bar_left, HEIGHT - 13, bar_right, HEIGHT - 13), fill=DIVIDER, width=2)
    active_right = bar_left + int((bar_right - bar_left) * max(0.0, min(1.0, progress)))
    if active_right > bar_left:
        draw.line((bar_left, HEIGHT - 13, active_right, HEIGHT - 13), fill=ACCENT, width=2)
    return image


def generate_gif(stats: dict[str, int], output: Path) -> None:
    labels = ["CONTRIBUTIONS", "COMMITS", "PULL REQUESTS", "PUBLIC REPOS", "STARS EARNED"]
    subtitles = ["last 12 months"] * 3 + ["public profile", "original public repos"]
    targets = [stats["contributions"], stats["commits"], stats["pull_requests"], stats["public_repos"], stats["stars"]]

    frames: list[Image.Image] = []
    durations: list[int] = []
    for frame_index in range(26):
        progress = frame_index / 25
        eased = 1 - (1 - progress) ** 3
        current = [round(target * eased) for target in targets]
        frames.append(make_frame(current, labels, subtitles, progress))
        durations.append(65)
    frames.append(make_frame(targets, labels, subtitles, 1.0))
    durations.append(1800)

    output.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(output, format="GIF", save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True, disposal=2)


def generate_languages_card(language_totals: dict[str, int], output: Path) -> None:
    width, height = 1040, 300
    total = sum(language_totals.values())
    top_languages = sorted(language_totals.items(), key=lambda pair: pair[1], reverse=True)[:7]
    palette = ["#58A6FF", "#3FB950", "#D2A8FF", "#F0883E", "#79C0FF", "#F778BA", "#A5D6FF"]
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" rx="12" fill="#0D1117" stroke="#30363D"/>',
        '<text x="24" y="30" fill="#F0F6FC" font-family="Arial,sans-serif" font-size="16" font-weight="700">LANGUAGES ACROSS ORIGINAL PUBLIC REPOSITORIES</text>',
        '<text x="1016" y="30" text-anchor="end" fill="#8B949E" font-family="Arial,sans-serif" font-size="11">BY CODE BYTES</text>',
    ]
    if total == 0 or not top_languages:
        svg.append('<text x="24" y="90" fill="#8B949E" font-family="Arial,sans-serif" font-size="13">No public repository language data was returned.</text>')
    else:
        y = 68
        for index, (language, byte_count) in enumerate(top_languages):
            percent = byte_count / total * 100
            bar_width = 590 * byte_count / max(value for _, value in top_languages)
            color = palette[index % len(palette)]
            safe_language = html.escape(language)
            svg.extend([
                f'<text x="24" y="{y + 13}" fill="#C9D1D9" font-family="Arial,sans-serif" font-size="13">{safe_language}</text>',
                f'<rect x="210" y="{y}" width="590" height="13" rx="6" fill="#21262D"/>',
                f'<rect x="210" y="{y}" width="{bar_width:.1f}" height="13" rx="6" fill="{color}"/>',
                f'<text x="1016" y="{y + 12}" text-anchor="end" fill="#8B949E" font-family="Arial,sans-serif" font-size="12">{percent:.1f}%</text>',
            ])
            y += 31
    svg.append('<text x="24" y="280" fill="#8B949E" font-family="Arial,sans-serif" font-size="10">Calculated from GitHub language byte counts; forks excluded.</text>')
    svg.append("</svg>")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(svg), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", default=os.getenv("GITHUB_USERNAME", "Clerans"))
    parser.add_argument("--assets-dir", default="assets")
    args = parser.parse_args()
    token = os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")
    if not token:
        print("ERROR: Set GH_TOKEN or GITHUB_TOKEN to a GitHub token with public profile read access.", file=sys.stderr)
        return 2

    assets = Path(args.assets_dir)
    try:
        contribution_data = get_contributions(args.username, token)
        public_repos, stars, _original_repos = get_profile_repositories(args.username, token)
        stats = {
            "contributions": contribution_data["contributions"],
            "commits": contribution_data["commits"],
            "pull_requests": contribution_data["pull_requests"],
            "public_repos": public_repos,
            "stars": stars,
        }
        generate_gif(stats, assets / "github-stats.gif")
        print(f"Generated local GitHub profile assets for @{args.username}: {stats}")
        return 0
    except (requests.RequestException, KeyError, TypeError, ValueError, RuntimeError) as exc:
        print(f"ERROR: Could not generate verified GitHub profile statistics: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
