"""Run the whole project:   python main.py
Download everything again:  python main.py --refresh
(Claude's saved answers are reused; delete data/llm/ to ask it again.)
"""
import argparse
from collections import Counter

from dotenv import load_dotenv

from src import github, hn, llm, normalize, rank, report, signals


def main():
    parser = argparse.ArgumentParser(description="Rank Show HN GitHub launches by momentum.")
    parser.add_argument("--refresh", action="store_true", help="download the data again")
    parser.add_argument("--limit", type=int, help="quick test on N projects (overwrites output/ with just those)")
    args = parser.parse_args()
    load_dotenv()  # read the keys from .env

    print("STEP 1: Show HN posts, 23-29 November 2026 (UTC)")
    posts, per_day, data_as_of = hn.get_posts(refresh=args.refresh)
    for date, count in per_day.items():
        print(f"  {date}: {count}")
    with_link = sum(1 for post in posts if post["url"])
    text_only = sum(1 for post in posts if not post["url"] and post["story_text"])
    print(f"  total posts in the window:   {len(posts)}")
    print(f"    with a link:               {with_link}")
    print(f"    text only (no link):       {text_only}")
    print(f"    neither link nor text:     {len(posts) - with_link - text_only}")
    print(f"  data as of:                  {data_as_of}")

    print("\nSTEP 2: find the GitHub projects and merge duplicates")
    repos, left_out, counts = normalize.process(posts)
    normalize.save_csv("repos.csv", repos)
    normalize.save_csv("excluded_links.csv", left_out)
    print(f"  posts with no GitHub link:        {counts['posts_without_github_link']}")
    print(f"  posts with a GitHub link:         {counts['posts_with_github_link']}")
    print(f"    gave a project:                 {counts['posts_with_a_project']}")
    print(f"    link was not a usable project:  {counts['posts_github_link_but_no_project']}")
    print(f"  duplicates merged:                {counts['duplicates_merged']}")
    print(f"  UNIQUE PROJECTS:                  {counts['unique_repos']}")
    print(f"    found in the post's link:       {counts['found_in_link']}")
    print(f"    found in the post's text:       {counts['found_in_text']}")
    print(f"  links left out: {len(left_out)}")
    for reason, number in Counter(row["reason"] for row in left_out).most_common():
        print(f"    {number:3d}  {reason}")
    print("  saved: data/repos.csv and data/excluded_links.csv")

    print("\nSTEP 3: GitHub data")
    rows = repos[:args.limit] if args.limit else repos
    records = github.fetch_all(rows, refresh=args.refresh)
    projects, notes = github.apply_results(rows, records)
    if notes:
        normalize.save_csv("github_notes.csv", notes)
    changes = Counter(note["what"] for note in notes)
    print(f"  projects asked about:     {len(rows)}")
    print(f"  removed (only mentioned): {changes['removed']}")
    print(f"  renamed (followed):       {changes['renamed']}")
    print(f"  merged after renaming:    {changes['merged']}")
    print(f"  unavailable:              {changes['unavailable']}")
    print(f"  PROJECTS TO ASSESS:       {len(projects)}")
    print(f"  data as of:               {max(r['fetched_at'] for r in records.values())}")

    print("\nSTEP 4: Hacker News comments")
    discussions = {p["repo"]: hn.get_discussion(p, refresh=args.refresh) for p in projects}
    print(f"  projects with any comment:          {sum(p['total_comments'] > 0 for p in projects)}")
    print(f"  with comments from other people:    {sum(bool(d) for d in discussions.values())}")
    print(f"  comments kept:                      {sum(len(d) for d in discussions.values())}")

    print("\nSTEP 5: momentum signals")
    table = [signals.compute(p, records[p["data_name"]]) for p in projects]
    normalize.save_csv("signals.csv", table)
    measured = [row for row in table if row["status"] == "ok"]
    print(f"  projects measured:                  {len(measured)} (+ {len(table) - len(measured)} unavailable)")
    for label, test in [
            ("10+ stars since launch", lambda r: r["stars_since_launch"] >= 10),
            ("still committed to after launch", lambda r: r["commits_after_launch"] > 0),
            ("worked on 3+ different days", lambda r: r["active_days_after_launch"] >= 3),
            ("has a second contributor", lambda r: r["outside_contributors"] > 0),
            ("outsider opened an issue or PR", lambda r: r["outside_people_after_launch"] > 0),
            ("flag: repo under 3 days old", lambda r: r["flag_new_repo"]),
            ("flag: over 80% of stars at launch", lambda r: r["flag_burst"])]:
        print(f"  {label + ':':36s}{sum(map(test, measured))}")
    print("  saved: data/signals.csv")

    print("\nSTEP 6: Claude reads each project")
    answers = llm.assess_all(projects, records, discussions)
    tokens_in = sum(a["input_tokens"] for a in answers.values())
    tokens_out = sum(a["output_tokens"] for a in answers.values())
    cost = tokens_in / 1e6 * llm.PRICE_IN + tokens_out / 1e6 * llm.PRICE_OUT
    print(f"  projects answered:        {len(answers)} of {len(measured)}")
    print(f"  tokens in / out:          {tokens_in:,} / {tokens_out:,}  (about ${cost:.2f})")
    print(f"  invented quotes removed:  {sum(a['quotes_rejected'] for a in answers.values())}")
    for label, number in Counter(a["discussion_quality"] for a in answers.values()).most_common():
        print(f"    {number:3d}  {label}")

    print("\nSTEP 7: score, verdict, confidence")
    ranked = rank.rank(table, answers)
    counts = Counter(row["verdict"] for row in ranked)
    sure = Counter(row["confidence"] for row in ranked)
    for name in rank.ORDER:
        print(f"  {name:24s}{counts[name]:4d}")
    print(f"  confidence: High {sure['High']}, Medium {sure['Medium']}, Low {sure['Low']}")

    def line(row):
        return (f"    {row['rank']:3d}. {row['repo'][:44]:44s} score {row['score']:5.1f}  "
                f"{row['verdict']}, {row['confidence']}")

    scored = [row for row in ranked if row["status"] == "ok"]
    print("  top 5:", *[line(r) for r in scored[:5]], sep="\n")
    print("  bottom 5:", *[line(r) for r in scored[-5:]], sep="\n")
    worst = rank.most_misleading(ranked)
    print(f"  most misleading: {worst['repo']} ({worst['points']} HN points)\n    {worst['reason']}")

    print("\nSTEP 7b: Claude's second opinion on real adoption (changes no verdict)")
    opinions, totals = llm.judge_adoption(ranked, discussions)
    for row in ranked:
        row.update(opinions.get(row["repo"], {}))
    cost = totals["input_tokens"] / 1e6 * llm.PRICE_IN + totals["output_tokens"] / 1e6 * llm.PRICE_OUT
    print(f"  projects answered:        {len(opinions)} of {len(measured)}  (about ${cost:.2f})")
    print(f"  sentences removed (number not in the facts): {totals['rejected']}")
    pairs = Counter((row["verdict"], row.get("claude_adoption")) for row in ranked if row["status"] == "ok")
    for (verdict, adoption), number in sorted(pairs.items(), key=lambda p: (rank.ORDER.index(p[0][0]), -p[1])):
        print(f"    {verdict:24s}{str(adoption):22s}{number:4d}")

    print("\nSTEP 8: write the files")
    report.write(ranked, max(r["fetched_at"] for r in records.values()))
    print("  saved: output/ranked.csv and output/ranked.md")


if __name__ == "__main__":
    main()
