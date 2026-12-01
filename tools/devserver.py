"""Run VidShare locally with no Azure resources (for UI development and demos).

    python tools/devserver.py           # then open http://localhost:8000

It reuses the real ``VidShareService`` with an in-memory repository, a local
"blob store" served from this process, a fake sign-in (/.auth/login/github)
and simple stand-ins for the AI services. Not deployed (see .funcignore).
"""

from __future__ import annotations

import json
import mimetypes
import sys
import tempfile
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vidshare.auth import User  # noqa: E402
from vidshare.config import Settings  # noqa: E402
from vidshare.errors import ApiError  # noqa: E402
from vidshare.repo import InMemoryRepo  # noqa: E402
from vidshare.service import VidShareService  # noqa: E402

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
BLOB_DIR = Path(tempfile.mkdtemp(prefix="vidshare-blobs-"))


class LocalMedia:
    def upload_url(self, container, blob, content_type, minutes):
        return f"/_blob/{container}/{blob}?sig=dev"

    def read_url(self, container, blob, minutes):
        return f"/_blob/{container}/{blob}?sig=dev"

    def size(self, container, blob):
        p = BLOB_DIR / container / blob
        return p.stat().st_size if p.exists() else None

    def delete(self, container, blob):
        (BLOB_DIR / container / blob).unlink(missing_ok=True)


class DemoAi:
    def moderate(self, text):
        flagged = "hateful" in text.lower()
        return {"flagged": flagged, "maxSeverity": 4 if flagged else 0, "categories": {}}

    def sentiment(self, text):
        t = text.lower()
        label = "positive" if any(w in t for w in ("love", "great", "nice", "amazing")) else (
            "negative" if any(w in t for w in ("bad", "boring", "hate")) else "neutral")
        return {"label": label, "scores": {}}

    def describe_image(self, url):
        return {"tags": ["demo", "video"], "caption": "a frame from an uploaded video"}


SETTINGS = Settings(environment="local", prefix="dev-", feed_cache_seconds=0)
SVC = VidShareService(SETTINGS, InMemoryRepo(), LocalMedia(), DemoAi())


def worker(job):  # stands in for the queue-triggered function
    time.sleep(1.5)
    SVC.process_job(job)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _user(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        if "devuser" in cookie:
            name = cookie["devuser"].value
            return User(id=f"github:{name}", name=name, provider="github")
        return None

    def _send(self, status, body=b"", ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            raise ApiError(400, "invalid_json", "The request body must be JSON.") from None
        return data

    def _route(self, method):
        url = urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        user = self._user()
        try:
            if parts[:2] == [".auth", "login"]:
                name = q.get("user", "demo_user")
                return self._send(302, extra={"Location": q.get("post_login_redirect_uri", "/"),
                                              "Set-Cookie": f"devuser={name}; Path=/"})
            if parts[:2] == [".auth", "logout"]:
                return self._send(302, extra={"Location": "/", "Set-Cookie": "devuser=; Path=/; Max-Age=0"})
            if parts[:1] == ["_blob"] and len(parts) >= 3:
                path = BLOB_DIR / parts[1] / "/".join(parts[2:])
                if method == "PUT":
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                    return self._send(201)
                if path.exists():
                    return self._send(200, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")
                return self._send(404)
            if parts[:1] == ["api"]:
                rest = parts[1:]
                if rest == ["health"]:
                    return self._send(200, SVC.health())
                if rest == ["me"]:
                    return self._send(200, {"authenticated": bool(user), **({"name": user.name, "id": user.id} if user else {})})
                if rest == ["videos"] and method == "GET":
                    return self._send(200, SVC.list_videos(q.get("limit"), q.get("continuation")))
                if rest == ["videos", "upload-url"] and method == "POST":
                    return self._send(201, SVC.request_upload(user, self._json_body()))
                if rest == ["videos"] and method == "POST":
                    video, job = SVC.create_video(user, self._json_body())
                    threading.Thread(target=worker, args=(job,), daemon=True).start()
                    return self._send(202, video)
                if len(rest) == 2 and rest[0] == "videos":
                    if method == "GET":
                        return self._send(200, SVC.get_video(rest[1], user))
                    if method == "DELETE":
                        SVC.delete_video(user, rest[1])
                        return self._send(204)
                if len(rest) == 3 and rest[0] == "videos" and rest[2] == "comments":
                    if method == "GET":
                        return self._send(200, SVC.list_comments(rest[1], q.get("limit")))
                    return self._send(201, SVC.add_comment(user, rest[1], self._json_body()))
                if len(rest) == 3 and rest[0] == "videos" and rest[2] == "rating" and method == "PUT":
                    return self._send(200, SVC.rate_video(user, rest[1], self._json_body()))
                return self._send(404, {"error": {"code": "not_found", "message": "Unknown API route."}})
            rel = "/".join(parts) or "index.html"
            target = ROOT / "static" / rel
            if not target.is_file():
                target = ROOT / "static" / "index.html"
            body = target.read_bytes().replace(b"__APP_VERSION__", b"dev")
            return self._send(200, body, mimetypes.guess_type(target.name)[0] or "text/plain")
        except ApiError as err:
            return self._send(err.status, err.to_dict())

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_DELETE(self):
        self._route("DELETE")


if __name__ == "__main__":
    print(f"VidShare dev server on http://localhost:{PORT} (blobs in {BLOB_DIR})")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
