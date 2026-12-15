"""Step 7: score, verdict and confidence. Plain rules, so every result can be traced."""
import math

WEIGHTS = {"sustained": 0.35, "development": 0.25, "engagement": 0.25, "conversion": 0.15}
FLAG_PENALTY = 5      # points off per warning flag
MIN_STARS = 10        # fewer stars than this: ratios are noise
OLD_PROJECT = 100     # this many stars BEFORE the post = it already had an audience
ESTABLISHED_DAYS = 180  # ...and older than this = not a new launch at all
# The last two are listed for completeness; they are not part of the momentum ranking.
ORDER = ["Genuine momentum", "Mixed", "Too early to tell", "Inflated / short-lived",
         "Established project", "Unavailable"]


def established(row):
    return (row["stars_before_launch"] >= OLD_PROJECT
            and row["repo_age_at_launch_days"] > ESTABLISHED_DAYS)


def scale(value, full_marks):
    """Put a count on a 0-1 scale with diminishing returns: the step from 0 to 5
    matters more than from 95 to 100. `full_marks` and above scores 1."""
    return min(math.log1p(max(value, 0)) / math.log1p(full_marks), 1.0)


def helpers(row):
    """People besides the author working on it. For old projects, the all-time
    contributor list is history, so only those active since launch count."""
    if row["stars_before_launch"] >= OLD_PROJECT:
        return max(row["committers_after_launch"] - 1, 0)
    return row["outside_contributors"]


def part_scores(row):
    """The four parts of the score, each from 0 to 1."""
    enough = row["stars_since_launch"] >= MIN_STARS
    retention = min(row["retention"] or 0, 1.0) if enough else 0  # late spikes earn no extra
    conversion = [scale(row["stars_per_hn_point"], 5) if enough else 0]
    if row["stars_before_launch"] < OLD_PROJECT:  # an old project's forks are history
        conversion.append(scale(row["forks"], 20))
    return {
        "sustained": (retention + scale(row["stars_days_8_to_16"], 100)) / 2,
        "development": (scale(row["commits_after_launch"], 100)
                        + min(row["active_days_after_launch"] / 10, 1)
                        + scale(row["committers_after_launch"], 5)) / 3,
        "engagement": (scale(row["outside_people_after_launch"], 10)
                       + scale(row["outside_issues_after_launch"] + row["outside_prs_after_launch"], 20)
                       + scale(helpers(row), 5)) / 3,
        "conversion": sum(conversion) / len(conversion),
    }


def warnings(row):
    enough = row["stars_since_launch"] >= MIN_STARS
    checks = [
        (row["flag_new_repo"], "repository under 3 days old"),
        (row["flag_no_commits_after_launch"], "no code changes since launch"),
        (row["flag_single_contributor"], "single contributor"),
        (row["flag_burst"] and enough, "over 80% of stars in launch days"),
        (row["flag_spiky"], "over half of later stars on one day"),
    ]
    return [text for is_on, text in checks if is_on]


def follow_through(row):
    """Three yes/no questions about what happened after the launch."""
    return {
        "lasted": row["stars_since_launch"] >= MIN_STARS and (row["retention"] or 0) >= 0.1,
        "built": row["active_days_after_launch"] >= 3,
        # A co-author is not a stranger: only an outsider opening an issue or
        # pull request counts here. (Extra contributors still add to the score.)
        "outsiders": row["outside_people_after_launch"] >= 1,
    }


def high_attention(row):
    return row["points"] >= 20 or row["stars_launch_days"] >= 30


def decide(row, discussion):
    """Returns (verdict, True if the comment quality tipped it)."""
    checks = follow_through(row)
    enough = row["stars_since_launch"] >= MIN_STARS
    if not checks["lasted"] and not checks["outsiders"] and (
            high_attention(row) or (enough and not checks["built"])):
        return "Inflated / short-lived", False
    if not enough and not checks["outsiders"]:
        return "Too early to tell", False
    if all(checks.values()) and not row["flag_spiky"] and not row["flag_burst"]:
        return "Genuine momentum", False
    # Signals disagree. Only here may the comment quality tip the verdict.
    if discussion == "substantive_adoption" and sum(checks.values()) == 2:
        return "Genuine momentum", True
    if (discussion in ("critical_or_sceptical", "novelty_or_curiosity")
            and high_attention(row) and sum(checks.values()) <= 1):
        return "Inflated / short-lived", True
    return "Mixed", False


def confidence(row, verdict):
    """How much data there is, and whether the three questions agree."""
    lots = row["stars_since_launch"] >= 50 or row["points"] >= 50
    agree = sum(follow_through(row).values()) in (0, 3)
    if verdict == "Too early to tell":
        return "Low"
    if lots and agree and row["found_in"] == "link":
        return "High"
    if row["stars_since_launch"] >= MIN_STARS or high_attention(row):
        return "Medium"
    return "Low"


def reason(row, tipped, discussion):
    """The explanation is written by code from the same numbers that decided the verdict."""
    text = (f"{row['stars_since_launch']} stars since launch ({row['stars_days_8_to_16']} after week 1); "
            f"code changed on {row['active_days_after_launch']} of 16 days; "
            f"{row['outside_people_after_launch']} outsider(s) opened issues or pull requests; "
            f"{helpers(row)} other contributor(s).")
    if warnings(row):
        text += " Warnings: " + ", ".join(warnings(row)) + "."
    if row["stars_before_launch"] >= OLD_PROJECT:
        text += f" Existing project: {row['stars_before_launch']} stars before the post."
    if row["found_in"] == "text":
        text += " The post linked elsewhere, so its points may not be about the code."
    if tipped:
        text += f" Comment quality ({discussion.replace('_', ' ')}) tipped the verdict."
    return text


def rank(signal_rows, answers):
    """Add verdict, score, confidence and reason, then sort best first."""
    ranked = []
    for signals in signal_rows:
        row = dict(signals, **{"claude_" + k: v for k, v in answers.get(signals["repo"], {}).items()})
        if row["status"] != "ok":
            row.update(score=0, verdict="Unavailable", confidence="Low",
                       reason="Deleted or made private since it was posted.")
        else:
            discussion = row.get("claude_discussion_quality", "no_discussion")
            parts = part_scores(row)
            raw = 100 * sum(WEIGHTS[name] * value for name, value in parts.items())
            verdict, tipped = decide(row, discussion)
            row.update({"score_" + name: round(value, 3) for name, value in parts.items()})
            row.update(score=round(max(raw - FLAG_PENALTY * len(warnings(row)), 0), 1),
                       verdict=verdict, confidence=confidence(row, verdict),
                       reason=reason(row, tipped, discussion))
            if established(row):
                row.update(verdict="Established project", confidence="High",
                           reason=f"Not a new launch: {row['repo_age_at_launch_days']:.0f} days old with "
                                  f"{row['stars_before_launch']} stars before the post. "
                                  + reason(row, False, discussion))
        ranked.append(row)
    ranked.sort(key=lambda r: (ORDER.index(r["verdict"]), -r["score"],
                               -(r.get("stars_since_launch") or 0), r["repo"]))
    for position, row in enumerate(ranked, start=1):
        row["rank"] = position
    return ranked


def most_misleading(ranked):
    """Largest gap between launch attention and what followed. Only posts that linked
    the repository itself, so the points really were about this code."""
    def gap(row):
        attention = max(scale(row["points"], 100), scale(row["stars_launch_days"], 100))
        after = (row["score_sustained"] + row["score_development"] + row["score_engagement"]) / 3
        return attention - after

    candidates = [r for r in ranked if r["status"] == "ok" and r["found_in"] == "link"
                  and r["verdict"] != "Established project"]
    return max(candidates, key=lambda r: (gap(r), r["points"]))
