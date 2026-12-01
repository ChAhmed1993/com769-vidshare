"""Business logic for VidShare. No HTTP or Azure SDK code lives here.

Architecture (Web-Queue-Worker, Weeks 3-4):
  web   -> the HTTP functions call the methods below and return quickly;
  queue -> create_video() returns a job message that the HTTP adapter puts on
           an Azure Storage queue;
  worker-> process_job() runs later, in a queue-triggered function, and does
           the slow AI enrichment without making the user wait.
"""

from __future__ import annotations

import datetime as dt
import logging
import time
import uuid
from collections.abc import Callable

from . import validation as v
from .ai import AiClient
from .auth import User
from .cache import TTLCache
from .config import Settings
from .errors import ApiError, bad_request, forbidden, not_found, unauthorized
from .media import MediaStore
from .repo import Repo

log = logging.getLogger(__name__)

STATUS_PROCESSING = "processing"
STATUS_READY = "ready"
STATUS_BLOCKED = "blocked"


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat(timespec="seconds")


class VidShareService:
    def __init__(
        self,
        settings: Settings,
        repo: Repo,
        media: MediaStore,
        ai: AiClient,
        *,
        clock: Callable[[], float] = time.time,
        new_id: Callable[[], str] = lambda: uuid.uuid4().hex,
        feed_cache: TTLCache | None = None,
    ):
        self.s = settings
        self.repo = repo
        self.media = media
        self.ai = ai
        self.clock = clock
        self.new_id = new_id
        self.feed_cache = feed_cache or TTLCache(settings.feed_cache_seconds)

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _require_user(user: User | None) -> User:
        if user is None:
            raise unauthorized()
        return user

    def _thumb_url(self, doc: dict) -> str | None:
        name = doc.get("thumbName")
        return self.media.read_url(self.s.thumb_blob_container, name, self.s.read_sas_minutes) if name else None

    @staticmethod
    def _rating(doc: dict) -> tuple[float | None, int]:
        count = int(doc.get("ratingCount") or 0)
        total = int(doc.get("ratingSum") or 0)
        return (round(total / count, 1) if count else None), count

    def _card(self, doc: dict) -> dict:
        avg, count = self._rating(doc)
        return {
            "id": doc["id"],
            "title": doc.get("title"),
            "creatorName": doc.get("creatorName"),
            "thumbnailUrl": self._thumb_url(doc),
            "durationSec": doc.get("durationSec"),
            "averageRating": avg,
            "ratingCount": count,
            "commentCount": int(doc.get("commentCount") or 0),
            "tags": doc.get("tags") or [],
            "createdAt": doc.get("createdAt"),
        }

    def _get_ready_video(self, video_id: str) -> dict:
        doc = self.repo.get_video(v.video_id(video_id))
        if not doc or doc.get("status") != STATUS_READY:
            raise not_found("Video not found.")
        return doc

    # ------------------------------------------------------------------ reads
    def health(self) -> dict:
        return {
            "status": "ok",
            "environment": self.s.environment,
            "version": self.s.app_version,
            "time": _iso(self.clock()),
        }

    def list_videos(self, limit: object = None, continuation: str | None = None) -> dict:
        limit = v.page_limit(limit)
        key = (limit, continuation)
        cached = self.feed_cache.get(key)
        if cached is not None:
            return cached
        items, token = self.repo.list_feed(limit, continuation or None)
        result = {"items": [self._card(doc) for doc in items], "continuation": token}
        self.feed_cache.set(key, result)
        return result

    def get_video(self, video_id: str, user: User | None = None) -> dict:
        doc = self.repo.get_video(v.video_id(video_id))
        is_owner = bool(doc and user and doc.get("creatorId") == user.id)
        if not doc or (doc.get("status") != STATUS_READY and not is_owner):
            raise not_found("Video not found.")
        detail = self._card(doc)
        detail.update(
            {
                "description": doc.get("description", ""),
                "status": doc.get("status"),
                "caption": doc.get("caption"),
                "isOwner": is_owner,
                "videoUrl": self.media.read_url(self.s.video_blob_container, doc["blobName"], self.s.read_sas_minutes)
                if doc.get("status") == STATUS_READY or is_owner
                else None,
            }
        )
        if user:
            mine = self.repo.get_rating(doc["id"], user.id)
            detail["myRating"] = mine["stars"] if mine else None
        return detail

    def list_comments(self, video_id: str, limit: object = None) -> dict:
        doc = self._get_ready_video(video_id)
        items = self.repo.list_comments(doc["id"], v.page_limit(limit, default=20, maximum=50))
        return {
            "items": [
                {
                    "id": c["id"],
                    "userName": c.get("userName"),
                    "text": c.get("text"),
                    "sentiment": (c.get("sentiment") or {}).get("label"),
                    "createdAt": c.get("createdAt"),
                }
                for c in items
            ]
        }

    # ----------------------------------------------------------------- writes
    def request_upload(self, user: User | None, body: dict) -> dict:
        """Step 1 of an upload: hand the browser short-lived upload URLs (valet key)."""
        self._require_user(user)
        ctype = v.content_type(body.get("contentType"))
        v.size_bytes(body.get("sizeBytes"), self.s.max_upload_bytes)
        video_id = self.new_id()
        ext = v.ALLOWED_VIDEO_TYPES[ctype]
        minutes = self.s.upload_sas_minutes
        return {
            "videoId": video_id,
            "videoUploadUrl": self.media.upload_url(self.s.video_blob_container, f"{video_id}{ext}", ctype, minutes),
            "thumbnailUploadUrl": self.media.upload_url(self.s.thumb_blob_container, f"{video_id}.jpg", "image/jpeg", minutes),
            "expiresInMinutes": minutes,
            "maxBytes": self.s.max_upload_bytes,
        }

    def create_video(self, user: User | None, body: dict) -> tuple[dict, dict]:
        """Step 2: save the metadata once the browser has uploaded the file.

        Returns (public video view, queue message for the worker).
        """
        user = self._require_user(user)
        video_id = v.video_id(body.get("videoId"))
        ctype = v.content_type(body.get("contentType"))
        title = v.clean_text(body.get("title"), field="title", min_len=1, max_len=100)
        description = v.clean_text(body.get("description"), field="description", min_len=0, max_len=500)
        duration = v.duration(body.get("durationSec"))

        blob_name = f"{video_id}{v.ALLOWED_VIDEO_TYPES[ctype]}"
        size = self.media.size(self.s.video_blob_container, blob_name)
        if size is None:
            raise bad_request("Upload the video file before saving its details.", code="upload_missing")
        if size > self.s.max_upload_bytes:
            self.media.delete(self.s.video_blob_container, blob_name)
            raise bad_request("Video is too large.", code="too_large")
        if self.repo.get_video(video_id):
            raise ApiError(409, "conflict", "This video has already been saved.")

        thumb = f"{video_id}.jpg"
        has_thumb = self.media.size(self.s.thumb_blob_container, thumb) is not None
        now = self.clock()
        doc = {
            "id": video_id,
            "type": "video",
            "title": title,
            "description": description,
            "creatorId": user.id,
            "creatorName": user.name,
            "blobName": blob_name,
            "thumbName": thumb if has_thumb else None,
            "contentType": ctype,
            "sizeBytes": size,
            "durationSec": duration,
            "status": STATUS_PROCESSING,
            "tags": [],
            "caption": None,
            "ratingSum": 0,
            "ratingCount": 0,
            "commentCount": 0,
            "createdTs": now,
            "createdAt": _iso(now),
        }
        self.repo.create_video(doc)
        log.info("video created", extra={"videoId": video_id, "sizeBytes": size})
        return self._card(doc) | {"status": STATUS_PROCESSING}, {"videoId": video_id, "enqueuedTs": now}

    def delete_video(self, user: User | None, video_id: str) -> None:
        user = self._require_user(user)
        doc = self.repo.get_video(v.video_id(video_id))
        if not doc:
            raise not_found("Video not found.")
        if doc.get("creatorId") != user.id:
            raise forbidden("Only the creator can delete this video.")
        self.media.delete(self.s.video_blob_container, doc["blobName"])
        if doc.get("thumbName"):
            self.media.delete(self.s.thumb_blob_container, doc["thumbName"])
        self.repo.delete_video(doc["id"])
        self.feed_cache.clear()

    def add_comment(self, user: User | None, video_id: str, body: dict) -> dict:
        user = self._require_user(user)
        doc = self._get_ready_video(video_id)
        text = v.clean_text(body.get("text"), field="text", min_len=1, max_len=500)

        moderation = self.ai.moderate(text)
        if moderation and moderation["flagged"]:
            raise ApiError(422, "rejected_by_moderation",
                           "This comment was blocked by content moderation. Please rephrase it.")
        sentiment = self.ai.sentiment(text)
        now = self.clock()
        comment = {
            "id": self.new_id(),
            "videoId": doc["id"],
            "userId": user.id,
            "userName": user.name,
            "text": text,
            "sentiment": sentiment,
            "moderation": moderation,
            "createdTs": now,
            "createdAt": _iso(now),
        }
        self.repo.add_comment(comment)
        self.repo.increment_video(doc["id"], {"commentCount": 1})
        return {
            "id": comment["id"],
            "userName": user.name,
            "text": text,
            "sentiment": (sentiment or {}).get("label"),
            "createdAt": comment["createdAt"],
        }

    def rate_video(self, user: User | None, video_id: str, body: dict) -> dict:
        user = self._require_user(user)
        doc = self._get_ready_video(video_id)
        stars = v.stars(body.get("stars"))
        previous = self.repo.get_rating(doc["id"], user.id)
        self.repo.upsert_rating(
            {"id": f"{doc['id']}:{user.id}", "videoId": doc["id"], "userId": user.id,
             "stars": stars, "updatedAt": _iso(self.clock())}
        )
        deltas = {"ratingSum": stars - previous["stars"], "ratingCount": 0} if previous else {"ratingSum": stars, "ratingCount": 1}
        updated = self.repo.increment_video(doc["id"], deltas)
        avg, count = self._rating(updated)
        return {"averageRating": avg, "ratingCount": count, "myRating": stars}

    # ----------------------------------------------------------------- worker
    def process_job(self, message: dict) -> str:
        """Queue worker: enrich a new video with AI, then publish or block it.

        Idempotent: a message delivered twice does no harm, because a video that
        is no longer 'processing' is skipped.
        """
        started = self.clock()
        video_id = v.video_id(message.get("videoId"))
        doc = self.repo.get_video(video_id)
        if not doc:
            log.warning("job for missing video %s", video_id)
            return "missing"
        if doc.get("status") != STATUS_PROCESSING:
            return "skipped"

        fields: dict = {}
        vision = None
        if doc.get("thumbName"):
            vision = self.ai.describe_image(self._thumb_url(doc))
        if vision:
            fields["tags"] = vision["tags"]
            fields["caption"] = vision["caption"]

        moderation = self.ai.moderate(f"{doc.get('title', '')}\n{doc.get('description', '')}")
        fields["moderation"] = moderation
        fields["status"] = STATUS_BLOCKED if moderation and moderation["flagged"] else STATUS_READY
        fields["processedAt"] = _iso(self.clock())
        fields["processingMs"] = int((self.clock() - started) * 1000)
        if message.get("enqueuedTs"):
            fields["queueWaitMs"] = int((started - float(message["enqueuedTs"])) * 1000)
        self.repo.update_video(video_id, fields)
        self.feed_cache.clear()
        log.info("video processed", extra={"videoId": video_id, "status": fields["status"]})
        return fields["status"]
