"""LangGraph pipeline for ONE lead: research -> draft -> human review -> save.

review can loop back to draft with feedback, which is where LangGraph earns its keep.
Nothing is ever sent. Approved emails are saved as drafts for you to send yourself.
"""
from __future__ import annotations

import csv
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Literal, TypedDict

import httpx
from bs4 import BeautifulSoup
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

MODEL = os.environ.get("AGENT_MODEL", "claude-sonnet-5-5")
OUT_DIR = Path("output")
TRACKER = OUT_DIR / "tracker.csv"


class Draft(BaseModel):
    subject: str = Field(description="Short, specific subject line, under 8 words")
    body: str = Field(description="Email body, 90-120 words, plain text, no placeholders")


class State(TypedDict, total=False):
    lead: dict
    profile: dict
    offline: bool
    site_text: str
    subject: str
    body: str
    feedback: str
    decision: Literal["approve", "regenerate", "skip", "quit"]
    status: str


# ---------- nodes ----------

def research(state: State) -> State:
    url = (state["lead"].get("website") or "").strip()
    if not url:
        return {"site_text": ""}
    if not url.startswith("http"):
        url = "https://" + url
    try:
        r = httpx.get(url, timeout=15, follow_redirects=True,
                      headers={"User-Agent": "Mozilla/5.0 (internship-agent; single page read)"})
        soup = BeautifulSoup(r.text, "html.parser")
        for t in soup(["script", "style", "noscript", "svg"]):
            t.decompose()
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        meta = soup.find("meta", attrs={"name": "description"})
        desc = meta.get("content", "") if meta else ""
        text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:3000]
        return {"site_text": f"TITLE: {title}\nDESCRIPTION: {desc}\nPAGE TEXT: {text}"}
    except Exception as exc:  # site down, blocked, etc.
        return {"site_text": f"(could not read website: {type(exc).__name__})"}


SYSTEM = """You write short cold emails from a student to a startup founder, asking about an internship.
Rules:
- Use ONLY facts from the PROFILE and the WEBSITE TEXT. Never invent experience, numbers, or company details.
- Mention exactly one specific thing the company builds, taken from the website text. If the website text is
  missing or unclear, keep it honest and general instead of guessing.
- 90-120 words. Plain text. No flattery, no buzzwords, no 'I hope this email finds you well'.
- Include one concrete project from the profile and one clear, low-pressure ask (a short chat or who to talk to).
- Address the person by first name. Sign off with the candidate's name, GitHub and resume link.
"""


def _build_prompt(state: State) -> str:
    lead, profile = state["lead"], state["profile"]
    prompt = (
        f"PROFILE:\n{profile}\n\nRECIPIENT: {lead.get('name')} ({lead.get('title')}) at {lead.get('company')}\n\n"
        f"WEBSITE TEXT:\n{state.get('site_text', '')}\n"
    )
    if state.get("feedback"):
        prompt += f"\nPREVIOUS DRAFT:\n{state.get('body')}\n\nUSER FEEDBACK TO APPLY: {state['feedback']}\n"
    return prompt


def _gemini_draft(prompt: str) -> Draft:
    """Free option: Google Gemini API (key from aistudio.google.com)."""
    key = os.environ["GEMINI_API_KEY"]
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt +
            '\nReply ONLY with JSON: {"subject": "...", "body": "..."}'}]}],
        "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
    }
    r = None
    for attempt in (1, 2):
        try:
            r = httpx.post(url, json=body, headers={"x-goog-api-key": key}, timeout=120)
            break
        except httpx.TimeoutException:
            print(f"  (Gemini was slow, trying again... {attempt}/2)")
    if r is None:
        raise RuntimeError(f"Gemini did not answer (model {model}). Try again in a minute.")
    if r.status_code != 200:
        raise RuntimeError(f"Gemini error {r.status_code} (model {model}): {r.text[:300]}")
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    return Draft(**json.loads(text))


def _claude_draft(prompt: str) -> Draft:
    import anthropic

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=MODEL, max_tokens=800, temperature=0.4, system=SYSTEM,
        tools=[{"name": "write_email", "description": "Return the finished email.",
                "input_schema": Draft.model_json_schema()}],
        tool_choice={"type": "tool", "name": "write_email"},
        messages=[{"role": "user", "content": prompt}],
    )
    for block in resp.content:
        if block.type == "tool_use":
            return Draft(**block.input)
    raise RuntimeError("Claude did not return an email")


def _llm_draft(state: State) -> Draft:
    prompt = _build_prompt(state)
    if os.environ.get("GEMINI_API_KEY"):
        return _gemini_draft(prompt)
    if os.environ.get("ANTHROPIC_API_KEY"):
        return _claude_draft(prompt)
    raise RuntimeError("No API key set. Run 2_REAL_TEST.bat and paste your Gemini key.")


def draft(state: State) -> State:
    if state.get("offline"):  # plumbing test, no API call
        first = (state["lead"].get("name") or "there").split()[0]
        return {"subject": f"Internship question: {state['lead'].get('company')}",
                "body": f"Hi {first},\n\n[offline test draft]\n\n{state['profile'].get('name')}"}
    d = _llm_draft(state)
    return {"subject": d.subject, "body": d.body}


def review(state: State) -> State:
    lead = state["lead"]
    print("\n" + "=" * 70)
    print(f"{lead.get('company')}  ->  {lead.get('name')} <{lead.get('email')}>")
    print("=" * 70)
    print(f"Subject: {state['subject']}\n\n{state['body']}\n")
    while True:
        c = input("[a]pprove  [r]egenerate with feedback  [s]kip  [q]uit > ").strip().lower()
        if c == "a":
            return {"decision": "approve", "feedback": ""}
        if c == "r":
            return {"decision": "regenerate", "feedback": input("What should change? > ").strip()}
        if c == "s":
            return {"decision": "skip"}
        if c == "q":
            return {"decision": "quit"}


def save(state: State) -> State:
    lead = state["lead"]
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "drafts").mkdir(exist_ok=True)
    status = "drafted" if state["decision"] == "approve" else "skipped"
    if status == "drafted":
        slug = re.sub(r"[^a-z0-9]+", "-", (lead.get("company") or "company").lower()).strip("-")
        (OUT_DIR / "drafts" / f"{slug}.txt").write_text(
            f"To: {lead.get('email')}\nSubject: {state['subject']}\n\n{state['body']}\n", encoding="utf-8")
    new = not TRACKER.exists()
    with TRACKER.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "company", "name", "email", "status"])
        w.writerow([datetime.now().strftime("%Y-%m-%d"), lead.get("company"), lead.get("name"),
                    lead.get("email"), status])
    return {"status": status}


def route(state: State) -> str:
    return {"regenerate": "draft", "approve": "save", "skip": "save"}.get(state["decision"], END)


def build():
    g = StateGraph(State)
    g.add_node("research", research)
    g.add_node("draft", draft)
    g.add_node("review", review)
    g.add_node("save", save)
    g.add_edge(START, "research")
    g.add_edge("research", "draft")
    g.add_edge("draft", "review")
    g.add_conditional_edges("review", route, {"draft": "draft", "save": "save", END: END})
    g.add_edge("save", END)
    return g.compile()
