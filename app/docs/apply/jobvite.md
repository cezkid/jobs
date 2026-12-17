# Jobvite application forms - measured facts

Jobvite = careers site for many employers, one host (`jobs.jobvite.com/<tenant>/job/<id>`; freehire
`source` jobvite, 7,074 US rows, 2026-12-17; 60 of 60 sampled `/go/` links led to that shape). Measured
2026-12-17: `apply-form measure` on 4 tenants (A-D; 2 loads each, canary ok, 9 of 9 blocked), `apply-form try`
on the same 4, plus one live application filled by hand through the Claude Chrome extension on tenant A (the
user sent it). Tenant named by letter, never employer. A is the only one with a consent page and the only one
whose later pages were seen.

## Link and form

- Posting `/<tenant>/job/<id>` (also `/careers/<tenant>/job/<id>`: a plain GET answers 200, one posting; a live
  application through that link is unmeasured); form = `+ /apply`. The same job
  id showed under two tenants (a company and its parent, tenant A): tenant + id name a job.
- A job id the tenant doesn't have: 303 to `/careers/<tenant>/jobs?error=404` (synthetic id). A real closed
  posting: unmeasured. `closed(url)` reads that redirect (a plain GET, the redirect not followed); `gone` reads the same words off the tab.
- The apply page is an Angular app. Its definition of the whole form sits in the page's inline script
  (`preScreeningFormFields`, plain HTTP; self-identification and screening included) - not used: `read`
  takes the boxes off the user's tab, page by page.
- Box ids are made per question: `jv-field-<id>` (short on a screening page: `jv-field-f4`); the same on two
  loads of page 1 (0 of 4 tenants changed); on later pages unmeasured. Radios: `input[type=radio]` id `jv-field-<id>-<n>`, name = `<id>`,
  `label[for=id]`; clicking sets one.

## Pages

| Page | What is on it | Seen |
|---|---|---|
| 0, "Data Consent" | list "Location of Residence and Language" (US / Canadian-French / European Economic Area / Other Areas), consent words (background checks, contact with past employers), buttons "I Accept" / "I Decline" | tenant A only; B-D go straight to page 1 |
| 1, the application | "Add Resume*" + "Select" (opens "Attachment Options": Dropbox / File / Type or Paste Resume), Personal Information, employer questions, "Social Profile (optional)" button "Attach LinkedIn profile", "Additional Files" (Add Cover Letter / Add Portfolio), button Next | 4 of 4 |
| 2, "Voluntary Self Identification" | radios gender, Hispanic or Latino, race (only after No), "Your Name*" + "Today's Date*" (`input type=date`: value `YYYY-MM-DD`, `12/17/2026` rejected), veteran block, a second "Your Name" + "Today's Date" pair (the same two labels); Next | tenant A, by hand |
| 3, "<Tenant> - US Screening Form ..." | work authorization, sponsorship, compensation range radios; LinkedIn link text box; button "Send Application" = Submit | tenant A, by hand |

Page 1 boxes (tenants A-D): First Name*, Last Name*, Email*, Phone* (`type=tel`, "Cell Phone" on one),
Preferred Name, Pronouns, Address, City, State / Location (select, "Not Applicable" first), Zip, Country*
(select, values `string:United States`); employer questions as select (Yes / No, or their own list), radio
Yes / No, text, textarea. Required = `*` in the label.

## Widgets (4 tenants, 2026-12-17)

| Box | On the page | Filler rule |
|---|---|---|
| text / tel / textarea | plain inputs | `fill`, read back; Angular took a plain value |
| select | native | pick by option text; the first option is "Select an option..." |
| radio | native radios, styled labels | click like a person (`dom.put_ticks`) |
| Resume, cover letter | hidden `#file-input-0` (resume), `#file-input-1` (cover letter), `#file-input-2` (portfolio, tenant A); labelled "File" | found by place, not label: `file-input-0` is the resume, each "Add Cover Letter" / "Add Portfolio" button the page shows takes the next one in page order; set on the input (no scroll: it is hidden); the page then shows the name + "remove" |
| paste boxes | hidden textareas `jv-edit-resume-textarea0`, `jv-paste-resume-textarea<n>` | never questions |
| Attach LinkedIn profile | button, OAuth | never used |
| signature | "Your Name*" + "Today's Date*" under the self-identification blocks | the applicant's own |
| security check | reCAPTCHA badge on tenant C (invisible; what it checks: unmeasured) | named as the user's step |
| Next / Send Application | buttons | never clicked (the user's) |

## What leaves the computer, when

`apply-form try`, every write blocked + logged, 3 tenants with page 1 (B-D), a test PDF in each file box:

| Step | Writes | Tenants |
|---|---|---|
| page load | Google Analytics `g/collect` x2 (4 of 4); LinkedIn `talentwidgets/apply-with-linkedin` x3-6 (2 of 4); reCAPTCHA `reload` (1 of 4) | 4 |
| resume chosen | POST `jobs.jobvite.com/careers/resource/resume` | 3 of 3 |
| cover letter chosen | POST `jobs.jobvite.com/careers/resource/coverletter` | 3 of 3 |
| typing, choices, radios | 0 form writes; Google Analytics `g/collect` (the address shows no typed text; the body is not logged) while filling on 1 of 3 | 3 |
| Next | `--next` on one tenant: the next page showed 0 boxes while writes were blocked - not measurable | 1 |
| Send Application | form + files, once - never clicked, unmeasured | - |

Earliest point anything the applicant typed leaves: Next (unmeasured what it sends); the files leave when
chosen. `FILE_ON_CHOICE` tells `prepare` to say so. Consent (page 0): what choosing the location or clicking
I Accept sends is unmeasured - the lab never clicks a consent box.

## Unmeasured

Pages after Next in the lab (blocked); the consent page's buttons; a real closed posting; tenants with no
Resume box or no Next; a live application through the `/careers/<tenant>/` link; what the Google Analytics and LinkedIn
requests carry; whether "Send Application" needs the reCAPTCHA.
