"""Step 8: write output/ranked.csv (everything) and output/ranked.md (readable)."""
import csv
from collections import Counter
from pathlib import Path

from src import rank

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
FIRST_COLUMNS = ["rank", "repo", "url", "verdict", "confidence", "score", "reason",
                 "claude_description", "claude_problem_solved", "claude_category",
                 "claude_discussion_quality", "claude_evidence_quotes", "claude_rationale",
                 "claude_adoption", "claude_assessment"]


def cell(text):
    """Make text safe to put inside a table cell."""
    return str(text).replace("|", "\\|").replace("<", "&lt;").replace("\n", " ")


def write_csv(ranked):
    rows = []
    for row in ranked:
        row = dict(row, url="https://github.com/" + row["repo"])
        if isinstance(row.get("claude_evidence_quotes"), list):
            row["claude_evidence_quotes"] = " / ".join(row["claude_evidence_quotes"])
        rows.append(row)
    columns = FIRST_COLUMNS + [c for c in dict.fromkeys(k for r in rows for k in r) if c not in FIRST_COLUMNS]
    with open(OUTPUT_DIR / "ranked.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns, restval="")
        writer.writeheader()
        writer.writerows(rows)


def table_row(row):
    description = row.get("claude_description") or ("(gone)" if row["status"] != "ok" else "LLM unavailable")
    quotes = row.get("claude_evidence_quotes") or []
    why = row["reason"]
    if row.get("claude_assessment"):
        label = row["claude_adoption"].replace("_", " ")
        why += f" **Claude on adoption ({label}):** {row['claude_assessment']}"
    if quotes:
        why += f' *A commenter:* "{quotes[0]}"'
    numbers = "-" if row["status"] != "ok" else (
        f"{row['stars_since_launch']} / {row['active_days_after_launch']} / {row['outside_people_after_launch']}")
    what = cell(description)
    if row.get("claude_problem_solved"):
        what += "<br>*Solves:* " + cell(row["claude_problem_solved"])
    return (f"| {row['rank']} | [{cell(row['repo'])}](https://github.com/{row['repo']}) | {what} "
            f"| {numbers} | {row['score']} | {row['verdict']} | {row['confidence']} | {cell(why)} |")


def write_markdown(ranked, data_as_of):
    counts = Counter(row["verdict"] for row in ranked)
    worst = rank.most_misleading(ranked)
    lines = [
        "# Show HN, 23-29 November 2026 (UTC): which GitHub launches have momentum?",
        f"\nData as of {data_as_of}. {len(ranked)} repositories.",
        "\n| Verdict | Repositories |", "|---|---|",
        *[f"| {name} | {counts[name]} |" for name in rank.ORDER],
        f"\n**Most misleading launch:** [{worst['repo']}](https://github.com/{worst['repo']}), "
        f"{worst['points']} HN points. {worst['reason']}",
        "\n**Key numbers** = stars since launch / days (of 16) with code changes / outsiders who opened "
        "an issue or pull request. Ranked by verdict, then score (0-100). Full signals are in `ranked.csv`.",
        "\n\"Claude on adoption\" is a second opinion from the measured facts. It does not set the verdict.",
        "\n\"Established project\" and \"Unavailable\" are listed last for completeness. They are not "
        "judged as new launches.",
        "\n| # | Repository | What it is | Key numbers | Score | Verdict | Confidence | Why |",
        "|---|---|---|---|---|---|---|---|",
        *[table_row(row) for row in ranked],
    ]
    (OUTPUT_DIR / "ranked.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write(ranked, data_as_of):
    OUTPUT_DIR.mkdir(exist_ok=True)
    write_csv(ranked)
    write_markdown(ranked, data_as_of)
