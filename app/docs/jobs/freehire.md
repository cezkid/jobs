# freehire API - contract, measured behavior, rejected sources

Every fact here measured against live API; date on each. Re-measure w/ `uv run app/jobs.py probe`
before trusting count.

## Contract (2026-09-15)

- Base `https://freehire.me/api/v1`, keyless. Rate limit: below.
- `GET /jobs/search` -> `{"data":[...],"meta":{"total":N,"limit":L,"offset":O}}`.
- Pagination ceiling `offset+limit <= 10000` => pass wider than 10k rows truncates silently;
  narrow it w/ `posted_within_days`. Truncated pass closes nothing (`ingest/freehire.py`): rows
  past the ceiling were never fetched, so their absence proves nothing.
- `GET /jobs/facets?<same filters>` -> live counts per facet value. Lists EVERY valid value for
  every facet in one call => `uv run app/jobs.py probe --facets [<facet>]` instead of guessing
  slugs one probe at a time (unknown slug answers 0, never error, so a guess loop is silent
  and slow). 47 `category` values, 2026-09-20.
- `GET /jobs/<slug>` -> one posting, description whole (search rows carry ~1,000 chars); also
  serves closed postings (search never does). `GET /agent/jobs/search` = same filters + rows, full
  description (5,343 chars vs 994, 2026-10-01; 5,855 vs 986, same speed, 2026-10-09) - the job check
  uses it (`freehire.SEARCH`): pay ranges + "About us" sit past the first 1,000 chars
  ([HR + people leadership](#hr--people-leadership), `pay-filter.md` #Pay read from the posting).
- `company_slug=<slug>` filters to one employer (undocumented, accepted - not in `ignored_params`;
  `american-red-cross` 99 US, 2026-10-09). Unused.
- `GET /geo/cities?q=<text>` -> exact `cities=` values (`uv run app/jobs.py probe --city <text>`).
  `cities=` matches exact value only: `new york` misses `New York City`.
- Row fields: `public_slug` `title` `company` `company_slug` `url` `source` `location` `cities`
  `countries` `regions` `work_mode` `skills` `collections` `posted_at` `created_at`
  `last_seen_at` `closed_at` `description` `enrichment` `reality` `requires_clearance` (true or
  absent: 45,763 US rows, 2026-10-01).
- Filter facets: `category` `skills` `work_mode` `countries` `regions` `cities`
  `employment_type` `seniority` `collections` `company_size` `salary_min` + `salary_currency`
  `visa_sponsorship` `experience_years_min` `posted_within_days` `sort` `order`, + (2026-10-01)
  `q` w/ `q_fields=title` ([Title search](#title-search)), `requires_clearance`,
  `open_within_days` (first-seen date; posted<=7d 76,484 vs open<=7d 67,666 US - not used yet),
  `<facet>_exclude` (null-safe: `category_exclude=marketing` = 798,143 - 27,237 exactly).

## Rate limit (2026-12-10)

- Search answers `x-ratelimit-limit: 300`, `x-ratelimit-reset: 60` and counts on its own. Job records
  (`/jobs/<slug>`) and company records (`/companies/<slug>`) share a second count of 300 (two runs, 13
  asks). `/go/` carries no limit header and lowers neither count.
- A 429 in the fetch ends that search pass as cut short: nothing closed for it, the rest next check.
- The asks after a fetch (links, company records, older jobs) share one `asks.Budget`: a 429, a run of
  `asks.WORKERS` timeouts, or `asks.CHECK_ASKS_S` from the start of the check stops every later ask. The
  rest wait for the next check; the log says why (`asks stopped early (...)`).
- Record asks per check: `freehire.RECORD_ASKS`, older jobs (`RECHECK_BATCH`) first, company records get
  the rest. A first check has no older jobs, so all of it goes to company records.

## Category slugs (2026-09-19, `countries=us`)

`healthcare` 29,971 - `sales` 85,154 - `finance` 16,233 - `legal` 10,673 - `education` 3,463.
`nursing` and `customer_support` answer 0 - real slugs `healthcare`, `support`. Unknown slug
returns 0, never error => never guess: `probe --facets category countries=us` lists all 47 w/
counts in one call.

## `reality` + pay fields (2026-09-24, 500 newest US rows)

- `reality` = `{class, age_days, repost_count, mass_posting_count, fake_freshness}`, on every
  row. `class` facet: `fresh` 181k, `stale` 587k, `likely-evergreen` 7.7k. `age_days` median 70
  on `stale`. `fake_freshness` true on 133/500: `posted_at` restamped while `age_days` stays old
  => age shown + sorted from `age_days`, `posted_at` only fallback.
- `repost_count` = postings sharing the role's fingerprint, any status; `mass_posting_count` =
  the open ones; both count the job itself. Relisted = `repost_count - mass_posting_count`
  (earlier copies that closed) - freehire's own classifier subtracts the same way. Raw
  `repost_count` (2026-09-30) called copies open at once "reposted": 75 of 111 demoted rows on a
  real 1,275-row list (38 at 3/3, class fresh); live 500 newest US rows, 30 of 35 with
  `repost_count >= 3`. `likely-evergreen` = 2 of: 90+ days old, relisted 3+, 5+ copies open, "always
  hiring" text.
- Rank demotes (never hides) relisted `>= rank.repost_demote`, `age_days >= rank.old_days`,
  `likely-evergreen` - one doubt however many fire, each named in reasons.
- Separate `ghost` object `{level: possible|likely, criteria}` exists in freehire's code, computed
  on read; absent on 100/100 likely-evergreen US rows + the detail row checked (2026-10-01).
  Dormant - re-probe before using it.
- `salary_period` null on 315/500, incl. rows w/ pay; `hour` 17k rows US-wide. Period missing
  => value < 1000 hourly, < 10000 monthly (`rank.pay`). One `month` row read 70000-100000 -
  label wrong at source, left as is.

## Visa sponsorship (2026-09-24, `countries=us`)

`enrichment.visa_sponsorship`: `false` 36,846, `true` 13,775 of 775,975 rows - null on 93.5%, so
a `visa_sponsorship=` filter drops nearly every job. Weak label: of 12 full postings (one per
company) marked `false`, 4 say so in the text ("visa sponsorship is not available"), 8 say
nothing; of 12 marked `true`, none mentions sponsorship. Search rows carry only the first
~1000 chars of `description`, so the full posting is read via `GET /jobs/<slug>`. => user who
needs a sponsor (`work_authorization.needs_sponsorship`): `false` rows demoted w/ reason, never
hidden; `true` never boosted. Tailoring reads the full posting and quotes the line.

## Closing + stale rows

Passes sharing a tier close together (`freehire.run`): only rows none of them returned, inside the
shortest window they fetched. Closed per pass (2026-10-07 to -08), an internship search's second tag
pass closed every row only the first found - 40 of 214 open on one fresh check.

`close_missing` closes only rows posted inside a pass's `posted_within_days` window: older rows
are never re-fetched, so never closed. Window = the one the pass actually fetched at: each pass starts at
`window.days` (7) or its own `posted_within_days`, widens through `window.widen_to` while it
returns fewer than `window.min_jobs` (30) rows (`app/defaults.yml`, counts measured 2026-09-26). `rank` sorts open rows no fetch returned in more than
`rank.stale_days` (default 14) days, read off `jobs.fetched_at`, to the bottom of their tier w/
reason "may be closed - not seen in Nd"; digest never announces them. Demoted, not hidden:
hiding a still-open job costs a chance, showing a closed one costs a click.

Rows the window no longer reaches are asked about one by one after each check
(`freehire.recheck`): `GET /jobs/<slug>` (listing id only; privacy table row), `closed_at` set or
404 -> closed here; open -> asked again in `RECHECK_DAYS` (2); no answer -> next check. Never asked
first (most recently seen of them first), then longest since asked; `RECHECK_BATCH` a check (#Rate limit). Measured 2026-10-27 on a real list (3,368 open):
of 219 sampled open rows outside the window, 83 marked closed or gone - 11 of 45 last seen 5-7
days ago, 15 of 52 at 8-14 days (not yet stale-demoted); 8 of the first 70 shown, links 404 or
"Position Closed". `reality.age_days` is as of the fetch that stored it: `rank.age` adds the days
since `fetched_at` (those rows read "first seen 1d ago" 12 days on).

Same pass drops jobs closed 30+ days (`store.DROP_CLOSED_DAYS`) the user never acted on - no
status, application step, interview ask or score kept (owner 2026-10-27: 1,444 of 1,462 closed
rows). Their `numbers` + `seen` rows stay: a number is never given twice, and a job that reopens
is not announced again. Removing rows never makes numbers smaller - they count up per job shown.

The job search's own word lags the employer: same day, 4 of the first 70 shown it still called
open had a dead employer page (Ashby 404, a careers page saying "Position Closed"). Not fetched here - the
employer's page would be a new thing off the computer; `status open` + the Apply step catch it.

Jobs in progress (`status open`, `status.still_open`) read the same signals: `closed_at` set ->
"may be closed - gone from your job search since D"; unseen more than `rank.stale_days` ->
"may be closed - not seen in N days", counted from the last check, not today, so a morning
check that stopped running reads "can't tell - no job check in N days", never closed. Pasted
postings + jobs applied outside have no row => "can't tell - check the link". No re-fetch of
the employer's page: it would send a new thing off the computer.

`status open` first asks the job search itself, `GET /jobs/<slug>` per listed job in progress
(listing id only; privacy table row). Search never returns a closed row, the detail endpoint
does. Measured 2026-10-01 on 6 rows our list had closed: 3 answered 200 w/ `closed_at`, 3
answered 404 (gone from the catalogue); an open row: `closed_at` null, `last_seen_at` = last
crawl that found it. => closed_at -> "may be closed - the job search marked it closed on D"
(its own rules include closing by age, so never "closed"); 404 -> "may be closed - the job
search no longer lists it"; `last_seen_at` older than `rank.stale_days` -> "may be closed";
else open. Request fails -> the list's own signals above.

## Staffing firms (2026-10-13)

Project / program manager users: "too many recruiter postings instead of the companies direct". Newest
300 US rows per title, 30 days: IT project manager 95 from `adzuna`, nearly all staffing firms (System
One, Genesis10, TEKsystems, ZipStaff); technical project / program manager 46 (Eliassen, PTR Global,
SoftPath); project manager 25 (about half); program manager 11. Employers' own hiring systems
(Greenhouse, Workday, Taleo ...) carry almost none. `adzuna` also carries direct employers (J.P. Morgan,
AWS, Vanguard, Ford, Booz Allen) => no source block.

- Row has no company type. Search facet `company_type=outstaff` = staffing firms (Kforce, Genesis10,
  Eliassen, Motion Recruitment) but tags few rows: 114 of 16,458 technical PM titles. `agency` =
  marketing / creative agencies (VML, Code and Theory), `outsource` = consultancies and engineering
  firms (Capgemini, Mesa Associates) - real employers, never used.
- Company record (`GET /companies/<slug>`, already asked at each check for the website) carries
  `company_types` - the union over its postings: Conch, SoftPath, Mondo, System One all `outstaff`.
  Every employer of 1,000 PM rows (595) + 502 adzuna rows (399): `outstaff` on 37 + 132. Raw it also
  took Peraton, CACI, Clarity Innovations (government contractors), Tekni-Plex (packaging), so
  `companies.staffing` = outstaff, no `government` type, no industry outside staffing's own. Left 165,
  read by hand all staffing / IT contracting firms but DCS Corporation, Capgemini Engineering, 3cloud.
- Name (`rank.STAFFING_NAME`: staffing, recruiting, personnel, placement, talent ...): 21 names in both
  samples, all staffing firms. A hiring system's host is cut first (`x.zohorecruit.com`).
- Posting text (`rank.STAFFING_TEXT`: C2C, corp-to-corp, "on W2", "W2 contract"): 32 of 1,502 rows,
  25 of their firms on record already, the other 7 staffing firms. Rejected: "our client" (consulting
  firms' own postings - Accenture Federal, DLR Group), "staffing" (equal-opportunity wording), plain
  "W2" (a contractor's "Full-Time, W2"), "recruiting partner" (AWS, Anduril name their own).
- Employer left unnamed (2026-10-27, user: Founding Engineer results "mixed"): of 8 Founding
  Engineer rows on a React list, 6 posted by a recruiter for a startup it won't name, 1 marked.
  `rank.STAFFING_TEXT` also takes "Our client is a / an ...", "Our client, a ...", "about our client",
  "on behalf of our client" and a rewrite opening "About the Role Join an early-stage ... team" (Clera,
  True Talent): 97 of 2,509 stored rows, 71 on record already, the rest recruiters or outsourcers
  (Luxoft, Software Mind) read by hand; 2,400 newest US rows (PM, consultant, analyst, software) 17,
  every one placing at another company. Plain "our client" + "our client is the ..." (an agency)
  stay out. One-word names (`recruitingfromscratch`, `decircletalentpartner`) have no word edge:
  recruit / talent anywhere in a name without spaces (`rank.STAFFING_ONE_WORD`). React list: 21 of
  143 shown named "staffing firm", 4 of 8 founding rows. Left: reposters under a name not theirs
  (`urban-ridge-supplies` lists Auth0 + Noto jobs, `nsimechanical` an AI startup's) - `rank
  --suspects` lists them for a blocklist.
- What #Rate limit leaves a check, newest fetched job's employer first; `asks.WORKERS` at once.
- => "staffing firm" named on every such job, sorted lower (`rank.staffing: lower`, default) - a
  demerit like a level mismatch, never hidden unasked: some contract work only comes through them.
  `keep` = named only; `blocklist.staffing: true` hides (`job-setup` #4 asks when 1 in 10+);
  a firm's posting not naming the employer says "employer not named" + sorts lower still
  (`rank.unnamed_employer`), never hidden unasked.
- Unnamed employer (2026-10-29, user: "keep legit ones, only way is through them"): React list, 114
  staffing rows, 51 matched the wording above; read by hand, 7 more said it another way ("one of our
  clients", "join our client", "Our client is revolutionizing", "About the Company Our client",
  "Join a small, early-stage ... team") -> 61 of 116 after. Left out: a firm's own "our clients",
  "on behalf of its client, Altimetrik" (named). Unnamed is no sign of a fake - a firm keeps its
  client back for its fee or the client's wish; many of the rest are just as vague ("a high-growth
  NYC startup"). User then: sort lower, never hide unasked => "employer not named", one demerit more.
- Misses + false marks, same list (2026-10-29): unflagged rows scanned for recruiter wording ("the
  client", "direct hire", "contract-to-hire", "our recruiters", "hiring partner", "Paraform") - every
  hit a direct employer (consultancies' "the client's environment", "Our recruiters will answer").
  False marks all from the record: SAIC (`outsource` + `outstaff`, no `government`), Appnovation
  (`agency`, `outsource`, `outstaff`, `product`); Blend 360 lost `outstaff` since its 30-day cache.
  Mixed types don't separate them - Raydar (`inhouse`, `product`, `outstaff`) and Syndesus recruit for
  unnamed clients - so no rule yet. A row filed under a staffing association's name is a reposter
  (posting is Trio WFS's) - `rank --suspects`.
  Example PM search, live: 5 of 179 open, all hourly pay that had sorted them near the top.

## Defects handled in code

- **`q=` alone matches prose** (2026-09-15). `q=react` returned "Lifecycle Marketing Manager".
  Same for any occupation keyword. `cfg.q_problem` rejects `q` w/o `q_fields: title` - see
  [Title search](#title-search).
- **Facets ignore `q_fields`** (2026-10-09). `/jobs/facets?q=...&q_fields=title` answers with
  `meta.ignored_params: [{"param": "q_fields"}]`; without q_fields its counts read the words anywhere
  in a posting - "compliance" (3,562 US jobs titled it) summed to 61,000+ across categories,
  management alone 13,666. `probe --facets` with `q` tallies the newest 500 rows itself
  (`probe.title_facets`); `-` = untagged.
- **Unknown filter = every job** (2026-09-30). A misspelled param is ignored, not refused:
  `bogus_param=1` -> 798,143 US rows, flagged only in `meta.ignored_params` (`[{"param": ...}]`,
  search + facets). `freehire.understood` stops the pass before anything is stored.
- **A job board's clearance tag in titles** (2026-10-09). adzuna appends "with Security Clearance" to any
  cleared job's title ("Software Developer III with Security Clearance"): 814 of 5,347 US "security" titles
  in 30 days, 734 of them not security work; 392 of 2,320 "security engineer" titles; the job search's
  `requires_clearance` on 279 of the 814. `freehire.pay_word_only` drops a row whose searched word sits only
  in the tag; `normalize` sets the clearance flag from it.
- **`url` blank** (2026-11-25). Search rows and a job's own record carry `url: ""`: 26 of 281 new rows
  2026-11-23, 28 of 147 the next day, 149 of 157 on 2026-11-25; 100 of 100 unfiltered rows, 50 of 50 each on
  Workday, Greenhouse, Ashby, Lever. New field `apply_url` = `<base>/go/<public_slug>` (100 of 100; some
  end `?src=web`): 302, the employer's link in `Location`, tagged `utm_source=freehire.me` as `url` was.
  `ingest/freehire.py` `links()` asks it header-only at each job check for open rows with no link
  (`LINK_BATCH` a check, newest fetch first, newest posted first inside one; no link there -> again after `LINK_RETRY_DAYS`, no answer -> next check), stores `Location`,
  never follows it. A refetched row keeps the link it had (`store.upsert`): before, every refetch blanked it
  (312 of 6,701 rows on one list). `applied_count` read 0 after one header-only ask (n = 1) - whether a
  GET counts is unmeasured. `external_id` (`host/site:/job/...` on Workday, `board:id` on Greenhouse) could
  rebuild some links - not used: a built link is a guess.
- **`posted_at` stamped again** (2026-12-27). Old listings come back at the top of `sort=posted_at`. On the
  newest 300 US `comeet` rows, the 287 that led to an employer's own site had `posted_at` a median 68 days after
  `created_at` (270 over 7 days); the 13 `comeet.com` rows, 14 days (8 over 7). Other sources are unmeasured.
  Not handled in code.
- **Every link tagged** (2026-09-30). `url` carries `utm_source=freehire.me` (1431 of 1431 stored
  rows); a link copied from the employer's page doesn't. `store.link_key` drops `utm_*` before
  comparing; links stay as served.
- **WhatJobs links die in days** (2026-10-23). `whatjobs` rows link `whatjobs.com/pub_api__cpl__...`, a
  pay-per-click hop, not the posting. 161 open rows: every link first seen 7+ days ago (80 checked)
  answered 301 to WhatJobs' home page while the job search still listed it open; 3 of 7 at 4 days. A live
  one shows "redirected in 5 seconds", then hops on to another board's tracker (ZipRecruiter, Appcast,
  Jobrapido, Placed), never straight to the employer. 1 of 40 had a same-company copy from another source,
  so no link swap (`apply/listing_copy.py` style) helps. => `rank.link_days.whatjobs`: past it the row sorts
  + stays off Today like a stale one, reason "link likely dead". WhatJobs answers 429 after ~60 quick
  requests - probe one per 6 s.
- **Geography facets OR together** (2026-09-19). `regions` `countries` `cities` in one pass widen,
  never narrow: `countries=us` + `cities=new york,...` returned all-US hybrid/onsite (461 rows vs
  93 real). `cfg.load` rejects two in one pass; city tier uses `cities` alone.
- **City names carry no state** (2026-10-08). `cities=` matches the name in any state or country, and
  the row's `cities` list is loose (a Milford CT row under `Newark`; chain postings list 60 cities).
  100 newest: `Newark` CA 40, NJ 11; `Wayne` PA 32, MI 16, NJ 11; `Washington` pulls Washington state.
  A DC-area search (8 cities, internship passes): 29 of 78 rows named only other states (Seattle,
  Redmond, Arlington TX, Alexandria NSW). `regions` holds continents, no state filter. => a city pass
  carries `states:` (local only, `cfg` checks the codes); `rank.far` drops a row whose `location`
  names only other states or `countries` lacks us. No state written / remote => kept (can't tell):
  0 wrong drops on 151 rows read by hand.
- **Metro areas** (2026-10-26). `metros=` takes the job search's metro names, country in brackets
  (`New York City (US)`; `probe --facets metros countries=us` lists them w/ counts) and matches each row's
  own `metros` list - the city and its suburbs. React jobs, 7 days: `cities=New York City` 243,
  `metros=New York City (US)` 288 - 56 new (Jersey City 36, Norwalk CT 3, Rutherford 2, Secaucus,
  Hoboken, Parsippany, Woodbridge, Iselin, Yonkers, Stamford ...), 11 gone, every one w/o a real place
  ("United States", "Remote", blank). A North Jersey user's city tier never saw Jersey City (its own
  `cities=` value). Metro rows still carry loose tags (Saint Paul MN, Menlo Park CA 1 each) => keep
  `states:`. Geography facet like the rest: alone in its pass.
- **Reposter pollution** (2026-09-15). `jobgether` re-lists other employers' postings, held 4 of
  top 12 rows. Every profile blocklists the company `jobgether`; that catches only rows naming it (most name another
  firm, below, and pass); `uv run app/jobs.py rank --suspects` lists companies spanning
  `rank.suspect_min_categories` enrichment categories.
- **`jobgether` company names** (2026-12-17). One employer's posting came as two rows under two other firms' names;
  the real employer only in the text ("Position at <employer>"), the closing line names the wrong firm too. Its
  rows open "This is a fully remote job, the offer is available from: <places>" (300 of 300 sampled). Match a copy by
  title + text, never company (`apply/listing_copy.py`). `source=jobvite` rows carry `external_id` `<tenant>:<id>`.
- **HTML entities in names** (2026-12-27). `company` came as `JPMorgan Chase &amp; Co.` on 13 of 3,956 stored
  rows, all `source=dice`, fetched 2026-12-11 to 2026-12-25 (the slug says `-amp-` too); 18 other dice rows
  carried the plain `&` (one user's job list). `title` + `location`: 0 of 3,956. Stored as sent, the entity
  shows as text and the row matches no other JPMorgan row as the same employer. `text.plain_line` makes a name
  one plain line: it decodes each HTML entity that ends in `;`, however often encoded (never the legacy `&AMP` /
  `&not` forms: "R&AMPLE", "Sales&notes" are words; a real name inside words, `Research&Product;`, decodes too),
  removes what `strip_hidden` removes (`&#xE0041;` decodes to one) and turns line breaks and space runs into one
  space (`&#10;` would start a new line on the Today page). Used on `title`, `company`, `location` at
  `normalize`, on `title` + `company` of a job's own record (`jd.parse`), on the rows `listing_copy` and
  `coverage` compare, and inside `rank.norm_company` (a name in `blocklist.companies` may hold the entity).
  `freehire.decode_stored` repairs stored `jobs` rows + the record of a listed job (`applications`) at each job
  check. Not repaired: a record no listing holds (its key is built from its names), job folders and their files,
  `company_slug`.
- **Test postings live in results** (2026-09-19). `builtin-integration-sandbox` ("Senior
  Financial Analyst - Job 89 9/19/2026 ...") held 5 of 100 finance remote rows, also in
  `software_engineering`; no `enrichment.requirements` => cannot be tailored. Example profile
  blocklists it.
- **`posted_at` no novelty signal** (2026-09-15). Stamped at crawl time in batches:
  `posted_within_days=1` 25 rows vs `=7` 47. Novelty = `seen` table keyed on `public_slug`;
  `posted_within_days` only bounds fetch.
- **Enrichment tags leak across categories** (2026-09-15). freehire tags `react` onto marketing
  roles => `skills=` search needs `blocklist.categories: [marketing, sales]` locally.

## Internships + early career (2026-10-07, `countries=us`)

- Facets: `employment_type` internship 17,726 of 813,575 rows (~52% untagged); `seniority` intern
  15,622 (~75% untagged). Titles open: "intern" 7,979, "entry level" 2,728, "summer intern" 2,094,
  "junior" 1,974, "internship" 1,895, "co-op" 952, "new grad" 539, "early career" 303.
- 300 newest intern-titled rows: tagged internship 196, full_time 87, part_time 17 => the title
  decides the type (`rank.title_type`; one way - it keeps a job, never hides one); `seniority`
  intern on 297. Either tag (`seniority=intern` or `employment_type=internship`, two passes, one
  tier) covers 199 of 200 "internship", 156 of 171 "summer analyst", 70 of 90 "summer associate",
  153 of 200 "co-op" titles; "student assistant" / "student worker" (campus jobs) 9 + 18 of 344.
  Each tag alone misses up to a third. 300 newest `seniority=intern`: 200 intern/co-op titles, the
  rest trainee, new grad and a few mislabels (AI Engineer II, a Director) - `career_level: entry`
  sorts those lower.
- `enrichment.experience_years_min` often reads a sub-bar: 2 on "8+ years ... at least 2 on platform teams", 4 on
  "12+ years ... at least 4 of people management". 180 hard postings an AI judged (no line says years, readers
  disagree): tag right on 46, the posting's own text on 147 - ranking reads the text (`resume/posting_years.py`,
  `jobs/best-next.md` #Years from the posting's text); the tag only when there's no text.
- `enrichment.experience_years_min`: on 990 of 1,600 rows (8 categories), 749 >= 3; but 407 of
  990 have no years line in the required asks, and on early-career titles it reads wild ("Software
  Engineer - New Grad" 10, "Entry Level Sales Representative" 20, "18+ years old" 7). => a
  student's years demerit reads the required lines (`knockout.years_asked`: 1,149 reads on 10,360
  lines, 1 changed by the school-study rule, a true fix), never the tag.
- Graduation windows on required lines: 92 of 616 unique student required lines (2,268 intern /
  new grad / entry level / co-op / early career rows); 0 on 11,719 required lines of ordinary
  postings except 2 real summer-analyst programmes (`knockout.graduation_window`, hand-checked:
  1 misread - a line the source cut mid-date, now read open-ended). 144 of 308 intern rows state an
  enrolment or graduation requirement; 133 titles carry the year ("Summer 2027") - the
  internship's year, not a graduation window, never read as one.
- Pay on 74 of 308 intern rows (62 hourly, median top $49/hr on this tech-heavy source - never
  typical); 1 says "unpaid" in its first 1,000 characters.

## Project + program management (2026-10-09, `countries=us`)

Titled jobs, open / posted in the last 30 days: project manager 26,319 / 8,749, program manager 12,203 /
5,379, technical program manager 2,105 / 1,150 (212 remote), delivery manager 1,288, technical project
manager 844 / 354 (115 remote), program management 746, IT project manager 727 (84 remote), program
director 311, PMO 300, IT program manager 170. "program manager" holds every TPM title; "technical
project manager" + "IT project manager" are not in it. New York City: TPM 152, program manager 556;
Charlotte: program manager 101, TPM 3.
- Categories: `project_management` 40,139, its 1,000 newest: project manager titles 556, program
  manager 213, coordinators + assistants 105, TPM 66, technical project manager 21; about a fifth
  construction / facilities / field by title word. 1,000 newest TPM titles: project_management 902,
  hardware 33, management 17; "program manager": project_management 878, management 56.
- Business analysts are a separate job: `business_analysis` 6,859, 490 of its 500 newest titled
  analyst. 1,000 newest "business analyst" titles: business_analysis 747, data_analytics 95,
  operations 34, finance 21, project_management 13. A PM title pass brings none (0 analyst titles
  in 1,000 TPM, 2 "Program Analyst" in 1,000 program manager) => a PM who gets analyst jobs has a
  `business_analysis` (or data_analytics / finance) pass: never add one for a PM.
- Kinds by title word (1,000 newest, rough): TPM - software / IT / data / cloud / security ~790,
  hardware / manufacturing / defense / space ~115; "project manager" - construction / facilities /
  field ~260, software / IT ~150, plain ~490; "program manager" - 254 software / IT, the rest
  operations, defense, supply chain, social services (youth, day programs), HR, marketing. Need a
  clearance: TPM 112 of 1,000, program manager 168, project manager 36. "Portfolio manager" (1,370)
  in finance = investment management, not a PMO.
- Industry has no filter. `category=finance` = finance jobs (analysts, accountants), not jobs at
  banks. `domains` (fintech 15,513 US) is null on 47-56% of PM rows; of 57 TPM rows at banks, card
  networks, insurers by name, 42 untagged (every JPMorgan Chase row) => never a `domains` filter.
  Their industry counts through resume match (`best.py`).
- Engineering background asks, rejected as a rank rule: 225 of 702 TPM postings w/ requirements
  name CS / engineering in a required line, nearly all a degree "or equivalent" or a "TPM or
  software engineering" menu; a hard "N years as a software engineer" w/o alternative 20 of 1,249
  PM postings. PMP / PgMP / SAFe / ITIL asks are read (`knockout.credentials_asked`).
  Read instead (2026-10-28, 1,462 live US postings w/ requirements): an engineer's background - worked
  as one, coding, "strong / deep technical depth" - TPM 36 of 413, technical project manager 21 of 395,
  IT project manager 2 of 329, program manager 4 of 325. `rank.engineer_background: false` (a manager
  who leads technical work at a high level) sorts those lower; degree, managing software projects and
  "enough technical depth to follow" left out. "No coding required" said in 1 of 2,230 => no boost.
- What the interviews test (2,858 postings' full descriptions, TPM / finance split): delivery,
  stakeholders, risk 86-94%; system design 46% of TPM; SOX / Basel / CCAR ~0 =>
  `app/docs/apply/interview.md` #Program managers.
Shape: `app/profiles/program-manager.yml`.

## HR + people leadership

2026-10-09, `countries=us`. Titled jobs, open / posted in the last 30 days: HR 12,744 / 5,216, human resources 8,823 / 3,652,
people 3,553 / 1,656, HR business partner 2,490, people operations 1,240, HR director 395, director of
human resources 394, head of people 218, people director 175, vice president human resources 116,
people and culture 106, head of HR 50, chief human resources officer 45, CHRO 43, VP human resources
34, VP people 18, VP HR 16, chief people officer 10, SVP human resources 5. Tagged remote: human
resources 194, HR 271, people 165, head of people 8 - `work_mode` null on 53-76% of these rows.
- `category=hr` 8,780: newest 1,000 by title word - leading (director / VP / chief / head / officer)
  130, manager / lead / partner 357, coordinator / generalist / specialist / assistant ... 472.
  `seniority=c_level` in hr 475 (315 leading titles, 65 support titles mis-tagged); the three title
  passes "human resources" + "HR" + "people" hold 466 of them, the rest learning + development heads.
  Leading titles per 1,000 newest: human resources 148, people 151, HR 48. => title passes +
  `career_level: leader` (`rank.below_leader`: 1,301 of 3,341 unique HR rows carry a support word w/o
  a leading one - generalist 430, specialist 227, coordinator 181, analyst 97, assistant 85; "Executive
  Assistant to the CHRO" counts as support). Shape: `app/profiles/hr-leader.yml`.
- "HR" also matches a rate or shift in a title: 184 of 1,000 newest ("$20.25/hr", "Staff RN 12 Hr",
  "26/hr to start") => `freehire.pay_word_only` drops them at the job check; "Payroll/HR", "2027 HR
  Intern" keep it.
- "people" brings other work, ~1 in 7: People Products / People Tech engineers + designers, "People
  Solutions" account managers, "Helping People" consumer jobs => `blocklist.title_phrases` after a count.
- Pay: the job search's pay field on 1-8% of these rows per phrase, a dollar amount in the full text
  on 28-50%; leading titles 559: field 17, text range 237 (director median top $180k, VP / head
  $225k, chief $240k). => `paytext` (`pay-filter.md` #Pay read from the posting).
- Nonprofits: no filter (`domains`, `company_type` hold none; `company_type=nonprofit` answers 0).
  The employer calls itself one ("is a 501(c)(3) nonprofit organization") on 107 of 4,790 HR-titled
  rows' full text, 27 of 559 leading titles; another ~175 mention it otherwise (asks for nonprofit
  experience, clients, volunteer perks). `GET /companies/<slug>` carries `organization_type` ("Non-Profit", "Private", "Public",
  "Government" ... set on 123 of 250 random HR employers) + `industries` (`nonprofit`): 20 of 250 say
  nonprofit vs 6 by text, 4 both; 2 of the 20 are recruiting firms (misfiled). => `rank.posting_says:
  [nonprofit]` names it from either, never filters (`companies.nonprofit`). Big charities are thin
  here (freehire prunes non-tech roles at employers w/o tech evidence): American Red Cross 105 jobs,
  Salvation Army 214, YMCA 12, Habitat 3, Goodwill 0, Planned Parenthood 0 - say so if they want a
  nonprofit move.
- HR certification asks: 182 lines name SHRM / HRCI credentials on 9,768 unique required lines; 16
  ask one outright, the rest "preferred". A senior one answers its junior one (`knockout.ANSWERED_BY`:
  SHRM-SCP -> SHRM-CP, SPHR -> PHR).

## Work with no category: compliance + risk (2026-10-09, `countries=us`)

No `compliance` (or risk, audit, privacy) category among the 47. Titled jobs, open / posted in the
last 30 days: compliance 3,562 / 1,408 (manager 1,494, analyst 815, officer 396, specialist 177,
associate 77), regulatory affairs 965, GRC 376, privacy 300, risk analyst 286, internal audit 218,
regulatory compliance 187, trade compliance 162, AML 124, BSA 61, KYC 37, financial crimes 57,
sanctions 29, healthcare compliance 30, chief compliance officer 68. 500 newest "compliance": legal
248, management 73, security 43, project_management 34, finance 15, rest across 20+;
`work_mode` null 308, remote 94; `requires_clearance` 30. 1,000 newest by title word: security / GRC /
cyber 112, environmental / safety / fleet 77, trade / import / export 70, housing / grants /
government 66, engineer 45, tax / payroll 37, quality / validation 35, attorney / counsel 24,
healthcare 26, broker-dealer / investment 19, AML / BSA / KYC / fraud 15, product manager 13;
515 general (Compliance Analyst / Manager / Officer). => title passes, one phrase each, one tier
(`app/profiles/compliance.yml`); a category pass would drop half and add lawyers.
Risk, open / last 30 days: risk 2,283 / 826 (259 remote), risk manager 1,223, risk & compliance 316,
risk and compliance 136, risk analyst 286, credit risk 133, technology risk 89, enterprise risk 85,
IT risk 71, SOX 60, insurance risk 59, operational / fraud risk 47 each, model risk 46, market risk 43,
third-party risk 42, clinical risk 39, risk adjustment 27 (medical coding), ERM 25. 1,000 newest
"risk": management 422, security 153, project_management 44, legal 42, sales 37; 135 say compliance
too; remote 120, clearance 36. By word: security / cyber / IT 193, data / analytics 96, engineer 75
(insurance risk engineers = loss control), insurance / clinical / patient 70, operational /
enterprise 65, software / product 57, credit / lending 52, market / treasury / quant 44, third-party
/ vendor 37, sales 35, fraud / AML 27, model 22, risk adjustment 17; 338 general (Risk Manager).
Hospital Risk Manager posts often ask an active RN licence.
Required lines asking to hold a licence or certification (`knockout.credentials_asked`): 38 of
6,990 compliance, 41 of 5,003 risk (risk, risk management, SOX, internal controls, ERM): Series 7 /
24 / 57 / 63, CAMS, CPA, CIA, CISA, CRISC, CISSP, CPHRM, CTPRP, CBCP, RN. FRM, PRM, CFA, ARM, CPCU
show up as wishes ("preferred", "a plus") - never read as asked.

## Cybersecurity + information security (2026-10-09, `countries=us`)

Titled jobs, open / posted in the last 30 days: security 12,205 / 5,347, security engineer 4,815 / 2,320,
cybersecurity 2,727 / 1,098, cyber 2,000 / 688, information security 1,483 / 620, security analyst 1,348,
cyber security 1,053, identity 719, security architect 670, cloud security 652, devsecops 638, security
operations 625, product security 468, IAM 467, threat 441, application security 423, GRC 373, incident
response 285, security director 285, vulnerability 259, detection 226, red team 132, penetration tester 129,
SOC analyst 114, infosec 108, CISO 83, chief information security officer 80, director of security 79, head of
security 41, VP security 33. "cyber" does not hold "cybersecurity" (word stems).
- `category=security` 12,100 open, 4,976 posted in 30 days: 4,904 security titles; the rest hospital / guard
  "Security Operations Center Officer" dispatch, "Incident Response Manager (Armed)", "Executive Assistant -
  CISO". Every CISO, head and director title found by a title pass was already in it. => the base pass
  (`app/profiles/cybersecurity.yml`).
- Outside it: "cyber" adds 207 of 688 (management 30, software 26, untagged 22: Cyber SOC Manager, Sr Manager -
  Cyber Defense), "information security" 65 of 620 (54 management: ISO, ISSM), "cybersecurity" 30 of 1,098.
  "security engineer" adds 745 - 392 of them the clearance tag above, the rest security software engineers
  and plain software engineers ("Software Engineer (Security)"); "product security" 83, "security
  engineering" 64 (Security Engineering Manager), "security program manager" 84 - a pass each on the user's
  yes. A plain "security" pass: 2,368 outside the category, ~400 cyber - physical security managers, guards,
  security sales, "Employment Security", the clearance tag.
- Need a clearance: 1,181 of 4,976 category jobs (122 of 841 remote). Required lines: 707 of 5,248 postings
  name one, 503 ask one held (Secret 189, Top Secret 140, TS/SCI 174; a polygraph 59) - `knockout.clearance_asked`
  vs the level their resume shows (`rank.asks_beyond`). The flag is missing on 10 of 549 senior postings w/ a
  required clearance line - read off the line (`rank.clearance`).
- Certifications on required lines: 557 of 23,420 unique lines name a cyber cert - CISSP 282, Security+ 203,
  CISM 138, CISA 96, CySA+ 65, CCSP 55, CEH 51, CASP+ 51, GSEC 50, GCIH 43, CCNA 42, SSCP 36, OSCP 29; DoD
  8570 / 8140 named on 626, a category + level ("IAT Level II") read off DoD's chart on 156 postings
  (`knockout.dod_asked`). Before: 118 read; Security+ never (a word ending "+").
- Level: senior IC titles 1,964 of 5,248, director / VP / chief / head 290; numbered first rungs ("Analyst I",
  "Tier 1") 85 (`rank.first_rung`). Pay stated in the text: senior median top of range $202k (p25 $172k, 1,108
  of 1,964), leaders $250k (p25 $204k, 149 of 290).
- Where: Washington 310, New York City 309, San Francisco 184, Austin 114, Seattle 113, Arlington 93,
  McLean 58, Reston 56, "Maryland City" (Fort Meade) 53, Huntsville 37, Colorado Springs 26.
Resume side (certs, clearance, ask match): `docs/resume/bullets.md` #Security resumes; interviews:
`docs/apply/interview.md` #Security.

## Video work: editing, shooting, motion (2026-10-09, `countries=us`)

Titled jobs, open / posted in the last 30 days (remote open): video 817 / 334 (143), editor 556 / 223
(138), content creator 459 / 158, video editor 263 / 111, videographer 221 / 61 (14), multimedia 198,
video producer 149 / 77, motion designer 135 / 61 (32), animator 84, video content 61, media producer
41, videographer/editor 35, VFX 33, motion graphics 32, creative producer 31, post-production 18,
assistant editor 6, colorist 4, film editor 1. A slash joins words ("videographer/editor" 35, not in
"videographer"). City: New York City video 122, editor 68; Los Angeles proper video 20 (its studios
sit in Burbank, Santa Monica, Culver City).
`category=creative` 1,270 US, its 500 newest: video producer 22, video editor 19, photographers 50+,
game artists + animators; 500 newest "video" titles: creative 223, marketing 58, management 43, design
32, software_engineering 22, project_management 17, sales 14, 25+ others => title passes
(`app/profiles/video.yml`), never the category alone. Noise in the "video" pass (500 newest): engineer
/ developer 67 (streaming, Prime Video), sales 15, software / product manager 13, network / AV 11,
scientist 7; in "editor": technical writer 64, photo editor 48, social media editor 19, news 15, copy 8.
1,023 video / editor / motion rows: `employment_type` null 486, full_time 214, contract 182, part_time
104; `work_mode` null 584, remote 191; `salary_period` set on 161 (year 120, hour 37, month 4), no day rates seen.
Required asks (4,253 lines on 551 rows): portfolio / reel on 204 rows (`knockout.portfolio_asked`; hand
check below), Premiere 231 lines, After Effects 193, social formats 315, camera / shooting 287,
storytelling 173, broadcast / news 172, years 297, degree 125, AI tools 105, DaVinci 56, Final Cut 54,
color grading 38, edit test 37, drone / Part 107 12, union / guild 4.
Portfolio reader, hand-checked on 6 fields' required lines (video 3,828, creative 2,490, marketing
1,985, software 2,272, finance 1,759, healthcare 763): hits 209 / 121 / 23 / 2 / 1 / 0. Cut before:
"managing portfolios", "cash portfolios", "a portfolio of strategic investments", "enterprise
portfolio", "the NBCUniversal portfolio", Instagram "Reels", slot-machine "reel spins".
Freelance / temporary titles, 3,000 newest rows over 6 fields: 63; tagged contract 38, part_time 15,
full_time 5, internship 4 => `rank.TITLE_TYPES` reads them contract.
Resume side (import, numbers, credits, reel link, letters): `docs/resume/bullets.md` #Video resumes.

## Software engineering kinds

2026-10-09, `countries=us`. Software engineering = many jobs under one name. Categories split it
by title: newest 1,000 each, `frontend` 1,000 titled front-end, `fullstack` 881 full-stack + 119
front-end, `backend` 982 back-end, `mobile` 919 mobile, `embedded` 949 systems.
`software_engineering` (42,421) holds the
rest: 582 of 1,000 titled plainly ("Senior Software Engineer"), 163 systems, 132 back-end, 49
infra, 41 data / AI, 16 front-end. A plain title's kind shows only in `skills`: of 582, front-end
tags (react, typescript, css ...) on 201, back-end / systems tags w/o any front-end one on 225,
neither 152. Titles filed elsewhere (500 newest each): "ui developer" design 375, frontend 65;
"ui engineer" design 174, frontend 45; "web developer" software_engineering 308, fullstack 98,
frontend 43 - real developer jobs (react / javascript / css tags), so a `category=frontend` search
misses most UI and web developers.
`skills=` values OR together (react 15,528, typescript 26,504, both 33,981).

Front-end search, remote US: `category=frontend,fullstack` 1,279; `software_engineering` +
`skills=react,typescript,javascript,angular,vue,nextjs` 1,896, none overlapping, 1,323 plain
titles; title passes new to both: ui developer 19 of 29, ui engineer 20 of 26, ux engineer 19 of
22, web developer 24 of 112. `design` + front-end skills: 151, half product designers => title
passes instead. Shape: `app/profiles/frontend.yml`.

`rank.software_kinds` (`app/software.py`): a title's role words decide (front-end, back-end,
embedded, mobile, platform, data ...), its language words only when it has none - "Senior Backend
Engineer (TypeScript)" is back-end (19 of 1,000 `backend` rows read front-end on the language
alone); plain titles are read off skill tags, sorted lower only on another kind's stack w/ none of
theirs. As front-end + full-stack: `frontend` + `fullstack` 2,000 of 2,000 kept; `backend` 992 of
1,000 flagged, `mobile` 993, `embedded` 997 - every one kept names front-end work too ("Front-End/
Back-End Engineer", "Embedded UI Engineer"). The remote skills pass above: 1,418 kept, 478 lower.
Plain titles lowered by tags: 18 of 250 mention front-end words anywhere, read by hand mostly
in passing ("integrate backend services with frontend applications"). Sorted lower, never hidden;
`blocklist.software_kinds` hides by title only, after the user sees the count.
A language they don't want ("no Java"): `rank.avoid_skills` reads the required lines, not the tags,
when there are any - a front-end list, 2026-10-12: 31 of 161 open rows name Java in a required line or
tag, 17 only as one choice of several ("Python, Node.js, or Java"), so 14 sort lower. A title naming it goes
after every other job (`rank.title_avoided`, 2026-11-03).
Customer-facing titles (2026-10-28, `customer` kind): the job search tags pre-sales, setup + support
jobs w/ the product's stack - "Solutions Engineer - NYC" carried react + typescript, read as
front-end, #3 of a front-end user's nearby list. Category can't sort them: `solutions_engineering`
held 54 open rows of a React search, 40 Forward Deployed (builds software). Title words do: of 2,558
open rows, 44 named (sales / solutions / presales / customer / implementation / support engineer,
technical consultant, technical account manager), 0 Forward Deployed, 0 "Software Engineer,
Solutions Engineering" (the team, not the job). Sorted lower for any `rank.software_kinds` w/o it.

## Null facets outside tech (2026-09-19)

Healthcare sample: `seniority` null ~95% of rows, `work_mode` ~85%, `employment_type` ~30%.
Filtering on facet drops every null row, not only mismatches. => filter only on facets whose
probe tally shows few `-` (null); `work_mode=remote` safe (remote rows carry it). TUI lists null
seniority as `unspecified`.

## Filters vs rank boosts (2026-09-15, `skills=react` remote US slice)

Hard filter drops rows w/ NO data, not rows that fail:
- `salary_min=<floor>` cut 177 -> 40; only 91 of 247 carried salary. => `rank.salary_floor_usd`
  compared to TOP of posted range ($55k-$90k meets $60k), applied locally, never as a search
  param; rows then ordered by midpoint. Under it = hidden by `rank.pay_filter`, no pay listed kept
  unless they choose (`pay-filter.md`).
- `collections` cut 177 -> 21. => `rank.boost_collections` boost, below pay: `bigtech`
  `unicorn` `yc` mean nothing outside tech, so only order rows w/o pay. Default `fortune500`.
- `employment_type` / level: same null problem => `rank.employment_types` + `rank.career_level`
  demote clear mismatches (title words, stated type); null never demoted.
- `category=frontend,fullstack` cut 247 -> 103, dropped React roles filed under
  `software_engineering`. => tech search by one skill uses `skills=` alone, no `category=`.
  Kind of software work (front-end, not back-end): [Software engineering kinds](#software-engineering-kinds).
- `seniority` facet skewed (senior 168, junior 3, middle 6): junior levels live in title string,
  not facet.

## Title search

`q=<words>&q_fields=title` matches titles only. Measured 2026-10-01, `countries=us`:

| title | unquoted | quoted (every word) |
|---|---|---|
| nurse | 269 | 111 |
| registered nurse | 240 | 50 |
| RN | 19,851 | 19,827 |
| teacher | 85 | 69 |
| accountant | 52 | 18 |
| medical assistant | 3,759 | 275 |
| data analyst | 23,232 | 3,462 |
| software engineer | 37,068 | 30,043 |

Unquoted, one word also matches longer words ("nurse" -> "Nursery ...", 35 of the first 100) and
several words match any of them ("staff accountant" 12,818, mostly Staff ... Engineer) =>
`freehire.phrase` always quotes. No OR: `"registered nurse" OR "rn"` -> 24 (titles holding both)
=> one phrase per pass (`cfg.q_problem` rejects a list). `probe --title A --title B` counts each
form, open + posted in the last 30 days.
Quoted is every word, any order, word stems - not the phrase as written (2026-10-09): titles not
holding it literally, "technical project manager" 149 of 844, "IT project manager" 210 of 727,
"technical program manager" 53 of 1,000, "program manager" 85 of 1,000. Mostly the same job
("Project Manager - Technical", "Technical Project/Program Manager", "Technical Program
Management"); a few the opposite ("Non-Technical Project/Program Manager", "Project Manager (Non
IT)") or another job ("Program Security Manager") - `blocklist.title_phrases` once counted.

## Companies (2026-10-03)

Job rows carry `company` + `company_slug`, no website. `GET /companies/<company_slug>` ->
`data.company.company_info.website` (Notion https://notion.so, Figma https://figma.com);
`company_info` empty for some (Muse Group); 404 = no record. 17 of 30 companies of the newest 30
US postings had a website. No about-us URL anywhere => main website only, never a guessed path or a
URL built from the slug. Python urllib w/o a User-Agent gets 403; httpx fine.
`app/companies.py`: asked at the job check (50 per check, one after another), cached in
`companies` 30 d, failure = asked again next check; Today links it, else plain name (no web search, owner 2026-10-03).

## What the job source leaves out

freehire is an IT job board and prunes the rest by design (their catalog-pruning design,
2026-07-25; dictionary `internal/dict/classify/nontech.go`): titles on a hands-on/non-tech list
are deleted at every company, and non-tech roles at companies w/ no tech evidence. The list holds
whole words - nurse, registered nurse, lpn, cna, teacher, accountant, pharmacist, therapist,
driver, cashier, warehouse... - so the short form can survive: Healthcare 31,964 US jobs, 17,849
titled RN, 50 "registered nurse"; teacher 69, accountant 18 open (0 posted in 30 days)
(2026-10-01). => a category count says nothing about one role: setup counts every form of the
user's title (`probe --title`) and says plainly when the source carries few. Counts move as
pruning waves run - re-measure, never quote these.

## Rejected sources (2026-09-15)

- **Himalayas** - every filter returns identical `totalCount=104918`; bulk dump, not search API.
- **`wallentx/jobscout`** - human commits stop 2026-06-24; new source needs Go code. Layout
  reference only.
- **Remotive** - 16 jobs total, filters ignored.
