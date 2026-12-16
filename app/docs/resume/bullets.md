# Bullets - what a line has to do, and what the evidence actually supports

Checked 2026-09-22 vs career centres (Harvard, MIT, Emory, Berkeley, Arizona, UConn), ATS vendor
docs (Greenhouse, Lever), screening data (HireRight 2025), recruiter surveys. Each rule names its
basis; thin basis says so. Scope: claim text `lint.py` sees (bullets + summary); page geometry ->
`typeface.md`.

Rejected: [What did not survive](#what-did-not-survive),
[Considered, not mechanised](#considered-not-mechanised); retired/softened 2026-09-24:
[Reviewed 2026-09-24](#reviewed-2026-09-24). Read before re-proposing a rule.

## The thing that decides it: precedence

**Accuracy > Substance > Relevance > Clarity.** Lower tier never justifies breaking a higher one.

Guards one failure: a lower rule manufacturing a higher breach (demand a number the writer lacks ->
number invented). So each rule = **enforce** (code decides) or **report** (code names, only the
writer fixes). No rule that pressures invention is enforced.

---

## Tier 1 - Accuracy

Can cost the offer, not just the interview. Claims a third party checks.

| Rule | Basis | |
|---|---|---|
| Employer, title, dates match verification | HireRight 2025 (1,000+ HR/talent pros): over 3/4 of businesses asked found discrepancies in the past 12 months; most common: undisclosed criminal records, education, work history. Work history checks turned up mismatches most often in every region (72% of respondents APAC, 64% EMEA; Sept 2025 release); rate 9.9% (FY21) -> 14.3% (FY24). Role length = field most likely checked. Mirrored posting title = suffix user confirms, never a level their title lacks: "Staff Nurse (Nurse Manager)" claims a promotion. Headline title (top line) becomes the posting's on every copy: a label, not a record - same limits, level vs the role(s) held now; "Senior" from years in the work (posting's ask, 5 floor, 8 unstated), asked; never another level (`page-format.md` #The headline). | enforce: `title-changed`, `employer-changed`, `dates-changed`; `tailor.check_selection` fails a `title_mirror` not whole words of the posting title or adding a level word (`tailor.SENIORITY`: Senior, Lead, Principal, Staff, Manager, Director, Head, Chief, Supervisor, Architect, VP ...; grade numeral at the end, upward only); `check_headline_title` the same for the top line |
| Overlap fine; **unlabelled** overlap isn't | National Resume Writers' Association: "concurrent roles are not frowned upon." Same employer -> stacked titles; different -> marker (part-time, freelance, contract), else reads as date mistake. | enforce: `role-dates-overlap`, incl. same-employer case; a marker in either title or employer (`lint.CONCURRENT`: freelance, part-time, contract, self-employed, consultant, per diem ...) is the label - no warning (2026-10-09: it warned on a "Freelance Video Editor" overlapping the news job it grew out of) |
| Every number defensible in interview | Insight Global 2025 (Atomik Research, n=1,005 US HR + talent leaders, Oct 2024): 88% say they can tell AI-written applications, 54% would care; names no tells. No controlled study of an undefendable number's cost: consensus + adjacent fraud data. A qualifier is part of the number: "about 120" defended as "120" is a claim nobody made. | enforce **in tailoring**, and in resume-gaps' contract: a number the old line or the user's answer qualifies (about, approximately, over, more than, nearly, up to, under, ~, + ...; not before a time unit: "over 3 years" says when) fails written bare, and so does a bare word the source only says as co- ("co-led" -> "led") - `lint.dropped_qualifier`, 0 reports on 2,198 tracked lines vs themselves (2026-10-10). Tailoring + letter prompts say keep it; their checks don't yet. Note below |
| Year in a bullet inside the role's dates | No external source; internal consistency. Jobscan 2026 runs against it (dates on header, not bullets). | **report only** - see [Considered, not mechanised](#considered-not-mechanised) |
| No uncheckable grade | Berkeley: "minimize the use of adjectives and adverbs"; Arizona: "better to be clear than be complicated". *Advanced, best-in-class, world-class, industry-leading* carry nothing; the fact behind them does. Word-ban lists = resume-product blogs; defensible core is substitution. **Grade word inside a term isn't a grade** (*Advanced Cardiac Life Support*, *advanced practice nurse*). | enforce: `unmeasurable-grade`, skipped when facts or posting use the word |

**Where numbers are actually born.** `unresolved-entity` FAILs a tailored number in no master
claim. Nothing checks master itself - where numbers enter - beyond resume-gaps (each number from
the old line or the user's answer, its qualifier kept); no code tells recalled from guessed.
`round-metric` catches only generated `10|15|20|25|30|40|50|100%` absent from master (eight values).
A human still vouches for every master figure.

## Tier 2 - Substance

What earns the line its space.

| Rule | Basis | |
|---|---|---|
| Bullet carries **evidence**: outcome metric, else scope (how many / large / often, source known to writer) or named qualitative result (approval won, process adopted, audit passed). None -> reported, never filled. A digit is no evidence by itself: a date, clock time, ratio, picture size or name (Sony FX3, 9:16, 4K, "Jan 2022 - Jun 2023") says no how many (`lint.has_count`, [Video resumes](#video-resumes-2026-10-09)). | Most contested point. MIT PAR ends in a result; Emory: "Action Verb + task, resulting in quantitative outcome". But **Arizona: not every bullet needs a numeric result** ("whenever possible"). Emory splits *scale* from *results* questions: scope alone = quantified. | **report** - proxy `specificity` |
| **Every clause adds something new.** Fails when true of any instance ("a component library, so new screens assemble from existing pieces"), restates the opening, or true of anyone in the role ("shipping features end to end"). | Mirror of Tier 1: true by definition -> conveys nothing, spent words at 7 s. Arizona warns against bullets to "sound professional". Duty dressed as outcome - Harvard, Emory, Berkeley rank last. | **report**: `empty-clause` WARNs, purpose-clause form only (*names nothing specific*, not *adds nothing*); other forms report |
| Achievements over duties | Most consistent rule found, no dissent. Harvard: "not demonstrating results" a top mistake; Emory: "daily job duties and tasks" heads "do not include"; Berkeley: "the impact that your work had". | **report** - lives in facts, not shape |
| Scope vs change numbers differ; all-one-kind role worth noticing | Emory "Scale" vs "Results" questions; MIT scale ("over 100,000 data points", "size of your department, event, budget") vs % change. Both quantify. | **report only** - enforcing demands a scope number; Tier 1 wins |
| No hedged opener - **unless the hedge is the truth** | Arizona cuts "helped to", "worked on", "responsible for". Dissent: UConn *recommends* "assisted", "collaborated" - objection is the opening, not the word. Own "assisted with" -> "performed" = ownership claim (next row), Tier 1. | **report**: `hedge` WARNs, quiet when another fact uses it. Prompt keeps sourced hedge, bans upgrades (assisted -> performed, coordinated -> led, member -> lead) |
| Ownership matches actual role | Screening red flag: "led" work merely joined, "managed" w/ no reports, team result as personal. Surfaces at reference checks. | **report only** - measured 100% false positives (below). `tailor.py`: never upgrade the candidate's part |
| No two bullets on one template | No source found naming repeated sentence structure as a tell: Insight Global 2025 reports 88% of hiring managers say they can tell AI-written applications, 54% would care, but lists no tells (report re-read 2026-10-03). Convention: varied openings read as distinct work. | partial: `same-verb-opening` compares first words. **No shipped check measures syntax.** `uniform-bullet-length` = word-count spread, unmeasured |

## Tier 3 - Relevance

Getting in front of a person.

| Rule | Basis | |
|---|---|---|
| Posting's literal term for anything searched (tools, certifications, licences, titles, hard skills) - **only for what the candidate has.** Replaces wording, never introduces a thing; unbacked term = gap to report. | Mechanism = recruiter *search*: Greenhouse Boolean (AND/OR/NOT, quotes, wildcards); Lever matches variations, **not** acronyms; Jobscan ATS Usage Report 2026 (vendor detection, Fortune 500 career pages): 97.4% on a detectable ATS; Jobscan State of the Job Search 2025 (vendor survey, 384 recruiters, Feb-Mar 2025): 76.4% filter applicants by skills, 55.3% by job title. | already in `tailor.py`; `unresolved-entity` + `inferences` enforce possession |
| Don't write for an auto-rejecter | "75% auto-rejected" = Preptel, defunct vendor, no method. Enhancv 2025 (n=25 US recruiters): 92% no auto-reject on formatting, content or design; the other 2 auto-reject on match or experience thresholds (+ 1 Phenom recruiter w/ a score cutoff, same page); 84% rely on knock-outs. Density not a score. **Knock-outs real but narrow**: work authorisation, licences, location, minimum qualifications, long gap (HBS/Accenture 2021 *Hidden Workers*, `schema.MAX_GAP_MONTHS`). | report: `knockout.shortfalls` - years, degree, and a licence or certification (CPA, CAMS, Series 24 - `credentials_asked`, 2026-10-09: 6,990 compliance + 5,003 risk + 7,069 other required lines, 143 reads hand-checked after 14 kinds of misread were fixed; an exam part - "FRM Part I" - holds nothing; "at least one certification" vs no certification or licence anywhere in the resume details, `certification_asked`, 2026-12-16: 2 of 8,816 unique required lines on one job list, both true) a required line asks that the resume visibly misses, quoted before tailoring + in the report; never a score or a block. Measured 2026-10-01: 104 live postings (4 fields), 668 required lines, 51 years + 24 degree reads, 0 misread |
| Lead each role w/ bullet most relevant to **this** posting | Indeed: most important at top. Berkeley: follow "the order or priority that the employer has stated in their position description". | already in `tailor.py`; `lead-bullet-weak` warns: opener no number, later one has |
| Bullet counts follow relevance, recency breaking ties | Emory flat "3-5 bullet points below each role"; taper backed by no source or data: convention. `tailor.py` ladder (3-5 recent, 6 max, 2-3 older) ranks by relevance: role proving a *required* item keeps those bullets; oldest -> 0 only if it proves nothing required. Every proven required item on page, leading its entry (Berkeley). `bullet-taper` catches *inversion* only; even spread passes. | soft; `bullet-taper` WARN |
| 10-15 years, older only if exceptionally relevant | Indeed, Monster, Coursera: relevance + age-discrimination exposure. Consensus, no study fixes cut-off. Drop only from list end, ended 15+ years ago (`tailor.OLD_ROLE_YEARS`); mid-career drop = date hole (gap, below). | enforce: `check_selection` fails other drops |
| Level readable from scope the candidate has (team, budget, volume, scale). Absent -> unsignalled; never adjust verb or number to reach a level. | Screening checks "the seniority and ownership the job needs". Practitioner heuristic, not measured. | **report only** |

## Tier 4 - Clarity

Surviving one pass at scanning speed.

| Rule | Basis | |
|---|---|---|
| One idea, one sentence - **unless the page disagrees** | UConn: "one sentence, typically 1-2 lines"; MIT: "bite-sized chunks ... 1-2 lines"; Emory: at least one full line, two max. **`line-fill` + `pages` are FAIL gates; this is style:** splitting a filled line at its semicolon measured 87% -> 65% row + 21% stub (floor 40%). Page wins. | in `tailor.py`; **never enforce a sentence count** |
| Required certifications under the summary | Knock-out (Tier 3) must be found on first pass, not page two's foot. | enforce: `tailor.page_model` moves Certifications up when a requirement names a held one (full name or bracketed short form) |
| Assume ~7 s first pass | One vendor's studies: The Ladders 2018 press release - 7.4 s, up from 6 s in its 2012 study; 2018 sample not stated. The 2012 report: **30 recruiters**, eye-tracked over 10 weeks. Both opened 2026-10-03. Not peer-reviewed, one vendor, no replication. Every "6-second scan" traces here. Buys headings, titles, each role's first bullet. | n/a |
| Acronym expanded at least once | Lever search misses acronyms (Jobscan's Lever guide, 2026; Lever's own help pages don't say). Gloss once per page. Employer-internal jargon -> replaced, not glossed. **Vs Tier 3: does the reader's field write it that way** - specialist term keeps spelling, internal shorthand doesn't. | in `tailor.py` (only place posting is known) |
| Every number names what it counts | Modelled in every Emory + MIT example ("over 100,000 data points", "4 team members"), never stated. Baseline strengthens a % ("18 minutes to 7") - **report missing, never demand:** often a former employer's figure. | **report** |
| Uniform bullet punctuation | No source; consistency. Real master ends claims w/ period, `master.example.yml` none -> mixed page. | `tailor.py`: follow master |

---

## What the page cannot fix

Outside bullet wording; outranks it.

**Layout beats wording for machine readability.** Ladders 2018 (vendor eye-tracking): multi-column, clutter, missing headers
and job titles sank resumes - same as ATS guides flag (tables, text boxes, graphics,
header/footer). Jobscan parser pass rates: 88% Workday, 91% Greenhouse, 93% Lever. `render.py` ->
single-column, heading-led; render gates check tables, images, header/footer text.

Readable != filled in. Forms (Workday, iCIMS, Taleo, SuccessFactors) fill fields from *line shape*
(heading, then detail). Measured on Workday, 2026-09: `BA, Field | School` -> school "Field |
School", Degree empty ("BA" not on its list), "<Town> CC" unmatched. So `render.py` prints
institution on its own line, spelled-out degree + field under (`DEGREES`); `entry-lines` re-reads
each PDF for whole heading + detail lines; `abbreviated-school` warns. Workday Skills box often
empty regardless (own skill list only) - form, not file; convention, unmeasured.

Languages: own `Languages` heading, each w/ its level in brackets (`Spanish (Fluent)`), never in
Skills. One per entry in the file; the page prints them on one row, comma-separated - each still
pairs w/ its own level, which is what parsers store (unmeasured which layout parses better). Parsers store language + level (Textkernel data model); Jobscan, Indeed: name-then-level,
standard scale (ILR US government, CEFR Europe). "English and Spanish - fluent in reading, writing
and speaking" pairs level w/ one or neither. Vendor docs + convention, unmeasured.
`language-level` warns; level asked, never guessed.

**Gap length matters; a reason line is their call (evidence mixed), never erases it.** `schema.MAX_GAP_MONTHS` = 6 flags,
`LONG_GAP_MONTHS` = 12 raises the note (`gap_note`):
- Filters: Hidden Workers (HBS/Accenture 2021) Fig 7 - 48% of execs whose software ranks or
  filters said it filtered middle-skill candidates on gaps over 6 months. US/UK/DE pooled,
  self-reported, 2020. *One big survey, self-report.* Not "half of all employers".
- Length: D'hert/Baert/Lippens 2026 meta-analysis (~67k applicants, 7 countries pooled) - 1-6
  and 7-12 months n.s., 13-18 months -21% callbacks, 19-36 months -27%. US studies disagree: fall by ~8
  months (Kroft 2013), no link (Farber 2016, Nunley 2017). *Strong, pooled; onset mixed in US.*
- Reason: Namingit 2021 (US, 3,771 applications, gap of seven months or more) - callbacks 27.4% no
  gap, 25.6% explained, 23.3% unexplained: explaining recovered ~55% of the penalty. Reason was an
  illness (cancer) + full recovery, in the cover letter. *One US field study (large).* Kristal 2023 (UK, n=9,022,
  2.5-yr gap): childcare line no effect vs silence - but that trial found no clear gap penalty
  either. *One UK field experiment (large).*
- So: 6-12 months, a one-line reason is their call (helped for one health reason, not for
  childcare). 12+, a line plus recent work, study or
  volunteering really done. Search still running = no penalty talk, never numbers at the user.
- Vendor surveys (LiveCareer, MyPerfectResume 2025) dropped: no method, contradicted on length.

**Short tenure is not a bullet problem.** Remedy = contract/part-time marker, or nothing. Indeed
Hiring Lab 2025: median tenure ~2 years 3 months, job-hopping slowing. Pattern draws scrutiny, not
one instance.

## What the code checks

`lint.py` measures; writer rewrites. `hit()`: WARN on own words, FAIL on generated.

| Check | Catches | Severity |
|---|---|---|
| `title-changed`, `employer-changed`, `dates-changed` | identity field altered | FAIL |
| `unknown-entry`, `inference-source` | entry or added claim w/o master source | FAIL |
| `unresolved-entity` | generated number, tool, company in no master fact; "1,000" = "1000" | FAIL |
| `ai-era` | AI wording / tool before its release in an older role. `RAG` capitals only, never red-amber-green; bare *evals*, *embeddings*, *fine-tuning* excluded | FAIL generated, WARN own |
| `role-dates-overlap` | role ends after next starts; same-employer named; skipped when either is labelled concurrent (freelance, part-time, contract ...) at different employers | WARN |
| `company-legal-id` | employer missing Inc./LLC; never "Self-employed" / "Freelance" | WARN |
| `contact-link` | a contact link w/ no web address in it ("Reel") - prints as a link to nowhere | WARN, own file |
| `round-metric` | generated `10|15|20|25|30|40|50|100%` not in master (`N%`, `N percent`, `N per cent`) | via `hit()` |
| `unmeasurable-grade` | uncheckable grade, bullet or summary, unless posting/fact uses it | via `hit()` |
| `empty-clause` | purpose clause (so, allowing, enabling, ...) w/o number, proper noun, known tool | WARN |
| `specificity` | no product, stack item, number, proper noun | via `hit()` |
| `style-word` | 17 words over-represented in generated prose, unless posting/fact uses it | via `hit()` |
| `hedge` | helped, contributed to, assisted with, played a key role - unless a fact uses it | WARN |
| `resume-verb` | leveraged, spearheaded, orchestrated, synergized, drove innovation - unless posting/fact uses it | WARN |
| `rule-of-three`, `not-only-but-also` | two generated-prose shapes; three names or numbers in a row ("TikTok, Reels and YouTube Shorts", "the 5, 6 and 11 p.m. newscasts") are facts, not the shape | WARN |
| `same-verb-opening` | consecutive bullets, same first word | WARN |
| `uniform-bullet-length` | word-count spread below craft floor (unmeasured) | WARN |
| `lead-bullet-weak` | opener no number that counts (`has_count`), later one has | WARN |
| `bullet-taper` | older role more bullets than newer above | WARN |
| `canonical-casing` | drifted tech spellings (15 names) | WARN |
| `em-dash`, `markdown`, `invisible-unicode` | generated-text characters; `markdown` also takes bracketed placeholders (`[insert metric]`, `{company}`, `<number>`) a template left unfilled - they print as is or paste into an employer's box (probed 2026-10-10). Not `<100ms`; not one a name in their facts holds (`[24]7.ai`); one in their own sentence WARNs. 0 hits on tracked resume text (2026-10-11). Capitalised ones ("[VERIFY]", "XX%") already fail `unresolved-entity`. `resume-gaps` refuses a reworded line carrying one | via `hit()` |
| `font-coverage` | a character the typeface can't draw (✓ ★ Greek μ; Vietnamese ị ạ ơ ư in Caladea) - Typst prints it in a font of its own. Own facts (a name, an employer) WARN: can't be rewritten | via `hit()`, own or every missing letter in their facts -> WARN |
| `street-address`, `personal-details`, `old-graduation-year`, `old-certification-year`, `abbreviated-school`, `expected-date-passed` | own file only (`resume-lint`): house number, apartment, suite, ZIP in location; birth date, age, marital status, nationality; a degree still `expected: true` past its date (asked, never assumed finished); degree or certification 15+ years ago w/o `hide_year` (degree 20+ years -> detail recommends it, feedback adds the bundle note once); shortened school (CC, Univ., U of); languages line not one language + bracketed level | WARN |
| `spelling` | British form (`US_FORMS`: theatre, colour, organise, modelling, licence...) or unknown word one letter from a known one, likely word named. Skips skills, stack, `WORK_WORDS` (workflow, dataset, telehealth...), names, tool tokens; generated may use any facts/posting word. Scorers fail the page on one error | via `hit()` |
| `compound-modifier` | one of 32 open two-word modifiers before noun (*live streaming channels*, *full stack engineer*); never after (*shipped end to end*) | WARN |
| `overused-opening` | one opener on 4+ bullets (convention, unmeasured) | WARN |
| `filler-word` | *successfully*, *actively*, first person (me, my, we, our; *I* only opening a sentence). *the, that, which, their*, *lazy* ("lazy loading") left out | WARN |
| `pages`, `line-fill`, `no-prose-block` | page geometry (`render.py` gates) | FAIL |
| `contact-line (info)` | rows the contact line takes, read off page 1; never fails (the user's own facts); a wrap that costs a page fails `pages` / `budget` | info |
| `split-words`, `text-color`, `heading-gap` | letters 0.04em+ apart; non-black text outside links; unequal heading space - [page-format.md](page-format.md) | FAIL |
| `budget` | words outside every window: one page 75-100% full, or two w/ second 60%+. Facts too few for lowest window -> info | FAIL / info |
| `no-abbreviated-title` | Sr./Jr. in role heading - never name ("Robert Hayes Jr.") or employer | FAIL |
| selection: mirror, skills, coverage, dropped role | `tailor.check_selection`: mirror claiming a level, skill not in master, coverage evidence off page, role dropped not from old end | FAIL |

## Why each rule - in words the user can take

Chat's answer when asked why a line was flagged; first line of "Check before sending.md".
Mirrored from `lint.WHY`; `test_lint` keeps them in step.

| Rule | Plain words |
|---|---|
| `title-changed` | Your job title must match what your employer's records say. |
| `employer-changed` | The employer's name must match what their records say. |
| `dates-changed` | Job dates must match what your employer's records say. |
| `unknown-entry` | Every job on the page has to come from your resume. |
| `inference-source` | New wording has to point back to something your resume already says. |
| `unresolved-entity` | A number, tool or name appears that your resume never mentions. |
| `ai-era` | AI wording on a job that ended before those tools existed reads as backdated. |
| `role-dates-overlap` | Two jobs overlap in dates - fine if both were real, but a checker will ask. |
| `company-legal-id` | Employer names are often written with Inc. or LLC in official records. |
| `contact-link` | A link on your contact line needs its web address, like vimeo.com/yourname - a word alone opens nothing, and a printed page shows only the word. |
| `round-metric` | A round percentage your resume never states looks made up. |
| `unmeasurable-grade` | Words like 'world-class' can't be checked; the fact behind them says more. |
| `empty-clause` | Part of this line may explain something the reader already knows. |
| `specificity` | This line names nothing a reader can picture: no number, tool or name. |
| `style-word` | This word shows up far more in AI-written text than in people's writing. |
| `hedge` | 'Helped' or 'assisted' is fine when it is true; just check it describes your part. |
| `resume-verb` | Words like 'spearheaded' read as filler when every line uses one. |
| `rule-of-three` | Lists of three in a row are a pattern readers link with AI writing. |
| `not-only-but-also` | 'Not only ... but also' is a pattern readers link with AI writing. |
| `same-verb-opening` | Two lines in a row start with the same word. |
| `uniform-bullet-length` | Every line is about the same length, which reads as templated. |
| `lead-bullet-weak` | The first line under this job has no number, but a later one does. |
| `bullet-taper` | An older job has more lines than a newer one. |
| `canonical-casing` | A tool name is spelled differently from its official spelling. |
| `em-dash` | Long dashes are a common sign of AI-written text. |
| `font-coverage` | Your resume's typeface has no shape for this character, so it prints in another typeface that looks out of place. |
| `markdown` | Formatting symbols would show up as stray characters. |
| `invisible-unicode` | An invisible character could trip up job-site software. |
| `street-address` | City and state is enough; a street address adds nothing and exposes you. |
| `personal-details` | US employers don't expect these; they invite bias. |
| `abbreviated-school` | Application forms match your school against a list of full names, so a short form like "CC" matches nothing. |
| `language-level` | Resume readers store each language with its own level, so write one per line with the level in brackets, like Spanish (Fluent). |
| `expected-date-passed` | Your resume still says you expect to finish this degree, and that date has passed. Did you finish? The page keeps saying Expected until you say. |
| `old-graduation-year` | A graduation year from 15+ years ago lets a reader guess age; you may leave the year off and keep the degree. |
| `old-certification-year` | A certification year from 15+ years ago lets a reader guess age; you may leave the year off and keep the certification. |
| `spelling` | Resume scanners count a spelling mistake against the whole page, and US employers read British spellings as mistakes. |
| `compound-modifier` | Two words describing the next one take a hyphen - live-streaming channels, full-stack engineer. |
| `overused-opening` | One word starts many of your lines; a different true verb here and there reads less repetitive. |
| `filler-word` | Words like 'successfully' or 'my' take room and add nothing the line does not already say. |

## What the fill advice aims at

`line-fill` fails below `MIN_LINE_FILL` (40%); advice was once worked back from it: skills line at
39% -> **"cut 41 or add ~1"** - clears the gate, leaves 60% empty. Floor = "bad enough to stop the
page?", not "what fills the line?". Now separate numbers; only advice moved - **nothing that passed
fails now**. Floor at 90% measured + rejected: 3 lines on a real passing resume fail, 2 skills
lists, fixable only by padding w/ unused tools.

| Number | Where | Value | Why there |
|---|---|---|---|
| `MIN_LINE_FILL` | `render.py`, FAIL gate | 40% | Unchanged. Tails cluster 3-35% then stop -> threshold, not knob |
| `TARGET_LINE_FILL` | `render.py`, `add ~N` target | 90% | Filled-reading wrapped blocks land at 93% + 98%; 10% spare stops the last word spilling to its own row |
| `TWO_LINE_FILL` | `tailor.py`, low edge of two-line window | 60% | **Not** `TARGET_LINE_FILL`: aiming high empties the window. Caladea window chars: 49 at 40%, 28 at 60%, 14 at 75%, 4 at 85%, **empty at 90%.** 60% = fullest edge w/ ~4 words of choice |

At 40% the edge sold a 145-char bullet as "fills two" w/ second row 48% empty -> a real resume's
49%-full second row (ten words, half a line white). Edge now 166 chars; 145-165 = the no-write gap.

## The blind spot this document had

Rubric passed: *"Expanded the shared component library to every micro-frontend, so new screens
assemble from existing pieces and every app shares one consistent interface."* 14 of 22 words
define a component library - in the most-read line on the page (most recent role, first bullet).
Passed every tier: true, real scope number, right role + position, one sentence. Rubric banned what
the reader *can't* check, not what they *already know* - same failure, opposite ends. Hence
`empty-clause`. Any tier asking only "true?" + "evidence?" passes true, evidenced, empty.

**Measured before shipping.** Purpose-clause form only:

| corpus | bullets | hits | false positives |
|---|---|---|---|
| real resume | 29 | 1 | 0 |
| `master.example.yml` | 4 | 0 | 0 |
| same candidate's prior resume (out of sample) | 32 | 1 | 0 |
| constructed adversarial clauses | 8 | 4 | **1** |

False positive: *"Added Storybook so designers review components before merge"* - real workflow
change, no number or proper noun. Limit: detects *names nothing specific*, not *adds nothing* ->
WARN, on generated text too since 2026-09-24.

## Video resumes (2026-10-09)

Audit for video editors, videographers, motion designers: 3 made-up resumes (staff short-form social
editor, 4 yrs; freelancer w/ 6 concurrent clients + a broadcast news job; videographer w/ a BFA +
festival credits), each imported from PDF and .docx, run through render, lint, feedback, gaps, then
tailored to 9 live postings (3 each: short-form, freelance long-form, assistant editor, videographer;
freehire 2026-10-09). Import findings: [resume-file.md](resume-file.md).

| Seen | Count | Now |
|---|---|---|
| Digit read as a number (`NUMBER = \d`) | 4 of 23 video lines "numbered" only by a camera, ratio, client dates or newscast times; feedback said "9 of 9 lines say how many", resume-gaps asked 0 of them; checklist "Yes - a line with a number" on a credit's dates | `lint.has_count` (feedback, gaps, `lead-bullet-weak`, checklist strength). Digits in a tool or credential they list name it ("Office 365"). 298 digit strings in tests + fixtures: 49 read as no count, every one a date, year, grade or name. "15-90 second ads", "6-part series" still count - length of the work is scope |
| Labelled overlap warned | 1 of 1 freelancer | skipped when labelled ([Tier 1](#tier-1---accuracy)) |
| "Self-employed" asked for Inc./LLC | 2 of 3 resumes, in every checklist | skipped |
| Rule-of-three on lists of names / numbers | 4 hits on 3 resumes: 2 platform or newscast lists; 2 prose ("documentary, branded and music video work", "weddings, concerts and corporate events" - still flagged) | names + numbers skipped |
| "Premiere Pro" reported missing from Skills beside "Adobe Premiere Pro" | 1 of 6 tools on resume A | a maker's name is no part of the tool (`feedback.core`) |
| Portfolio / reel ask "Not shown" w/ a reel on the contact line | 2 of 9 postings asked, both read "Not shown" (204 of 551 video postings w/ requirements ask) | `links[i]` evidence, filled in by code ("Yes - a link to your work"); never LinkedIn |
| Credits in an `other` section | uncitable as evidence; printed under Certifications at the page foot | `other[i].lines[j]` evidence; a Credits / Filmography heading prints right after the jobs (convention in film + TV resumes, unmeasured). Lines stay verbatim, never chosen per posting - a long credit list is theirs to trim |
| Credit role upgraded | 0 seen (the AI was this audit's author), no rule existed | Hold: role as held (Assistant Editor never "Editor"; IMDb, end titles), `job-tailor` + `AGENTS.md` + the tailoring prompt |
| Client under NDA | 2 of 3 resumes name one ("national beverage brand", "unreleased streaming docuseries") | prompt: described as master describes it, never a name or title; `job-tailor` |
| Letter barred from words the resume says in another form | 22 of 552 gap words on 9 postings: edits, captions, interviews, shooting ... | `best.root` on both sides |
| Letter for a text box w/o the reel | every portfolio posting | "Reel: vimeo.com/name" (the posting's word, else Portfolio) under the letter, by code |
| Soft skill read as a gap to fill | 12 of 1,233 video requirement lines: taking feedback, "creative, enthusiastic, solution-oriented mindset" | `tailor.TRAITS`; "feedback" alone stays a craft word in motion design |

Declined: a knockout for guild or union membership (4 required lines of 4,253 - `freehire.md` #Video
work) - an `other` line as they write it; a "views / subscribers" number rule - resume-gaps already
asks for how many, how often, what changed; a credits schema of its own - one `other` line per credit
is the conventional one-line shape (title, role, network or festival, year) and parses as text.

## HR leader resumes (2026-10-09)

Audit for a head of HR at a large nonprofit, open to companies + nonprofits: a made-up Chief People
Officer resume (9,000-staff human services nonprofit, VP HR at a hospital system, plant HR manager;
SHRM-SCP + SPHR) through lint, feedback and the ask match against the 1,714 required lines of 559
live director / VP / chief HR postings (freehire 2026-10-09).

| Seen | Count | Now |
|---|---|---|
| Asks for SHRM-CP / PHR marked missing for a SHRM-SCP + SPHR holder | 4 of 16 HR certification lines asked outright (182 name one, most "preferred") | `knockout.ANSWERED_BY`: a senior credential answers its junior one, a body's name ("SHRM and/or HRCI") any of its own |
| "HRIS" ask unbacked by a resume naming Workday HCM | 18 of 566 unbacked asks | `best.SAME_THING`: an HR system by name backs "HRIS"; "HR" + "human resources" back each other. Backed 821 -> 839 |
| HR case detail on the page (an employee's name, accommodation, investigation, settlement) | no rule (SAR + client rules only) | Hold: scope + outcome only - `job-tailor`, `job-interview`, `AGENTS.md`, the tailoring prompt. ADA keeps medical + accommodation records confidential (29 CFR 1630.14) |
| Nonprofit facts tailored for a company posting asking P&L, revenue, equity pay | 10 of 566 unbacked asks name P&L / financial or business acumen / commercial experience | Hold: a gap to tell them, never a word to add; their own facts in words both sides read (headcount, budget owned, board committee). "Development" = fundraising, said as such |
| Numbers, wording, leadership | feedback: 8 of 10 lines numbered, 4 leadership, 0 wording notes | nothing to change - HR scale (headcount, turnover %, time-to-fill, $ under budget) already counts |

Declined: a nonprofit-only or company-only filter (none exists - `jobs/freehire.md` #HR + people
leadership; named on each job instead); a "DEI" wording rule - the posting's term for what their
experience backs is the existing keyword rule, nothing HR-specific to add.

## Security resumes (2026-10-09)

Audit for a cybersecurity expert: a made-up director of cyber defense (24x7 SOC at a federal contractor,
principal security architect, Army cyber officer; CISSP-ISSMP, Security+ CE, GCIH, CCSP; Active TS/SCI with
CI polygraph) against the 12,351 unique required lines of 2,586 senior / leader US security postings, and
the same resume with only a Secret clearance + Security+ (freehire 2026-10-09, 5,248 postings).

| Seen | Count | Now |
|---|---|---|
| Security+, CySA+, CASP+ / SecurityX never read as asked (a word ending "+", not initials) | 203 + 65 + 69 of 557 cert lines | `knockout._COMPTIA`; "Sec+", "Security +", CAP = CGRC, CASP+ = SecurityX are one cert (`SAME_AS`) |
| "CISSP required" marked missing for a CISSP-ISSMP holder (the hyphen hid it) | 27 lines ask ISSAP / ISSEP / ISSMP | concentrations answer the CISSP (`ANSWERED_BY`); "Associate of ISC2" never counts as CISSP |
| DoD 8570 / 8140 lines skipped whole ("MUST have IAM level 2 Certification on Day 1") | 156 postings name a category + level | read off DoD's baseline chart (`DOD_BASELINE`): any cert there, or a higher IAT / IAM level's, answers it; 8140 work roles alone still say nothing (a degree or training also qualifies) |
| A clearance read as yes / no: a Secret holder's list = a TS/SCI holder's | 503 postings ask one held, at a level | `knockout.clearance_short`: "asks an active TS/SCI clearance, your resume shows a Secret clearance" - sorted lower, never hidden; 124 of 2,586 senior jobs for the Secret holder; 590 clearance lines read by hand |
| The resume's own "Active TS/SCI with CI polygraph" unread by the match (`other` sections skipped) | 102 clearance asks unbacked for a holder | `best.resume_facts` reads `other`; a clearance line only by its level - its "CI" backed "CI/CD" asks |
| "Must be a U.S. citizen" counted as unbacked for everyone | 73 asks | can't tell from a resume (the work-permit answer, setup) |
| "identity and access management", EDR, SIEM, PAM, SOAR, pen testing unbacked by a resume naming IAM / Okta / CrowdStrike / Splunk / CyberArk | 28 asks | `best.SAME_WORDS` folds the long name to its short form on both sides (expanding a short form instead put "information" + "event" on the page from "SIEM"); a tool backs its kind. Unbacked 5,058 -> 4,858 (10 newly unbacked: "Application security" etc. had been backed by "security" alone) |
| "cyber" flagged as a typo for "caber"; pentest, SIEM, EDR, botnet, smishing too | 1 of 12 lines | `lint.WORK_WORDS` |
| "Stood up the vulnerability management program" not read as initiative | feedback: initiative 0 lines | `feedback.QUALITIES`: "stood up", "standing up a" - never a stand-up meeting |
| Classified detail, a pen-test client or finding, a breach on the page | no rule | Hold - `job-tailor`, `job-interview`, `AGENTS.md`, the tailoring prompt; clearance said as held (level, active or not, polygraph) |

Lint + feedback otherwise: 12 of 12 lines numbered, 4 leadership; rule-of-three warns on two tool lists
("Okta, Zscaler and device posture checks") left - report-only, the user's call.

Declined: a per-level clearance filter (the job search's flag is yes / no; sorted by the posting's own
line instead); reading Public Trust as a clearance (a suitability check, often open to green-card holders);
Q / L DOE clearances by name beyond "Q clearance" (3 lines).

## Reviewed 2026-09-24

Adversarial review as a nurse, new graduate, finance analyst: rules pushing invention or failing a
true resume forever. Re-propose an old form only w/ new evidence.

| Was | Now | Why |
|---|---|---|
| Budget floor 500 words | One page = 75-100% of page capacity at this density; two pages unchanged; 860 ceiling kept | Full page ~378 words in Caladea -> window (500-378) empty, every one-page resume failed. Prompt prefers one page under ~5 years or when facts fit |
| Budget fails short page | Info when all facts can't reach lowest window | Gate truth can't pass = demand to invent |
| `no-abbreviated-title` on whole PDF | Role headings only | "Robert Hayes Jr.", "Martin Luther King Jr. Hospital" failed forever |
| Style + grade words banned | Pass when a fact or posting uses the word | *Advanced Cardiac Life Support (ACLS)*, *Consumer Insights*, *leveraged finance* = field terms; paraphrase loses search match (Tier 3) |
| `across`, `within` style words | Removed | Carry scope ("across 6 teams") = evidence (Tier 2) |
| Hedges banned in prompt | Sourced "assisted with" kept; upgrades banned | Ban pushed "assisted" -> "performed": ownership claim, Tier 1 |
| `ai-era` matched `rag`, `evals`, `embeddings`, `fine-tuning` any case; failed own wording | `RAG` capitals, not "RAG status"; bare words dropped; own wording WARNs | RAG status reports, nurse competency evals, maths embeddings read as backdated AI |
| `empty-clause` FAIL on generated | WARN always | Only measured false positive was a real change |
| "1,000" vs "1000" unresolved; `round-metric` missed "20 percent" | Separators stripped; written percent accepted | Both failed the candidate's own number |
| Coverage = on-page bullets only | + `certifications[i]`, `education[i]`, `skills:<item>` | Licence proven by Certifications read as gap, inviting a restating bullet |
| Certifications near end | Under summary when a requirement names a held one | Knock-out belongs on first pass |
| Never drop a role | Trailing roles ended 15+ years ago may go | 10-15 year convention (Tier 3); end only -> no date hole |
| Bullet counts by age | By relevance, recency breaks ties; required evidence on page, leading | Old role proving a required item cut to 0 |
| Skills lines filled by adding items | Trim/merge groups; never add; item not in master FAILs | Barely-used tool = padding ([What the fill advice aims at](#what-the-fill-advice-aims-at)) |
| Line fit by any cut | Never cut number or name; shorten other words | Number = evidence (Tier 2) |
| `title_mirror` substring match | Whole words; FAIL on added seniority word; listed for user (same for `headline_title`, level vs role(s) held now, "Senior" from years aside) | "Nurse Manager" onto "Staff Nurse" = promotion |
| Year-only dates -> "Jan 2019 - Dec 2021" on import | Year stays year; year-only end -> years only; compare at shared precision | Invented month may fail background check (Tier 1) |
| Import recovery skipped any all-caps line as heading | Named section headings only | "ACTIVE TS/SCI CLEARANCE", "BLS/ACLS CERTIFIED" could drop silently; every left-out line now shown |
| No volunteer/awards/clearances; projects needed dates | `other` sections verbatim; undated projects OK | Fact w/o field = lost on import |
| Education always after Experience | First when no jobs; a degree in progress over under 24 months of work done before it began (campus, part-time + summer jobs are a student's); or a degree ended within 12 months over under 24 months of work, overlapping jobs counted once. `education_first` in their file wins (convention either way) | New graduate's strongest line was last; a senior's campus job + 2 internships summed past 24 months unmerged and buried the degree; a returning adult's 18 years must still lead |
| Nothing flagged street address, birth date, marital status | `street-address`, `personal-details` WARN (untailored); `old-graduation-year` + `old-certification-year` suggest `hide_year`; degree 20+ years old -> recommended as one bundle (grad + cert years, oldest roles, long years count) | US hiring doesn't ask; invites bias; year never hidden w/o user's say. Grad year alone moved callbacks, shorter history alone didn't (fair-screening.md "Age cues") |
| Gap only ever a gap | `career_break` entries w/ jobs, no lines, counted as covered | Named break answers what a silent gap raises |
| Time in school read as a work break | A school's `start`-`end` covers months between jobs (never before the first job); no start on file covers nothing - setup asks it. While it closes a gap the page shows the school's dates ("Aug 2023 - Expected May 2027") | Two summer internships flagged 9- and 13-month "breaks" that were classes; the program can't explain a gap the reader still sees |
| A degree in progress read as held | "Expected May 2027" on the page; `expected: true` set by import keeps it so past the date until the user says (lint `expected-date-passed`); evidence + letters say "(expected May 2027)"; tailor prompt: never written as held | Hold: degrees are checked (National Student Clearinghouse ~97% of US enrolment) |
| Summary 1-2 lines (prompt, file notes) | Up to 4, last well filled; 57-word cap unchanged | Guidance: 3-6 lines. 57 words already ~5 lines (~12 words/line Caladea); cap 90 would allow 7 |
| No spelling check | `spelling` WARN own, FAIL generated; typo-shaped + British only | Scorers fail page on one error; US reads *theatre* as one. Plain dictionary flagged *workflow*, *dataset*, *telehealth* -> one-letter-off unknowns only |
| Dropped items unexplained; report in slugs + ids | `reasons` per dropped bullet, role, skill; "Check before sending.md" plain words, ids/rules in trailing parenthetical | User can challenge only decisions w/ visible reasons |

## Considered, not mechanised

Measured on real 29-bullet resume + `master.example.yml`; rejected. No hits = unproven; all false
positives = dead.

| Candidate | Measured | Why not |
|---|---|---|
| `date-outside-role` - bullet year outside role span | **0 hits either corpus.** Motivating example: bullet + header agreed in source; where dates differ, no year in bullet. Real error was a *date* error - `role-dates-overlap` caught it 4 times. | Unproven; false positives semantic: *Windows 2000*, *port 2019*, *modernised a 2014 codebase* are correct English, no regex separates. Prose in Tier 1 |
| `bullet-two-sentences` | 2 hits, **both false positives**: one line at 87% + 88%; split -> 65/21%, 60/28%, two stubs under 40% | Worse page for a style note, vs two FAIL gates |
| `acronym-without-expansion` | 16 acronyms, ~13 false positives (AWS, UI, REST, PHP, US, UK) | Needs hand-kept "known acronyms" list - judgment as regex, wrong on occupation change. `tailor.py` covers the knowable case |
| `ownership-verb-exceeding-title` | 1 hit per corpus, **both false positives**: "Led a 4-person team" under *Lead Developer*; "Led design system migration", normal IC work | Needs reporting line; no file has it |
| `bare-percentage-without-baseline` | 3 hits, all true, all good bullets | Fix needs a number candidate lacks. Report only |
| `years-claim` - summary "N+ years" above whole years the dated jobs add up to | 6 claims in 10 real tailored summaries (2026-10-01): **0 over**; `unresolved-entity` already fails a years number in no fact | Unproven. Tier 1 basis real (numbers defensible); re-propose w/ a hit |
| `verb-upgrade` - generated bullet opens led / managed / owned ... while every cited source opens assisted / helped / supported ... | 218 generated bullets: 10 strong-verb openers, **0 upgrades** | Unproven; the prompt bans upgrades. resume-gaps refuses one in a user's answer (`lint.upgraded_verb`) - that path writes from their words, a contract, not a lint guess. "Co-led" no longer vouches "led" (2026-10-10: `\bled\b` matched inside it) |
| `skills-without-a-line` - skill item no bullet names | 27 of 60 items on a real resume (2026-10-01), all true | Report would push cutting real skills; the full list is where search terms land ([page-format.md](page-format.md) #Advice declined, "Cut skills to 6-12"). The reverse - tools lines name that Skills leaves out - is reported (`feedback.unlisted_tools`: 4 of 4 real) |
| `stale-tech-in-skills` - tool as current skill past end of life | 1 true positive, 0 false positives | Judgment, not measurement: needs occupation-specific end-of-life table; tool is for any occupation. Weakest evidence: staffing-firm advice, no measured penalty. Revisit w/ an occupation-neutral source |
| hedge upgrade (`lint.hedge_upgrade`) - a cited fact opens assisted / helped ..., the line opens led / owned ... on the same work | Decision 2026-10: **report-only**. Operator count 2026-10-15 (`measure/claim_drift.py`, kind g): 0 lines - no tailored output on the measured install; FAIL needs >= 1 true hit in real AI output, 0 false positives on >= 300 lines; fixtures don't count | "Worth a second look" in Check before sending.md (`tailor.second_looks`); letters WARN. A line identical to the user's own is never flagged. Re-propose as FAIL w/ the counts |
| reach claim (`lint.reach_claim`) - "company-wide", "adopted by" no cited fact says in the same family | Decision 2026-10: **report-only**, same 0-line count (kinds h, i; as above) | Same route as hedge upgrade; a false FAIL would cost a try and leave the untailored resume |
| vendor credit (`lint.vendor_credit`) - a fact says a vendor built it, the line opens "Built" | Decision 2026-10: **report-only**, same 0-line count (kinds h, i; as above) | Same route; letters WARN, never FAIL (letters unmeasured) |
| claim_drift (a) number qualifier dropped ("about 120" -> "120") | **0 hits** (2026-10-11, below) | Unproven as a tailoring / letter FAIL. Prompts say keep it; resume-gaps already enforces it (`lint.dropped_qualifier`) |
| claim_drift (b) co- dropped ("co-led" -> "led") | **0 hits** | Unproven, as (a) |
| claim_drift (c) superlative, "first" / "only" no cited fact uses | **0 hits** (both) | Unproven; `unmeasurable-grade` covers the grade words |
| claim_drift (d) long run copied from the posting | 2 lines at 5 tokens, 0 at 6+; **both false positives**: "EC2 and S3" tokenises as 5 (`lint.TOKEN` splits letters from digits) - 3 words, the stack the fact names | Dead as a gate at 5; no line copies posting prose. Re-measure on words, not tokens, before any threshold |
| claim_drift (e) posting's top word repeated | 23 of 23 tailored pages: same count as untailored, 0 more | Unproven; keyword stuffing not seen |
| claim_drift (f) bracket placeholder | **0 hits** | Unproven as tailoring FAIL; AI-written text already checked (`lint` bracket placeholder, plan-d4t.7) |

Generated-text drift measured 2026-10-11 by [measure/claim_drift.py](measure/claim_drift.py) on the
owner's live install: 23 tailored resumes, 534 lines, 0 skipped, **0 letters** (letter side
unmeasured). Read-only, no network; counts + hand judgement only, no claim text kept. Ship rule per
kind: >= 1 true hit and 0 false positives -> FAIL in `tailor.check_selection` + `letter.check`;
0 hits -> unproven row above. **No kind earned a FAIL.** One owner's resumes, one occupation:
re-run when other occupations' job folders exist, and on letters once any are made.

## What did not survive

**"Avoid inflated verbs" (`resume-verb`, WARN) - shipped, stated reason wrong.** No survey,
eye-tracking or career-centre source found against *spearheaded*, *orchestrated*, *leveraged*.
**Indeed's own bullet guide uses "Spearheaded"**; university verb lists recommend this register
over hedging. Sources object instead to vague self-descriptors (*passionate*, *results-driven*,
*team player* - summaries, not bullets) and one strong verb on every bullet or attached to nothing
verifiable. Kept as WARN: cheap proxy for verb monotony, a real AI tell. Better-evidenced check =
`same-verb-opening`.

**"Add soft-skill keywords to close the match gap."** Rejected by own Tier 3 evidence: recruiters
search posting skills, systems don't score-reject.

**"Every bullet needs an outcome metric."** Contradicted by Arizona, vs Tier 1; enforcing it
produced a request to invent a cost-savings figure. Report a role w/ no outcome; never demand one
per bullet.

Common in resume tools, declined 2026-10-01 (re-propose only w/ new evidence):

| Practice | Why not |
|---|---|
| A 0-100 "ATS readiness" or job-match score | weights uncalibrated by their makers' own account; layout invisible to them; recruiters don't auto-reject on a score (Enhancv 2025: 92%) - checks named one by one instead (Tier 3) |
| "Keyword strength" vs the market's top skills | rewards adding terms = stuffing; posting's term only for what they have (Tier 3) |
| "Quantify with %, ×, $" - only those count as numbers | scope numbers count (Emory, MIT); demanding % invites invented ones (`round-metric`) - same failure as the metric-per-bullet rule above |
| Points for the posting's exact title anywhere on the page | no score; the title goes where it is true - role mirror as a suffix, headline title in place of theirs on every copy - never a level ("Senior" from years aside, confirmed) (Tier 1) |
| The posting's spelling replaces the candidate's | Lever search misses acronyms: both forms, the user's kept (Tier 4) |
| 3-5 bullets for every role | counts follow relevance, retired 2026-09-24 (Tier 3) |
| Missing employment dates backfilled from a guess | a date the user never gave can fail a background check (Tier 1) |

Added 2026-10-11 (popular, no written decision until then; same rule):

| Practice | Why not |
|---|---|
| STAR / XYZ / CAR shape enforced on every bullet | substance kept: evidence per bullet reported, never demanded (Tier 2, report only). Forcing the result part asks for a figure the writer may lack -> invented (Tier 1 beats Tier 2; [the metric-per-bullet rule](#what-did-not-survive)); every line one template (Tier 2 "No two bullets on one template"); a fixed three-part sentence fights `line-fill`. Convention, no study opened |
| Functional / skills-first layout (skills grouped up top, jobs bare or left off) | roles newest first, lines under each (`schema.check_reverse_chronological`); forms fill job, title, dates from line shape - a role w/o its own lines leaves fields empty ([What the page cannot fix](#what-the-page-cannot-fix), Workday measured 2026-09). Label convention, no study opened |
| Page size + spelling tables per country | out of scope: a US job search (home page "counts the US jobs that match"; job search measured w/ `countries=us`, `jobs/freehire.md`); A4 already declined ([page-format.md](page-format.md) #Advice declined); `spelling` uses US forms |
| Several page designs / themes | every gate + `measure.py` calibrated to one template; typeface already swappable ([typeface.md](typeface.md) #Changing it); no callback evidence for any design found |
| AI "polish" rewording the master resume | their wording wins (AGENTS.md); lint on their own words shows the fix, their call (WARN); missing numbers + leadership asked via `resume-gaps`, only their answers go in; rewording happens per job, confirmed. Policy |
| Points for school prestige, job-hopping or gaps in a score | no score exists (the 0-100 score row above); never inferred from school (AGENTS.md); short tenure not a bullet problem, a gap reported w/ its evidence, never scored ([What the page cannot fix](#what-the-page-cannot-fix)) |

Mislabel guard: the "6-second scan" is **downgraded**, not rejected - kept as ~7 s, one vendor (Tier 4).
Page count by years is **soft-adopted** (`tailor.py` prompt: one page under about 5 years, or when the
facts fit); only a hard years-to-pages rule is declined - the `budget` windows decide.

## Sources

HireRight 2025 Global Benchmark Report (June + Sept 15 2025 releases). Insight Global, *2025 AI in Hiring* (Atomik Research,
n=1,005 US HR + talent-acquisition executives it calls hiring managers, fielded Oct 2024; a staffing firm's survey). Enhancv ATS auto-rejection study, 2025 (n=25), via IT Brief. The
Ladders eye-tracking study, 2018 press release + HR Dive (sample not stated); its 2012 report (30 recruiters, 10 weeks). Jobscan ATS Usage Report 2026 + keyword
guidance 2026. Jobscan State of the Job Search 2025 (384 recruiters, Feb-Mar 2025). Greenhouse Boolean search docs. Career centres: Harvard FAS Mignone Center, MIT
CAPD, Emory CPD, UC Berkeley, University of Arizona, UConn. National Resume Writers' Association.
Indeed Career Guide; Indeed Hiring Lab 2025. HBS/Accenture, *Hidden Workers: Untapped Talent*,
2021, Fig 7 (cited by `schema.py`). D'hert, Baert, Lippens, Socio-Economic Review 24(3), 2026 (gap meta-analysis). Nunley, Pugh, Romero, Seals, ILR Review 2017.
Kroft, Lange, Notowidigdo, QJE 2013. Namingit, Blankenau & Schwab, "Sick and tell", JEBO 2021. Kristal,
Nicks, Gloor & Hauser, Nature Human Behaviour 2023 (trial run w/ the Behavioural Insights Team). Textkernel.
Jobscan, Lever ATS guide 2026 (acronyms not matched). Sources cited only in code: Kobak et al., Science
Advances 2025 (excess style words in PubMed abstracts 2010-2024, `lint.py`); AARP age-proof resume
tips + Indeed (graduation year, `lint.py`); Chicago Manual of Style 7.89 + AP Stylebook (compound
hyphens, `lint.py`); Kickresume (57-word summary cap, `render.py` - source not found 2026-10-03, unverified).
