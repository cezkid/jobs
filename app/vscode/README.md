# CEZ Job Finder: AI Resume Tailor and Job Tracker

Find jobs, tailor your resume and fill in applications with your own AI: Claude, ChatGPT or GitHub Copilot.

The extension is free. It needs a paid AI plan: Claude Pro, ChatGPT Plus or GitHub Copilot Pro. It works on Windows 10 or 11 and on Mac.

## Start

1. Install the extension.
2. Click the CEZ Job Finder icon on the left of VS Code.
3. Click Set up. Then fill in the short form.

## What you can do

- **Find jobs.** Job Finder checks for new US jobs through the day and ranks them for your search.
- **Tailor your resume.** Pick a job. Your AI writes a resume for that posting. It uses only the facts in your own resume.
- **Apply.** Job Finder fills in the form on supported hiring sites. It never clicks Submit.
- **Track your jobs.** The My Jobs list shows each job with its resume, by its stage.
- **Write a cover letter or a follow-up email.** You send it from your own email.
- **Practice for an interview.** Your AI asks questions from the posting.

## What you see

The icon on the left of VS Code opens the side bar of Job Finder, in each window:

- **Today:** the best jobs to apply to next, with a button for each step.
- **My Jobs, My Resume, Guides and Settings:** your files, one click away.

## What it changes on your computer

The extension changes no VS Code setting. It starts no program until you click in its side bar or choose Set up. In a folder that you do not trust, it shows no icon.

Setup does these steps:

- It downloads the program `uv` from GitHub (astral-sh/uv, one fixed version, its checksum verified), if your computer has no `uv`. `uv` then gets Python and the Python packages that the app needs.
- It makes the folder `jobs` in your home folder and puts the app there. The source code of the app is public.
- It adds the chat panel of your AI to VS Code (Claude or ChatGPT; GitHub Copilot is part of VS Code).
- It puts a CEZ Job Finder icon on your Desktop. On Windows, it also adds a Start menu shortcut and a `jobfinder:` link type, so that a job alert can open the app.

After setup, the app checks for new jobs on a schedule, on your computer. For an application form, it opens a window of the Chrome, Edge or Brave browser that you have.

A button with a task starts a chat with your AI, with the words typed in. Nothing is sent until you press Enter. With Claude, the first such click puts a small skill named job-finder in your `.claude` folder. In a chat that calls it, Claude can run the commands of Job Finder, read your Job Finder, Downloads, Desktop and Documents folders, and write in your private Job Finder folders without a question.

Job pages and company pages open as tabs in VS Code. VS Code keeps the sign-ins of those tabs.

How to remove Job Finder and clear those sign-ins: https://jobs.enrriquez.com/privacy.html#delete

## Your data

Your files stay on your computer. The extension has no analytics. It sends nothing to its maker, unless you choose to send a code fix.

| Who | What they get | When |
|---|---|---|
| freehire.me, the job search | Your search words and filters, the listed jobs that you work on and the companies on your job list, with your IP address. Not your resume. | At each job check, and when you work on a job |
| Your AI: Anthropic, OpenAI or GitHub | Your resume, the postings that you work on and what you type in the chat. With Claude, also the text and screenshots of pages that it reads in Chrome. GitHub can share Copilot data with Microsoft. | When you use the chat |
| An employer's hiring site | The resume and the answers that you apply with. Many sites get the resume file when you choose it, before you click Submit. Some sites also send data to Google, PostHog or Gainsight. | When you apply to that employer |
| Your email provider | The morning email, sent to yourself | Only if you turn on email alerts |
| GitHub, Astral, the Python Package Index and the Visual Studio Marketplace | Downloads of the programs above and of updates. They see your IP address and nothing about your resume, search or jobs. | At setup and at each update |

This data is not made anonymous. Each service keeps it under its own privacy policy, in the countries where it operates. The full table: https://jobs.enrriquez.com/privacy.html

## Links

- Website: https://jobs.enrriquez.com
- Source code: https://github.com/cezkid/jobs

Free and open source under the MIT license. Not affiliated with or endorsed by Anthropic, OpenAI or GitHub.
