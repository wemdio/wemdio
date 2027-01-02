#!/usr/bin/env python3
"""Update the Open Source Contributions table in README.md using the GitHub API."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

START_MARKER = "<!-- OSS-CONTRIBUTIONS:START -->"
END_MARKER = "<!-- OSS-CONTRIBUTIONS:END -->"
MAX_DISPLAY_PRS = 6
MAX_SEARCH_PAGES = 10


def _github_get(url: str, token: str) -> object:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "wemdio-profile-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _format_stars(count: int) -> str:
    if count >= 1000:
        value = f"{count / 1000:.1f}"
        if value.endswith(".0"):
            value = value[:-2]
        return f"{value}k"
    return str(count)


def _fetch_merged_external_prs(user: str, token: str) -> dict[str, list[int]]:
    query = f"is:pr is:merged author:{user} -user:{user} is:public"
    encoded = urllib.parse.quote(query)
    grouped: dict[str, set[int]] = {}
    for page in range(1, MAX_SEARCH_PAGES + 1):
        url = (
            f"https://api.github.com/search/issues?q={encoded}"
            f"&sort=updated&order=desc&per_page=100&page={page}"
        )
        data = _github_get(url, token)
        if not isinstance(data, dict):
            break
        items = data.get("items") or []
        for item in items:
            repo_url = str(item.get("repository_url") or "")
            if "/repos/" not in repo_url:
                continue
            full_name = repo_url.split("/repos/", 1)[1].strip("/")
            if "/" not in full_name:
                continue
            owner = full_name.split("/", 1)[0]
            if owner.lower() == user.lower():
                continue
            number = item.get("number")
            if isinstance(number, int):
                grouped.setdefault(full_name, set()).add(number)
        total = int(data.get("total_count") or 0)
        if not items or page * 100 >= total:
            break
    return {repo: sorted(nums, reverse=True) for repo, nums in grouped.items()}


def _fetch_commit_count(full_name: str, default_branch: str, user: str, token: str) -> int:
    total = 0
    branch = urllib.parse.quote(default_branch, safe="")
    author = urllib.parse.quote(user, safe="")
    for page in range(1, MAX_SEARCH_PAGES + 1):
        url = (
            f"https://api.github.com/repos/{full_name}/commits"
            f"?author={author}&sha={branch}&per_page=100&page={page}"
        )
        try:
            items = _github_get(url, token)
        except urllib.error.HTTPError:
            return total
        if not isinstance(items, list):
            break
        total += len(items)
        if len(items) < 100:
            break
    return total


def build_table(user: str, token: str) -> str:
    prs_by_repo = _fetch_merged_external_prs(user, token)
    rows: list[tuple[int, str, str]] = []
    for full_name, pr_numbers in prs_by_repo.items():
        try:
            repo_meta = _github_get(f"https://api.github.com/repos/{full_name}", token)
        except urllib.error.HTTPError:
            continue
        if not isinstance(repo_meta, dict) or repo_meta.get("private"):
            continue
        stars = int(repo_meta.get("stargazers_count") or 0)
        default_branch = str(repo_meta.get("default_branch") or "main")
        commit_count = _fetch_commit_count(full_name, default_branch, user, token)
        if commit_count <= 0:
            commit_count = len(pr_numbers)

        repo_link = f"[{full_name}](https://github.com/{full_name})"
        commits_url = (
            f"https://github.com/{full_name}/commits/{urllib.parse.quote(default_branch, safe='')}/"
            f"?author={urllib.parse.quote(user, safe='')}"
        )
        commits_link = f"[{commit_count}]({commits_url})"

        shown = pr_numbers[:MAX_DISPLAY_PRS]
        pr_links = ", ".join(
            f"[#{num}](https://github.com/{full_name}/pull/{num})" for num in shown
        )
        remaining = len(pr_numbers) - len(shown)
        if remaining > 0:
            more_url = (
                f"https://github.com/{full_name}/pulls"
                f"?q=is%3Apr+author%3A{urllib.parse.quote(user, safe='')}+is%3Amerged"
            )
            pr_links += f", [+{remaining} more]({more_url})"

        row = f"| {repo_link} | {_format_stars(stars)} | {commits_link} | {pr_links} |"
        rows.append((stars, full_name.lower(), row))

    rows.sort(key=lambda item: (-item[0], item[1]))
    lines = [
        "| Repository | Stars | Commits | Merged PRs |",
        "|---|---:|---:|---|",
        *[row for _, _, row in rows],
    ]
    return "\n".join(lines)


def update_readme(readme_path: Path, table: str) -> bool:
    original = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"{re.escape(START_MARKER)}[\s\S]*?{re.escape(END_MARKER)}"
    )
    replacement = f"{START_MARKER}\n{table}\n{END_MARKER}"
    if not pattern.search(original):
        raise SystemExit(f"Markers not found in {readme_path}")
    updated = pattern.sub(replacement, original, count=1)
    if updated == original:
        return False
    readme_path.write_text(updated, encoding="utf-8")
    return True


def main() -> None:
    user = os.getenv("GITHUB_USER", "wemdio").strip() or "wemdio"
    token = os.getenv("GITHUB_TOKEN", "").strip()
    readme_path = Path("README.md")
    table = build_table(user, token)
    changed = update_readme(readme_path, table)
    print("README.md updated" if changed else "README.md already up to date")


if __name__ == "__main__":
    main()
