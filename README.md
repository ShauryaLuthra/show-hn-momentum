# Show HN momentum: 23-29 November 2026

Which GitHub projects launched on "Show HN" that week have real momentum, and which only had attention?

- **Ranked assessment:** [output/ranked.md](output/ranked.md) (readable) and [output/ranked.csv](output/ranked.csv) (every signal)
- **Memo:** [memo.md](memo.md)

| Stage | Count |
|---|---|
| Show HN posts in the window | 1,028 |
| Posts with a GitHub link | 398 |
| Unique repositories | 355 |
| Removed (only mentioned in a post) | 2 |
| **Assessed** | **353** (4 since deleted or private) |

| Verdict | Repositories |
|---|---|
| Genuine momentum | 28 |
| Mixed | 58 |
| Too early to tell | 231 |
| Inflated / short-lived | 12 |
| Established project (not a new launch) | 20 |
| Unavailable | 4 |

## Run it

Needs Python 3.10 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

All downloads and model answers are saved in `data/`, so this reproduces the submitted ranking **without any keys**.

To download afresh, copy `.env.example` to `.env`, add a GitHub token (read access to public
repositories) and an Anthropic API key, then run `.venv/bin/python main.py --refresh`. Numbers will
differ because stars keep changing. Delete `data/llm/` to ask the model again.

Tests: `.venv/bin/python -m unittest discover tests`

## Pipeline

| Step | File | Does |
|---|---|---|
| 1 | `src/hn.py` | gets every Show HN post |
| 2 | `src/normalize.py` | cleans GitHub links, merges duplicates |
| 3 | `src/github.py` | downloads repository data |
| 4 | `src/hn.py` | downloads comments |
| 5 | `src/signals.py` | computes momentum numbers |
| 6 | `src/llm.py` | Claude describes each project and reads its discussion |
| 7 | `src/rank.py` | score, verdict, confidence |
| 7b | `src/llm.py` | Claude's second opinion: does the attention reflect real adoption? |
| 8 | `src/report.py` | writes the ranked files |

## Assumptions and choices

- **Window:** UTC, Hacker News's own clock: 23 Nov 00:00 up to, not including, 30 Nov 00:00.
- **Retrieval:** queried one day at a time. A single search returns at most 1,000 results and the week has 1,028.
- **What counts as a repository:** `github.com/owner/name`. Extra path, query, `#` and `.git` are removed and names lower-cased. Gists, profiles and `github.io` sites are left out. Every left-out link is listed with its reason in `data/excluded_links.csv`.
- **Links in post text** are used only if the post's own link is not a repository. We take the poster's own project (owner matches the username, or all links share one owner), preferring the one named in the post's title or web address. Otherwise we do not guess. Pull request and issue links in other people's projects are ignored.
- **Mentioned, not launched:** a project from post text is dropped if nothing connects its name to the poster **and** it is over a year older than the post.
- **Duplicates:** the earliest post is the launch. Points and comments are the **best single post**, so reposting cannot inflate them.
- **Volume:** far more than the expected 40-90 repositories. All were assessed; there was no pre-screen.
- **Stars over time:** GitHub restricted stargazer lists in 2026, so we use `/stargazers/history`, which gives stars per day.
- **Same window for everyone:** the 16 days starting on the posting day. "Launch days" are that day and the next.

## Signals, and why each matters

| Signal | What it shows |
|---|---|
| Stars in launch days, days 3-7, days 8-16 | whether interest continued after the first push |
| Retention: average stars per later day ÷ per launch day (with +1 and +5 added so tiny numbers cannot explode) | how much of the spike survived |
| Burst share, biggest single later day, days with any star | a one-off spike versus steady interest |
| Commits, days with commits, people committing | whether it is still being built |
| Outsiders opening issues or pull requests | people actually trying it |
| Other contributors | whether it depends on one person |
| Forks, stars per HN point | whether attention turned into use |
| Stars before launch, creation date, repository age | existing project or new launch |
| Topics, description, problem solved | what it is |

"Outsider" excludes the team (GitHub's OWNER, MEMBER, COLLABORATOR labels), bots and AI accounts.

## Score (0-100)

Counts are put on a 0-1 log scale, so early gains matter more than later ones.

| Part | Weight | Built from |
|---|---|---|
| Sustained attention | 35% | retention (capped at 1), stars in days 8-16 |
| Development | 25% | commits, active days, committers |
| Outside engagement | 25% | outsiders, their issues and pull requests, other contributors |
| Conversion | 15% | stars per HN point, forks |

Minus 5 points per warning: repository under 3 days old; no commits since launch; single contributor;
over 80% of stars in launch days; over half of later stars on one day.

The weights and cut-offs are judgement calls. There is no ground truth yet to fit them against.

## Verdict and confidence

Three yes/no questions: did attention **last** (10+ stars and retention of 0.1 or more), is it still
being **built** (commits on 3+ days), and did **outsiders** open an issue or pull request?

| Verdict | Rule |
|---|---|
| Inflated / short-lived | did not last, no outsiders, and either a big launch (20+ points or 30+ launch-day stars) or 10+ stars with no continued building |
| Too early to tell | under 10 stars and no outsiders |
| Genuine momentum | all three yes (or 2 of 3 plus real use in the comments), and no spike warning |
| Mixed | everything else. Only here can the comments tip it: real use turns a 2-of-3 with no spike into Genuine; novelty or doubt on a big launch with at most 1 of 3 turns it into Inflated |
| Established project | older than 180 days with 100+ stars before the post |

**Confidence:** High when there is plenty of data (50+ stars or points), the three answers agree and the
post linked the repository itself; Medium with 10+ stars or a big launch; Low otherwise.

## Where the language model was used, and where it was not

| Task | Who | Why |
|---|---|---|
| API calls, dates, link cleaning, de-duplication, matching repo to post | code | must be exact and repeatable |
| Every number, score, verdict, confidence and verdict reason | code | must be exact and traceable |
| Checking that quotes and numbers were really given to the model | code | catches invented text and arithmetic |
| What a project is, the problem it solves, its category | Claude | reading unstructured text |
| Whether comments show real use, novelty or doubt | Claude | judgement |
| Whether the attention reflects real adoption, in one sentence | Claude | judgement, from facts that code measured |

- Model: `claude-haiku-5-5`, with a fixed JSON answer shape. It does not accept a temperature setting, so repeatability comes from saving its answers.
- **Two separate calls per project.** The first (description, comment label) sees **no numbers**, so it is
  independent of them. The second (adoption) sees the measured facts but **not the verdict or score**, and
  cannot change either. It is told to copy numbers exactly; code blocks any number it was not given.
- Project READMEs and comments are treated as material, not instructions. Even if one tried to steer it, the model cannot set a number or a score.
- 698 calls cost about $0.17. One invented quote was removed.
- **Second opinion against the rules:** Claude called 16 of the 28 genuine projects real adoption, and none
  of the 12 inflated or 231 too-early ones. It is stricter than the rules, which need only one outsider;
  the genuine projects it doubts are the ones to check first.
- In this run the comment tie-breaker changed **no** verdict: only 57 projects had discussion to judge, so the
  ranking is decided by code. The model's part is describing projects and labelling their discussion.
- The code was written with help from Claude Code.

## API handling

- One GitHub request at a time; waits when GitHub's rate-limit headers say so. A full run is about 1,600 of the 5,000 hourly requests.
- Failed requests are retried. Deleted or private repositories are marked "unavailable"; renamed ones are followed.
- Very busy repositories are capped at 500 commits or issues. Issues are listed newest first, so for the
  7 capped ones the outsider count may be low. All 7 already have outsiders, so no verdict depends on it.
- Only the fields used are saved from GitHub, and email addresses are removed.

## Limitations

- **Very short time since launch:** 231 repositories have too little data to judge.
- **Bought stars** cannot be detected directly, since stargazer accounts are no longer listed.
- Claude's adoption sentences come from a small model and were only spot-checked.
- **Famous authors and companies** get attention regardless of the project.
- **Monorepos:** activity may belong to other parts of the repository.
- **Deleted repositories** cannot be measured.
- **Late boosts:** Hacker News can resurface a post days later, so "launch days" may miss the real spike.
- Stars come as whole days, and counts do not include stars later removed.
- Posts linking only a `github.io` site are excluded, because that is not a repository link.
- 292 projects had no comments from others, so the model had no discussion to judge.

## With more time

- Re-run after 30 and 90 days, check which verdicts held, and tune the weights on that.
- Add real usage data, such as package downloads.
- Recover repositories behind `github.io` sites.
- Spot-check the model's discussion labels by hand and measure how often they are right.
