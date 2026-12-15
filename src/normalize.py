"""Step 2: find the GitHub links, clean them, and merge duplicates.

All plain code, no AI: this must be exact and give the same answer every time.
"""
import csv
import html
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# github.com/<this>/... is one of GitHub's own pages, not somebody's username.
GITHUB_OWN_PAGES = {"about", "apps", "collections", "explore", "features", "marketplace",
                    "orgs", "search", "settings", "sponsors", "topics", "trending", "users"}

VALID_NAME = re.compile(r"[a-z0-9_.-]+")  # characters allowed in an owner or repo name

# A clickable link in the post text. We keep the real address (href) and throw away
# the visible words, because Hacker News shortens long links with "..."
HTML_LINK = re.compile(r'<a\s[^>]*?href="([^"]*)"[^>]*>.*?</a>', re.IGNORECASE | re.DOTALL)

# Any GitHub address inside plain text.
GITHUB_ADDRESS = re.compile(
    r"(?<![\w.@-])(?:https?://)?(?:[\w-]+\.)*(?:github\.com|github\.io)(?![\w-])(?:/[^\s<>\"']*)?",
    re.IGNORECASE)


def split_link(link):
    """Cut a link into (site, path parts). "?..." and "#..." are dropped."""
    link = link.strip().rstrip(".,;:!?)]}*'\"")  # punctuation left over from a sentence
    if "//" not in link:
        link = "https://" + link
    address = urlsplit(link)
    site = (address.hostname or "").removeprefix("www.")
    parts = [part for part in address.path.split("/") if part]
    return site, parts


def is_github_link(link):
    site, _ = split_link(link)
    return site in ("github.com", "github.io") or site.endswith((".github.com", ".github.io"))


def clean_link(link):
    """Return ("owner/repo", None) for a project, or (None, "why not")."""
    site, parts = split_link(link)
    if site == "gist.github.com":
        return None, "code snippet (gist)"
    if site.endswith("github.io"):
        return None, "website on github.io"
    if site != "github.com":
        return None, "another GitHub address, not a project"
    if not parts:
        return None, "GitHub home page"
    if parts[0].lower() in GITHUB_OWN_PAGES:
        return None, "GitHub's own page"
    if len(parts) == 1:
        return None, "profile only"

    owner = parts[0].lower()
    name = parts[1].lower().removesuffix(".git")
    if not VALID_NAME.fullmatch(owner) or not VALID_NAME.fullmatch(name):
        return None, "not a valid project name"
    return f"{owner}/{name}", None


def links_in_text(story_text):
    """Every GitHub address written in a post's text (each one once)."""
    text = html.unescape(story_text or "")     # "&#x2F;" becomes "/"
    text = HTML_LINK.sub(r" \1 ", text)        # keep only the real address of each link
    return list(dict.fromkeys(GITHUB_ADDRESS.findall(text)))


def squash(text):
    """For comparing names: "My-Tool.dev" -> "mytooldev"."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def pick_from_text(links, author, about_the_post=""):
    """Decide which project in the post text is the poster's own.

    Returns (repo or None, list of (link, why it was left out)).
    """
    left_out = []
    candidates = {}  # repo -> the first link that pointed to it
    for link in links:
        repo, reason = clean_link(link)
        if reason:
            left_out.append((link, reason))
            continue
        is_authors = repo.split("/")[0] == (author or "").lower()
        _, parts = split_link(link)
        points_at_discussion = len(parts) > 2 and parts[2] in ("pull", "issues")
        if points_at_discussion and not is_authors:
            left_out.append((link, "pull request or issue in someone else's project"))
            continue
        candidates.setdefault(repo, link)

    owned = [repo for repo in candidates if repo.split("/")[0] == (author or "").lower()]
    owners = {repo.split("/")[0] for repo in candidates}
    if owned:                      # rule 1: the owner's name matches the poster
        pool = owned
    elif len(owners) == 1:         # rule 2: every project link has the same owner
        pool = list(candidates)
    else:                          # several owners and no match: do not guess
        pool = []
    # Of the poster's projects, take the one named in the title or web address;
    # if none is, the first one mentioned.
    named = [repo for repo in pool
             if len(squash(repo.split("/")[1])) >= 3
             and squash(repo.split("/")[1]) in squash(about_the_post)]
    chosen = (named or pool or [None])[0]

    for repo, link in candidates.items():
        if repo != chosen:
            why = ("another project mentioned in the text" if chosen
                   else "several projects in the text, none owned by the poster")
            left_out.append((link, why))
    return chosen, left_out


def find_repo(post):
    """Find the project one post is about.

    Returns (repo or None, "link" or "text", list of (link, why left out)).
    """
    left_out = []
    url = post.get("url") or ""
    if url and is_github_link(url):
        repo, reason = clean_link(url)
        if repo:
            return repo, "link", []     # the post's own link wins
        left_out.append((url, reason))

    about = f"{post.get('title')} {url}"
    repo, more_left_out = pick_from_text(links_in_text(post.get("story_text")), post.get("author"), about)
    return repo, ("text" if repo else None), left_out + more_left_out


def merge(found):
    """One row per project. found = list of (repo, source, post)."""
    groups = {}
    for repo, source, post in found:
        groups.setdefault(repo, []).append((source, post))

    repos = []
    for repo, entries in groups.items():
        entries.sort(key=lambda entry: entry[1]["created_at_i"])  # earliest first
        source, launch = entries[0]
        launched = datetime.fromtimestamp(launch["created_at_i"], tz=timezone.utc)
        repos.append({
            "repo": repo,
            "launch_time_utc": launched.strftime("%Y-%m-%d %H:%M"),
            "launch_time": launch["created_at_i"],
            "launch_post_id": launch["objectID"],
            "title": launch["title"],
            "url": launch.get("url") or "",
            "author": launch["author"],
            "found_in": source,
            "posts": len(entries),
            "all_post_ids": " ".join(post["objectID"] for _, post in entries),
            # "best single post", so that posting many times cannot inflate the number
            "points": max(post["points"] or 0 for _, post in entries),
            "comments": max(post["num_comments"] or 0 for _, post in entries),
            "total_points": sum(post["points"] or 0 for _, post in entries),
            "total_comments": sum(post["num_comments"] or 0 for _, post in entries),
        })
    repos.sort(key=lambda row: (row["launch_time"], row["repo"]))
    return repos


def combine_rows(first, second):
    """Two rows that turned out to be the same project (it had been renamed)."""
    early, late = sorted([first, second], key=lambda row: row["launch_time"])
    both = dict(early)
    both["posts"] = early["posts"] + late["posts"]
    both["all_post_ids"] = early["all_post_ids"] + " " + late["all_post_ids"]
    for field in ("points", "comments"):
        both[field] = max(early[field], late[field])
        both["total_" + field] = early["total_" + field] + late["total_" + field]
    return both


def is_only_mentioned(row, created_at):
    """True if a project taken from post TEXT is probably not what the poster launched.

    Both must hold: nothing connects its name to the poster, AND it is more than a
    year older than the post. New projects are never dropped by this rule.
    """
    owner, name = row["repo"].split("/")
    if row["found_in"] != "text" or owner == (row["author"] or "").lower():
        return False

    about_the_post = squash(row["title"]) + " " + squash(row["url"])
    words = [owner, name] + re.split(r"[-_.]", name)
    if any(len(squash(word)) >= 4 and squash(word) in about_the_post for word in words):
        return False

    created = datetime.fromisoformat(created_at.replace("Z", "+00:00")).timestamp()
    return row["launch_time"] - created > 365 * 24 * 3600


def process(posts):
    """Run step 2 on all posts. Returns (repos, left_out_rows, counts)."""
    found, left_out_rows = [], []
    with_github_link = no_project = 0
    for post in posts:
        repo, source, left_out = find_repo(post)
        if repo:
            found.append((repo, source, post))
        elif left_out:
            no_project += 1
        if repo or left_out:
            with_github_link += 1
        for link, reason in left_out:
            left_out_rows.append({
                "post_id": post["objectID"], "title": post["title"], "link": link,
                "reason": reason, "post_still_included": "yes" if repo else "no",
            })

    repos = merge(found)
    counts = {
        "posts": len(posts),
        "posts_with_github_link": with_github_link,
        "posts_with_a_project": len(found),
        "posts_github_link_but_no_project": no_project,
        "posts_without_github_link": len(posts) - with_github_link,
        "unique_repos": len(repos),
        "duplicates_merged": len(found) - len(repos),
        "found_in_link": sum(row["found_in"] == "link" for row in repos),
        "found_in_text": sum(row["found_in"] == "text" for row in repos),
    }
    return repos, left_out_rows, counts


def save_csv(filename, rows):
    """Write a list of dictionaries as a spreadsheet file in data/."""
    DATA_DIR.mkdir(exist_ok=True)
    with open(DATA_DIR / filename, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
