# What you can ask

CEZ Job Finder is a side bar in your VS Code. To open it, click its icon on the left. Type in the chat of your
AI, in your own words. Click the empty box at the bottom of the chat, type and press Enter. To start a chat
that knows Job Finder, click **Ask Job Finder** or a button that starts a task. On the setup page, that button
is **Show me the chat**. This works even when a chat is already open. You never type commands or edit files.

## What to ask

- **Jobs:**
  - "Any new jobs?"
  - "Why is job 3 on my list?"
  - "Stop showing jobs from Acme Staffing"
  - "Hide jobs from staffing firms"
  - "Tell me which employers are nonprofits"

  A job from a staffing firm says "staffing firm" and sorts lower. It sorts even lower when it does not name the employer.
- **Pay:** Job Finder hides jobs that pay less than your lowest pay. If few new jobs come in one week, it
  shows the closest ones again and marks them.
  - "Change my lowest pay"
  - "Hide jobs with no pay listed"
- **Resume:**
  - "How good is my resume?"
  - "Help me add numbers to my resume"
  - "Change my phone number"
  - "Add my security clearance - active Secret"
  - "Add my Security+ certification"
- **One job:**
  - "Apply to job 3" (Job Finder makes your resume and fills the form. You check it and click Submit.)
  - "Make my resume for job 3"
  - "How well does my resume fit job 3?"
  - "What does the application for job 3 ask?"
  - "Write a cover letter for job 3"
  - "Why did you change that?"
  - "Ask me before you upload my resume" (use this if you let Apply upload your resume without a question)
- **Several jobs:** "Make my resume for jobs 2, 5 and 7". One chat does them one after the other.
- **Interviews:**
  - "Practice my interview for job 3"
  - "I had the interview for job 3 - go through it with me"
  - "I have a recorded video interview with Acme - here is the posting"
  - "Help me practice for a career fair"
  - "Practice the technical round for job 3 - I managed engineers but never coded"
  - "I got an offer for job 3 - what should I check before I sign?"
  - "I have an online coding test for job 3 - help me prepare". To learn how these tests work, read **[Online coding tests](Online%20coding%20tests.md)**.
- **No reply yet:**
  - "Write a follow-up for job 3"
  - "I followed up on job 3"
- **Where things stand:**
  - "I sent job 3"
  - "I heard back from job 3"
  - "Is job 3 still open?"
  - "Job 3 is closed"
- **About you:** Job Finder saves a note only when you say yes. It uses each note only for its purpose.
  - "What do you know about me?"
  - "Remember that I would rather not work for tobacco companies"
  - "Forget what I said about my health"
- **Anything:**
  - "Who can see my information?"
  - "Why?"
- **Light or dark:** CEZ Job Finder looks as your VS Code does. To change it, use the gear at the bottom left, then Themes.
- **Remove Job Finder:** "Remove CEZ Job Finder". It turns off the morning check and removes the CEZ Job Finder
  extension from VS Code. Then you delete the folder.
- **Students:** internships, part-time jobs, your first job and F-1 questions are in **[For students](For%20students.md)**.
  - "I am looking for a summer internship"
  - "Add my GPA"
  - "Add a class project to my resume"
  - "Add the club where I am treasurer"
  - "I graduated"
- **Bias:** If you worry about bias (your name, age or a break), ask at any time.
  **[Unfair hiring - what's known, what helps](Unfair%20hiring%20-%20what's%20known,%20what%20helps.md)**

Job numbers stay the same everywhere: in the chat, on the Today page and in the morning email.

## Where the jobs come from

**freehire.me** is a free public list of job postings. It collects them from the hiring pages of companies and
from job boards. Each job links to the real posting. Job Finder checks for new jobs every 2 hours through the
day. It tells you about them one time, each morning.

## In the side bar

**Today** is on top. It shows the jobs that need an action from you and the newest jobs. Below it are four
lists. To open a list, click its name.

| List | What is in it |
|---|---|
| **My Jobs** | each job you made a resume for, sorted by where it stands: **To apply**, **Applied**, **Heard back**, **Closed** |
| **My Resume** | your resume and your facts |
| **Guides** | short help pages such as this one |
| **Settings** | your search, the notes about you, what Job Finder knows about you, which AI |

- **"How do I see my resume?"** Open **My Resume** and click it.
- **"How do I see the jobs I applied to?"** Open **My Jobs**, then **Applied**. Click a job to see its files.
  Jobs that got an answer are under **Heard back** or **Closed**.
- A click opens a file as a tab in the same window. A guide or a posting shows as a formatted page. A Word file
  opens in Word, or in the program of your computer for it.
- Right-click a file to use **Show the file in its folder** or **Copy the file location**. You can also drag a
  file into the chat. To add your resume, use **+** (below).
- To say where a job stands, right-click it or click its three dots. If you tell the chat what happened, its
  folder moves too.
- If you move a folder by hand, Job Finder puts it back later. It does this when you change the status of a
  job, or when you start Job Finder from the Desktop icon. Until then, the list shows the job where its folder is.

## Your resume

- Give Job Finder your resume as a PDF or Word file. Click **+** at the top of **My Resume**, not the chat box.
  If the list is empty, click **Add my resume**.
- Job Finder reads the file and checks that nothing is lost. The allowance of your AI plan also lasts longer than
  if the AI opens the file itself.
- Your facts are in **Resume details.yml** in My Resume. Change a line, or tell the chat.
- Job Finder makes nothing up. Employers, titles and dates stay as you gave them.
- Job Finder makes one resume for each job, in **My Jobs**. You approve each reworded line first.
- To learn why it writes that way, read **[What makes a good resume](What%20makes%20a%20good%20resume.md)**.

## How to come back

Click the **CEZ Job Finder** icon on the left of VS Code, or double-click **CEZ Job Finder** on your Desktop.
On Windows, you can also click the morning notification. From the Desktop, a small "Opening CEZ Job Finder..."
picture shows at once. Then the side bar shows.

- To read a posting, click the title of the job on Today. To see the website of the company, click its name
  (when Job Finder knows the website). Each opens as a tab, and the side bar stays.
- If a page does not work there (some sign-ins), choose **Open in External Browser** in the "..." at the end of
  its address bar. Or ask in the chat, for example "Open the posting of job 3 in my browser".
- Best jobs or Waiting on you can show a job that you do not want, or that stopped taking applications. Click
  the three dots beside it, then Remove. Undo shows for 10 seconds.
- Click a button, such as "Apply", and its words go into the chat. With Claude, a new chat opens with the
  words in it. With ChatGPT, click the chat box and paste. The chat sends nothing until you press Enter.
