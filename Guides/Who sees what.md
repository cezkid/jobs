# Who sees what

**Everything in the file list on the left stays on this computer.** Ask "what do you know about
me?" to see it all on one page.

| What | Who sees it |
|---|---|
| Your resume, jobs, settings, notes about you, Today page | Only you - this computer |
| A copy of each chat with Claude (its chat history) | Only you - this computer, outside this folder; deleted after 30 days |
| Sign-ins and pages you open inside the CEZ Job Finder window | Only you - this computer, kept by VS Code for this window alone, outside this folder (not your usual browser). The website itself sees your visit, as in any browser |
| Sign-ins, and the list of pages you visited, for job or company pages you open from the side bar of another VS Code window | Only you - this computer, kept by VS Code, by default together for all its windows, outside this folder. The website itself sees your visit, as in any browser |
| What you're searching for (not your resume) | freehire.me, to find jobs |
| Which job from your list you make a resume for or ask about (not your resume) | freehire.me, to get the whole posting, what its application asks, or if it's still open |
| Your resume + jobs you ask about, what you say in interview practice, a note about you when it's used, and the jobs on your Today page when a Claude chat opens | Your own AI chat account (Claude, ChatGPT or GitHub Copilot - Copilot's may be shared with Microsoft) |
| The email app password, if you turn on the morning email (you type it in the chat; it's then kept on this computer) | Your own AI chat account |
| Files in your Downloads, Desktop and Documents folders the AI opens to find your resume, and web pages you give it | Your own AI chat account - it can open them without asking each time |
| Which of your jobs your browser history shows you applied to, when you ask "which did I send?" (read on this computer; only the answer goes to the chat) | Your own AI chat account |
| Pages Claude reads in your Chrome browser while it fills a Workday application (the page's words and pictures of it), and the titles and addresses of your open Chrome tabs | Your own Claude account, each time it reads the page |
| Pages GitHub Copilot reads inside the CEZ Job Finder window, or opened from another window's side bar - ones it opens itself, or ones you agree to share when VS Code asks (the page's words and pictures of it) | Your own GitHub account (may be shared with Microsoft), each time it reads the page |
| What you apply with | That employer, when you click Submit - many sites get your resume as soon as you choose it, a few get other parts as they're filled (Ashby: each answer as you fill its box, and a town or school letter by letter as you type it; Breezy: the address you type goes to Google letter by letter, for place suggestions; Teamtailor: a town letter by letter as you type it; Zoho Recruit: your email as you leave its box when the form has screening questions, and a zip code, city, state or skill letter by letter as you type it), and on some your email (on some also your name and phone) goes when you click Continue or Next on their first box, before the form; the AI tells you first |
| Your name, email, phone and town, on a JazzHR application | Gainsight, JazzHR's analytics company, when you click Submit - for about 1 in 100 applicants, picked by JazzHR's page |
| What you type on a Dover application (name, email, phone, answers) and your resume's file name | PostHog, Dover's analytics company, as you type - before you click Apply; Dover's page records every visit |
| Your visit to a Jobvite application (what the requests hold isn't measured; nothing you type is in their address) | Google, through the employer's Analytics tag, as the page loads and as you fill boxes; on some forms also LinkedIn and Google's reCAPTCHA, as the page loads |
| Which companies are on your job list (just their names on the job search, nothing about you) | freehire.me, at each job check (every 2 hours through the day), to find each company's website and whether it's a staffing firm |
| Which add-on to fetch: the name of the CEZ Job Finder add-on, plus what VS Code sends with every add-on request (nothing about your resume, search or jobs) | The Visual Studio Marketplace (Microsoft), each time CEZ Job Finder starts, at most once an hour while VS Code shows the Job Finder icon, and when VS Code checks add-ons on its own schedule |
| A download of the program `uv` (nothing about you), only when your computer has none | GitHub, one time, when the add-on sets CEZ Job Finder up |
| A follow-up email you send | The person you send it to, from your own email |

**Removing CEZ Job Finder:** sign-ins from pages opened in its window, and the CEZ Job Finder
add-on, stay in VS Code after the folder is deleted. Say "Remove CEZ Job Finder" in the chat first:
it turns off the daily check, clears the sign-ins and removes the add-on from VS Code. Then delete
the folder. If you deleted the folder first, remove the add-on yourself in VS Code's Extensions list.
Sign-ins from pages you opened from the side bar of another VS Code window stay. To clear them, press
Ctrl+Shift+P (on a Mac, Cmd+Shift+P), type Clear Storage and choose "Browser: Clear Storage
(Global)". This signs you out of every page in VS Code's browser. If you set VS Code to keep browser
data for each folder, choose "(Workspace)" in that window.

**Kept on this computer, not locked:** your files are plain files - anyone who can sign in to
your computer as you can open them, including saved form answers and the email app password.

**Updates:** each time it starts, CEZ Job Finder asks the Visual Studio Marketplace (Microsoft) for the newest
CEZ Job Finder add-on. The program comes inside the add-on.
While VS Code shows the Job Finder icon, the add-on also asks for its own newest version, at most once an hour.
VS Code installs it when your VS Code update settings allow, and the Job Finder side bar changes to it by itself.
The installer scripts download the program from GitHub once, at install time.

**Settings Sync:** if you turned it on in VS Code, VS Code can install the add-on on your other
computers. There, outside a CEZ Job Finder folder, it shows its icon and offers to set up, one time.

**VS Code's own usage reports to Microsoft:** switched off when CEZ Job Finder installed VS Code for you.

**AI training:** on a personal Claude, ChatGPT or GitHub Copilot plan, your chats may help train future AI
unless you switch it off. How, and what it doesn't cover: **[Keep your chats out of AI training](Keep%20your%20chats%20out%20of%20AI%20training.md)**

**A school AI account** (ChatGPT Edu, Claude for Education) belongs to your school: what its admins
can see is up to your school.

**If CEZ Job Finder itself breaks:** the AI can repair the program and asks before sharing that
repair with its maker. Only the repaired program code is sent - never your resume, jobs,
settings or anything personal. It's posted publicly on GitHub under your GitHub account name.
