"""Automatic fresher/internship outreach agent.

1. Reads profile.yaml and asks Gemini for job-title keywords that match your role.
2. Collects openings from several free sources (Remotive, RemoteOK, Hacker News
   "Who is hiring", YC hiring companies).
3. Keeps only posts that look fresher / intern / entry-level friendly and match your role.
4. Finds a contact email (in the post, or on the company website).
5. Writes a draft with Gemini. You only choose: approve / feedback / skip / quit.
   On approve the draft is saved and a Gmail compose window opens, ready to send.

NEW: a company (or an email address) you already approved is never shown again.
     The list is kept in output/sent_companies.json.
"""
import html as htmllib
import json
import random
import re
import subprocess
import sys
import time
import urllib.parse
import webbrowser
from pathlib import Path

import httpx
import yaml
from bs4 import BeautifulSoup

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE = Path(__file__).parent
OUT = BASE / "output" / "drafts"
OUT.mkdir(parents=True, exist_ok=True)
DONE_FILE = BASE / "output" / "auto_done.json"
SENT_FILE = BASE / "output" / "sent_companies.json"
KW_FILE = BASE / "output" / "keywords.json"
KEY_FILE = BASE / "key.txt"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
MODELS = ["gemini-2.5-flash", "gemini-flash-latest", "gemini-2.0-flash"]
PAGES = ["", "/contact", "/about", "/careers", "/jobs", "/team"]
BAD_EMAIL = ("sentry", "wixpress", "example.", "noreply", "no-reply", "@2x", ".png", ".jpg", ".svg", ".webp", "u003e")
GOOD_PREFIX = ("careers", "jobs", "hiring", "recruiting", "founders", "team", "hello", "hi", "contact", "info")
SKIP_HOSTS = ("linkedin", "indeed", "glassdoor", "facebook", "twitter", "x.com", "wikipedia", "crunchbase",
              "youtube", "remotive", "remoteok", "ycombinator", "instagram", "naukri", "lever.co",
              "greenhouse", "ziprecruiter", "wellfound", "angel.co", "github", "medium", "reddit", "bing.", "duckduckgo")
FRESHER_RE = re.compile(r"\b(freshers?|interns?|internships?|entry[- ]level|new[- ]grads?|graduates?|junior|jr\.?|trainee|"
                        r"apprentice|0\s*[-–to]+\s*[12]\s*years?|no experience)\b", re.I)
SENIOR_RE = re.compile(r"\b(senior|sr\.?|lead|staff|principal|manager|director|head of|architect|vp)\b", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LOC_OK = ("worldwide", "anywhere", "global", "india", "apac", "asia", "remote")
COMPANY_SUFFIX = {"inc", "llc", "ltd", "pvt", "private", "limited", "corp", "corporation", "gmbh", "co", "company", "plc"}


# ---------------------------------------------------------------- helpers
def get_key():
    import os
    k = os.environ.get("GEMINI_API_KEY", "").strip()
    if not k and KEY_FILE.exists():
        k = KEY_FILE.read_text().strip()
    if not k:
        print("First run: paste your Gemini API key (right-click) and press Enter.")
        print("It is saved only in key.txt in this folder, so it will not ask again.")
        k = input("Key: ").strip()
        KEY_FILE.write_text(k)
    return k


def load_done():
    return set(json.loads(DONE_FILE.read_text())) if DONE_FILE.exists() else set()


def save_done(done):
    DONE_FILE.parent.mkdir(parents=True, exist_ok=True)
    DONE_FILE.write_text(json.dumps(sorted(done)))


# ---------------------------------------------------------------- never mail the same company twice
def norm_company(name):
    """'Acme', 'ACME Inc.' and 'Acme LLC - Full Stack Intern' all become 'acme'."""
    name = re.split(r"\s[-\u2013\u2014:|]\s|\(", name or "")[0]
    words = re.sub(r"[^a-z0-9]+", " ", name.lower()).split()
    while len(words) > 1 and words[-1] in COMPANY_SUFFIX:
        words.pop()
    return " ".join(words)


def load_sent():
    """Companies and emails you already approved. Old drafts in output/drafts are imported too."""
    companies, emails = set(), set()
    if SENT_FILE.exists():
        try:
            data = json.loads(SENT_FILE.read_text(encoding="utf-8"))
            companies.update(data.get("companies", []))
            emails.update(data.get("emails", []))
        except Exception:
            pass
    for f in OUT.glob("*.txt"):
        try:
            first = f.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
        except Exception:
            continue
        if first.lower().startswith("to:"):
            e = first[3:].strip().lower()
            if "@" in e:
                emails.add(e)
    return companies, emails


def save_sent(companies, emails):
    SENT_FILE.parent.mkdir(parents=True, exist_ok=True)
    SENT_FILE.write_text(json.dumps({"companies": sorted(companies), "emails": sorted(emails)}, indent=1),
                         encoding="utf-8")


def clean_html(s):
    if not s:
        return ""
    soup = BeautifulSoup(htmllib.unescape(s), "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(" ")).strip()


def fetch(url):
    try:
        r = httpx.get(url, timeout=15, follow_redirects=True, headers=UA)
        if r.status_code == 200 and "text/html" in r.headers.get("content-type", "text/html"):
            return r.text
    except Exception:
        pass
    return ""


def pick_email(emails, domain=""):
    clean = []
    for e in emails:
        e = e.strip().strip(".,;:)>(<").lower()
        if any(b in e for b in BAD_EMAIL) or "@" not in e:
            continue
        if e not in clean:
            clean.append(e)
    if not clean:
        return None

    def score(e):
        s = 0
        if domain and domain in e.split("@")[1]:
            s -= 10
        if e.split("@")[0] in GOOD_PREFIX:
            s -= 5
        return s
    return sorted(clean, key=score)[0]


def scrape(site):
    base = site.rstrip("/")
    domain = urllib.parse.urlparse(base).netloc.replace("www.", "")
    emails, text = [], ""
    for p in PAGES:
        page = fetch(base + p)
        if not page:
            continue
        soup = BeautifulSoup(page, "html.parser")
        for a in soup.select('a[href^="mailto:"]'):
            emails.append(a["href"][7:].split("?")[0])
        emails += EMAIL_RE.findall(soup.get_text(" "))
        if p == "":
            for t in soup(["script", "style", "noscript"]):
                t.decompose()
            text = re.sub(r"\s+", " ", soup.get_text(" "))[:900]
        if pick_email(emails, domain) and text:
            break
    return pick_email(emails, domain), text


def find_site(name):
    """Look up a company's official website with DuckDuckGo."""
    try:
        r = httpx.post("https://html.duckduckgo.com/html/", data={"q": f"{name} official website"},
                       headers=UA, timeout=15)
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.select("a.result__a"):
            href = a.get("href", "")
            m = re.search(r"uddg=([^&]+)", href)
            url = urllib.parse.unquote(m.group(1)) if m else href
            u = urllib.parse.urlparse(url)
            if u.netloc and not any(b in u.netloc.lower() for b in SKIP_HOSTS):
                return f"{u.scheme or 'https'}://{u.netloc}"
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- Gemini
def gemini(prompt, key):
    last = None
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(3):
            try:
                r = httpx.post(url, headers={"x-goog-api-key": key}, timeout=120,
                               json={"contents": [{"parts": [{"text": prompt}]}]})
            except httpx.HTTPError as e:
                last = str(e)
                time.sleep(3)
                continue
            if r.status_code == 404:
                last = "model not found: " + model
                break
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code != 200:
                raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
            try:
                return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            except Exception:
                last = "empty reply"
                break
    raise RuntimeError(f"Gemini failed: {last}")


STRIP_WORDS = re.compile(r"\b(interns?|internships?|freshers?|juniors?|jr|entry[- ]level|trainee|graduate|new grad)\b", re.I)


def clean_keywords(kws):
    out = []
    for k in kws:
        k = re.sub(r"\s+", " ", STRIP_WORDS.sub(" ", str(k))).strip().lower()
        if len(k) >= 3 and k not in out:
            out.append(k)
    return out


def norm(t):
    return " " + re.sub(r"[^a-z0-9]+", " ", t.lower()).strip() + " "


def kw_in(kw, text_norm):
    variants = {kw.lower()}
    if "developer" in kw.lower():
        variants.add(kw.lower().replace("developer", "engineer"))
    if "engineer" in kw.lower():
        variants.add(kw.lower().replace("engineer", "developer"))
    for v in variants:
        k = norm(v)
        if k in text_norm or k.replace(" ", "") in text_norm.replace(" ", ""):
            return True
    return False


def get_keywords(profile, key):
    if "--keywords" in sys.argv:
        return clean_keywords(sys.argv[sys.argv.index("--keywords") + 1].split(","))
    if KW_FILE.exists():
        try:
            cached = clean_keywords(json.loads(KW_FILE.read_text()))
            if cached:
                return cached
        except Exception:
            pass
    kws = []
    try:
        out = gemini("Based on this student profile, return ONLY a JSON array of 6 short lowercase job-title "
                     "keywords (1-3 words each) for entry-level roles they should search for.\n\n"
                     + yaml.safe_dump(profile, allow_unicode=True), key)
        m = re.search(r"\[.*\]", out, re.S)
        kws = [str(k).lower().strip() for k in json.loads(m.group(0))] if m else []
    except Exception as e:
        print("  (could not get keywords from Gemini:", e, ")")
    if not kws:
        look = str(profile.get("looking_for", "software engineer"))
        kws = [w for w in re.findall(r"[a-zA-Z+#]{3,}", look.lower()) if w not in ("internship", "the", "and", "for")] or ["developer"]
    kws = clean_keywords(kws) or ["developer"]
    for extra in ("software engineer", "developer", "web developer"):
        if extra not in kws:
            kws.append(extra)
    KW_FILE.parent.mkdir(parents=True, exist_ok=True)
    KW_FILE.write_text(json.dumps(kws))
    return kws


# ---------------------------------------------------------------- sources
def loc_ok(loc):
    loc = (loc or "").lower().strip()
    return (not loc) or any(w in loc for w in LOC_OK)


def src_remotive(kws):
    out = []
    for kw in kws[:4]:
        try:
            r = httpx.get("https://remotive.com/api/remote-jobs", params={"search": kw, "limit": 40},
                          headers=UA, timeout=30)
            for j in r.json().get("jobs", []):
                out.append({"company": j.get("company_name", ""), "title": j.get("title", ""),
                            "loc": j.get("candidate_required_location") or "Remote",
                            "desc": clean_html(j.get("description")), "url": j.get("url", ""), "source": "Remotive"})
        except Exception as e:
            print("  Remotive failed:", e)
            break
    return out


def src_remoteok():
    out = []
    try:
        r = httpx.get("https://remoteok.com/api", headers=UA, timeout=30)
        for j in r.json():
            if not isinstance(j, dict) or "position" not in j:
                continue
            out.append({"company": j.get("company", ""), "title": j.get("position", ""),
                        "loc": j.get("location") or "Remote",
                        "desc": clean_html(j.get("description")) + " " + " ".join(j.get("tags", [])),
                        "url": j.get("url", ""), "source": "RemoteOK"})
    except Exception as e:
        print("  RemoteOK failed:", e)
    return out


def src_arbeitnow():
    """On-site, hybrid and remote jobs (mostly Europe, but includes many entry-level roles)."""
    out = []
    try:
        for page in (1, 2, 3):
            r = httpx.get("https://www.arbeitnow.com/api/job-board-api", params={"page": page}, headers=UA, timeout=30)
            for j in r.json().get("data", []):
                out.append({"company": j.get("company_name", ""), "title": j.get("title", ""),
                            "loc": (j.get("location") or "") + (" (remote)" if j.get("remote") else ""),
                            "desc": clean_html(j.get("description")) + " " + " ".join(j.get("tags", [])),
                            "url": j.get("url", ""), "source": "Arbeitnow"})
    except Exception as e:
        print("  Arbeitnow failed:", e)
    return out


def src_hn():
    out = []
    try:
        r = httpx.get("https://hn.algolia.com/api/v1/search_by_date",
                      params={"query": "Ask HN: Who is hiring", "tags": "story,author_whoishiring", "hitsPerPage": 5},
                      timeout=30)
        hits = [h for h in r.json().get("hits", []) if "who is hiring" in (h.get("title") or "").lower()]
        if not hits:
            return out
        thread = httpx.get(f"https://hn.algolia.com/api/v1/items/{hits[0]['objectID']}", timeout=60).json()
        for c in thread.get("children", []):
            text = clean_html(c.get("text"))
            if not text:
                continue
            head = text.split("|")
            out.append({"company": head[0].strip()[:60], "title": " | ".join(x.strip() for x in head[1:3])[:100],
                        "loc": " | ".join(x.strip() for x in head[2:4])[:80], "desc": text[:2500],
                        "url": f"https://news.ycombinator.com/item?id={c.get('id')}",
                        "source": "Hacker News"})
    except Exception as e:
        print("  Hacker News failed:", e)
    return out


def src_yc():
    out = []
    try:
        r = httpx.get("https://yc-oss.github.io/api/companies/hiring.json", timeout=60, follow_redirects=True, headers=UA)
        for c in r.json():
            if c.get("website"):
                out.append({"company": c["name"], "title": "",
                            "desc": (c.get("one_liner") or "") + " " + (c.get("long_description") or "")[:600],
                            "url": c["website"], "site": c["website"], "source": "YC startup",
                            "team": c.get("team_size") or 999})
    except Exception as e:
        print("  YC list failed:", e)
    return out


def filter_leads(raw, kws, prefer=()):
    """Keep fresher-friendly posts matching the role. Returns best-first list."""
    good = []
    for L in raw:
        title, desc = L.get("title", ""), L.get("desc", "")
        tn, bn = norm(title), norm(title + " " + desc[:2000])
        kw_title = any(kw_in(k, tn) for k in kws)
        kw_desc = any(kw_in(k, bn) for k in kws)
        fresher = bool(FRESHER_RE.search(title)) or bool(FRESHER_RE.search(desc[:2000]))
        if L["source"] == "YC startup":
            if not kw_desc:
                continue
            L["fresher"], L["score"] = False, 0
        else:
            if not (kw_title or kw_desc) or not fresher:
                continue
            if SENIOR_RE.search(title) and not FRESHER_RE.search(title):
                continue
            L["fresher"], L["score"] = True, (2 if kw_title else 1) + (1 if FRESHER_RE.search(title) else 0)
        if any(w in ((L.get("loc") or "") + " " + desc[:300]).lower() for w in prefer):
            L["score"] += 2
        good.append(L)
    random.shuffle(good)
    good.sort(key=lambda L: (-L["score"], L.get("team", 0)))
    return good


# ---------------------------------------------------------------- email writing
def write_email(profile, L, text, key, feedback="", previous=""):
    if L["title"]:
        role = f"Role in the posting: {L['title']} (source: {L['source']})."
        ask = "Mention the specific role. " + ("" if L.get("fresher") else "Do not claim the role exists for freshers; ask politely.")
    else:
        role = "No specific role is known."
        ask = "Ask politely about internship / fresher opportunities. Do not claim a specific opening exists."
    p = f"""Write a short cold email (90-120 words) from a student to a company about a fresher/internship opportunity.

STUDENT PROFILE (the ONLY facts you may use about the student):
{yaml.safe_dump(profile, allow_unicode=True)}

COMPANY: {L['company']}
{role}
Text from the posting / company: {text}

RULES:
- Use ONLY facts from the profile and the company text above. Never invent skills, projects, numbers or claims.
- {ask}
- Mention one specific thing about the company or role, and one relevant project/skill of the student.
- Address "Hi team," unless a person's name is clearly given in the text.
- Polite, specific, not salesy. End with a simple ask (short chat or who to talk to).
- Sign off with the student's name, then GitHub and resume links if present in the profile.
- Output format exactly: first line "SUBJECT: <subject>", then a blank line, then the email body. Nothing else.
"""
    if feedback:
        p += f"\nPrevious draft:\n{previous}\n\nRewrite it applying this feedback: {feedback}\n"
    out = gemini(p, key)
    m = re.match(r"\s*SUBJECT:\s*(.+?)\n+(.*)", out, re.S | re.I)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return f"Application: {L['title'] or 'internship'} - {L['company']}", out


def add_resume_link(body, link):
    """Put the tailored resume link into the email: replace an existing 'Resume: http...' line, else add one."""
    line = f"Resume (tailored for this role): {link}"
    lines = body.split("\n")
    for i, ln in enumerate(lines):
        if re.match(r"^\s*resume\b.*https?://", ln, re.I):
            lines[i] = line
            return "\n".join(lines)
    return body.rstrip() + "\n" + line


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


# ---------------------------------------------------------------- main
def main():
    count = int(sys.argv[sys.argv.index("--count") + 1]) if "--count" in sys.argv else 5
    profile = yaml.safe_load((BASE / "profile.yaml").read_text(encoding="utf-8"))
    if "Your Name" in json.dumps(profile):
        print("profile.yaml still contains the placeholder 'Your Name'. Please fill in your real details first.")
        return
    key = get_key()
    done = load_done()
    sent_cos, sent_emails = load_sent()
    kws = get_keywords(profile, key)
    print("Searching for fresher roles matching:", ", ".join(kws))
    raw = []
    for name, fn in (("Remotive", lambda: src_remotive(kws)), ("RemoteOK", src_remoteok),
                     ("Arbeitnow", src_arbeitnow), ("Hacker News", src_hn), ("YC startups", src_yc)):
        got = fn()
        print(f"  {name}: {len(got)} posts")
        raw += got
    prefer = ["india", "delhi", "ncr", "gurgaon", "gurugram", "noida", "worldwide", "anywhere", "apac", "asia"]
    if "--location" in sys.argv:
        prefer += [x.strip().lower() for x in sys.argv[sys.argv.index("--location") + 1].split(",") if x.strip()]
    leads = filter_leads(raw, kws, prefer)
    print(f"{len(leads)} posts match your role. Preparing drafts...\n")
    if not leads:
        print("Nothing matched. Try: 4_AUTO.bat again later, or edit output\\keywords.json (delete it to regenerate).")
        return
    shown = 0
    skipped_done = skipped_noemail = skipped_sent = 0
    for L in leads:
        if shown >= count:
            break
        ident = f"{L['company']}|{L['title']}"
        if ident in done or not L["company"]:
            skipped_done += 1
            continue
        co_key = norm_company(L["company"])
        if co_key in sent_cos:
            skipped_sent += 1
            continue
        print(f"Checking {L['company']} - {L['title'] or 'general'} [{L['source']}] ...")
        email = pick_email(EMAIL_RE.findall(L["desc"])) if L["source"] == "Hacker News" else None
        text = L["desc"][:1200]
        if not email:
            site = L.get("site") or find_site(L["company"])
            if site:
                email, site_text = scrape(site)
                text = (text[:800] + " | Website: " + site_text) if site_text else text
        if not email:
            print("  No contact email found, moving on.")
            skipped_noemail += 1
            done.add(ident)
            continue
        if email in sent_emails:
            print(f"  Already mailed {email} earlier, skipping.")
            skipped_sent += 1
            done.add(ident)
            continue
        try:
            subject, body = write_email(profile, L, text, key)
        except Exception as e:
            print("  Gemini error:", e)
            if "400" in str(e) or "403" in str(e):
                print("  The key looks invalid. Delete key.txt and run again.")
                return
            continue
        while True:
            print("\n" + "=" * 70)
            print(f"{L['company']}  ->  {email}")
            print(f"Role: {L['title'] or 'not specified'}   Location: {L.get('loc') or 'not stated'}   Source: {L['source']}   "
                  + ("(fresher-friendly post)" if L.get("fresher") else "(hiring company, fresher role not confirmed)"))
            print(f"Post: {L['url']}")
            print("=" * 70)
            print("Subject:", subject, "\n")
            print(body, "\n")
            c = input("[a]pprove  [r]egenerate with feedback  [s]kip  [q]uit > ").strip().lower()
            if c == "a":
                rpath = None
                if (BASE / "resume_data.json").exists():
                    try:
                        import resume_tailor
                        jd = (L["title"] + ". " + L["desc"]) if L["title"] else ""
                        who = json.loads((BASE / "resume_data.json").read_text(encoding="utf-8"))["name"].title()
                        print("Tailoring your resume to this job (content only, same design)...")
                        rpath, note = resume_tailor.make_resume(
                            jd, BASE / "output" / "resumes" / f"{who.replace(' ', '_')}_Resume_{slug(L['company'])}.pdf",
                            key, gemini)
                        print("Tailored resume saved:", rpath)
                        if note:
                            print("  Note:", note)
                        try:
                            import drive_upload
                            if drive_upload.is_configured():
                                print("Uploading to Google Drive...")
                                link = drive_upload.upload_pdf(rpath, f"{who} - Resume - {L['company']}.pdf")
                                body = add_resume_link(body, link)
                                print("Drive link added to the email:", link)
                            else:
                                print("  Google Drive is not set up yet (run 5_DRIVE_SETUP.bat), so no link was added.")
                                print("  Drag the PDF into the Gmail window to attach it.")
                                subprocess.Popen(["explorer", "/select,", str(rpath)])
                        except Exception as e:
                            print("  Drive upload failed:", e)
                            print("  Drag the PDF into the Gmail window to attach it.")
                            subprocess.Popen(["explorer", "/select,", str(rpath)])
                    except Exception as e:
                        print("  Resume step failed (email still ready):", e)
                (OUT / f"{slug(L['company'])}-{slug(L['title'])}.txt").write_text(
                    f"To: {email}\nSubject: {subject}\n\n{body}\n", encoding="utf-8")
                url = ("https://mail.google.com/mail/?view=cm&fs=1&to=" + urllib.parse.quote(email, safe="@")
                       + "&su=" + urllib.parse.quote(subject, safe="") + "&body=" + urllib.parse.quote(body, safe=""))
                try:
                    subprocess.run("clip", input=body.encode("utf-16"), check=False, shell=True)
                except Exception:
                    pass
                print("\nFinal email:\n" + "-" * 70 + "\n" + body + "\n" + "-" * 70)
                webbrowser.open(url)
                print("Gmail compose is opening, just press Send there.")
                print("(If the body is empty, press Ctrl+V. The email is already copied.)")
                # remember right now, so this company / email is never shown again
                sent_cos.add(co_key)
                sent_emails.add(email)
                save_sent(sent_cos, sent_emails)
                done.add(ident)
                save_done(done)
                shown += 1
                break
            if c == "r":
                fb = input("What should change? > ")
                try:
                    subject, body = write_email(profile, L, text, key, fb, body)
                except Exception as e:
                    print("Gemini error:", e)
            elif c == "s":
                done.add(ident)
                shown += 1
                break
            elif c == "q":
                save_done(done)
                print("Bye.")
                return
    save_done(done)
    print(f"\nFinished. Drafts handled: {shown}. Skipped: {skipped_done} already handled, "
          f"{skipped_sent} already mailed company/email, {skipped_noemail} with no email found.")
    if shown == 0 and skipped_done:
        print("Tip: delete the file output\\auto_done.json to reset the 'already handled' list.")
    print("Drafts are in output\\drafts. Run 4_AUTO.bat again for more.")


if __name__ == "__main__":
    main()
