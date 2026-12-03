"""Azure Functions entry point (Python v2 programming model).

This file is a thin HTTP/queue adapter. All decisions are made in
``vidshare.service`` so they can be unit-tested without Azure.

Routes (REST, plural nouns, Week 2 lecture):
  GET    /api/health
  GET    /api/me
  GET    /api/videos?limit=&continuation=
  POST   /api/videos/upload-url          (signed in)
  POST   /api/videos                     (signed in)
  GET    /api/videos/{id}
  DELETE /api/videos/{id}                (creator only)
  GET    /api/videos/{id}/comments
  POST   /api/videos/{id}/comments       (signed in)
  PUT    /api/videos/{id}/rating         (signed in)
  GET    /{*path}                        static web UI
Queue trigger: %JOBS_QUEUE%  -> VidShareService.process_job
"""

from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import socket
from pathlib import Path

import azure.functions as func

from vidshare.ai import AiClient
from vidshare.auth import get_user
from vidshare.config import Settings
from vidshare.errors import ApiError
from vidshare.media import BlobMediaStore
from vidshare.repo import CosmosRepo
from vidshare.service import VidShareService

mimetypes.add_type("font/woff", ".woff")  # self-hosted display font in static/fonts

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
log = logging.getLogger("vidshare")

STATIC_DIR = Path(__file__).parent / "static"
# Short, anonymous id of the instance that served a request. Load tests count
# the distinct values over time to show the platform scaling out and in.
INSTANCE_TAG = hashlib.sha256(socket.gethostname().encode()).hexdigest()[:8]
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
}
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data: blob: https://*.blob.core.windows.net; "
    "media-src 'self' blob: https://*.blob.core.windows.net; "
    "connect-src 'self' https://*.blob.core.windows.net; frame-ancestors 'none'"
)

_service: VidShareService | None = None


def service() -> VidShareService:
    """Create the service once per instance and reuse it (warm starts are fast)."""
    global _service
    if _service is None:
        s = Settings.from_env()
        repo = CosmosRepo(s.cosmos_endpoint, s.cosmos_key, s.cosmos_database,
                          s.videos_container, s.comments_container, s.ratings_container)
        _service = VidShareService(s, repo, BlobMediaStore(s.storage_connection), AiClient(s))
    return _service


# ------------------------------------------------------------------ helpers
def _json(body, status: int = 200, cache: str = "no-store") -> func.HttpResponse:
    headers = {**SECURITY_HEADERS, "Cache-Control": cache, "X-Served-By": INSTANCE_TAG}
    return func.HttpResponse(json.dumps(body), status_code=status, mimetype="application/json", headers=headers)


def _user(req: func.HttpRequest):
    s = service().s
    return get_user(req.headers, easy_auth_enabled=s.easy_auth_enabled, allow_dev_auth=s.allow_dev_auth)


def _body(req: func.HttpRequest) -> dict:
    try:
        data = req.get_json()
    except ValueError:
        raise ApiError(400, "invalid_json", "The request body must be JSON.") from None
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_json", "The request body must be a JSON object.")
    return data


def safe(req: func.HttpRequest, action) -> func.HttpResponse:
    """Run an API action; turn ApiError into JSON and log unexpected failures.

    (A plain helper is used instead of a decorator so the Functions runtime can
    still read each function's real parameters for its bindings.)
    """
    try:
        return action()
    except ApiError as err:
        return _json(err.to_dict(), err.status)
    except Exception:  # noqa: BLE001 - last-resort handler; details go to App Insights
        log.exception("Unhandled error on %s %s", req.method, req.url)
        return _json({"error": {"code": "server_error", "message": "Something went wrong."}}, 500)


# -------------------------------------------------------------------- API
@app.route(route="api/health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    return safe(req, lambda: _json(service().health()))


@app.route(route="api/me", methods=["GET"])
def me(req: func.HttpRequest) -> func.HttpResponse:
    def action():
        user = _user(req)
        if not user:
            return _json({"authenticated": False})
        return _json({"authenticated": True, "id": user.id, "name": user.name, "provider": user.provider})

    return safe(req, action)


@app.route(route="api/videos", methods=["GET"])
def list_videos(req: func.HttpRequest) -> func.HttpResponse:
    # Public, non-personal data: browsers may reuse it for a few seconds.
    return safe(req, lambda: _json(
        service().list_videos(req.params.get("limit"), req.params.get("continuation")),
        cache="public, max-age=10"))


@app.route(route="api/videos/upload-url", methods=["POST"])
def upload_url(req: func.HttpRequest) -> func.HttpResponse:
    return safe(req, lambda: _json(service().request_upload(_user(req), _body(req)), 201))


@app.route(route="api/videos", methods=["POST"])
@app.queue_output(arg_name="jobs", queue_name="%JOBS_QUEUE%", connection="MEDIA_STORAGE_CONNECTION")
def create_video(req: func.HttpRequest, jobs: func.Out[str]) -> func.HttpResponse:
    def action():
        video, job = service().create_video(_user(req), _body(req))
        jobs.set(json.dumps(job))  # hand the slow work to the queue worker
        return _json(video, 202)

    return safe(req, action)


@app.route(route="api/videos/{video_id}", methods=["GET"])
def get_video(req: func.HttpRequest) -> func.HttpResponse:
    return safe(req, lambda: _json(service().get_video(req.route_params["video_id"], _user(req))))


@app.route(route="api/videos/{video_id}", methods=["DELETE"])
def delete_video(req: func.HttpRequest) -> func.HttpResponse:
    def action():
        service().delete_video(_user(req), req.route_params["video_id"])
        return func.HttpResponse(status_code=204, headers=SECURITY_HEADERS)

    return safe(req, action)


@app.route(route="api/videos/{video_id}/comments", methods=["GET"])
def list_comments(req: func.HttpRequest) -> func.HttpResponse:
    return safe(req, lambda: _json(service().list_comments(req.route_params["video_id"], req.params.get("limit"))))


@app.route(route="api/videos/{video_id}/comments", methods=["POST"])
def add_comment(req: func.HttpRequest) -> func.HttpResponse:
    return safe(req, lambda: _json(
        service().add_comment(_user(req), req.route_params["video_id"], _body(req)), 201))


@app.route(route="api/videos/{video_id}/rating", methods=["PUT"])
def rate_video(req: func.HttpRequest) -> func.HttpResponse:
    return safe(req, lambda: _json(service().rate_video(_user(req), req.route_params["video_id"], _body(req))))


# ------------------------------------------------------------------ worker
@app.queue_trigger(arg_name="msg", queue_name="%JOBS_QUEUE%", connection="MEDIA_STORAGE_CONNECTION")
def process_video(msg: func.QueueMessage) -> None:
    # Exceptions propagate on purpose: the Functions runtime retries the message
    # (up to 5 times) and then moves it to the "-poison" queue for inspection.
    result = service().process_job(json.loads(msg.get_body().decode("utf-8")))
    log.info("job finished: %s (dequeue count %s)", result, msg.dequeue_count)


# --------------------------------------------------------------- static UI
@app.route(route="{*path}", methods=["GET"])
def static_files(req: func.HttpRequest) -> func.HttpResponse:
    rel = (req.route_params.get("path") or "").strip("/")
    if rel.startswith("api/"):
        return _json({"error": {"code": "not_found", "message": "Unknown API route."}}, 404)
    target = (STATIC_DIR / (rel or "index.html")).resolve()
    if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
        target = STATIC_DIR / "index.html"  # single-page app fallback
    ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    is_html = target.suffix == ".html"
    headers = {
        **SECURITY_HEADERS,
        "Cache-Control": "no-cache" if is_html else "public, max-age=3600",
    }
    if is_html:
        headers["Content-Security-Policy"] = CSP
    body = target.read_bytes()
    if is_html:
        body = body.replace(b"__APP_VERSION__", Settings.from_env().app_version.encode())
    return func.HttpResponse(body, status_code=200, mimetype=ctype, headers=headers)
