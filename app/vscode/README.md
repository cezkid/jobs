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

- A welcome page that sets up your search.
- A Today page with the best jobs to apply to next.
- A Jobs list in the Explorer.
- The look of the Job Finder window.

## Quiet in every other folder

Outside a Job Finder folder, the extension shows no page or list, writes nothing and starts no program until you choose to set up. It adds an optional editor choice for two Job Finder files, the command CEZ Job Finder: Set up, and one question, shown one time, about setting up. In a folder that you do not trust, it starts no program.

## What setup puts on your computer

Setup starts only when you choose Set up. It then does these steps:

- It downloads the program `uv` from GitHub (astral-sh/uv, one fixed version, its checksum verified), if your computer has no `uv`. `uv` then gets Python and the Python packages that the app needs.
- It makes the folder `jobs` in your home folder and puts the app there. The app comes inside this extension. Its source code is public.
- It adds extensions to a VS Code profile of its own: the chat panel of your AI (Claude or ChatGPT; GitHub Copilot is part of VS Code), a PDF viewer (tomoki1207.pdf) and a YAML checker (redhat.vscode-yaml).
- It puts a CEZ Job Finder icon on your Desktop.

After you set up your search, the app checks for new jobs on a schedule, on your computer. For an application form, it opens a window of the Chrome, Edge or Brave browser that you already have. To remove all of it: https://jobs.enrriquez.com/privacy.html#delete

## Your data

Your files stay on your computer. The extension sends nothing to its maker, and it has no analytics.

What leaves your computer, and when:

- **The job search (freehire.me):** your search words and filters, and which listed jobs you work on, with your IP address. Sent at each job check and when you work on a job. It is used to find and show jobs. Your resume is not sent.
- **Your AI (Anthropic, OpenAI or GitHub, the one you choose):** your resume, the postings that you work on and what you type in the chat. Sent when you use the chat, to your own account, under that company's terms. It is not made anonymous.
- **An employer's hiring site:** the resume and the answers that you apply with. Sent only when you apply to that employer. It is not made anonymous.
- **GitHub, the Python Package Index and the Visual Studio Marketplace:** downloads of the programs above and of updates. They see your IP address and nothing about your resume, search or jobs.

Each of these services keeps data under its own privacy policy, in the countries where it operates. The full table: https://jobs.enrriquez.com/privacy.html

## Links

- Website: https://jobs.enrriquez.com
- Source code: https://github.com/cezkid/jobs

Free and open source under the MIT licence. Not affiliated with or endorsed by Anthropic, OpenAI or GitHub.
