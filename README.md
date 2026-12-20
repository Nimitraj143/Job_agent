# Job Application Agent

A Python tool that finds fresher and intern openings, drafts an application email with Gemini, tailors a resume to the job description, and shares it through Google Drive. You review every email and press **Send** yourself.

> **Also available as an AI agent skill on Agensi:**
> https://www.agensi.io/skills/job-application-agent
> Works with Claude Code, Cursor, Codex and other agents. Free to install.

## How it works

1. **Keywords:** Gemini reads your profile and suggests job titles to search for.
2. **Search:** The agent checks Remotive, RemoteOK, Arbeitnow, Hacker News "Who is hiring" and Y Combinator startups.
3. **Filter:** It keeps posts that match your role and drops senior ones. If a fresher opening cannot be confirmed, it is marked as such.
4. **No repeats:** A company or email address you already approved is never shown again, even if it posts a different role.
5. **Contact:** It takes the email from the post, or looks for one on the company website. Posts without an email are skipped.
6. **Draft:** Gemini writes an email based on your profile and the job post or company website.
7. **Review:** You choose what happens to each draft.
8. **Resume:** On approval, the resume is tailored to the job description and saved as a PDF.
9. **Share:** The PDF is uploaded to Google Drive and its link is added to the email.
10. **Send:** Gmail compose opens pre-filled. You press Send.

| Key | Action |
|-----|--------|
| `a` | Approve the draft |
| `r` | Give feedback and rewrite |
| `s` | Skip |
| `q` | Quit |

## No repeat emails

When you approve a draft, the company and the email address are saved in `output/sent_companies.json` right away. From then on:

- Any post from that company is skipped. Names are compared without punctuation and endings such as Inc, LLC or Ltd, so "Acme", "ACME Inc." and "Acme LLC" count as one company.
- Any post that resolves to the same email address is skipped, whatever the company is called.
- Old drafts in `output/drafts` are imported on the first run, so companies you mailed before are covered too.

The save happens when you approve, before you press Send. If you approve a draft but do not send it, remove that company from `output/sent_companies.json` to see it again.

Skipping a post with `s` hides only that post (kept in `output/auto_done.json`). Delete `auto_done.json` to see skipped posts again. This does not affect the no-repeat list.

## Resume tailoring

The PDF layout is fixed in code. Gemini only returns content (summary, skill order, wording), and the code rejects new skills, technologies, companies or numbers. If the check fails twice, the original wording is used. Read each resume before sending, as the check cannot catch every mistake.

## Main files

| File | Purpose |
|------|---------|
| `auto_agent.py` | Search, filtering, drafting, review and the no-repeat check |
| `resume_tailor.py` | Resume tailoring and PDF creation |
| `drive_upload.py` | Google Drive upload and sharing |
| `4_AUTO.bat` | Runs the agent |
| `5_DRIVE_SETUP.bat` | One-time Google Drive login |

Files the agent creates in `output/` (never committed):

| File | Purpose |
|------|---------|
| `sent_companies.json` | Companies and emails you approved |
| `auto_done.json` | Posts you skipped or that had no email |
| `keywords.json` | Search terms suggested by Gemini |
| `drafts/` | Saved email drafts |
| `resumes/` | Tailored resume PDFs |

## Setup (Windows)

You need Python 3, a Gemini API key from [Google AI Studio](https://aistudio.google.com) and a Google account.

### 1. Install

```
git clone <repository-url>
cd <repository-folder>
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

`requirements.txt` includes `reportlab`, which is needed to create the resume PDF.

### 2. Add your own details

These files are personal and are not included in the repository. Create them in the project folder:

- `profile.yaml`: your name, school, skills, projects, GitHub and resume link
- `resume_data.json`: your resume content, in the structure `resume_tailor.py` reads

If `resume_tailor.py` contains a name or links in its layout, replace them with yours.

### 3. Set up Google Drive

1. Create a project in [Google Cloud Console](https://console.cloud.google.com).
2. Enable the **Google Drive API**. Without this, uploads fail with a 403 error.
3. In **Google Auth Platform**, choose an External audience and add your email under **Test users**. Without this, login fails with "Access blocked".
4. Create an OAuth client of type **Desktop app**.
5. Download the JSON, rename it to `credentials.json` and put it in the project folder.
6. Run `5_DRIVE_SETUP.bat` and allow access.

The app requests only the `drive.file` permission, so it can access only files it created. While the Google app is in Testing mode, you may need to log in again about every 7 days.

### 4. Run

Double-click `4_AUTO.bat`. The first run asks for your Gemini key and saves it locally in `key.txt`.

## Options

Set these after `auto_agent.py` in `4_AUTO.bat`:

- `--count 5`: number of drafts per run
- `--location "delhi,bangalore"`: show these locations first
- `--keywords "react,frontend"`: use your own search terms. More keywords give more matching posts.

## Privacy and limits

- Never commit `key.txt`, `credentials.json`, `drive_token.json` or the `output/` folder.
- Keep your project folder outside OneDrive or other synced folders, so your keys are not uploaded.
- Resume links are viewable by anyone who has the link, including your phone and email on the resume.
- LinkedIn, Naukri and Internshala are not supported.
- Many job posts have no contact email, so results can be few. Hacker News "Who is hiring" is renewed once a month.
