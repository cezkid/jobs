# Comeet application forms - measured facts

Comeet (also Spark Hire Recruit) hosts careers pages at `www.comeet.com/jobs/<company>/<company uid>/<slug>/<job uid>`.
Measured 2026-12-11: 4 postings on 4 tenants (A-D) read over plain HTTP; `apply-form try` on tenant B (1 page
load, canary ok, 9 of 9 blocked, 0 writes); the form opened and filled in headless Chrome on tenant A (no
request after typing, none after choosing a file). Tenant named by letter, never by company. Saved reads:
`app/tests/fixtures/comeet/tenant-<a-c>.json` (the page's three data objects, anonymised to Acme); saved form:
`fixtures/comeet/form.html` (the measured parts, words anonymised, a small script in place of Comeet's Angular).

## Links

`https://www.comeet.com/jobs/<company>/<company uid>/<slug>/<job uid>`, uids like `87.00B` and `C2.67B`. The slug
can be anything: Comeet answers the same page (`.../x/<job uid>` read 2026-12-11). `comeet.co` serves the same
page. freehire's `source` is `comeet`; its rows carry `utm_source=freehire.me`. Of the 30 newest US `comeet`
rows read 2026-12-11, 10 led to `www.comeet.com`; the rest led to the employer's own site with Comeet's widget in
it (`sunbit.com/careers/?job=<job uid>`, `<employer>/careers/co/<place>/<job uid>/<slug>/all`): those are not
matched here.

## Where the form comes from

The posting page carries three JSON objects in its script: `COMPANY_DATA`, `POSITION_DATA`, `QUESTIONNAIRES_DATA`.
`prepare` reads them with one GET (no cookie; the app's User-Agent passed Comeet's bot shield on 4 of 4).

- A gone posting: Comeet answers 200 with the company's page, `POSITION_DATA = null` - read as "may have closed".
- `COMPANY_DATA.application_form_settings.applicant_fields` = the tenant's switches for the form's own boxes.
  `{}` on tenants A, C, D: every box below shows, only the first five required. On tenant B it read
  `{email, phone, resume: false, website: false, coverletter: true, require_profile}`: that form showed the
  boxes listed, the cover letter required (`required` on the box), no Portfolio and no Personal note. Rule used:
  a non-empty dict shows only the listed boxes, its value is "required" (website, cover letter). One tenant:
  unmeasured beyond that. Resume is required on every form seen, whatever `resume` says.
- `QUESTIONNAIRES_DATA` = each questionnaire's `id`, `name`, `specific_type` (1 = the voluntary survey), and
  `questions`: `uid`, `title`, `type`, `options[].title`, `is_required` (the survey: `isRequired`). Every
  questionnaire is drawn inside the one form, in order (4 of 4 on tenant B).

| `type` | Widget | Shared kind |
|---|---|---|
| 1 | text box | text |
| 2 | textarea | longtext |
| 3 | radios | choice; Yes / No only -> yesno |
| 4 | dropdown | choice |
| 5 | ticks (one box per option) | multichoice; a lone "I Acknowledge" / "Confirmed" is an agreement - the user's |

Types 1-5 are the ones seen on 4 tenants (2026-12-11); another type is read as text, native `comeet:unknown`,
and `fill` leaves it to the user. A questionnaire shown only after Submit (`postSubmitQuestionnaires` in the
page's script) is never read. A tenant can add boxes the data does not name; `ids_on_page` lists them.

## Opening the form

`#showApplyForm` ("APPLY FOR THIS JOB") is a toggle: a second press closes the form, so `recover` presses it only
while no frame holds the boxes. The press adds an `iframe` named `comeet-applyform-<time>-<n>` (the name is made
per load - never a hook), src on `www.comeet.co/jobs/<uid>/<uid>/apply?token=...` (the token is per page load).
The form's boxes live in that frame, not the main frame, and on another host than the posting page, so
`dom.snapshot` skips it. `form_frame` finds the frame by `#inputFirstName`. READY is the button or the frame:
the main frame shows one of them before any click.

## Boxes

Inside `form#applyForm`, by `name`:

| name | id | Label | Kind / key | Required |
|---|---|---|---|---|
| firstName, lastName | inputFirstName, inputLastName | First name, Last name | text `first_name`, `last_name` | yes |
| email | inputEmail | Email | email | yes (tenant default) |
| phone | inputTel | Phone | phone - see below | yes (tenant default) |
| cv | cv | Resume ("Attach Resume") | file `resume` | yes |
| websiteUrl | inputLink | Personal website | url `website` (the resume's own site; no LinkedIn box seen) | tenant |
| coverLetter | coverLetter | Cover Letter | file `cover_letter` | tenant |
| portfolio | portfolio | Portfolio | file, no key: never the resume box, never drafted | no |
| comment | inputNote | Personal note | longtext | no |

Questionnaire boxes: text and textarea and dropdown boxes are named by their title (`name` = `id` = the title,
spaces and quotes as typed); radios `input[name=q<questionnaire id>_<uid>]`, ids `<qn>_<uid>_<option uid>`;
ticks `name=q<qn>_<uid>_<n>`. The question id used is `q<qn>_<uid>`. A bottom tick `#gdprConsent` ("keep my data
for an extended time", 1 of 4 tenants) is in no data: `ids_on_page` lists it, never ticked.

## Widgets

- Phone: intl-tel-input. The flag starts on United States +1 and the placeholder is `201-555-0123`. Filling
  `(201) 555-0123`, `2015550123` and `201-555-0123` all left `201-555-0123`; filling `+44 20 7946 0958` switched
  the flag to United Kingdom +44 and left `20 7946 0958` (headless Chrome, 2026-12-11). So ten digits (or 1 +
  ten) go in as they are, `+<code> ...` as typed; anything else is ASK. Read back: the box's digits end the
  answer's digits.
- Text, textarea: `fill` + change + blur kept the value (try, every text box on tenant B).
- Dropdown: `a[dropdown-toggle]` (`name` = title) inside a `[dropdown]` block; its list is `ul li a`, the first
  `div` the option's words (later ones describe it). Click the toggle, click the link, the toggle shows the
  words. Read back by the toggle's words: try showed all 9 on tenant B kept after the settle.
- Radios, ticks: `input` + `label[for]` with the option words; `fill` clicks the input (hidden under the styled
  label). Only the options offered; another answer is ASK.
- Resume: `input#cv` takes `set_input_files`; the file's name then shows beside the box ("Resume *" over
  `test_resume.pdf`). Cover Letter and Portfolio the same.
- Invisible reCAPTCHA (Google) loads in the form's frame while it is filled; its step is the page's own.

## What leaves the computer, when

- Nothing about the applicant while boxes are filled or a file is chosen. Measured 2026-12-11: after typing
  into every box on tenant A and choosing a PDF in Resume and Cover Letter, 6 s later the page had made only GETs
  (fonts, reCAPTCHA scripts), no request with a body; try on tenant B (resume chosen, every box filled) saw one
  request while filling, the address post named below, none for the file or the other boxes. Comeet's script appends the files to the Submit request
  (`attachments` in `careers.js`). So `FILE_ON_CHOICE` stays off: the resume goes at Submit.
- On open, the page's own scripts post to Google Analytics (page events, no typed text) and the LinkedIn
  "Apply with LinkedIn" button posts its widget form; a posting opened under another slug than its own (tenant B, `.../x/<uid>`) also
  posts the page's address to Comeet (`update-custom-url`, as the first box was filled). None carries a typed value.
- At Submit: everything - contact, answers, files - in one POST to Comeet for the employer. Submit is the
  button "SUBMIT APPLICATION"; Job Finder never presses it.

## After Submit

Unmeasured: no application was sent. Comeet's script shows a questionnaire shown after Submit in the same frame
(`postSubmitQuestionnaires`) and a thank-you address some tenants set (`thankyou-url` in the frame's address).
Browser history therefore may not tell a sent application (`sent.md`).
