"""Step 1: get every "Show HN" post from the one-week window.

We use the Algolia Hacker News Search API (free, no key needed).
We ask for ONE DAY AT A TIME because a single search can return at most
1,000 results, and the whole week has more than that.
"""
import html
import re
import time
from datetime import datetime, timedelta, timezone

import requests

from src import cache

SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"
ITEM_URL = "https://hn.algolia.com/api/v1/items/"
MAX_RESULTS_PER_SEARCH = 1000  # Algolia's limit
COMMENT_CHARS = 500            # longest single comment we keep
DISCUSSION_CHARS = 3000        # total comment text per project

# The window, in UTC (the clock Hacker News uses). Start included, end excluded,
# so the week is 23 Nov 00:00:00 up to and including 29 Nov 23:59:59.
WINDOW_START = datetime(2026, 11, 23, tzinfo=timezone.utc)
WINDOW_END = datetime(2026, 11, 30, tzinfo=timezone.utc)

# The only fields we need from each post.
FIELDS = ["objectID", "title", "url", "story_text", "points",
          "num_comments", "created_at_i", "author"]


def day_windows():
    """Cut the week into one-day pieces: [(start, end), ...] in Unix seconds."""
    windows = []
    day = WINDOW_START
    while day < WINDOW_END:
        next_day = day + timedelta(days=1)
        windows.append((int(day.timestamp()), int(next_day.timestamp())))
        day = next_day
    return windows


def download(name, url, params=None, refresh=False):
    """Return the saved copy if we have one, otherwise download and save it."""
    saved = cache.load(name)
    if saved and not refresh:
        return saved
    # Try 3 times, waiting a little longer each time, in case the network blips.
    for attempt in range(1, 4):
        try:
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()  # turn an error reply into an error here
            return cache.save(name, response.json())
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 * attempt)


def get_page(start, end, page, refresh):
    """One page of search results for one day."""
    params = {
        "tags": "show_hn",
        "numericFilters": f"created_at_i>={start},created_at_i<{end}",
        "hitsPerPage": MAX_RESULTS_PER_SEARCH,
        "page": page,
    }
    return download(f"hn/day_{start}_page{page}", SEARCH_URL, params, refresh)


def get_day(start, end, refresh):
    """Every post from one day, following all pages. Returns (posts, fetched_at)."""
    posts = []
    page = 0
    total_pages = 1
    while page < total_pages:
        record = get_page(start, end, page, refresh)
        data = record["data"]
        total_pages = data["nbPages"]
        expected = data["nbHits"]  # how many posts the search says exist
        if expected > MAX_RESULTS_PER_SEARCH:
            raise RuntimeError("One day has over 1,000 posts: split it into smaller pieces.")
        posts += data["hits"]
        page += 1

    if len(posts) != expected:
        raise RuntimeError(f"Expected {expected} posts but got {len(posts)}.")
    return posts, record["fetched_at"]


def check_posts(posts):
    """Stop the program if something is wrong with the list of posts."""
    ids = [post["objectID"] for post in posts]
    if len(ids) != len(set(ids)):
        raise RuntimeError("The same post appears twice.")
    for post in posts:
        if not WINDOW_START.timestamp() <= post["created_at_i"] < WINDOW_END.timestamp():
            raise RuntimeError(f"Post {post['objectID']} is outside the week.")


# ---------- Step 4: the comments under a post ----------

def plain_text(comment_html):
    """Comments arrive as web-page code. Remove the tags, then decode "&#x2F;" etc."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", comment_html or ""))
    return " ".join(text.split())


def pick_comments(item):
    """What OTHER people said: top-level comments, plus direct replies to the
    author's own comments (authors often post an intro and people answer under it)."""
    author = item.get("author")
    picked = []
    for comment in item.get("children", []):
        if comment.get("author") == author:
            picked += [r for r in comment.get("children", []) if r.get("author") != author]
        else:
            picked.append(comment)
    texts = [plain_text(comment.get("text")) for comment in picked]
    return [text for text in texts if text]  # deleted comments are empty


def shorten(comments):
    """Cap each comment and the total, so the AI step stays small and cheap."""
    kept, used = [], 0
    for text in comments:
        text = text[:COMMENT_CHARS]
        if used + len(text) > DISCUSSION_CHARS:
            break
        kept.append(text)
        used += len(text)
    return kept


def get_discussion(project, refresh=False):
    """The comments about one project (from every post of it)."""
    if not project["total_comments"]:
        return []  # nothing to download
    comments = []
    for post_id in project["all_post_ids"].split():
        record = download(f"hn/item_{post_id}", ITEM_URL + post_id, refresh=refresh)
        comments += pick_comments(record["data"])
    return shorten(comments)


def get_posts(refresh=False):
    """All Show HN posts in the window. Returns (posts, per_day_counts, data_as_of)."""
    posts = []
    per_day = {}
    fetch_times = []
    for start, end in day_windows():
        day_posts, fetched_at = get_day(start, end, refresh)
        date = datetime.fromtimestamp(start, tz=timezone.utc).strftime("%a %d %b")
        per_day[date] = len(day_posts)
        fetch_times.append(fetched_at)
        # keep only the fields we need
        posts += [{field: hit.get(field) for field in FIELDS} for hit in day_posts]

    check_posts(posts)
    return posts, per_day, max(fetch_times)
