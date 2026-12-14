# Oracle Recruiting Cloud application forms - measured facts

Oracle Recruiting Cloud = the recruiting part of Oracle's HR suite (Fusion HCM), used by large
employers; 5.1% of freehire's US postings (41.0k, 2026-10-03). `app/apply/systems/oracle.py` reads
the page the user is on (start box, then each step behind it, read generically by `dom`); shared
steps in `apply-systems.md`. Tenant named by letter, never employer; add yours as a new line.

**Measured: links, the start box (4 tenants, writes blocked, 2026-10-03); the steps behind it on one
real application (tenant E, 2026-12-14: read off the open tab, steps 1 and 4 in full, 2 and 3 in
part). Not measured: the requests each step sends.**

## Links

- `<pod>.fa.<dc>.oraclecloud.com/hcmUI/CandidateExperience/<lang>/sites/<site>/job/<id>` - every
  freehire `oracle` link (300 of 300 newest US, 2026-10-03). Hosts: `<pod>.fa.us2` (147),
  `fa-<x>-saasfaprod1.fa.ocs` / `<x>.fa.ocs` (83), `.fa.us6` (46), `.fa` (19), `em5`, `us1`, `us8`;
  1 on the employer's own domain - matched by Oracle's path, any host.
- `<id>` may carry letters (`REQ_814278`); ids are per employer, so the tab = host + site + id
  (`on_tab`), never the host alone.
- `application_url` = `.../<lang=en>/sites/<site>/job/<id>/apply/email`: the start box opens
  straight from it (4 of 4), in English - its steps are named by the English words.
- `measure --click "Apply Now"` on the job page (tenant A) clicked, but the read stayed on the job
  page; why unmeasured. `recover` opens the start box's link instead (a read), never clicks.

## Start box (tenants A, B, C, D)

"Job application form" - "Authentication screen. You don't need to have an account". The page's
own words: "Get started right away by providing us an email address. ... Your profile will be
created and kept up to date automatically as you enter details for each of your job applications."

| Box | Required | Filler |
|---|---|---|
| Email Address (`primary-email-<n>`, type email, autocomplete email) | yes | resume email |
| honeypot (`honey-pot-<n>`, text) - read as shown, meant for bots | no | never: not a question (`page_only`), `fill` refuses it. Its id number swaps with the email box's between employers (A: email 0 / trap 1, B: email 1 / trap 0): a stale hook fails on dom's label check |
| I agree with the terms and conditions (`legal-disclaimer-checkbox`) | yes | the applicant's own tick, never ours (`signs`) |
| Next, Cancel | - | Next = the applicant's click |
| "Do you want to communicate by phone instead?" (B only) | - | a switch to a phone box; not clicked - unmeasured |
| Cookie banner (A, C, D: Accept / Decline, Opt Out) | - | the applicant's choice; nothing clicks it |

Also on every page: a hidden digital-assistant box (`oda-work-summary-text-area`, required) -
dropped (`page_only`). It is on the page before the form's own boxes draw, and a wait on "any box"
ends on it (tenant E: the first read found no box of the form): on an application page `drawn`
reads until two reads show the same boxes of the form, `DRAW_S` at most. No password box (4 of 4). Captcha: none on 4 start boxes (2026-10-03); an
invisible hCaptcha + a `g-recaptcha-response` box on 2 of 7 start boxes (2026-10-06, 2 tenants) - the
applicant's own, listed as their step.

Easy Apply route (1 tenant, 2026-10-06): `.../apply/email` redirects to `.../easy-apply/email`, label
"What's your email?", heading "Authentication screen. Let's get started", button "Next" - same email
box name (`primary-email`), so `on_tab` + `read` treat it as the start box. The "communicate by phone
instead?" switch showed on a second tenant too.

`try`, 3 tenants (A, B, D): Email ok, terms left as the applicant's step, 0 writes sent.
`read` recognises the start box by its email box (`name=primary-email`), page = "Job application form".

## Read back (2026-10)

What `oracle.holds` reads off the page once the form had time to keep it (`form.recheck`: refilled
once, still gone -> FAIL to fill by hand) - what shows, never the answer it was given. `dom.holds` on
the page without the bot trap. Fixtures `app/tests/fixtures/oracle/start-box.html` +
`start-box-easy-apply.html` (rebuilt from measure reads); Chrome tests in `test_apply_oracle.py`.

| Box | Read back |
|---|---|
| Email | its value exactly as typed, shown + label unchanged; emptied -> not held |
| honeypot | never: a hook or title naming the trap reads as not held, filled or not |
| terms tick | never ours (`signs`) - not held, ticked or not |
| box not on the page | not held |

No upload on the start box. Steps behind it: `dom.holds` under the hook the box has now (`as_drawn`);
a list box holds what its input shows (a zip pick shows the zip alone).

## Closed posting (2026-10-06)

Measured over `.data/links/oracle-open.txt` + `-closed.txt` (42 links, 21 employers on the open list):
plain GETs of each posting's record + its site's job list, 2 s apart, 0 429; 20 page loads (max 6 per
host, canary ok each). Counts in `.data/measure/oracle-closed-check-2026-10-06.json`.

| List | Links | Record posted, on the job list | Record, no posted date, off list | Record gone (`items` []), off list |
|---|---|---|---|---|
| open | 26 | 19 | 3 | 4 |
| closed | 16 | 2 | 2 | 12 |

Start-box link loaded (9 links + 1 made-up id):

| Record | Links | Start box | "This job is no longer available." |
|---|---|---|---|
| posted (open 1, closed 1) | 2 | 2 | 0 |
| no posted date (open) | 1 | 1 | 0 |
| gone (open 4, closed 2) | 6 | 3 | 3 |
| made-up id | 1 | 0 | 1 |

- Closed page: `.../apply/email` redirects to the job page `.../job/<id>`, no boxes, words "This job is
  no longer available. You may also VIEW ALL JOBS / SEARCH FOR JOBS." (`form.CLOSED` matches).
- Record gone != closed: 3 of 6 gone records still opened a start box (2 tenants, Easy Apply on one).
  So the page decides first (`form.closed`: a box shows -> open; closed words -> closed); the record
  only speaks when neither shows.
- On the job list <=> posted start date past: 42 of 42. `ExternalPostedEndDate` past: 0 seen.
- Rule (`oracle.closed`): record gone -> "Oracle no longer has the posting on record - it may have
  closed"; end date past -> "may have closed"; no / future start date or any error -> "can't tell";
  posted -> None. Start box read as closed: 0 of 7.

## Steps after Next (tenant E, one application, 2026-12-14)

Read off the open tab while the owner applied. Requests on the wire: not captured.

- After Next on the start box the site asks the applicant to confirm who they are, the boxes filled
  from their email (the owner's words; that page was not read). A returning applicant's steps come
  filled from their profile.
- Steps: `.../apply/section/<n>`, heading "<title> application, step n of 4". BACK + NEXT under steps
  1-3, BACK + SUBMIT under step 4 (`more_pages`: no Submit button shown = a later page follows, so
  `fill` records the form as filled on the Submit step only, whatever earlier steps' questions the
  answers file still holds).
- After Submit the tab goes to `.../sites/<site>/my-profile`, "My Applications" (`sent.md`).

| Step | Boxes read | Filler |
|---|---|---|
| 1 | "Import your profile" file box; Title radios; First / Middle / Last Name; Email Address (read-only: the profile's); phone country code (list), Phone Number; Address: Country, Address Line 1-3, City, Tax District, County, State, Postal Code (lists, the lines aside); Preferred Location | resume into the import box (`upload_on_apply`), names, phone, address; a locked box is read, never typed (`dom.put_text`) |
| 2 "Application Questions" | none on one read, made before `drawn` waited for the form's boxes: cause not measured (late draw, or Yes / No answers that are not inputs, selects or radio roles). Its questions, from the owner's paste: 18 or older, authorized to work, sponsorship | a step that still shows no box: `read` says it is the applicant's |
| 3 Education, Experience | one tile per job the import read (title, employer, dates, edit + delete buttons), ADD EXPERIENCE; an open education form (Degree, School, end month + year, Country, Area of Study, CANCEL / SAVE) | none: a tile is not a box - the applicant checks them |
| 4 | the resume by name + REMOVE RESUME; Upload Cover Letter; Link 1, Link 2 (url); Ethnicity tick, race ticks; Gender, Military Spouse/Domestic Partner, Military Status, Veteran Status (lists); marketing tick; "Full Name" under E-Signature (`name=fullName`, required) | links; voluntary boxes, the marketing tick and the signature are the applicant's (`signature`: `name=fullName` or a box under an "E-Signature" heading -> `on_page`: never drafted, never filled, an answer written into the file refused by `questions.on_page`) |

- Later steps' ticks and file boxes are in the page from step 1, not shown: `dom.questions` lists a
  tick or a file box shown or not, so step 1's read prints them too. `fill` leaves a box that is
  not shown for its own step (LATER); a file box is the exception (the import box is not shown).
- Ids end in a counter the page gives at each draw: `addressLine1-26` became `-45` when the import
  redrew the address block. A question's id is its box's `name` (`[name="addressLine1"]`) when no
  other box on the page has that name, else its hook (`named`); `as_drawn` finds the box again
  under the hook it has now. After an import `fill` waits for the redraw (`redrawn`, `IMPORT_S` at
  most).
- Lists: `input[role=combobox][aria-controls=<id>-listbox]`; the open list is `div[role=grid]` of
  `div[role=row] > div[role=gridcell].cx-select__list-item` - no `role=option` (`dom.put_combo`
  reads the list the box names). State offers every 2-letter code whatever is typed. Postal Code
  offers the State's zips only, each "zip, city, county, state"; a pick shows the zip alone and fills
  City and County. Fill order: State, Postal Code, City, County (`ADDRESS_ORDER`); a list box that
  already shows its answer is left alone (`oracle.fill`, `oracle.shows`). The zip box alone takes the one option
  that opens with "answer," (`dom.put_combo` `led`) and waits for it up to `LIST_MS`: whether the
  list shows other rows before its own is not measured. Two towns under one zip = ASK.
- Saved address (`home_address`). This path ran on the hand-built page only (`step-1.html`, `?us`),
  never on the real step. The boxes under the "Address" heading get their keys from their titles
  (`questions.address_key`), so `prepare` answers them. State: the answer stays the saved full name,
  and `fill` picks its 2-letter code (`questions.also_written`; `dom.pick_of`, `dom.holds` and
  `oracle.shows` accept the two forms). Country: "United States" if the saved state is the full name
  of a US state. Not measured for the real Country box: the name its list uses for the US, how the
  list filters typed text (the fixture: by the first letters), if the box comes filled, and if a pick
  draws the address block again. City and County carry `follows` (the zip box's title). County, and
  City when no city is saved: `prepare` answers `true`, and `fill` says `ok` when the zip box holds
  a pick and the box shows a value (`zip_filled` waits `ZIP_FILLS_S` at most), else ASK. Not
  measured: the real delay, and if every tenant's zip pick fills them. The label of the phone
  country code list is not on record: the heading above it is not "Address", so it gets no key.
  Tax District: no saved answer.
- Import: choosing a file sends it; the page then shows Oracle's own reading of it - State, one tile
  per job, education, links - and the file as the application's resume on step 4. Misreads on one
  resume (job header "Title | Employer" over a line describing the employer, measured 2026-12-14): 3
  of 6 tiles "Unnamed Job Title" with the describing line as the employer, 1 start date taken from
  another job, the State of the city in the contact line in place of the profile's, a link as
  `https:///ww<domain>`. `steps` tells the applicant to check them before Next.

Apply flow read on 4 tenants (`recruitingCEApplyFlows`, a public GET): `LegalEnabledFlag` 4 of 4,
`EsignEnabledFlag` 4 of 4 (an e-signature step likely follows: typing their name is the applicant's
own act - `read` says so), `TCOptinEnabledFlag` 3 of 4, `OptinEnabledFlag` 2 of 4,
`QuickApplyEnabledFlag` 0 of 4. Settings (tenant A): `ORA_IRC_AUTO_CONFIRM_CANDIDATE_ENABLED` Y,
`SMS_ENABLED_EXTERNAL_CANDIDATES` N.

`read` takes whatever a step shows as plain boxes (`dom.questions`), page = its first heading, and
prints "one application measured - check every box".

Window: offered since the owner's yes 2026-10-07 (plan-k8n.20): `fill --in-window`, off by default, one holder
keeps the user's tab between pages; its note says pages after Next, the resume upload + any check at Submit are
untested there (`vscode-browser.md` "Oracle - route 2").

## Form definition

None public for the questions: they come after the applicant's profile is made, behind Next.
Public GETs, no key, same origin: `recruitingCEJobRequisitionDetails?expand=all&
onlyData=true&finder=ById;Id="<id>",siteNumber=<site>` (the posting) and `recruitingCEApplyFlows?
finder=findByRequisitionNumber;RequisitionNumber="<id>"` (flow flags, legal + e-signature text).

## What leaves the computer, when

| What | When |
|---|---|
| Listing id (posting, apply flow, site settings reads) | opening the start box |
| Visit tracking (`recruitingCEUserTrackings` POST, B), ad tags (Google, C) | page load (blocked in every run) |
| Listing id (posting record read) | only when no box shows, to say why (`closed`) |
| Email | the user's own click on Next - before the form |
| Resume file | choosing it in step 1's "Import your profile" box (the page shows what Oracle read from it at once, tenant E) - before Submit |
| Each step's answers | the user's click on Next at the latest (`NEXT_SENDS`). The start box's words: the profile is "kept up to date automatically as you enter details"; requests not captured, so whether a box is sent as it is filled is not measured |
| The application | the user's click on Submit |

## Tenant notes

- A (`<pod>.fa.us2`): start box, cookie banner; email filled by `try` (2026-10-03).
- B (`fa-<x>-saasfaprod1.fa.ocs`): start box offers phone instead of email; email filled by `try`.
- C (`<pod>.fa.us2`): start box with an extra note for current workers; measured, not tried.
- D (`<x>.fa.ocs`): start box, cookie banner with Opt Out; email filled by `try`.
- E (`<pod>.fa`): start box with a security check; an identity check after Next (the owner's words);
  4 steps, one real application sent by the owner (2026-12-14), steps 2-4 filled by hand. The step
  filler as it is now ran on hand-built pages only (`fixtures/oracle/step-*.html`), never on a live
  step.
