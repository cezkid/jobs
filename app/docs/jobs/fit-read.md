# Fit read

`job-fit` reads one posting against the resume details before any resume work. It answers "is
job 12 worth my time?" with what the resume backs and what is missing. It makes no job folder and
no resume. Code: `app/resume/jobfit.py`. Skill route: `job-find` step 5.

## Why it exists

The Best lists order jobs by word match (`best-next.md`). Word match is an estimate for order. It
agrees with an AI judge on 0.74-0.77 of ask lines (measured 2026-10-12, 540 lines). It is not a
basis for a person to drop or keep one job. The fit read is that basis: an AI judges each ask
against cited resume lines, and code checks the judgement and counts the result.

Source of the method: career-ops (MIT), its requirement-to-evidence table. Taken: importance read
from the posting before the resume, and "an inferred gap never counts". Not taken: its 1-5 score
and its 4.0 apply line. career-ops gives no evidence for that line.

## Steps

1. `job-fit prepare 12` fetches the posting (its listing id only) and writes the AI task. A pasted
   posting goes through `job-fit posting` first.
2. The AI writes `fit.json`: one entry per requirement.
   - `weight`, from the posting alone: `must`, `matters` or `minor`.
   - `shown`, from the resume details: `yes`, `partly`, `no` or `cant_tell`.
   - `evidence`: refs into the resume details, the same refs as the tailoring coverage table.
3. `job-fit check 12` checks the answer. Then it prints the read and stores `result.json`.

Files: `.data/fit/<job>/`. The task holds the resume details without the contact block.

## What code refuses

| Rule | Why |
|---|---|
| `yes` and `partly` cite a ref that exists; `no` and `cant_tell` cite none | The person sees their own line, as written. A judgement with no line is an opinion |
| `partly` carries a note | The note says what differs (fewer years, a related tool) |
| No `yes` on a line `knockout.shortfalls` reads as a visible miss | Dated years, degree level and licences are facts in the file. The AI cannot overrule them (`AGENTS.md` Hold tier) |
| No `no` on a trait or a form question (work permit, age, travel, hours) | A resume does not answer these lines. Silence is not a gap. A wrong "missing" stops an application the person should send |
| No `must` on a wish, a trait, or a line the posting does not word as a condition | Importance comes from the posting's words, never from the fit |

## How the result is counted

Code counts. The AI never picks the label.

- Counted asks: weight `must` or `matters`, and shown is not `cant_tell`.
- Backed share = (`yes` + `PARTLY_COUNTS` x `partly`) / counted.
- "most": share at or over `MOST_SHARE`, more than half of the counted asks are `yes`, and no
  `must` is missing. First live read (2026-12-11, one full-stack posting, the owner's resume): 4
  `yes` and 4 `partly` of 9 gave "most ... 4 of 9" before the half rule. The sentence did not agree with its count.
- "few": share under `FEW_SHARE`, or `MUSTS_MISSING_FEW` musts are missing.
- "some": all other cases. No counted ask: "too little to tell".

The cut-offs are convention, not a study. Agreement of the label with a human label: not measured.

## What the person hears

"Your resume backs most of what this job asks: 5 of 7 asks that matter, 1 more partly." Then the
backed lines, the partly lines with the difference, and the missing asks. Then the list's own
reasons for a listed job: pay, place, age, and each thing that sorts it lower (`rank.reasons`).

- Words and counts, never a number score.
- Never what the employer will do. How firm a minimum is varies by employer.
- Never "apply" or "skip". The person decides.

Third failed check: the stop line gives the word match and the visible misses (`jobfit.by_words`).

## What it reads

Resume details and the posting. It never reads the About me notes `values`, `workplace` or
`personal`: those are for the fit question the person asks about a company (`about-me.md`).

## Evidence: does a targeted search get more replies?

Looked up 2026-12-11. No source found shows that fewer applications bring more replies or offers.
User text promises nothing about replies.

| Source | Kind | Finding | Limit |
|---|---|---|---|
| LinkedIn + Censuswide, 2025, 8,035 HR professionals, asked 2024-11-28 to 2024-12-18 ([press release](https://news.linkedin.com/2025/talent-campaign-b2b-press-release)) | Vendor survey | 73% said fewer than half of the applications they receive meet all listed criteria | Opinion of recruiters, asked by a platform. Says nothing about replies |
| Belot, Kircher, Muller, IZA DP 10068 (2016), Review of Economic Studies (2019) ([abstract](https://www.iza.org/publications/dp/10068)) | Small study, field experiment | A tool that suggested more occupations "significantly increases their job interviews" | Abstract gives no number. It supports a wider search for people who searched narrowly, the opposite direction |
| TalentWorks, 2018, reported by [CNBC](https://www.cnbc.com/2018/12/12/matching-half-of-a-jobs-requirements-might-still-get-you-an-interview.html) | Vendor data, second hand | Applicants who matched about half of the requirements had interview odds near those who matched most | Primary post not read. Press reports give different thresholds. Not used as a basis |

Not found: a peer-reviewed study of callbacks by requirement match; a peer-reviewed study of
resume tailoring and callbacks; offers per application by volume.

## Limits

- A line that mixes a form question with a real ask ("based in the US, strong Python") can be
  `cant_tell` or backed, never `no`. The safe direction: unknown is not negative.
- The AI's weight and its `partly` / `no` calls are judgement. The check holds their shape and the
  facts in the file, not their taste.
- One read per job, on request. A read of the whole list breaks the Speed rule (`AGENTS.md`).
