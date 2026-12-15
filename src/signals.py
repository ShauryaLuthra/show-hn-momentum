"""Step 5: turn the GitHub data into momentum numbers. Plain arithmetic, no AI.

Fairness: every project is measured over the SAME length of time, the 16 days
starting on the day it was posted. "Launch days" are the posting day and the next.
"""
from datetime import datetime

LAUNCH_DAYS = 2
WINDOW_DAYS = 16  # the latest post (29 Nov) has exactly 16 finished days of data
DAY = 24 * 3600

# Accounts that are not people. AI assistants: their code counts as work on the
# project, but they are not counted as a person. Bots: not counted at all.
AI_ACCOUNTS = {"claude", "codex", "copilot", "cursoragent", "ampagent"}
BOT_ACCOUNTS = {"codesmith-bot", "snyk-bot", "step-security-bot"}
INSIDERS = {"OWNER", "MEMBER", "COLLABORATOR"}  # GitHub's labels for the team


def is_bot(who, kind):
    who = (who or "").lower()
    return who not in AI_ACCOUNTS and (kind == "Bot" or who.endswith("[bot]") or who in BOT_ACCOUNTS)


def is_person(who, kind):
    """A human with a GitHub account. (Unlinked emails are skipped on purpose:
    one person with two emails would look like two people.)"""
    who = (who or "").lower()
    return kind == "User" and who not in AI_ACCOUNTS and who not in BOT_ACCOUNTS


def to_time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def stars_per_day(star_weeks):
    """{day number: stars}. GitHub gives weeks, each with 7 daily counts."""
    days = {}
    for week in star_weeks or []:
        for offset, count in enumerate(week["days"]):
            days[week["week"] // DAY + offset] = count
    return days


def star_signals(project, info, star_weeks, fetched_time):
    daily = stars_per_day(star_weeks)
    first_day = project["launch_time"] // DAY
    # Stop at day 16, or earlier if the data is younger. Today is never counted: it is unfinished.
    end_day = min(first_day + WINDOW_DAYS, fetched_time // DAY)

    def total(start, stop):
        return sum(daily.get(day, 0) for day in range(int(start), int(stop)))

    launch = total(first_day, min(first_day + LAUNCH_DAYS, end_day))
    later = total(first_day + LAUNCH_DAYS, end_day)
    since_launch = launch + later
    later_days = max(end_day - first_day - LAUNCH_DAYS, 0)
    all_after = sum(count for day, count in daily.items() if day >= first_day)
    whole_window = [daily.get(day, 0) for day in range(int(first_day), int(end_day))]
    biggest_later_day = max(whole_window[LAUNCH_DAYS:], default=0)

    # "Smoothing": add 1 to the later stars and 5 to the launch stars, so that tiny
    # numbers cannot produce a huge ratio (1 star then 3 stars is not "3x growth").
    retention = None
    if since_launch and later_days:
        retention = round(((later + 1) / later_days) / ((launch + 5) / LAUNCH_DAYS), 3)

    return {
        "stars_now": info["stargazers_count"],
        "stars_before_launch": max(info["stargazers_count"] - all_after, 0),
        "stars_launch_days": launch,
        "stars_days_3_to_7": total(first_day + LAUNCH_DAYS, min(first_day + 7, end_day)),
        "stars_days_8_to_16": total(first_day + 7, end_day),
        "stars_since_launch": since_launch,
        # average stars per later day, compared with the average per launch day
        "retention": retention,
        "days_with_stars": sum(count > 0 for count in whole_window),
        # share of the later stars that arrived on the single biggest day
        "top_day_share": round(biggest_later_day / later, 3) if later >= 10 else None,
        # share of the stars that came in the launch days (1.0 = all of them)
        "burst_share": round(launch / since_launch, 3) if since_launch else None,
    }


def development_signals(project, data):
    start = project["launch_time"]
    end = (start // DAY + WINDOW_DAYS) * DAY
    commits = [c for c in data["commits"]
               if start <= to_time(c["date"]) < end and not is_bot(c["who"], c["type"])]
    committers = {c["who"] for c in commits if is_person(c["who"], c["type"])}
    return {
        "commits_after_launch": len(commits),
        "commits_capped": data["commits_capped"],
        "active_days_after_launch": len({c["date"][:10] for c in commits}),
        # if there are commits, at least one person was behind them
        "committers_after_launch": max(len(committers), 1) if commits else 0,
    }


def engagement_signals(project, data):
    owner = data["info"]["owner"].lower()
    people = [p for p in data["contributors"] if is_person(p["who"], p["type"])]
    humans = max(len(people), 1)  # at least the author
    main_author = max(people, key=lambda p: p["contributions"])["who"].lower() if people else owner

    start = project["launch_time"]
    end = (start // DAY + WINDOW_DAYS) * DAY
    outside = [i for i in data["issues"]
               if start <= to_time(i["created_at"]) < end
               and i["association"] not in INSIDERS
               and (i["who"] or "").lower() not in (owner, main_author)
               and is_person(i["who"], i["type"])]
    return {
        # everyone besides one author, so a co-author is counted here too
        "outside_contributors": humans - 1,
        "outside_issues_after_launch": sum(not i["is_pr"] for i in outside),
        "outside_prs_after_launch": sum(i["is_pr"] for i in outside),
        "outside_people_after_launch": len({i["who"] for i in outside}),
        "issues_capped": data["issues_capped"],
    }


def compute(project, record):
    """One row of signals for one project. Every row has the same columns."""
    row = {key: project[key] for key in
           ["repo", "status", "launch_time_utc", "found_in", "points", "comments", "posts",
            "launch_post_id", "title"]}
    data = record["data"]
    if data["status"] != "ok":
        row.update({column: None for column in SIGNAL_COLUMNS})
        return row

    info = data["info"]
    fetched_time = to_time(record["fetched_at"])
    row.update(star_signals(project, info, data["star_weeks"], fetched_time))
    row.update(development_signals(project, data))
    row.update(engagement_signals(project, data))
    row["repo_created_at"] = info["created_at"]
    row["topics"] = ", ".join(info["topics"] or [])
    row["forks"] = info["forks_count"]
    row["stars_per_hn_point"] = round(row["stars_since_launch"] / max(project["points"], 1), 2)
    row["repo_age_at_launch_days"] = round((project["launch_time"] - to_time(info["created_at"])) / DAY, 1)
    row["flag_new_repo"] = row["repo_age_at_launch_days"] < 3
    row["flag_no_commits_after_launch"] = row["commits_after_launch"] == 0
    row["flag_single_contributor"] = row["outside_contributors"] == 0
    row["flag_burst"] = (row["burst_share"] or 0) > 0.8
    row["flag_spiky"] = (row["top_day_share"] or 0) > 0.5
    return row


SIGNAL_COLUMNS = [
    "stars_now", "stars_before_launch", "stars_launch_days", "stars_days_3_to_7",
    "stars_days_8_to_16", "stars_since_launch", "retention", "days_with_stars", "top_day_share",
    "burst_share", "flag_spiky",
    "commits_after_launch", "commits_capped", "active_days_after_launch", "committers_after_launch",
    "outside_contributors", "outside_issues_after_launch", "outside_prs_after_launch",
    "outside_people_after_launch", "issues_capped", "forks", "stars_per_hn_point",
    "repo_created_at", "topics", "repo_age_at_launch_days", "flag_new_repo", "flag_no_commits_after_launch",
    "flag_single_contributor", "flag_burst"]
