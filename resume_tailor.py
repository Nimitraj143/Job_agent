"""Tailors the resume CONTENT to a job description. Layout is fixed in code, so the AI cannot change formatting.

The AI only returns text (summary, skill order, project/bullet wording). Code then checks that nothing
new was invented (no new skills, numbers or technology names) and draws the PDF with the same template.
"""
import copy
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor, black
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = HexColor("#1F3864")
GREY = HexColor("#555555")
LINK = "#0B5CD5"
BASE = Path(__file__).parent


# ------------------------------------------------------------------ drawing (fixed template)
def _styles(scale=1.0):
    body = ParagraphStyle("body", fontName="Times-Roman", fontSize=10.6 * scale, leading=12.7 * scale)
    return {
        "name": ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=18 * scale, leading=21 * scale,
                               alignment=TA_CENTER, textColor=NAVY),
        "contact": ParagraphStyle("contact", fontName="Times-Roman", fontSize=8.7 * scale, leading=11 * scale,
                                  alignment=TA_CENTER, textColor=GREY),
        "head": ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=8 * scale, leading=9.6 * scale,
                               textColor=NAVY, spaceBefore=10 * scale, spaceAfter=1),
        "body": body,
        "bullet": ParagraphStyle("bullet", parent=body, leftIndent=24 * scale, bulletIndent=11 * scale),
        "bold": ParagraphStyle("bold", parent=body, fontName="Times-Bold"),
        "right_i": ParagraphStyle("ri", parent=body, fontName="Times-Italic", alignment=2),
        "right_link": ParagraphStyle("rl", parent=body, fontName="Times-Italic", alignment=2),
    }


def _heading(text, st):
    return [Paragraph(text.upper(), st["head"]),
            HRFlowable(width="100%", thickness=0.7, color=NAVY, spaceBefore=0, spaceAfter=3)]


def _row(left, right, st, left_style="body"):
    t = Table([[left, right]], colWidths=[None, 150])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def _build(data, path, scale):
    st = _styles(scale)
    e = lambda s: escape(s)  # noqa: E731
    story = [Paragraph(e(data["name"]), st["name"])]
    links = " • ".join(f'<link href="{l["url"]}" color="{LINK}"><u>{e(l["text"])}</u></link>' for l in data["links"])
    story.append(Paragraph(e(data["contact_before"]) + links + e(data["contact_after"]), st["contact"]))

    story += _heading("Professional Summary", st) + [Paragraph(e(data["summary"]), st["body"])]

    story += _heading("Education", st)
    for ed in data["education"]:
        story.append(Paragraph(f"<b>{e(ed['school'])}</b> | {e(ed['place'])}", st["body"]))
        story.append(_row(Paragraph(e(ed["degree"]), st["body"]), Paragraph(e(ed["dates"]), st["right_i"]), st))

    story += _heading("Technical Skills", st)
    for sk in data["skills"]:
        story.append(Paragraph(f"{e(sk['label'])}: " + " • ".join(e(i) for i in sk["items"]), st["body"]))

    story += _heading("Projects", st)
    for i, pr in enumerate(data["projects"]):
        link = f'<link href="{pr["url"]}" color="{LINK}"><u>GitHub</u></link>'
        story.append(Spacer(1, 2 if i else 0))
        story.append(_row(Paragraph(e(pr["name"]), st["bold"]), Paragraph(link, st["right_link"]), st))
        for b in pr["bullets"]:
            txt = e(b)
            if pr.get("bold_first_word"):
                first, _, rest = txt.partition(" ")
                txt = f"<b>{first}</b> {rest}"
            story.append(Paragraph(txt, st["bullet"], bulletText="•"))

    story += _heading("Experience", st)
    for ex in data["experience"]:
        story.append(Paragraph(e(ex["title"]), st["bold"]))
        for b in ex["bullets"]:
            story.append(Paragraph(e(b), st["bullet"], bulletText="•"))

    story += _heading("Certifications", st)
    for c in data["certifications"]:
        story.append(Paragraph(e(c), st["body"]))

    pages = {"n": 0}

    def count(canvas, doc):
        pages["n"] = doc.page

    doc = SimpleDocTemplate(str(path), pagesize=letter, leftMargin=45, rightMargin=45, topMargin=40, bottomMargin=36,
                            title=data["name"] + " - Resume", author=data["name"])
    doc.build(story, onFirstPage=count, onLaterPages=count)
    return pages["n"]


def render_pdf(data, path):
    """Draw the resume with the fixed template. Shrinks the font slightly only if it would spill to page 2."""
    for scale in (1.0, 0.97, 0.94, 0.91, 0.88):
        if _build(data, path, scale) == 1:
            return True
    return False


# ------------------------------------------------------------------ safe tailoring
def _original_text(d):
    parts = [d["summary"]]
    for s in d["skills"]:
        parts += [s["label"]] + s["items"]
    for p in d["projects"]:
        parts += [p["name"]] + p["bullets"]
    for x in d["experience"]:
        parts += [x["title"]] + x["bullets"]
    parts += d["certifications"] + [d["education"][0]["degree"], d["education"][0]["school"]]
    return " ".join(parts)


def _vocab(text):
    vocab = set()
    for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9.+#/-]*", text):
        w = w.strip(".-/").lower()
        vocab.add(w)
        vocab.update(p for p in re.split(r"[-/]", w) if p)
    return vocab


def suspicious_words(new_text, orig_vocab):
    """Words that look like new technology/product names or numbers not present in the original resume."""
    bad = []
    for m in re.finditer(r"[A-Za-z0-9][A-Za-z0-9.+#/-]*", new_text):
        w = m.group(0).strip(".-/")
        if not w or w.lower() in orig_vocab:
            continue
        if w.lower().rstrip("s") in orig_vocab:
            continue
        starts = new_text[:m.start()].rstrip()
        sentence_start = (not starts) or starts[-1] in ".;:!?(\u2022"
        looks_tech = (any(c.isdigit() for c in w) or "." in w or "+" in w or "#" in w
                      or any(c.isupper() for c in w[1:]) or (w[0].isupper() and not sentence_start))
        if looks_tech:
            bad.append(w)
    return bad


def validate(new, orig):
    """Return (clean_data, problems). Anything the AI should not touch is taken from the original."""
    problems = []
    out = copy.deepcopy(orig)
    vocab = _vocab(_original_text(orig))
    orig_items = {i.lower() for s in orig["skills"] for i in s["items"]}
    orig_labels = {s["label"] for s in orig["skills"]}

    summ = str(new.get("summary", "")).strip()
    if summ and len(summ) <= int(len(orig["summary"]) * 1.25):
        bad = suspicious_words(summ, vocab)
        if bad:
            problems.append(f"summary contains new terms: {bad}")
        else:
            out["summary"] = summ
    elif summ:
        problems.append("summary too long")

    skills = []
    for s in new.get("skills", []):
        if s.get("label") not in orig_labels:
            problems.append(f"unknown skill label {s.get('label')}")
            continue
        items = []
        for i in s.get("items", []):
            if str(i).lower() in orig_items:
                items.append(next(x for o in orig["skills"] for x in o["items"] if x.lower() == str(i).lower()))
            else:
                problems.append(f"new skill '{i}'")
        if items:
            skills.append({"label": s["label"], "items": items})
    if skills and {s["label"] for s in skills} == orig_labels:
        out["skills"] = skills

    orig_projects = {p["name"]: p for p in orig["projects"]}
    projects = []
    for p in new.get("projects", []):
        op = orig_projects.get(p.get("name"))
        if not op:
            problems.append(f"unknown project {p.get('name')}")
            continue
        bullets = [str(b).strip() for b in p.get("bullets", []) if str(b).strip()]
        if not (2 <= len(bullets) <= len(op["bullets"])):
            problems.append(f"bad bullet count in {op['name']}")
            continue
        bad = suspicious_words(" ".join(bullets), vocab)
        if bad:
            problems.append(f"{op['name']} contains new terms: {bad}")
            continue
        projects.append({**op, "bullets": bullets})
    if len(projects) == len(orig["projects"]) and len({p["name"] for p in projects}) == len(projects):
        out["projects"] = projects
    return out, problems


def tailor(orig, jd_text, key, gemini):
    """Ask the AI for content-only changes. One retry with the list of problems; falls back to the original."""
    schema = {k: orig[k] for k in ("summary", "skills", "projects")}
    schema["projects"] = [{"name": p["name"], "bullets": p["bullets"]} for p in orig["projects"]]
    prompt = f"""You are editing the TEXT CONTENT of a resume to fit a job description. You do NOT control design.

CURRENT RESUME CONTENT (JSON):
{json.dumps(schema, ensure_ascii=False, indent=1)}

JOB DESCRIPTION / POSTING:
{jd_text[:3500]}

WHAT YOU MAY DO
- Rewrite the summary (similar length, max {len(orig['summary'])} chars) to emphasise what in the resume is most relevant to this job.
- Reorder the skill lines and the items inside each line so the most relevant come first. Keep every label. You may drop items that are clearly irrelevant, but never rename them.
- Reorder the projects (most relevant first). Reorder bullets, and lightly reword them to use the job's wording
  ONLY where it describes something the resume already says. Keep at least 2 bullets per project.

WHAT YOU MUST NEVER DO
- Never add a skill, tool, technology, project, number, metric, company or achievement that is not already in the resume.
- Never claim experience the resume does not show, even if the job asks for it.
- Never change names, dates, links, education or certifications. Do not output formatting, markdown or HTML.

Return ONLY JSON with exactly this shape and nothing else:
{{"summary": "...", "skills": [{{"label": "...", "items": ["..."]}}], "projects": [{{"name": "...", "bullets": ["..."]}}]}}
"""
    last_problems = []
    for attempt in range(2):
        p = prompt if attempt == 0 else prompt + f"\nYour previous answer was rejected for: {last_problems}. Fix these and try again."
        try:
            raw = gemini(p, key)
            m = re.search(r"\{.*\}", raw, re.S)
            new = json.loads(m.group(0))
        except Exception as ex:
            last_problems = [f"invalid JSON ({ex})"]
            continue
        clean, last_problems = validate(new, orig)
        if not last_problems:
            return clean, []
    # keep whatever parts passed validation, but report the issue
    clean, _ = validate({}, orig)
    return clean, last_problems


def make_resume(jd_text, out_path, key, gemini, data_path=None):
    """Returns (path, note). note explains if the original wording was used."""
    data_path = Path(data_path or BASE / "resume_data.json")
    orig = json.loads(data_path.read_text(encoding="utf-8"))
    note = ""
    data = orig
    if jd_text and len(jd_text.strip()) > 80:
        data, problems = tailor(orig, jd_text, key, gemini)
        if problems:
            note = "AI changes were rejected by the safety check (" + "; ".join(problems)[:200] + "), so the original wording was used."
    else:
        note = "No job description available, so the original resume was used."
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not render_pdf(data, out_path):
        note += " (Warning: resume did not fit on one page.)"
    return out_path, note
