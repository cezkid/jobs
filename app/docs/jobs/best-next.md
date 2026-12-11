# Best to apply next

Today page section, chat brief (`today --brief`), morning email + pop-up and `rank --best` share one
order: `app/best.py`. Today + brief split it in two lists (below, "Two lists"); email stays one order. Replaced "New since last check" (owner 2026-10-04): a job from last week that
fits beats today's that doesn't. "N new since last check" stays as a header figure.

## Which jobs

Open rows on their list (rank's hides + blocks applied) w/ no job folder, not applied, not closed,
not stale (likely filled, `freehire.md` reality). Email: unseen rows only, same score.

## Score

Fit leads: match + title weigh most, place and age next. Each factor 0-1, weighted mean
(`rank.best_next` in `app/defaults.yml`), less `demerit` per demerit. Pay and how much a posting
asks are never weighed (#Fit first); pay is said in the why line. Ties: listing id order => same
list reads the same every time.

| Factor | How | Why + basis |
|---|---|---|
| match (0.35) | share of the posting's **required** asks the resume backs: years asked vs dated years (`knockout.dated_years`), degree asked vs held, a language asked vs their Languages line at working level (every non-English one it names; Conversational / Basic back none; English alone not counted - the resume is in it; 88 of 1,966 live required lines name one, 2026-10-08), a licence or certification asked vs its short form anywhere in their resume details or a certification's initials ("Certified Internal Auditor" = CIA; one from an either/or list answers it; any other certificate never does; an exam part or candidacy - "FRM Part I", "CFA Level II Candidate" - holds nothing yet; before 2026-10-09 "Active CAMS certification" counted as backed by any certificate and Series 63 backed Series 24), a portfolio or reel asked vs a link to their work in their contact links (not LinkedIn; 204 of 551 video postings ask one - before 2026-10-09 it counted against everyone, link or not), named tool (Excel, SAP) on the resume - a maker or edition alone names none ("Adobe", "Pro": a resume w/ Photoshop + Final Cut Pro backed 60+ asks for Premiere Pro or After Effects before 2026-10-09; "the Adobe Creative Suite" / "Microsoft Office" by name is backed by any of that maker's tools), several-word names read as one (After Effects, Final Cut, Media Composer, Power BI, United States), else half the ask's content words found - each word also w/o its plural or -ed / -ing (edit / edits / edited / editing met no other form at 6 letters before 2026-10-09; old vs new on 13,000 required lines of 6 fields w/ a matching resume each: video + creative +290 backed (portfolio asks most), finance / software / healthcare +6 to +8, marketing +12; every change outside video read by hand, video by sample + the word each turned on). Traits ("detail-oriented") not counted. Age minimum, work permit, physical-ability asks not counted - answered on the form ("Must be at least 18 years of age", "Authorized to work in the US without sponsorship", "able to lift 50 pounds"; age 18+ on 12 of 143 forms read, a work permit on 70, `app/web/research/knockout-questions-2026-10.csv`; before 2026-10-10 each counted against everyone, as citizenship did); nor age-coded asks ("recent college graduate", "digital native", "young" - never "young children") (`best.NOT_ON_RESUME`; a real ask on the same line - years, a degree - is read first; a driver's licence or CDL is a credential, read as one). The years a posting's text asks (`resume/posting_years.py`, #Years from the posting's text) = one more ask when no line said years; `experience_years_min` only when there's no text, never on an early-career title or an intern / junior row (`rank.early_career`): there the tag read 10 on "Software Engineer - New Grad", 20 on "Entry Level Sales Representative", 7 on "18+ years old" (2026-10-07) | Minimum qualifications are a real knock-out (Hidden Workers 2021, HBS/Accenture - survey; Enhancv 2025, n=25 recruiters - vendor survey; `resume/bullets.md`). Weighs most. Word overlap = an estimate for order, never a verdict; `job-tailor` judges each ask w/ the user |
| title (0.5) | share of the posting title's kind-of-work words found in their own past titles + headline (half) and anywhere in their resume details (half) - level, schedule and place words left out ("Senior", "Manager", "II", "Remote"), the bracketed part too; "front-end" / "frontend" / "front end" one word (also back end, full stack). No resume, or a title of level words only => 0.5. A plain software title whose asks never name their kind of work keeps `plain_title` (0.6) of it (#Plain software titles). Why line says "title unlike your past work" only when no word meets | 2026-10-11: an HR director's top 10 held "Tableau Developer", a brokerage analyst's "Payroll Tax Analyst"; match reads asks only, and 4 in 10 postings list none. 1,050 live titles (finance, HR leader, front-end; a fixture resume each) judged same field / adjacent / other by `claude -p` (Sonnet), one run per batch: top-10 quality (nDCG, the judged labels) 0.55 / 0.97 / 0.82 at weight 0 => 0.79 / 0.97 / 1.00 at 0.25. Raised to 0.5 on 2026-10-12 (below, "Measured as a whole"). Own titles weigh half: "analyst" met "variance analysis" (6-letter stems), so "Financial Analyst" read as a senior accountant's own title. Word overlap, an estimate |
| where (0.15) | their own where-first order (search settings passes): first 1, last 0 | Their stated preference, nothing inferred |
| fresh (0.15) | 1 posted today, linear to 0 at `fresh_days` (21); posting date = freehire's first sighting, else when it reached their list | Owner: "newer jobs are better". Old postings are more often filled or ghost (`freehire.md` reality, stale). Convention |
| demerit (-0.15 each) | listed pay under their pay floor - hidden unless let back in a thin week (`pay-filter.md`), never pay no floor can be read against (`best.under_floor`, `rank.incomparable`); then rank's own: likely ghost (a closing date its posting says has passed counts here, once), a title they already acted on at this employer (#Acted on before), level/hours mismatch (internships only: a title naming no internship, early-career level or student programme), no sponsor, clearance they can't hold, a student's "asks 3+ years" / graduation window missed, a required licence or certification their resume details never name - "asks Series 24" (`rank.asks_beyond`, `knockout.credentials_asked`; counted once per credential however many lines ask it - "Series 7" folds into "Series 7 and Series 63", `rank.credential_asks`), an active clearance above the one their resume shows (`knockout.clearance_short`), a skill they'd rather not work in - "asks Java" (`rank.avoid_skills`, `rank.avoided`). A title naming it ("title says Java", `rank.title_avoided`) goes further: after every other job on the list, whatever its score; one demerit left "Java Full Stack Developer" at #7 + #8 of a React user's remote list (2026-11-03) | Same signals rank already demotes by; under their floor = their own setup answer |

Match is read with `match_prior` (2) asks added at half-backed: (backed + 1) / (counted + 2). 1 of 1
= 0.67, 3 of 3 = 0.8, 8 of 8 = 0.9, 0 of 1 = 0.33. Why: 2026-10-11, 1,200 live rows (finance, HR
leader, front-end, video; a fixture resume each): 4 in 10 list no requirements, so their only ask
was the years tag - "Matches 1 of 1" read as a perfect match and held 2-6 of the top 10 above
"5 of 6" and "8 of 8". A share off one ask is weak evidence; the same shrink-to-the-middle as a
Laplace / Bayesian average (convention, not a study).

## Fit first (2026-12-11)

Owner: the order shown at the start of the day is the best fit. Pay (weight 0.2, place among the
listed pay) and asks (0.15, fewer required asks scored higher) left the score. Both sorted a job by
something other than whether the resume fits it.

Measured 2026-12-11: one senior full-stack / front-end resume, its 49 open jobs (29 remote, 20
nearby), each rated 0-3 for fit by an AI (Sonnet) from the title + required asks alone - told to
ignore pay, place and age. Top-10 nDCG, remote / nearby:

| | remote | nearby |
|---|---|---|
| before | 0.815 | 0.753 |
| no pay | 0.790 | 0.884 |
| no pay, no asks (now) | 0.825 | 0.905 |
| + no fresh lead (`fresh_first: null`, one window) | 0.790 | 0.853 |
| match + title only, no fresh lead | 0.767 | 0.830 |

The nearby gain is the signal; remote is level (0.01 on 29 jobs is noise), and "no pay" alone lowers
remote. The fresh lead and place stay: without them the order rated lower here.

How strong: weak. One resume, one rater, 49 jobs, not held out. The rater was told to ignore pay, so
this metric can never count against removing pay (#Again, every job rated: "the ratings leave it out
on purpose"). The earlier, larger rating agrees on direction: each factor alone, asks parts good
picks from poor 0.50 of the time and pay 0.41 (1,007 rows, 4 fields). Here: title 0.79, asks 0.71,
match 0.68, fresh 0.60, pay 0.59 (124 pairs). The basis is the owner's call that fit leads; the
numbers check that the call does not cost fit.

Not measured again: `title`, `place`, `plain_title` and `fresh_first` were tuned with pay and asks in
the mean. Their figures in this doc and in `defaults.yml` describe the score of their date.

Kept from the pay factor, as one demerit said in the why line ("below your pay"): listed pay under
their floor (`best.under_floor`). It cost up to 0.07 of the score inside the pay weight and costs
0.15 now. Such a job is on the list only when the pay filter let it back in a thin week.

Not kept from the asks factor: halving for a seniority tag 2+ rungs above theirs. A demerit for it
was tried 2026-10-12 with no gain held out (#Judged again), and the tag is loose. The title rule
(`rank.mismatches`, "title above your level") still sorts such a job lower; the why line still says
"director level, above yours".

`status progress` compares sent jobs by fit (the stored match + title parts), never by the stored
total: a total from before this change weighed pay.

## Employers spread, copies sink

After the score, inside each freshness group: each job less `repeat` (0.1) per job from the same
employer placed above it, and less `twin` (0.5) when a copy of the same posting sits above -
same title + the same description opening (markup left out), or the same title + the same 3+
required asks word for word. Order only: `best` stays as scored, nothing hidden.
Why: 2026-10-11, same 1,200 rows: one employer held 2 of the top 10 (UnitedHealth Group), and
35 postings sat twice under two company names - an aggregator's copy (jobgether, himalayas) or
a brand + its parent (PlayStation Global / Sony Interactive Entertainment, Safelite / Belron);
every one read by hand was the same job. Ten picks across ten employers spread the bet; one
employer's system sees every application to it. Convention (recommender re-ranking, MMR), not
a study. Copies kept apart by `rank.collapse` (one row per company + title + place) - a
different company name means a different row there.

A job board's copy (`rank.BOARDS`) takes `twin` from the start when the employer's own copy is on the list, so the
own one leads whichever was seen first: the link goes where the application is sent. `rank.collapse` keeps the own
one too, unless only the board's lists pay. 2026-11-02, a React list of 2,436: about 25 board copies above their own, one
at #2 (Hims & Hers from jobicy, its own Ashby copy past #1,000) - first seen later, so it read "posted today". Boards held 10 of the
two lists' top 20. Top-10 nDCG (#Read from career-ops) 0.530 without, 0.532 with. Any source not named counts as the employer's own: today's order.

## Freshest first

Before the score: jobs posted in the last day (`fresh_windows[0]`) go first, best first among them.
Fewer than `fresh_enough` (5) there => the window widens - 2, 3, 5, 7, 14, 21 days - until it holds
that many; then the next group starts the same way. Older than the last window or age unknown = last.
Why: owner 2026-10-08, "start with 1 day and if not keep expanding" - top picks sat 5-7 days old while
19 open jobs had gone up in the last day; the `fresh` weight alone (0.15) let the other factors outvote a
week. Old postings are more often filled (`freehire.md` reality). Convention, not a study.

Only the first `fresh_first` (5) picks come from that window; after them every other job by score,
any age (`fresh` still weighs). Why: 2026-10-12, on a 375-job security list the last-day window
held about 60 jobs, mostly senior or off-field, and the whole top 10 came from it - a 5-day-old
"Security Analyst" against a security analyst's resume sat at #152. Top-10 nDCG (AI fit ratings,
below): 0.695 => 0.713 on the 4 tuning fields, 0.452 => 0.554 on the 5 held out; HR leader alone lost
(0.92 => 0.84 - its last-day jobs were strong). The owner's 2026-10-08 case (top picks 5-7 days old
while 19 went up in the last day) still holds: the lead 5 are the freshest. `fresh_first: null` =
every job in window order, as before.

No resume yet, or a posting w/ no required asks listed => match neutral 0.5; Today says once
"Add your resume for a better order".

## Why line

Plain words in the score's order: "Matches 8 of 10 asks · (title unlike your past work) · $160k
(meets your pay) · remote · posted 2 days ago", then any demerit reason. Never a number score.

When the one ask counted is the job search's years tag (no requirement lines, or none readable): "Asks 5+
years, you have them" / "Asks 8+ years, you have 6" (`best.years_only`). Before 2026-10-12 it said "Matches
1 of 1 asks" - read as a perfect match on the 4 in 10 postings that list no requirements.

## What counts as an ask

The job search tags each requirement line required or preferred; the tag is often wrong, so:
- **Wishes cut out** (`best.asked`): a line that is all wish ("Bachelor's in Accounting or related
  preferred", "MBA or CPA a plus") asks nothing; a wish inside a required line is cut ("6+ years
  (healthcare a plus)" asks the years). A part that also says required / must stays. 2026-10-12,
  7,249 required lines on 1,007 live rows: 217 all wish, 187 cut. Never "5 plus years",
  "competitive advantage".
- **Not on a resume** (`best.NOT_ON_RESUME`, counted neither way): also time zone + working hours,
  on-site / commute / relocation, "based in the US", travel ("travel up to 10%" - never "travel and
  expense reports", "travel arrangements"), hours a week, an employer's equal-opportunity statement.
  69 such lines read by hand, all right.
- **Years of what** (`backed`): a years ask is met only when the years are there AND half the words
  of what they are years of ("3+ years hands-on experience managing OneTrust" - before, any 3 years
  of work met it). "5+ years of experience" alone still needs the years only. 270 years lines where
  the years were enough, an AI asked whether the resume shows that kind of work: years alone agreed
  49% of the time, years + subject 75%; reading any one option of an "A, B or C" list 70-71%.
- **"IT" in capitals** = information technology (also "information technology" spelled out), never
  the filler "it": "Sr. IT Compliance Analyst" was a perfect title for an AML analyst.
- **A name of several words** (capitalised in a row, "of" / "for" / "the" between) is one tool, met
  when half its words are: before, "Uniform System of Accounts for the Lodging Industry (USALI)" was
  met by "Accounts" on any accounting resume. "/" splits names ("Excel/Google Sheets" = two);
  "-based" / "-driven" endings left out. 27 of 5,900 lines changed, read by hand.
- **A name of two words needs both** ("NIST SP 800-53" was met by NIST CSF, "Full Stack Developer" by
  any developer); a kind-of-thing word in a name is left out like "-based" ("HR Expertise", "NIST
  Framework", "Security Processes" - the name is the rest). "React.js" / "Node JS" = React / Node
  ("Node.js" was met by "Next.js", the "js" they share). "US" / "USA" / "United States" are no skill
  ("US payroll regulatory requirements" was met by "US GAAP"). Measured 2026-10-12: 540 required lines
  read by word overlap (60 per field, half met by the old rule, half not), each labelled by `claude -p`
  (Opus, high effort) "does this resume show it": agreement 0.741 => 0.765. Then 43 lines it changes
  that were never tuned on, labelled the same way: new rule right on 37, old on 6. Top-10 nDCG held
  out +0.001 / +0.002 (Sonnet / Opus labels), tuning unchanged.

## Measured as a whole (2026-10-11)

Same 1,050 live rows, fixture resume per field. `claude -p` (Sonnet), one run per field, rated each
job in the top 30 of 4 settings (108 jobs) 0-3 from the resume + the title + its required asks
(right work and meets most asks = 3; pay, place, age ignored). Top-10 quality (nDCG on those ratings):

| | finance | HR leader | front-end |
|---|---|---|---|
| before 2026-10-11 (no prior, title, spread) | 0.06 | 0.68 | 0.46 |
| + `match_prior` 2 | 0.27 | 0.73 | 0.45 |
| + `title` 0.25, spread (now) | 0.72 | 0.81 | 0.75 |

Title 0.4, match 0.5, prior 4 or pay 0.1 moved no field more than a few points either way: left as they were.
An AI's ratings on one resume per field - a check on direction, not a study. Not tried: a demerit
for meeting a third or less of 4+ asks - word overlap reads 150 of 498 front-end rows that low.

### Again, every job rated (2026-10-12)

1,007 live rows, 4 fields, every candidate job rated 0-3 by `claude -p` (Sonnet; 19 runs of 60 jobs,
each closed when done) against one fixture resume per field: senior accountant (finance search), HR
director (HR leader), front-end engineer, video editor. Top-10 nDCG, average of 4 fields:

| | avg | finance | HR | front-end | video |
|---|---|---|---|---|---|
| start of 2026-10-11 | 0.466 | 0.16 | 0.69 | 0.45 | 0.56 |
| + prior, spread | 0.507 | 0.26 | 0.79 | 0.43 | 0.56 |
| + title 0.25 | 0.636 | 0.41 | 0.85 | 0.68 | 0.61 |
| + names, wishes, not-on-resume lines | 0.644 | 0.44 | 0.85 | 0.68 | 0.61 |
| + own titles half | 0.654 | 0.48 | 0.85 | 0.68 | 0.61 |
| + title 0.5 (now) | 0.685 | 0.51 | 0.92 | 0.71 | 0.61 |

Each factor alone, how often it puts a job rated 3 above one rated 0-1 (0.5 = a coin): title 0.86,
match 0.78, fresh 0.61, asks 0.50, pay 0.41 (better-paid jobs sit above their level more often; the
ratings leave pay out on purpose). Pay left the score on 2026-12-11 (#Fit first).

Tried, not kept (no gain): each word weighed by how rare it is among the list's asks (0.642); level
read from the posting's + their own titles when the tags are missing (0.653 vs 0.654); without
freshness groups 0.625 (they stay - and the ratings ignore age, which favours dropping them).

### Held out (2026-10-12)

The weights above were set on those 4 resumes; 5 more were never tuned on: security analyst
(security search), program manager, AML compliance analyst, junior front-end (front-end search),
FP&A analyst (finance search), each with the career level its resume shows. 1,451 jobs rated the same
way. Top-10 nDCG: start of 2026-10-11 0.351, before `fresh_first` 0.452, now 0.554 (security 0.16 =>
0.40, compliance 0.22 => 0.45, FP&A 0.29 => 0.68). Own titles at half was slightly worse held out
(0.348 => 0.323 at title 0.25) - kept, title 0.5 more than covers it, watch it.

Tried, not kept: a degree's subject vs the subject asked (77% vs 76% agreement with the AI on 184
lines - it calls Finance close enough to Business, words can't); title read by its best part or its
first part (split at "," / " - "; worse on all fields); a freshness window counting only good-looking
jobs toward `fresh_enough` (one field gained, nothing held out).

### Judged again by a stronger AI (2026-10-12)

Every label above came from Sonnet at default effort, so the gains might partly fit its quirks. The same
46 prompts (2,454 jobs, 9 resumes) were run again by `claude -p --model opus --effort high`. Agreement
with Sonnet: same rating 70%, within one 99%, weighted kappa 0.84 (0.73 security - 0.90 video). Opus
rates a little higher (+0.08 to +0.33 a job), mostly 0s Sonnet gave that Opus calls 1.

Top-10 nDCG, start of 2026-10-11 => now (`fresh_first` off in brackets). "Tuning + level" = the 4 tuning
resumes with the career level their resume shows (setup always asks it; the tuning set had none):

| labels | tuning | tuning + level | held out |
|---|---|---|---|
| Sonnet | 0.466 => 0.713 (0.695) | 0.448 => 0.739 (0.688) | 0.351 => 0.555 (0.452) |
| Opus | 0.551 => 0.772 (0.778) | 0.533 => 0.803 (0.784) | 0.409 => 0.689 (0.553) |

What holds: every gain since 2026-10-11, on both judges. `fresh_first` 5: held out +0.10 / +0.14, tuning
+ level +0.05 / +0.02; on the tuning set without levels Opus has it 0.006 behind. HR leader loses under
both judges (0.92 => 0.84 Sonnet, 0.95 => 0.82 Opus) - its lead 5 rate 3, 3, 3, 2, 3, the loss is a VP
role and a clearance job further down; finance without a level loses too (Opus 0.70 => 0.62). Kept: the
held-out gain is the larger one, and the ratings ignore age, which favours dropping it. Tried 3 / 7 / 10:
3 ties 5 held out and loses HR leader more (0.70 / 0.75), 7 loses held out (0.51 / 0.63). Title 0.5: best
held out under both (0.25 / 0.35 / 0.5 / 0.7 / 0.9 = 0.488 / 0.504 / 0.554 / 0.531 / 0.526 Sonnet; 0.607 /
0.635 / 0.687 / 0.666 / 0.655 Opus); Opus tuning prefers 0.35 (0.785 vs 0.772) - kept at 0.5.

Tried, not kept (held out no better, both judges):
- A capped bonus for preferred asks the resume backs (weight 0.03-0.1, cap 2-5): every setting lost,
  0.01-0.06 held out. Caveat: the rating prompt shows required asks only, so it can't reward this.
- A demerit for a level 2+ rungs above theirs, on top of the halving the asks factor then gave it: where it fires the jobs rate
  lower (frontend-jr 0.36 vs 1.11, Opus), but held out +0.001 / -0.004 at 0.05-0.25 - few reach the top 10.
- A degree "or equivalent experience" met by the degree at that level: the line reading agrees with the
  AI (35 of 38 such lines met; 94 of 108 changed lines right) but held out loses 0.008 / 0.010, security
  0.40 => 0.36 - every security posting carries the line, so match tells them apart less; read as "can't
  tell" loses too. The subject words in them help the order even when the line itself is met.
- An "A, B and C" list of tools met only by half of them (0.741 => 0.724 on the 540 lines); a share of
  2/3 or 0.6 of an ask's words (0.724 / 0.731); the 25 commonest ask words left out (no change); RESTful
  read as REST (4 right, 5 wrong of 9 changed lines).
- Title: generic words ("Group", "Corporate", "Expert") left out - the unmet title words on well-rated
  jobs are field words ("partner" for HR, "producer" for video), not generic ones.

## Two lists (2026-10-23)

Owner: "not just one best to apply list, but two - one for remote and one for nearby". Today + the chat
brief show "Best remote jobs to apply to" and "Best jobs near you to apply to" (`best.lists`): remote =
`work_mode` remote, nearby = the rest (hybrid, on-site, untagged). Each list scored on its own - freshness
windows, employer spread inside it - in their where-first order (remote first when
their first tier searches remote). One kind only => one "Best to apply next" list, as before.
`rank --best --where remote|nearby` = one list (its "Show more" words). Today shows 20 of each, the rest in the chat
(owner 2026-11-03: "20 for remote and 20 for nearby for everybody"; was 10); a list short of 20 widens its age limit
(`rank.age_min_jobs`), jobs already acted on and titles naming an avoided skill not counted. Fewer only when the search holds fewer.
Window's Today page (2026-10-29, owner: "combine into one section ... tabs all | remote | nearby"): the two
lists drawn as one "Best jobs" section, tabs All · Remote · Nearby stuck to the window's top while the list
scrolls (`app/vscode/today.js` bestTabs). All = the two lists in turn, the where-first one leading - no new
order, each list's own kept; each tab its own "more" line (All: "show me more jobs to apply to"). Tab picked
kept across redraws. Today.md + the brief keep two headings (no tabs in Markdown or chat).

Inside one list the tier order says nothing, so `where` reads as **place** (weight `place`, 0.3):
- remote: open to where they live (`best.open_to`; home = their resume's state, plus every city tier's
  `states`): 1 US-wide, "or Remote", or names their state; 0 abroad ("Remote Canada", "Lisbon"),
  `countries` w/o us, "West Coast", or remote in another state ("Remote - Texas", "US Remote - Arizona");
  0.5 an office in another state or a city alone ("Tampa, FL, United States", "San Jose") - can't tell.
- nearby: office in their area (`best.near`): 1 location names a tier city or state; 0 names only a
  place elsewhere ("Toronto, ON" filed under New York City - city tags are loose, `freehire.md`); else
  the share of its city tags that are theirs ("Manhattan, United States" + [New York City] = 1,
  "United States" + [New York City, San Francisco] = 0.5).

Measured: 826 live front-end rows (the front-end profile's passes, remote US + a 19-city North Jersey / NYC
tier w/ states NJ, NY), two resumes - senior Vue engineer in Jersey City (`resume/master.example.yml`,
career level senior) and a junior React developer in Hoboken (career level entry). Every job rated by
`claude -p` (Sonnet) for fit 0-3 (as above) AND place: can they work it from home (remote open to a
New Jersey resident, or an office they can commute to). Gain = fit when place yes, fit - 1 unclear, 0 no.
Top-10 nDCG (remote / nearby):

| | senior | junior |
|---|---|---|
| one list, then split by kind | 0.108 / 0.287 | 0.530 / 0.602 |
| each list scored on its own | 0.203 / 0.314 | 0.606 / 0.571 |
| + place 0.3 (now) | 0.205 / 0.314 | 0.662 / 0.649 |

Place 0.15 / 0.5 / 0.8 / 1.2: junior 0.620 / 0.662 / 0.658 / 0.656 remote, 0.571 / 0.639 / 0.622 / 0.622
nearby; senior unmoved at any weight (its top 10 are all open to them - its loss is fit, below). The
AI's place vs `open_to` on the 549 remote rows: read 1 => 350 yes, 43 unclear, 7 no; read 0 => 36 no, 10
unclear, 7 yes; read 0.5 => 47 unclear, 33 no, 16 yes. Nearby (277): read 1 => 233 yes, 18 unclear, 0 no;
the AI calls nearly every nearby row workable (an office list naming New York City), so `near` moves little.

Second judge: each list's top 10, old vs now, rated again by `claude -p --model opus` - average gain
(Sonnet / Opus): senior remote 0.7 / 0.7 => 1.0 / 0.9, nearby 1.2 / 1.5 => 1.4 / 1.5; junior remote 1.8 / 1.6
=> 2.3 / 1.7, nearby 1.9 / 1.9 => 2.0 / 1.9. Same direction, smaller under Opus.

`fresh_first` 0 / 3 per list: senior remote gains (0.29 / 0.21), every other list loses - kept at 5.

Held out (never tuned on): a mid-level full-stack Angular engineer in Newark, plain past titles ("Software
Engineer II"), career level mid. One list then split => each list on its own (+ `plain_title`, below): remote
0.364 => 0.347, nearby 0.246 => 0.262; `place` alone 0.269 => 0.347 remote. The loss: each list placed pay
among its own jobs only - remote and nearby pay apart (NYC offices pay more), so a remote job's pay was read
against remote jobs alone. Pay placed among every job: remote 0.415, nearby 0.283
(senior 0.329 / 0.342 => 0.328 / 0.350, junior unchanged). Also tried, worse: the whole pool scored as one
list (one freshness window, one employer spread) then split - senior remote 0.261, junior 0.627 / 0.581;
no employer spread - junior nearby 0.544. A check on direction, one resume each - not a study. Pay is not
weighed now (#Fit first).

### Distance (2026-10-26)

Owner, North Jersey, New York City area search: "pay is important but so is distance" - every nearby
job scored the same place (1, a tier state named) whether 8 miles off (Jersey City) or 33 (Stamford).
Now `near` reads miles when it can (`app/places.py`): straight line from their home (`home_address`
city + state, else the resume's town) to the job's nearest office its location names, else its city
tags; 1 at `near_miles` (10) or closer, 0 at `far_miles` (40), straight between. A town named w/o a state
is read in the tier's `states` ("Newark, United States" in a New York City area search = Newark NJ),
else the biggest of that name. Town list: GeoNames cities1000, US rows (17,343 towns of 1,000+ people,
CC BY 4.0, `app/us-places.tsv`). Office or home unknown => the reading above. The line says it:
"Jersey City, 8 miles from home" - the office measured, not the job search's first city tag (one
New York job read "Los Angeles").

Live, 93 nearby jobs on the owner's list: 93 placed - New York City 75 (11 mi), Jersey City 8 (8), Livingston,
Manhattan, Iselin (19) 1 each, and 7 whose only office is far (Albany 128 mi; Pittsburgh, Chicago, Los
Angeles, Mountain View ...) - city-tagged New York, now 0 for place, at the foot of the list.
Cut-offs are convention, not a study: 40 straight-line miles is an hour or more by road or rail around a
big city. Not re-rated by an AI judge (#Two lists) - a check on direction, one user's list.

### Level words for a mid-level user (2026-10-26)

Owner: "senior jobs are hard to get ... software engineer 1, 2, 3 preferred". `career_level: mid` read only
director / VP / chief as above; now Senior, Sr, Lead, Principal and Staff too (`rank.LEVEL_MISMATCH`) - one
demerit, never hidden; numbered II / III never. Words that name no level are read out first, for entry and
mid (`rank.ENTRY_TITLE_KEEP`): shift lead, lead generation, senior living / care, member of technical staff,
staff accountant / nurse / auditor. Hiding Senior titles outright stays the user's call (`blocklist.title_phrases`,
counted first: `rank --would-hide senior`).

### Plain software titles (2026-10-23)

Senior lists stayed low: its own past titles are plain ("Senior Software Engineer"), so every plain
"Software Engineer" posting met its title word for word - the top 10 held them, the AI rated them 1 of 3
(back-end work, often). Now a plain software title whose required asks never name their kinds of work
(`rank.software_kinds`, by role or stack: "front-end", "React", `software.ROLE` / `LANGUAGE`) keeps
`plain_title` (0.6) of its title fit (`best.plain_unnamed`). Of 322 plain titles in the 826 rows, asks
naming the kind rated 1.06 for the senior, the rest 0.74 (junior 0.46 / 0.28).

| top-10 nDCG (remote / nearby) | senior | junior |
|---|---|---|
| before | 0.205 / 0.314 | 0.662 / 0.649 |
| `plain_title` 0.6 (now) | 0.329 / 0.342 | 0.662 / 0.649 |

0.3 / 0.5 / 0.7 the same; 0.8 senior 0.305 / 0.342. Junior unmoved: its own titles say front-end, so plain
titles already scored low. Held-out mid-level resume (above): 0.287 / 0.238 => 0.347 / 0.262, same at 0.4-0.8.

Tried, not kept:
- Every plain title cut (no reading of its asks): senior 0.341 / 0.349 at 0.6, but 0.442 / 0.286 at 0.4 -
  swings w/ the weight; junior remote 0.662 => 0.637.
- Asks or description naming the kind: senior 0.224 / 0.301 - nearly every description names front-end
  somewhere (221 of 322).
- A title naming their kind read as a full title fit (`max(fit, 1)`): by `rank.software_kinds` junior remote
  0.662 => 0.506, nearby 0.649 => 0.406 - it lifted "Full Stack Engineer" titles their resume never names;
  by the kinds their own summary + titles name, junior nearby 0.703 but remote 0.518; gated on level, no
  better (seniority tags mostly missing).

## Shown

Today page + side panel: 10 per list (owner 2026-10-11, was 5). Chat brief: 3 per list. Morning email: up to `alert.DIGEST_CAP`. The rest: "show me more
jobs to apply to".

## Read from career-ops (2026-11-02)

Owner: "check how career-ops filters / sorts jobs, take the best parts". Repo read at `1ebef70` (MIT): `scan.mjs`, `jd-years.mjs`,
`detect-reposts.mjs`, `closing-soon.mjs`, `classify-tier.mjs`, `role-clarity.mjs`, `filter-audit.mjs`, `rank-pipeline.mjs`, `modes/oferta.md`. Its order
is an AI's 1-5 per posting; its filters are hard drops (title, place, years, salary, visa). Nothing here hides a job: what it reads, we sort by.

Measured as a whole: 2,046 live rows of 6 fields, 8 resumes (senior / mid / junior front-end, HR leader, security, program manager,
video, AML compliance), never tuned on; no weight changed. Top-10 nDCG (`claude -p`, Sonnet, every top-30 job rated 0-3, the years a posting says shown):

| | base | now |
|---|---|---|
| senior front-end | 0.437 | 0.409 |
| junior front-end | 0.445 | 0.628 |
| mid front-end | 0.817 | 0.817 |
| HR leader (remote / nearby) | 0.571 / 0.418 | 0.571 / 0.418 |
| security | 0.608 / 0.424 | 0.602 / 0.465 |
| program manager | 0.519 / 0.564 | 0.519 / 0.564 |
| video | 0.679 / 0.438 | 0.679 / 0.476 |
| compliance | 0.451 / 0.301 | 0.471 / 0.300 |
| average | 0.513 | 0.532 |

Second judge, each top 10 rated by `claude -p --model opus`: average rating 1.63 => 1.62, flat (Sonnet 1.42 => 1.46): junior +0.2, security remote
+0.2, senior + mid front-end -0.2 each. So: a clear gain for someone junior, no change in fit overall - a check on direction, one resume each. Most
lists move one or two jobs. What's taken is taken for what the ratings can't see: a why line that says what the posting says, the employer's
own link, no relisted job shown as new. Fit ratings ignore all three.

### Years from the posting's text

Of 2,436 rows on one list, 596 list no requirements and 506 more no years line; the job search's tag stood in. It reads sub-bars: 2 on "8+ years ... at least
2 on platform teams", 4 on "12+ years ... at least 4 of people management", so the why line said "Asks 2+ years, you have them". `posting_years.asked`
reads the posting's text, rules from career-ops' `jd-years.mjs`. 180 postings where the readers disagree (hard ones, no line says years), `claude -p`
(Sonnet) asked the overall bar; tuned on 87, held out 93:

| right of 93 held out | |
|---|---|
| the tag | 26 |
| career-ops' lowest figure | 43 |
| first bar stated | 61 |
| now: first bar + doing-words after the years + a wish after the figure read as about what follows + one skill's years when nothing else | 75 |
| now, else the tag | 63 |

So the first bar, not career-ops' lowest (theirs gates a hard drop, where a wrong reading hides a job; here it orders) - the lowest only among degree paths
or levels offered as alternatives. No bar read => no ask, never the tag: 23 of 93 tag readings where the AI found none. The tag is left for postings with no text
(under `rank.THIN_POSTING`). `rank.asks_beyond` reads it too: an entry-level user hears "asks 5+ years" off a posting with no lines. Top-10 nDCG 0.526 tag, 0.532 text.

In the lines too (`knockout.years_asked`): "1.5+ years" read as 5 (6 lines of 15,646), years offered in place of a degree no longer an ask of
a degree holder (6 lines).

Tried, not kept: counting the years only when they fall short (a met "2+ years" says little): average 0.527, mid front-end 0.817 => 0.693. A demerit for
years 3+ or 5+ beyond theirs (career-ops' `experience_filter` band): 0.537, all of it one list's one job; every other list unchanged.

### Acted on before

A job they saved, sent or passed on comes back: a new link, so the slug and link checks miss it, and it reads as new. career-ops dedupes by company + role against
its history (`scan.mjs`) and keeps same-role cooldowns. Here, for `again_days` (90, its repost window - convention):
- the same title at that employer: one demerit, the why says it ("you applied for this title here 12 days ago", "they said no to this title ..."). Never hidden:
  a sibling opening shares the title. Same title = the same set of words, `detect-reposts.mjs`' title identity: its fuzzy match read "Solutions Engineer - Munich" vs "- Berlin"
  as one. 2026-11-02, one user's 72 acted jobs vs 2,436 open: 4, one a "no" 11 days back; with bracket parts left out, 2 more that were other teams, so they stay in.
- any other job there starts one `repeat` down: 122 open rows. Spreads the bet, as #Employers spread. A job marked closed says nothing about the next.
- the same posting under another company name (`posting_keys`, #Employers spread: a job board's copy, a brand + its parent):
  one demerit + `twin`, the why names the name they acted under ("you applied for this same posting under LegalShield 5 days ago").
  2026-11-10: a Himalayas copy under PPLSI of a LegalShield Workday posting sent 5 days back sat #1 on the remote list - other
  name, so the title check missed it, and its own copy was off the list (acted on), so `twin` had nothing above it. With it: #52 of
  63; one more caught on the same 101 open jobs (Disney / Disney Entertainment and ESPN, 40 days). Never hidden, as above.

The morning email reads it too (`alert.unseen_ranked`): a relisted job never arrives as new without saying so. Fit ratings can't show this: their resumes have no history.

### Closing dates + sponsorship

- A closing date the posting states (`rank.closing_date`, from `closing-soon.mjs`, MM/DD only when it can't be DD/MM): passed = a ghost doubt, said ("its closing date has passed (Oct 14)") -
  the job search still lists them open. Within 14 days: said ("closes Nov 14"), no score. 2,046 rows of 6 fields: 18 state one, 3 passed; 2,436 software rows: 9, 6. Rare, cheap. "Open until at least" isn't one.
- "We can't sponsor" in a posting's own words when the tag is empty (`rank.NO_SPONSOR`, `scan.mjs` `DEFAULT_VISA_NEGATIVE`), only for those who need a sponsor: 65 more on 2,120 untagged
  rows beside 211 tagged. 30 of 30 sampled read right; "with or without sponsorship" read out.

### Read and left

- `rank-pipeline.mjs`, its AI score per posting: needs an AI running at every job check, with no one there.
- Contractor wording ("1099"): 22 of 2,436, 13 tagged contract already; of 3 tagged full time, one says "No 1099".
- Language order: 2 of 2,436 not in English.
- `classify-tier.mjs`: a title's tier, Associate rules included. `rank.LEVEL_MISMATCH` + `ENTRY_TITLE_KEEP` read the same.
- `role-clarity.mjs`, description quality as a ghost sign: career-ops itself says it reports only, no effect on its score; nothing shows it parts fit from unfit.
- `filter-audit.mjs` (which title words earn their keep): a search-settings tool, not an order. Worth a look if settings tuning needs one.

## Rejected

- Keyword-density score vs the posting: rewards stuffing, which `resume/bullets.md` rejects.
- Hiding low scorers: order only; their search settings decide what's on the list.
- GitHub job tools reviewed 2026-10-11 (JobSpy, JobFunnel, Resume-Matcher, AIHawk forks,
  career-ops, InternPilot): most only collect jobs or ask an AI for a 1-10 score per job - no
  formula to copy. Taken: employer spread + copy detection (JobFunnel removes copies by
  description similarity), title fit (career-ops' title filter, here graded against the resume). Tried,
  not kept: a capped bonus for preferred asks backed (2026-10-12, below). Not yet: a score-band vs
  interview-rate report from their own statuses (career-ops `calibrate`, advisory, needs applications first).
- Reply-rate report: built as `status progress` (on request only). Score band vs reply, plus speed,
  staffing and list-vs-pasted: a verdict only at p < 0.05 (Fisher's exact) with 5+ replies on each
  side, else "no clear difference yet". Waiting jobs are never no-reply; catch-up days left out.
