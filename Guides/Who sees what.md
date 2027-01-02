# Who sees what

**All that is in your CEZ Job Finder folder stays on this computer.** To see all of it on one page, ask
"what do you know about me?".

| What | Who sees it |
|---|---|
| Your resume, jobs, settings, notes about you, Today page | Only you - this computer |
| A copy of each chat with Claude (its chat history) | Only you - this computer, outside this folder. Claude deletes it after 30 days |
| Sign-ins, and the list of pages you visited, for job or company pages you open in VS Code | Only you - this computer. VS Code keeps them outside this folder, by default together for all its windows. The website itself sees your visit, as in any browser |
| What you search for (not your resume) | freehire.me, to find jobs |
| Which job from your list you make a resume for or ask about (not your resume) | freehire.me, to get the whole posting, what its application asks, or if it is still open |
| Your resume and the jobs you ask about, what you say in interview practice, and a note about you when it is used. The jobs on your Today page also go to the chat when a Claude chat opens in the Job Finder folder. They also go when you use Ask Job Finder with no request | Your own AI chat account (Claude, ChatGPT or GitHub Copilot). Copilot chats may be shared with Microsoft |
| The email app password, if you turn on the morning email. You type it in the chat, and this computer then keeps it | Your own AI chat account |
| Files in your Downloads, Desktop and Documents folders that the AI opens to find your resume, and web pages you give it | Your own AI chat account. Claude reads those files and does not ask each time. It asks before it opens a web page, unless the chat works in the Job Finder folder |
| Which of your jobs your browser history shows you applied to, when you ask "which did I send?". Job Finder reads the history on this computer. Only the answer goes to the chat | Your own AI chat account |
| Pages that Claude reads in your Chrome browser while it fills a Workday application: the words of the page and pictures of it. Also the titles and addresses of your open Chrome tabs | Your own Claude account, each time it reads the page |
| Pages that GitHub Copilot reads in VS Code: the words of the page and pictures of it. These are pages that it opens itself, or pages that you agree to share when VS Code asks | Your own GitHub account (may be shared with Microsoft), each time it reads the page |
| What you apply with | That employer, when you click Submit. Many sites get your resume as soon as you choose it. A few get other parts as you fill them (see below). On some, your email (on some also your name and phone) goes when you click Continue or Next on their first box, before the form. The AI tells you first |
| Your name, email, phone and town, on a JazzHR application | Gainsight, the analytics company of JazzHR, when you click Submit. This is for about 1 in 100 applicants, whom the JazzHR page chooses |
| What you type on a Dover application (name, email, phone, answers) and the file name of your resume | PostHog, the analytics company of Dover, as you type, before you click Apply. The Dover page records every visit |
| Your visit to a Jobvite application. We did not measure what the requests hold. Their address has nothing that you type | Google, through the Analytics tag of the employer, as the page loads and as you fill boxes. On some forms also LinkedIn and Google's reCAPTCHA, as the page loads |
| Which companies are on your job list (only their names on the job search, nothing about you) | freehire.me, at each job check (every 2 hours through the day). Job Finder asks it for the website of each company and if the company is a staffing firm |
| Which extension to get: the name of the CEZ Job Finder extension. Also what VS Code sends with each extension request (nothing about your resume, search or jobs) | The Visual Studio Marketplace (Microsoft) gets this at setup. It also gets it each time you start it from its Desktop icon (on Windows, also from the Start menu or the morning notification). It also gets it when VS Code checks extensions on its own schedule |
| A download of the program `uv` (nothing about you), only when your computer has none | GitHub, one time, when the extension sets CEZ Job Finder up |
| A follow-up email that you send | The person you send it to, from your own email |

**Parts that some sites get as you fill them:**

- Ashby: each answer as you fill its box, and a town or school letter by letter as you type it.
- Breezy: the address you type goes to Google letter by letter, for place suggestions.
- Teamtailor: a town letter by letter as you type it.
- Zoho Recruit: your email as you leave its box when the form has screening questions. A zip code, city, state or skill goes letter by letter as you type it.

**To remove CEZ Job Finder:** the extension, and the sign-ins from job and company pages, stay in VS Code after
you delete the folder.

- First say "Remove CEZ Job Finder" in the chat. It turns off the daily check. It removes the extension from VS Code, and the small `job-finder` skill that it gave Claude.
- Then delete the folder. If you deleted the folder first, remove the extension yourself in the Extensions list of VS Code.
- To clear the sign-ins, press Ctrl+Shift+P (on a Mac, Cmd+Shift+P), type Clear Storage and choose
  "Browser: Clear Storage (Global)". This signs you out of each page in the browser of VS Code.
- If you set VS Code to keep browser data for each folder, choose "(Workspace)" in that window.

**Your files are on this computer, and they are not locked.** They are plain files. Anyone who can sign in to
your computer as you can open them, which includes saved form answers and the email app password.

**Updates:** CEZ Job Finder asks the Visual Studio Marketplace (Microsoft) for the newest extension each time
you start it from its Desktop icon. On Windows, a start from the Start menu or the morning notification does
the same. VS Code also asks on its own schedule. The program comes inside the extension. An open side bar
changes to a newer extension by itself. Nothing restarts. The installer scripts download the program from
GitHub one time, at install.

**Settings Sync:** if you turned it on in VS Code, VS Code can install the extension on your other computers.
There, it shows its icon and offers to set up, one time.

**Usage reports from VS Code to Microsoft:** they are on unless you turn them off. In the Settings of VS Code,
search "telemetry".

**AI training:** on a personal Claude, ChatGPT or GitHub Copilot plan, your chats may help train future AI
unless you turn that off. To learn how, and what it does not cover, read
**[Keep your chats out of AI training](Keep%20your%20chats%20out%20of%20AI%20training.md)**.

**A school AI account** (ChatGPT Edu, Claude for Education) belongs to your school. Your school decides what
its admins can see.

**If CEZ Job Finder itself breaks:** the AI can repair the program. It asks before it shares that repair with
its maker. Only the repaired program code is sent, never your resume, jobs, settings or anything personal.
GitHub shows it publicly under your GitHub account name.
