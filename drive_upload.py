"""Uploads a PDF to your Google Drive ("Tailored Resumes" folder), makes it view-by-link, returns the link.

Uses only the narrow 'drive.file' permission: this app can see ONLY the files it creates itself.
One-time setup: put credentials.json (OAuth "Desktop app" client) in this folder and run 5_DRIVE_SETUP.bat.
"""
import base64
import hashlib
import http.server
import json
import secrets
import socketserver
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import httpx

BASE = Path(__file__).parent
CRED_FILE = BASE / "credentials.json"
TOKEN_FILE = BASE / "drive_token.json"
SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER_NAME = "Tailored Resumes"


def _req(method, url, **kw):
    kw.setdefault("timeout", 60)
    return httpx.request(method, url, **kw)


def is_configured():
    return CRED_FILE.exists()


def _client():
    data = json.loads(CRED_FILE.read_text(encoding="utf-8"))
    c = data.get("installed") or data.get("web")
    if not c:
        raise RuntimeError("credentials.json is not a 'Desktop app' OAuth client file.")
    return c


def _load_token():
    return json.loads(TOKEN_FILE.read_text()) if TOKEN_FILE.exists() else {}


def _save_token(t):
    TOKEN_FILE.write_text(json.dumps(t))


def login():
    """Open the browser once so you can allow access. Saves a refresh token."""
    c = _client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<h3>Done. You can close this tab and go back to the black window.</h3>")

        def log_message(self, *a):
            pass

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as srv:
        port = srv.server_address[1]
        redirect = f"http://127.0.0.1:{port}"
        state = secrets.token_urlsafe(16)
        url = c.get("auth_uri", "https://accounts.google.com/o/oauth2/auth") + "?" + urllib.parse.urlencode({
            "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
            "access_type": "offline", "prompt": "consent", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256"})
        print("Opening your browser to allow Google Drive access. If it does not open, paste this link in Chrome:\n" + url)
        webbrowser.open(url)
        srv.timeout = 240
        t = threading.Thread(target=srv.handle_request)
        t.start()
        t.join(250)
    if result.get("state") != state or "code" not in result:
        raise RuntimeError("Google login did not finish: " + str(result.get("error", "no response")))
    r = _req("POST", c.get("token_uri", "https://oauth2.googleapis.com/token"), data={
        "code": result["code"], "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
        "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier})
    j = r.json()
    if "refresh_token" not in j:
        raise RuntimeError("Google did not return a token: " + r.text[:200])
    _save_token({"refresh_token": j["refresh_token"], "access_token": j["access_token"],
                 "expires_at": time.time() + j.get("expires_in", 3600) - 60})
    print("Google Drive connected.")


def _access_token():
    t = _load_token()
    if not t.get("refresh_token"):
        login()
        t = _load_token()
    if t.get("access_token") and t.get("expires_at", 0) > time.time():
        return t["access_token"]
    c = _client()
    r = _req("POST", c.get("token_uri", "https://oauth2.googleapis.com/token"), data={
        "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
        "refresh_token": t["refresh_token"], "grant_type": "refresh_token"})
    j = r.json()
    if "access_token" not in j:
        # refresh token expired or revoked -> log in again
        print("Google login expired, signing in again...")
        TOKEN_FILE.unlink(missing_ok=True)
        login()
        return _load_token()["access_token"]
    t.update({"access_token": j["access_token"], "expires_at": time.time() + j.get("expires_in", 3600) - 60})
    _save_token(t)
    return t["access_token"]


def _folder_id(tok):
    t = _load_token()
    if t.get("folder_id"):
        chk = _req("GET", f"https://www.googleapis.com/drive/v3/files/{t['folder_id']}",
                   headers={"Authorization": f"Bearer {tok}"}, params={"fields": "id,trashed"})
        if chk.status_code == 200 and not chk.json().get("trashed"):
            return t["folder_id"]
    r = _req("POST", "https://www.googleapis.com/drive/v3/files", headers={"Authorization": f"Bearer {tok}"},
             json={"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Could not create Drive folder: {r.status_code} {r.text[:200]}")
    t["folder_id"] = r.json()["id"]
    _save_token(t)
    return t["folder_id"]


def multipart_body(meta, content, mime="application/pdf"):
    boundary = "resume" + secrets.token_hex(8)
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
            f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() + content + f"\r\n--{boundary}--".encode()
    return boundary, body


def upload_pdf(path, name):
    """Upload, share by link (anyone with the link can view), return the link."""
    tok = _access_token()
    folder = _folder_id(tok)
    boundary, body = multipart_body({"name": name, "parents": [folder], "mimeType": "application/pdf"},
                                    Path(path).read_bytes())
    r = _req("POST", "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id",
             headers={"Authorization": f"Bearer {tok}", "Content-Type": f"multipart/related; boundary={boundary}"},
             content=body, timeout=120)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Drive upload failed: {r.status_code} {r.text[:200]}")
    fid = r.json()["id"]
    p = _req("POST", f"https://www.googleapis.com/drive/v3/files/{fid}/permissions",
             headers={"Authorization": f"Bearer {tok}"}, json={"role": "reader", "type": "anyone"})
    if p.status_code not in (200, 201):
        raise RuntimeError(f"Could not share the file: {p.status_code} {p.text[:200]}")
    return f"https://drive.google.com/file/d/{fid}/view?usp=sharing"


if __name__ == "__main__":
    import sys
    if "--setup" in sys.argv:
        if not is_configured():
            print("credentials.json not found in this folder. Follow the setup steps first.")
        else:
            try:
                login()
                tok = _access_token()
                _folder_id(tok)
                print(f"All set. Your resumes will go to the '{FOLDER_NAME}' folder in your Drive.")
            except Exception as e:
                print("Setup failed:", e)
