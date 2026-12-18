# Job Application Agent

A Python tool that finds fresher and intern openings, drafts an application email with Gemini, tailors a resume to the job description, and shares it through Google Drive. You review every email and press **Send** yourself.

## How it works

1. **Keywords:** Gemini reads your profile and suggests job titles to search for.
2. **Search:** The agent checks Remotive, RemoteOK, Arbeitnow, Hacker News "Who is hiring" and Y Combinator startups.
3. **Filter:** It keeps posts that match your role and drops senior ones. If a fresher opening cannot be confirmed, it is marked as such.
4. **Contact:** It takes the email from the post, or looks for one on the company website. Posts without an email are skipped.
5. **Draft:** Gemini writes an email based on your profile and the job post or company website.
6. **Review:** You choose what happens to each draft.
7. **Resume:** On approval, the resume is tailored to the job description and saved as a PDF.
8. **Share:** The PDF is uploaded to Google Drive and its link is added to the email.
9. **Send:** Gmail compose opens pre-filled. You press Send.

| Key | Action |
|-----|--------|
| `a` | Approve the draft |
| `r` | Give feedback and rewrite |
| `s` | Skip |
| `q` | Quit |

## Resume tailoring

The PDF layout is fixed in code. Gemini only returns content (summary, skill order, wording), and the code rejects new skills, technologies, companies or numbers. If the check fails twice, the original wording is used. Read each resume before sending, as the check cannot catch every mistake.

## Main files

| File | Purpose |
|------|---------|
| `auto_agent.py` | Search, filtering, drafting and review |
| `resume_tailor.py` | Resume tailoring and PDF creation |
| `drive_upload.py` | Google Drive upload and sharing |
| `4_AUTO.bat` | Runs the agent |
| `5_DRIVE_SETUP.bat` | One-time Google Drive login |

## Setup (Windows)

You need Python 3, a Gemini API key from [Google AI Studio](https://aistudio.google.com) and a Google account.

### 1. Install

```
git clone <repository-url>
cd <repository-folder>
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

### 2. Add your own details

These files are personal and are not included in the repository. Create them in the project folder:

- `profile.yaml`: your name, school, skills, projects, GitHub and resume link
- `resume_data.json`: your resume content, in the structure `resume_tailor.py` reads

If `resume_tailor.py` contains a name or links in its layout, replace them with yours.

### 3. Set up Google Drive

1. Create a project in [Google Cloud Console](https://console.cloud.google.com).
2. Enable the **Google Drive API**.
3. In **Google Auth Platform**, choose an External audience and add your email under **Test users**.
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
- `--keywords "react,frontend"`: use your own search terms

## Privacy and limits

- Never commit `key.txt`, `credentials.json` or the saved Google login token.
- Resume links are viewable by anyone who has the link, including your phone and email on the resume.
- LinkedIn, Naukri and Internshala are not supported.
- Many job posts have no contact email, so results can be few.
