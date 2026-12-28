# Comeet application forms - measured facts

Comeet (also Spark Hire Recruit) hosts careers pages. Measured 2026-12-11 on 4 tenants (A-D, never named): the
posting data read over plain HTTP on all 4; the form opened and filled in headless Chrome on A; `apply-form try`
(canary ok, 0 writes sent, 8-9 blocked each) on B, C and D. Page templates + script read from `www.comeet.co`
the same day. Saved reads: `app/tests/fixtures/comeet/tenant-*.json` (the three data objects, anonymised to Acme),
`page-excerpt.html`, and `form.html` (the measured parts, words anonymised, a small script in place of Comeet's
Angular).

## Links

`https://www.comeet.com/jobs/<company>/<company uid>/<slug>/<job uid>`; a uid is two to five letters or digits,
a dot, two to five more (`00.000`). The slug can be anything: Comeet answers the same page. `comeet.co` serves
the same page. freehire's `source` is `comeet`, its rows carry `utm_source=freehire.me`. Of the 30 newest US rows
read 2026-12-11, 10 led to `www.comeet.com`; 20 led to the employer's own site with Comeet's widget in it
(`<employer>/careers/?job=<job uid>`, `<employer>/careers/co/<place>/<job uid>/<slug>/all`): those are not matched.

Measured 2026-12-27, newest US rows, each link read through `apply_url`: 0 of 50, 3 of 100, 13 of 300 and 87 of
500 matched. No `comeet.com` or `comeet.co` link failed to match, and no employer had both kinds. The top rows were
old listings with a new `posted_at` (freehire.md "`posted_at` stamped again"). The first match was row 51, the 17th
employer: the live test reads one link per employer.

## Where the form comes from

The posting page's script carries `COMPANY_DATA`, `POSITION_DATA` and `QUESTIONNAIRES_DATA`. `prepare` reads
them with one GET (no cookie; the app's User-Agent passed Comeet's bot shield on every read). Each is found as a
line that starts `NAME = ` (the page also holds `OLD_COMPANY_DATA` and employer prose with the same words).

- A gone posting: Comeet answers 200 with the company's page and `POSITION_DATA = null` - read as "may have
  closed". A page with no data (a bot check) or data that does not parse is "can't tell", never "closed".
- Which boxes (`COMPANY_DATA.application_form_settings.applicant_fields`, read in the page script's
  `getDefaultConfigBySettings`): an empty dict shows First name, Last name, Email, Phone, Resume, Personal
  website, Cover Letter, Portfolio and Personal note; required are the names, Email, Phone and Resume. A non-empty
  dict shows a box only when its key is listed (`email`, `phone`, `resume`, `linkedin`, `website`, `coverletter`,
  `portfolio`, `personalnote`) and that box is required when the value is `true`. Resume and LinkedIn are
  required by `require_profile` (`none` when unset): `resume` or `resume-linkedin` for Resume, `linkedin` or
  `resume-linkedin` for LinkedIn; `none` and `any` require neither box. Measured: tenant B listed its fields
  (cover letter required, no Portfolio, no Personal note); the others had an empty dict. LinkedIn in the empty
  case is unmeasured (no box on the 3 forms).
- Two ticks, shown by `POSITION_DATA` flags: `#gdprConsent` when `is_consent_needed` (keep my data longer),
  `#smsOptIn` when `is_sms_consent_needed` (it has no `name`). Both are the user's, never ticked.
- `QUESTIONNAIRES_DATA` = each questionnaire's `id`, `name`, `specific_type` (1 = the voluntary survey),
  `show_collapsed_in_application_form`, and `questions`: `uid`, `title`, `type`, `explanation`, `fineprint`,
  `options[]` (`uid`, `title`), `is_required` (the survey: `isRequired`). Every questionnaire is drawn inside the
  form, except a collapsed one with no required question: it is hidden behind its link (the widget template's
  `ng-show`), so `fill` says "folded" and leaves it. The words under a question join its title, so what decides
  a consent or a voluntary question sees them.

| `type` | Widget | Shared kind |
|---|---|---|
| 1 | text box | text |
| 2 | textarea | longtext |
| 3 | radios | choice; Yes / No only -> yesno |
| 4 | dropdown (radios in the phone layout) | choice |
| 5 | ticks, one per option | multichoice; a lone tick is an agreement or acknowledgement, left to the user |
| 6 file, 7 date | no box in the template | text, native `comeet:unknown`, left to the user |
| 8 | words only | skipped |

Types 1-5 were seen on 4 tenants. A questionnaire shown only after Submit (`postSubmitQuestionnaires` in the
script) is never read. A question without a `uid`, a questionnaire without an `id` and a null title are skipped or
left empty; the page has nothing to address.

## Opening the form

The Apply button is `button[data-qa="applyButton"]` (`id=showApplyForm` is reused by two other buttons in the
template). It is removed once the form is open. Pressing it draws an `iframe` named `comeet-applyform-<time>-<n>`
on `www.comeet.co` (src `.../apply?token=...`; the name changes per load, the token was the same on two loads of
one posting). `recover` presses the button only while no such frame exists; a frame already drawn is waited for.
`READY` is the button or the frame. `form_frame` takes the frame by that name prefix plus `#inputFirstName`: the
refer-a-friend form shares the template. `dom.snapshot` skips the frame (another host).

## Boxes

Inside `form#applyForm`, by `name` (shown as above):

| name | Label | Kind / key |
|---|---|---|
| firstName, lastName | First name, Last name | text `first_name`, `last_name` |
| email, phone | Email, Phone | email, phone |
| cv | Resume ("Attach Resume") | file `resume` |
| linkedin (`#linkedin`, type url) | LinkedIn profile | url `linkedin`, from the resume's link |
| websiteUrl | Personal website | url `website` |
| coverLetter | Cover Letter | file `cover_letter` |
| portfolio | Portfolio | file, no key: never the resume box |
| comment | Personal note | longtext |

Questionnaire boxes: text, textarea and dropdown boxes are named by their title (`name` = `id` = the title); two
with one title cannot be told apart, so `fill` asks. Radios are `input[name=q<questionnaire id>_<uid>]`, ticks
`name=q<qn>_<uid>_<n>`; both have `id=<qn>_<uid>_<option uid>`, which is how an option is found (the label can
carry an extra explanation span). Question id: `q<qn>_<uid>`.

## Widgets

- Phone: intl-tel-input, `initialCountry` = the server-detected country (United States on the test machine,
  empty elsewhere). The number goes in as `+<country code><digits>`: ten digits are US / Canada (+1), `+<code> ...`
  as given, anything else is ASK. Read back: the flag's `+<code>` plus the box's own digits equal the number
  exactly (live 2026-12-11, tenant A: `(201) 555-0123` -> flag United States +1, box `201-555-0123`;
  `+44 20 7946 0958` -> United Kingdom +44, `20 7946 0958`).
- Text, textarea: `fill` + change + blur kept the value (try, every text box on B).
- Dropdown: `a[dropdown-toggle]` inside a `[dropdown]` block; its list is `ul li a`, the first `div` the option's
  words. Click the toggle, click the link, the toggle shows the words (try: all 9 on B kept after the settle).
- Radios, ticks: `fill` clicks the input (hidden under the styled label).
- Resume: `input#cv` takes `set_input_files`; the file's name then shows beside the box. Cover Letter the same.
- Invisible reCAPTCHA (Google) loads in the form's frame while it is filled; its step is the page's own.

## What leaves the computer, when

- While boxes are filled or a file is chosen: 0 sent. Chrome with the real form (tenant A, a PDF in Resume and
  Cover Letter): 6 s later only GETs (fonts, reCAPTCHA scripts), no request with a body. `try` on B, C and D:
  every write blocked (8-9 per run), none of them the file or a box; the one that follows the form is
  `update-custom-url`, which posts the posting's address and nothing about the applicant. Comeet's script
  appends the files to the Submit request (`attachments`), so the resume goes at Submit and `FILE_ON_CHOICE` stays
  off.
- On open, the page's scripts post to Google Analytics and the LinkedIn "Apply with LinkedIn" widget posts its
  own form: page events and nothing typed.
- At Submit ("SUBMIT APPLICATION", never pressed): everything in one POST to Comeet for the employer.

## After Submit

Unmeasured: nothing was submitted. The script shows a questionnaire after Submit in the same frame
(`postSubmitQuestionnaires`) and a thank-you address some tenants set (`thankyou-url`). `sent.md` has the row.
