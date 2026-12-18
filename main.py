"""Draft-only internship email agent. Never sends anything."""
import argparse
import csv
import sys
from pathlib import Path

import yaml
from openpyxl import load_workbook

import graph


def newest_excel():
    folder = Path.home() / "Documents" / "Startup Finder"
    files = sorted(folder.glob("*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def read_leads(path):
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb["employees"] if "employees" in wb.sheetnames else wb.active
    rows = ws.iter_rows(values_only=True)
    header = [str(h or "").strip() for h in next(rows)]
    idx = {h: i for i, h in enumerate(header)}
    need = ["Employee Name", "Company Name", "Website", "Job Title", "Email"]
    for n in need:
        if n not in idx:
            sys.exit(f"Excel is missing column: {n}")
    leads = []
    for r in rows:
        email = str(r[idx["Email"]] or "").strip()
        if not email or "@" not in email:
            continue
        leads.append({
            "name": str(r[idx["Employee Name"]] or "").strip(),
            "company": str(r[idx["Company Name"]] or "").strip(),
            "website": str(r[idx["Website"]] or "").strip(),
            "title": str(r[idx["Job Title"]] or "").strip(),
            "email": email,
        })
    return leads


def already_done():
    if not graph.TRACKER.exists():
        return set()
    with graph.TRACKER.open(encoding="utf-8") as f:
        return {row["email"].lower() for row in csv.DictReader(f)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--excel")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--offline", action="store_true", help="test without Claude/API key")
    a = ap.parse_args()

    path = Path(a.excel) if a.excel else newest_excel()
    if not path or not path.exists():
        sys.exit("No Excel file found. Use --excel yourfile.xlsx")
    profile = yaml.safe_load(Path("profile.yaml").read_text(encoding="utf-8"))
    done = already_done()
    leads = [l for l in read_leads(path) if l["email"].lower() not in done][: a.limit]
    print(f"Using {path.name}: {len(leads)} new lead(s)")

    app = graph.build()
    for lead in leads:
        out = app.invoke({"lead": lead, "profile": profile, "offline": a.offline})
        if out.get("decision") == "quit":
            break
    print("Done. Drafts are in output/drafts. Nothing was sent.")


if __name__ == "__main__":
    main()
