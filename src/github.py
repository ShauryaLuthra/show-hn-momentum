"""Step 3: download the GitHub data for each project.

One request at a time (GitHub asks clients not to fire many at once), and every
project's answers are saved, so a re-run never asks twice.

We save only the fields we use. That keeps the files small and keeps people's
names and email addresses out of them.
"""
import base64
import hashlib
import os
import time
from datetime import datetime, timezone

import requests

from src import cache, normalize

API = "https://api.github.com"
MAX_PAGES = 5  # at most 500 commits / issues / contributors per project, then "500+"
README_CHARS = 3000


# ---------- talking to GitHub politely ----------

def make_session():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("Put GITHUB_TOKEN in the .env file (see .env.example).")
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}",
                            "Accept": "application/vnd.github+json",
                            "User-Agent": "show-hn-momentum"})
    return session


def seconds_until_reset(response):
    reset_time = int(response.headers.get("X-RateLimit-Reset", time.time() + 60))
    return max(reset_time - time.time(), 0) + 1


def seconds_to_wait(response):
    """If GitHub refused because we asked too much, how long to wait (else 0)."""
    if response.status_code not in (403, 429):
        return 0
    if "Retry-After" in response.headers:
        return int(response.headers["Retry-After"])
    if response.headers.get("X-RateLimit-Remaining") == "0":
        return seconds_until_reset(response)
    if "rate limit" in response.text.lower():
        return 60
    return 0  # a real "not allowed", not a speed limit


def get(session, url, params=None):
    """One request. Waits when GitHub says so, retries if something breaks."""
    for attempt in range(1, 6):
        try:
            response = session.get(url, params=params, timeout=30)
        except requests.RequestException:
            time.sleep(2 * attempt)
            continue
        wait = seconds_to_wait(response)
        if wait:
            print(f"    GitHub says slow down: waiting {wait:.0f} seconds")
            time.sleep(wait)
        elif response.status_code >= 500 or response.status_code == 202:
            time.sleep(2 * attempt)  # GitHub's side is busy: try again
        else:
            if response.headers.get("X-RateLimit-Remaining") == "0":
                wait = seconds_until_reset(response)
                print(f"    hourly limit used up: waiting {wait:.0f} seconds")
                time.sleep(wait)
            return response
    raise RuntimeError(f"GitHub kept failing for {url}")


def get_list(session, url, params=None):
    """All pages of a list. Returns (items, True if we stopped early)."""
    items = []
    for _ in range(MAX_PAGES):
        response = get(session, url, params)
        if response.status_code in (204, 404, 409, 410):  # nothing there, or empty project
            return items, False
        if response.status_code == 403 and "too large" in response.text:
            return items, True
        response.raise_for_status()
        items += response.json()
        url = response.links.get("next", {}).get("url")  # GitHub gives the next page's address
        params = None
        if not url:
            return items, False
    return items, True


# ---------- keeping only what we need ----------

def fingerprint(text):
    """Stands in for an email address: same person, same code, address not stored."""
    return "anon-" + hashlib.sha256(text.lower().encode()).hexdigest()[:10]


def trim_info(info):
    keep = ["full_name", "stargazers_count", "forks_count", "subscribers_count",
            "open_issues_count", "created_at", "pushed_at", "topics", "description",
            "language", "archived", "fork"]
    trimmed = {key: info.get(key) for key in keep}
    trimmed["owner"] = info["owner"]["login"]
    trimmed["owner_type"] = info["owner"]["type"]  # "User" or "Organization"
    return trimmed


def trim_commit(commit):
    account = commit.get("author") or {}  # empty if the email has no GitHub account
    written_by = commit["commit"]["author"] or {}
    return {
        "who": account.get("login") or fingerprint(written_by.get("email") or "?"),
        "type": account.get("type") or "Unknown",
        "date": commit["commit"]["committer"]["date"],
    }


def trim_contributor(person):
    return {
        "who": person.get("login") or fingerprint(person.get("email") or person.get("name") or "?"),
        "type": person.get("type"),
        "contributions": person.get("contributions"),
    }


def trim_issue(issue):
    user = issue.get("user") or {}
    return {
        "who": user.get("login"),
        "type": user.get("type"),
        "association": issue.get("author_association"),  # OWNER, MEMBER, NONE, ...
        "created_at": issue["created_at"],
        "is_pr": "pull_request" in issue,  # GitHub lists pull requests among issues
    }


# ---------- one project ----------

def fetch_repo(session, repo, launch_time):
    """Everything we need about one project."""
    response = get(session, f"{API}/repos/{repo}")  # a renamed project is followed
    if response.status_code in (403, 404, 451):
        return {"status": "unavailable", "note": f"GitHub answered {response.status_code}"}
    response.raise_for_status()
    info = trim_info(response.json())
    base = f"{API}/repos/{info['full_name']}"
    since = datetime.fromtimestamp(launch_time, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Stars per day, newest 30 weeks (more than enough to cover the launch).
    stars = get(session, f"{base}/stargazers/history", {"per_page": 30})
    star_weeks = [{"week": w["week"], "days": w["days"]} for w in stars.json()] \
        if stars.status_code == 200 else None

    # "until" matters for very busy projects: without it, the 500-commit cap would be
    # filled by the newest commits and miss the ones right after launch.
    until = datetime.fromtimestamp(launch_time + 17 * 86400, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    commits, commits_capped = get_list(session, f"{base}/commits",
                                       {"since": since, "until": until, "per_page": 100})
    people, people_capped = get_list(session, f"{base}/contributors", {"per_page": 100, "anon": 1})
    # GitHub lists newest first, so past 500 the oldest are missed (marked as capped).
    issues, issues_capped = get_list(session, f"{base}/issues",
                                     {"state": "all", "since": since, "per_page": 100})

    readme_response = get(session, f"{base}/readme")
    readme = ""
    if readme_response.status_code == 200:
        raw = base64.b64decode(readme_response.json().get("content", ""))
        readme = raw.decode("utf-8", errors="replace")[:README_CHARS]

    return {
        "status": "ok",
        "info": info,
        "star_weeks": star_weeks,
        "commits": [trim_commit(c) for c in commits],
        "commits_capped": commits_capped,
        "contributors": [trim_contributor(p) for p in people],
        "contributors_capped": people_capped,
        "issues": [trim_issue(i) for i in issues],
        "issues_capped": issues_capped,
        "readme": readme,
    }


def fetch_all(rows, refresh=False):
    """Download (or read the saved copy of) every project. Returns {repo: record}."""
    records = {}
    session = None
    for number, row in enumerate(rows, start=1):
        name = "github/" + row["repo"].replace("/", "__")
        record = None if refresh else cache.load(name)
        if record is None:
            session = session or make_session()  # only needed if we must download
            record = cache.save(name, fetch_repo(session, row["repo"], row["launch_time"]))
        records[row["repo"]] = record
        if number % 25 == 0 or number == len(rows):
            print(f"    {number}/{len(rows)} projects ready", flush=True)
    return records


def apply_results(rows, records):
    """Use what GitHub told us: drop mentioned-only, follow renames, merge repeats.

    Returns (projects to assess, rows describing what happened).
    """
    projects, notes = {}, []
    for row in rows:
        data = records[row["repo"]]["data"]
        row = dict(row, status=data["status"])
        if data["status"] == "ok":
            new_name = data["info"]["full_name"].lower()
            if normalize.is_only_mentioned(row, data["info"]["created_at"]):
                notes.append({"repo": row["repo"], "what": "removed",
                              "detail": "only mentioned in the post: old project, no link to the poster"})
                continue
            if new_name != row["repo"]:
                notes.append({"repo": row["repo"], "what": "renamed", "detail": f"now {new_name}"})
            row["data_name"] = row["repo"]  # where its saved data lives
            row["repo"] = new_name
        else:
            row["data_name"] = row["repo"]
            notes.append({"repo": row["repo"], "what": "unavailable", "detail": data["note"]})

        if row["repo"] in projects:
            notes.append({"repo": row["repo"], "what": "merged", "detail": "same project under two names"})
            projects[row["repo"]] = normalize.combine_rows(projects[row["repo"]], row)
        else:
            projects[row["repo"]] = row
    return list(projects.values()), notes
