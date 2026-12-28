# CEZ Job Finder: AI Resume Tailor and Job Tracker

Tailor your resume, track your applications and find new jobs with your own AI: Claude, ChatGPT or GitHub Copilot.

Install this extension and start. Setup gets what it needs for you: you download nothing else yourself.

The extension is free. It needs a paid AI plan: Claude Pro, ChatGPT Plus or GitHub Copilot Pro. It works on Windows 10 or 11 and on Mac.

## What you can do

- **Find jobs.** The extension checks for new US job listings through the day, ranks them for your search and sends one daily summary.
- **Tailor your resume.** Pick a job. Your AI writes a resume or CV for that posting. It uses only the facts in your own resume.
- **Write a cover letter or a follow-up email.** You send it from your own email.
- **Fill in application forms.** The extension fills in forms on supported hiring sites. It never presses Submit.
- **Use it as a job tracker.** See which jobs you saved, sent, or heard back on.
- **Practice for an interview.** Your AI asks questions drawn from the posting.

## What you see

- An icon on the left of VS Code. It sets Job Finder up, asks about your search, then shows your Today page, in the side bar of any window.
- A Today page with the best jobs to apply to next.
- A Jobs list in the Explorer.
- The look of the Job Finder window.

## Quiet in every other folder

Outside a Job Finder folder, the extension shows no page or job list, writes nothing and starts no program until you open its view on the left or choose to set up Job Finder. The view shows your Today page from your Job Finder folder. A look at it starts no program. Its status buttons save in your Job Finder folder, where a job's folder can move to its new stage. Its job and company links open as tabs in the window that you are in. VS Code keeps the sign-ins of those tabs, by default together for all its windows. To clear them, run Browser: Clear Storage (Global) from the Command Palette. This signs you out of every page in VS Code's browser. If you set VS Code to keep browser data for each folder, run Browser: Clear Storage (Workspace) in that window. If a site does not work in a tab, choose Open in External Browser in the menu at the end of the page's address bar. A button with a task starts a chat with your AI in the window that you are in, with the words typed in. Nothing is sent until you press Enter. With Claude, the first such click puts a small skill named job-finder in your `.claude` folder. It tells Claude where your Job Finder folder is. In a chat that calls it, Claude can run Job Finder's own commands for a task, read that folder and your Downloads, Desktop and Documents folders, and write in your private Job Finder folders without a question. That chat stays in Claude's chat history for the folder that you are in. It adds an icon on the left, an optional editor choice for two Job Finder files, the commands CEZ Job Finder: Set up and CEZ Job Finder: Open, and one question, shown one time, about setting up. In a folder that you do not trust, it starts no program.

## What setup puts on your computer

Setup starts only when you choose Set up. It then does these steps:

- It downloads the program `uv` from GitHub (astral-sh/uv, one fixed version, its checksum verified), if your computer has no `uv`. `uv` then gets Python and the Python packages that the app needs.
- It makes the folder `jobs` in your home folder and puts the app there. The app comes inside this extension. Its source code is public.
- It adds the chat panel of your AI to VS Code (Claude or ChatGPT; GitHub Copilot is part of VS Code), in the VS Code profile that you use. A VS Code that cannot show a PDF also gets a PDF viewer (tomoki1207.pdf).
- It puts a CEZ Job Finder icon on your Desktop. On Windows it also adds a Start menu shortcut and a `jobfinder:` link type, so that a job alert can open the app.
- The Desktop icon opens Job Finder in a window of its own. Its first start makes a VS Code profile named CEZ Job Finder and adds the chat panel, the PDF viewer and a YAML checker (redhat.vscode-yaml) there. It marks the app's folder as trusted, puts the sign-in sites of your AI on the trusted list and turns off the usage reports of the YAML checker. For Claude, it also marks the folder as trusted in Claude Code.

After you set up your search, the app checks for new jobs on a schedule, on your computer. For an application form, it opens a window of the Chrome, Edge or Brave browser that you already have. To remove it: https://jobs.enrriquez.com/privacy.html#delete

Those steps remove the schedule, the sign-ins, this extension, its Claude skill and the folder. They leave these for you to remove: `uv` and its Python, the VS Code profile CEZ Job Finder, the other extensions, the icons and the link type.

## Your data

Your files stay on your computer. The extension sends nothing to its maker, unless you choose to send a code fix. It has no analytics.

What leaves your computer, and when. These are the main items; the full table is at the link below.

- **The job search (freehire.me):** your search words and filters, the listed jobs that you work on and the companies on your job list, with your IP address. Sent at each job check and when you work on a job. It is used to find and show jobs. Your resume is not sent.
- **Your AI (Anthropic, OpenAI or GitHub, the one you choose):** your resume, the postings that you work on and what you type in the chat. Sent when you use the chat, to your own account, under that company's terms. With Claude, this includes the text and screenshots of pages that it reads in Chrome. GitHub can share Copilot data with Microsoft. It is not made anonymous.
- **An employer's hiring site:** the resume and the answers that you apply with. Sent when you apply to that employer. Many sites get the resume file when you choose it, before you click Submit. Some sites also send data to other companies: Google (address suggestions, analytics), PostHog and Gainsight (analytics). It is not made anonymous.
- **Your email provider:** the morning email, sent to yourself. Sent only if you turn on email alerts.
- **GitHub, Astral, the Python Package Index and the Visual Studio Marketplace:** downloads of the programs above and of updates. They see your IP address and nothing about your resume, search or jobs.

Each of these services keeps data under its own privacy policy, in the countries where it operates. The full table: https://jobs.enrriquez.com/privacy.html

## Links

- Website: https://jobs.enrriquez.com
- Source code: https://github.com/cezkid/jobs

Free and open source under the MIT licence. Not affiliated with or endorsed by Anthropic, OpenAI or GitHub.
