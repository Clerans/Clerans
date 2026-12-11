#!/usr/bin/env python3
"""Generate local GitHub profile graphics from the GitHub API."""
from __future__ import annotations

import argparse
import html
import os
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
from PIL import Image, ImageDraw, ImageFont

API = "https://api.github.com"
GRAPHQL = "https://api.github.com/graphql"
DEFAULT_TIMEZONE = "Asia/Colombo"
BACKGROUND = (13, 17, 23)
FOREGROUND = (240, 246, 252)
MUTED = (139, 148, 158)
ACCENT = (88, 166, 255)
DIVIDER = (48, 54, 61)
WIDTH, HEIGHT = 1200, 190
STREAK_WIDTH, STREAK_HEIGHT = 1200, 152


def resolve_timezone(tz_name: str | None = None) -> ZoneInfo:
    """Resolve and validate the configured IANA timezone."""
    name = (tz_name or os.getenv("STREAK_TIMEZONE") or os.getenv("GITHUB_TIMEZONE") or DEFAULT_TIMEZONE).strip()
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unsupported timezone '{name}'. Set STREAK_TIMEZONE to a valid IANA timezone.") from exc


def resolve_token() -> str:
    """Return the GitHub API token from environment variables or raise a clear error."""
    token = (os.getenv("GH_STATS_TOKEN") or os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    if not token:
        raise PermissionError(
            "Missing GitHub API authentication token. Set GH_STATS_TOKEN (GitHub Actions secret) "
            "with read access to retrieve public contribution data."
        )
    return token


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


def graphql_request(query: str, variables: dict[str, Any], token: str) -> dict[str, Any]:
    """Execute a GitHub GraphQL query and validate its payload."""
    response = requests.post(
        GRAPHQL,
        headers=api_headers(token),
        json={"query": query, "variables": variables},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        messages = "; ".join(error.get("message", "GraphQL error") for error in payload["errors"])
        raise RuntimeError(f"GitHub GraphQL query failed: {messages}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("GitHub GraphQL API returned an empty data payload.")
    return data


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
    data = graphql_request(
        query,
        {
            "login": username,
            "from": start.isoformat().replace("+00:00", "Z"),
            "to": now.isoformat().replace("+00:00", "Z"),
        },
        token,
    )
    user = data.get("user")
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


def flatten_calendar_days(
    weeks: list[dict[str, Any]],
    *,
    max_date: date | None = None,
) -> dict[date, int]:
    """Flatten GraphQL calendar weeks into deduplicated date -> contributionCount."""
    counts_by_date: dict[date, int] = {}
    for week in weeks:
        for day in week.get("contributionDays", []):
            day_date = date.fromisoformat(day["date"])
            if max_date is not None and day_date > max_date:
                continue
            count = int(day["contributionCount"])
            counts_by_date[day_date] = max(counts_by_date.get(day_date, 0), count)
    return counts_by_date


def get_contribution_history(
    username: str,
    token: str,
    tz: ZoneInfo,
    *,
    now: datetime | None = None,
) -> tuple[dict[date, int], date]:
    """Fetch complete contribution calendar history across all account years."""
    now_local = (now or datetime.now(timezone.utc)).astimezone(tz)
    today_local = now_local.date()

    years_query = """
    query($login: String!) {
      user(login: $login) {
        createdAt
        contributionsCollection {
          contributionYears
        }
      }
    }
    """
    meta_data = graphql_request(years_query, {"login": username}, token)
    user = meta_data.get("user")
    if not user:
        raise RuntimeError(f"GitHub user @{username} was not found by the GraphQL API.")

    created_at_local = datetime.fromisoformat(user["createdAt"].replace("Z", "+00:00")).astimezone(tz)
    years = [int(y) for y in user["contributionsCollection"].get("contributionYears", [])]
    start_year = min([created_at_local.year, *years]) if years else created_at_local.year

    calendar_query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """

    counts_by_date: dict[date, int] = {}
    for year in range(start_year, today_local.year + 1):
        range_start = datetime(year, 1, 1, 0, 0, 0, tzinfo=tz)
        if year == created_at_local.year and created_at_local.date() > range_start.date():
            range_start = created_at_local.replace(hour=0, minute=0, second=0, microsecond=0)
        range_end = (
            now_local.replace(microsecond=0)
            if year == today_local.year
            else datetime(year, 12, 31, 23, 59, 59, tzinfo=tz)
        )
        if range_start > range_end:
            continue

        year_data = graphql_request(
            calendar_query,
            {
                "login": username,
                "from": range_start.isoformat(),
                "to": range_end.isoformat(),
            },
            token,
        )
        year_user = year_data.get("user")
        if not year_user:
            raise RuntimeError(f"GitHub user @{username} disappeared during history retrieval.")
        weeks = year_user["contributionsCollection"]["contributionCalendar"]["weeks"]
        year_counts = flatten_calendar_days(weeks, max_date=today_local)
        for day_date, count in year_counts.items():
            counts_by_date[day_date] = max(counts_by_date.get(day_date, 0), count)

    return counts_by_date, today_local


def calculate_streaks(counts_by_date: dict[date, int], today: date) -> dict[str, Any]:
    """Compute current streak, longest streak, last contribution date, and active day count."""
    active_dates = sorted(day for day, count in counts_by_date.items() if count > 0 and day <= today)
    total_contribution_days = len(active_dates)
    last_contribution_date = active_dates[-1] if active_dates else None

    if counts_by_date.get(today, 0) > 0:
        cursor: date | None = today
    elif counts_by_date.get(today - timedelta(days=1), 0) > 0:
        cursor = today - timedelta(days=1)
    else:
        cursor = None

    current_streak = 0
    current_end = cursor
    current_start: date | None = None
    while cursor is not None and counts_by_date.get(cursor, 0) > 0:
        current_streak += 1
        current_start = cursor
        cursor -= timedelta(days=1)
    if current_streak == 0:
        current_start = None
        current_end = None

    longest_streak = 0
    longest_start: date | None = None
    longest_end: date | None = None
    run = 0
    run_start: date | None = None
    prev_day: date | None = None
    for active_day in active_dates:
        if prev_day is not None and (active_day - prev_day).days == 1:
            run += 1
        else:
            run = 1
            run_start = active_day
        if run > longest_streak:
            longest_streak = run
            longest_start = run_start
            longest_end = active_day
        prev_day = active_day

    return {
        "current_streak": current_streak,
        "current_start": current_start,
        "current_end": current_end,
        "longest_streak": longest_streak,
        "longest_start": longest_start,
        "longest_end": longest_end,
        "last_contribution_date": last_contribution_date,
        "total_contribution_days": total_contribution_days,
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


def format_days(count: int) -> str:
    return f"{count:,} {'day' if count == 1 else 'days'}"


def format_date_long(value: date | None) -> str:
    if value is None:
        return "No contributions yet"
    return f"{value:%B} {value.day}, {value.year}"


def format_date_range(start: date | None, end: date | None) -> str:
    if start is None or end is None:
        return "No active streak"
    if start == end:
        return f"{start:%b} {start.day}, {start.year}"
    if start.year == end.year:
        if start.month == end.month:
            return f"{start:%b} {start.day} - {end.day}, {end.year}"
        return f"{start:%b} {start.day} - {end:%b} {end.day}, {end.year}"
    return f"{start:%b} {start.day}, {start.year} - {end:%b} {end.day}, {end.year}"


def format_recency(last_date: date | None, today: date) -> tuple[str, str]:
    if last_date is None:
        return "No recorded activity", "#8B949E"
    delta = (today - last_date).days
    if delta == 0:
        return "Active today", "#3FB950"
    if delta == 1:
        return "Yesterday", "#8B949E"
    return f"{delta:,} days ago", "#8B949E"


def generate_streak_card(streak: dict[str, Any], today: date, output: Path) -> None:
    """Render a minimal dark-themed SVG card for contribution streak statistics."""
    current = int(streak["current_streak"])
    longest = int(streak["longest_streak"])
    total_days = int(streak["total_contribution_days"])
    last_date: date | None = streak["last_contribution_date"]

    current_value = format_days(current)
    longest_value = format_days(longest)
    last_value = format_date_long(last_date)

    current_sub = format_date_range(streak["current_start"], streak["current_end"])
    longest_sub = (
        format_date_range(streak["longest_start"], streak["longest_end"])
        if longest > 0
        else "No contributions yet"
    )
    last_sub, last_sub_color = format_recency(last_date, today)
    active_days_label = f"{total_days:,} ACTIVE {'DAY' if total_days == 1 else 'DAYS'}"

    font_stack = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif"
    desc_text = html.escape(
        f"Current contribution streak: {current_value}. "
        f"Longest contribution streak: {longest_value}. "
        f"Last contribution: {last_value}."
    )
    active_badge_x = STREAK_WIDTH - 28
    estimated_badge_width = len(active_days_label) * 7.4 + max(0, len(active_days_label) - 1) * 1.1
    dot_x = active_badge_x - estimated_badge_width - 10

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{STREAK_WIDTH}" height="{STREAK_HEIGHT}" viewBox="0 0 {STREAK_WIDTH} {STREAK_HEIGHT}" role="img" aria-labelledby="streak-title streak-desc">',
        '<title id="streak-title">GitHub Contribution Streak</title>',
        f'<desc id="streak-desc">{desc_text}</desc>',
        f'<rect x="0.5" y="0.5" width="{STREAK_WIDTH - 1}" height="{STREAK_HEIGHT - 1}" rx="12" fill="#0D1117" stroke="#30363D"/>',
        f'<text x="28" y="25" fill="#58A6FF" font-family="{font_stack}" font-size="10.5" font-weight="700" letter-spacing="1.4">CONTRIBUTION STREAK</text>',
        f'<circle cx="{dot_x:.1f}" cy="21" r="3.5" fill="#3FB950"/>',
        f'<text x="{active_badge_x}" y="25" text-anchor="end" fill="#3FB950" font-family="{font_stack}" font-size="10.5" font-weight="700" letter-spacing="1.1">{html.escape(active_days_label)}</text>',
        '<line x1="400" y1="40" x2="400" y2="138" stroke="#30363D" stroke-width="1"/>',
        '<line x1="800" y1="40" x2="800" y2="138" stroke="#30363D" stroke-width="1"/>',
        # Column 1: Current Streak (subtle orange flame)
        '<g transform="translate(191, 41)">',
        '<path d="M9.5 1.2C9.5 1.2 14.5 5.4 14.5 10.2C14.5 13.5 12.1 16 8.8 16C5.6 16 3.5 13.7 3.5 10.6C3.5 8.1 5 6 5.9 5.1C5.9 5.1 5.7 7.1 6.9 7.8C6.7 5.2 8.2 2.7 9.5 1.2Z" fill="#F0883E"/>',
        '<path d="M9.1 8.1C9.1 8.1 11.4 9.9 11.4 12.1C11.4 13.7 10.2 14.9 8.8 14.9C7.3 14.9 6.3 13.8 6.3 12.3C6.3 11 7.1 9.8 7.7 9.3C7.7 9.3 7.6 10.4 8.3 10.8C8.2 9.7 8.6 8.8 9.1 8.1Z" fill="#FFA657"/>',
        '</g>',
        f'<text x="200" y="90" text-anchor="middle" fill="#F0F6FC" font-family="{font_stack}" font-size="28" font-weight="700">{html.escape(current_value)}</text>',
        f'<text x="200" y="114" text-anchor="middle" fill="#F0F6FC" font-family="{font_stack}" font-size="12" font-weight="700" letter-spacing="1.2">CURRENT STREAK</text>',
        f'<text x="200" y="133" text-anchor="middle" fill="#8B949E" font-family="{font_stack}" font-size="11.5">{html.escape(current_sub)}</text>',
        # Column 2: Longest Streak (blue trophy)
        '<g transform="translate(591, 41)" fill="none" stroke="#58A6FF" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">',
        '<path d="M5 2.5H13V6.5C13 8.9 11.2 10.7 9 10.7C6.8 10.7 5 8.9 5 6.5V2.5Z" fill="#58A6FF" fill-opacity="0.16"/>',
        '<path d="M5 4H2.7C2.1 4 1.8 4.4 1.8 5C1.8 6.6 2.9 7.8 4.8 8"/>',
        '<path d="M13 4H15.3C15.9 4 16.2 4.4 16.2 5C16.2 6.6 15.1 7.8 13.2 8"/>',
        '<path d="M9 10.7V13.8M6.2 15.5H11.8"/>',
        '</g>',
        f'<text x="600" y="90" text-anchor="middle" fill="#58A6FF" font-family="{font_stack}" font-size="28" font-weight="700">{html.escape(longest_value)}</text>',
        f'<text x="600" y="114" text-anchor="middle" fill="#F0F6FC" font-family="{font_stack}" font-size="12" font-weight="700" letter-spacing="1.2">LONGEST STREAK</text>',
        f'<text x="600" y="133" text-anchor="middle" fill="#8B949E" font-family="{font_stack}" font-size="11.5">{html.escape(longest_sub)}</text>',
        # Column 3: Last Contribution (green calendar)
        '<g transform="translate(991, 41)" fill="none" stroke="#3FB950" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">',
        '<rect x="2" y="3.5" width="14" height="12" rx="2" fill="#3FB950" fill-opacity="0.14"/>',
        '<path d="M2 7.5H16M5.8 1.8V4.5M12.2 1.8V4.5"/>',
        '<path d="M6.4 11.4L8.2 13.1L11.8 9.6"/>',
        '</g>',
        f'<text x="1000" y="90" text-anchor="middle" fill="#F0F6FC" font-family="{font_stack}" font-size="25" font-weight="700">{html.escape(last_value)}</text>',
        f'<text x="1000" y="114" text-anchor="middle" fill="#F0F6FC" font-family="{font_stack}" font-size="12" font-weight="700" letter-spacing="1.2">LAST CONTRIBUTION</text>',
        f'<text x="1000" y="133" text-anchor="middle" fill="{last_sub_color}" font-family="{font_stack}" font-size="11.5">{html.escape(last_sub)}</text>',
        "</svg>",
    ]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(svg), encoding="utf-8")


def validate_svg(svg_path: Path) -> None:
    """Parse and verify structural integrity of a generated SVG file."""
    if not svg_path.exists() or svg_path.stat().st_size == 0:
        raise RuntimeError(f"Generated SVG does not exist or is empty: {svg_path}")
    raw = svg_path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    if not root.tag.endswith("svg"):
        raise RuntimeError(f"Expected <svg> root element in {svg_path}, got {root.tag}")
    for required_attr in ("viewBox", "width", "height"):
        if not root.attrib.get(required_attr):
            raise RuntimeError(f"SVG {svg_path} is missing required attribute '{required_attr}'")
    for forbidden in ("GH_STATS_TOKEN", "GITHUB_TOKEN", "Bearer ", "ghp_", "github_pat_"):
        if forbidden in raw:
            raise RuntimeError(f"Sensitive marker '{forbidden}' unexpectedly present in {svg_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", default=os.getenv("GITHUB_USERNAME", "Clerans"))
    parser.add_argument("--assets-dir", default="assets")
    parser.add_argument("--timezone", default=None)
    args = parser.parse_args()

    try:
        token = resolve_token()
        tz = resolve_timezone(args.timezone)
    except (PermissionError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    assets = Path(args.assets_dir)
    try:
        contribution_data = get_contributions(args.username, token)
        public_repos, stars, _original_repos = get_profile_repositories(args.username, token)
        counts_by_date, today_local = get_contribution_history(args.username, token, tz)
        streak = calculate_streaks(counts_by_date, today_local)
        stats = {
            "contributions": contribution_data["contributions"],
            "commits": contribution_data["commits"],
            "pull_requests": contribution_data["pull_requests"],
            "public_repos": public_repos,
            "stars": stars,
        }
        generate_gif(stats, assets / "github-stats.gif")
        streak_svg_path = assets / "contribution-streak.svg"
        generate_streak_card(streak, today_local, streak_svg_path)
        validate_svg(streak_svg_path)
        print(
            f"Generated local GitHub profile assets for @{args.username}: "
            f"stats={stats}, streak={{current={streak['current_streak']}, "
            f"longest={streak['longest_streak']}, "
            f"last={streak['last_contribution_date']}, "
            f"active_days={streak['total_contribution_days']}}}"
        )
        return 0
    except (requests.RequestException, KeyError, TypeError, ValueError, RuntimeError, ET.ParseError) as exc:
        print(f"ERROR: Could not generate verified GitHub profile statistics: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
