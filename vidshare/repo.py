"""Data access (repository pattern) for videos, comments and ratings.

Cosmos DB for NoSQL stores the semi-structured metadata; the video files
themselves (unstructured data) live in Blob Storage (Week 4 lecture).

Partitioning choices:
* videos   -> partition key /id       (point reads by id are 1 RU)
* comments -> partition key /videoId  (all comments for a video in one partition)
* ratings  -> partition key /videoId  (one document per user per video)
"""

from __future__ import annotations

import copy
import threading
from typing import Any, Protocol

FEED_FIELDS = (
    "id",
    "title",
    "creatorName",
    "thumbName",
    "durationSec",
    "ratingSum",
    "ratingCount",
    "commentCount",
    "tags",
    "createdAt",
    "createdTs",
)


class Repo(Protocol):
    def create_video(self, doc: dict) -> dict: ...
    def get_video(self, video_id: str) -> dict | None: ...
    def update_video(self, video_id: str, fields: dict) -> dict: ...
    def increment_video(self, video_id: str, deltas: dict[str, int]) -> dict: ...
    def delete_video(self, video_id: str) -> None: ...
    def list_feed(self, limit: int, continuation: str | None) -> tuple[list[dict], str | None]: ...
    def add_comment(self, doc: dict) -> dict: ...
    def list_comments(self, video_id: str, limit: int) -> list[dict]: ...
    def get_rating(self, video_id: str, user_id: str) -> dict | None: ...
    def upsert_rating(self, doc: dict) -> dict: ...


class InMemoryRepo:
    """Used by the unit tests and for running the app with no cloud resources."""

    def __init__(self) -> None:
        self.videos: dict[str, dict] = {}
        self.comments: dict[str, list[dict]] = {}
        self.ratings: dict[str, dict] = {}
        self._lock = threading.Lock()

    def create_video(self, doc: dict) -> dict:
        with self._lock:
            if doc["id"] in self.videos:
                raise ValueError("duplicate id")
            self.videos[doc["id"]] = copy.deepcopy(doc)
            return copy.deepcopy(doc)

    def get_video(self, video_id: str) -> dict | None:
        doc = self.videos.get(video_id)
        return copy.deepcopy(doc) if doc else None

    def update_video(self, video_id: str, fields: dict) -> dict:
        with self._lock:
            self.videos[video_id].update(copy.deepcopy(fields))
            return copy.deepcopy(self.videos[video_id])

    def increment_video(self, video_id: str, deltas: dict[str, int]) -> dict:
        with self._lock:
            doc = self.videos[video_id]
            for key, delta in deltas.items():
                doc[key] = doc.get(key, 0) + delta
            return copy.deepcopy(doc)

    def delete_video(self, video_id: str) -> None:
        with self._lock:
            self.videos.pop(video_id, None)
            self.comments.pop(video_id, None)
            for key in [k for k in self.ratings if k.startswith(f"{video_id}:")]:
                self.ratings.pop(key)

    def list_feed(self, limit: int, continuation: str | None) -> tuple[list[dict], str | None]:
        ready = [v for v in self.videos.values() if v.get("status") == "ready"]
        ready.sort(key=lambda v: v.get("createdTs", 0), reverse=True)
        start = int(continuation or 0)
        page = ready[start : start + limit]
        nxt = str(start + limit) if start + limit < len(ready) else None
        return [{k: copy.deepcopy(v.get(k)) for k in FEED_FIELDS} for v in page], nxt

    def add_comment(self, doc: dict) -> dict:
        with self._lock:
            self.comments.setdefault(doc["videoId"], []).append(copy.deepcopy(doc))
            return copy.deepcopy(doc)

    def list_comments(self, video_id: str, limit: int) -> list[dict]:
        items = sorted(self.comments.get(video_id, []), key=lambda c: c["createdTs"], reverse=True)
        return copy.deepcopy(items[:limit])

    def get_rating(self, video_id: str, user_id: str) -> dict | None:
        doc = self.ratings.get(f"{video_id}:{user_id}")
        return copy.deepcopy(doc) if doc else None

    def upsert_rating(self, doc: dict) -> dict:
        with self._lock:
            self.ratings[doc["id"]] = copy.deepcopy(doc)
            return copy.deepcopy(doc)


class CosmosRepo:
    """Cosmos DB implementation. The SDK is imported lazily so that the unit
    tests and the rest of the package do not need it installed."""

    def __init__(self, endpoint: str, key: str, database: str, videos: str, comments: str, ratings: str):
        from azure.cosmos import CosmosClient  # noqa: PLC0415 (lazy import on purpose)

        # One client per process, reused across invocations (connection pooling).
        self._client = CosmosClient(endpoint, credential=key, consistency_level="Session")
        db = self._client.get_database_client(database)
        self._videos = db.get_container_client(videos)
        self._comments = db.get_container_client(comments)
        self._ratings = db.get_container_client(ratings)

    @staticmethod
    def _strip(doc: dict) -> dict:
        return {k: v for k, v in doc.items() if not k.startswith("_")}

    def create_video(self, doc: dict) -> dict:
        return self._strip(self._videos.create_item(doc))

    def get_video(self, video_id: str) -> dict | None:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError  # noqa: PLC0415

        try:
            return self._strip(self._videos.read_item(item=video_id, partition_key=video_id))
        except CosmosResourceNotFoundError:
            return None

    def update_video(self, video_id: str, fields: dict) -> dict:
        ops = [{"op": "set", "path": f"/{k}", "value": v} for k, v in fields.items()]
        return self._strip(self._videos.patch_item(item=video_id, partition_key=video_id, patch_operations=ops))

    def increment_video(self, video_id: str, deltas: dict[str, int]) -> dict:
        # Server-side atomic increments: no read-modify-write race between
        # concurrent function instances.
        ops = [{"op": "incr", "path": f"/{k}", "value": v} for k, v in deltas.items() if v]
        if not ops:
            return self.get_video(video_id) or {}
        return self._strip(self._videos.patch_item(item=video_id, partition_key=video_id, patch_operations=ops))

    def delete_video(self, video_id: str) -> None:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError  # noqa: PLC0415

        for container in (self._comments, self._ratings):
            for item in container.query_items(
                "SELECT c.id FROM c WHERE c.videoId = @v",
                parameters=[{"name": "@v", "value": video_id}],
                partition_key=video_id,
            ):
                container.delete_item(item=item["id"], partition_key=video_id)
        try:
            self._videos.delete_item(item=video_id, partition_key=video_id)
        except CosmosResourceNotFoundError:
            pass

    def list_feed(self, limit: int, continuation: str | None) -> tuple[list[dict], str | None]:
        fields = ", ".join(f"c.{f}" for f in FEED_FIELDS)
        query = f"SELECT {fields} FROM c WHERE c.status = 'ready' ORDER BY c.createdTs DESC"
        pager = self._videos.query_items(
            query, enable_cross_partition_query=True, max_item_count=limit
        ).by_page(continuation)
        page = next(pager, [])
        items = [dict(item) for item in page]
        return items[:limit], pager.continuation_token

    def add_comment(self, doc: dict) -> dict:
        return self._strip(self._comments.create_item(doc))

    def list_comments(self, video_id: str, limit: int) -> list[dict]:
        query = (
            "SELECT TOP @n c.id, c.videoId, c.userName, c.text, c.sentiment, c.createdAt, c.createdTs "
            "FROM c WHERE c.videoId = @v ORDER BY c.createdTs DESC"
        )
        params: list[dict[str, Any]] = [{"name": "@n", "value": limit}, {"name": "@v", "value": video_id}]
        return [dict(i) for i in self._comments.query_items(query, parameters=params, partition_key=video_id)]

    def get_rating(self, video_id: str, user_id: str) -> dict | None:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError  # noqa: PLC0415

        try:
            return self._strip(self._ratings.read_item(item=f"{video_id}:{user_id}", partition_key=video_id))
        except CosmosResourceNotFoundError:
            return None

    def upsert_rating(self, doc: dict) -> dict:
        return self._strip(self._ratings.upsert_item(doc))
