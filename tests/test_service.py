import pytest
from conftest import upload_and_create

from vidshare.cache import TTLCache
from vidshare.errors import ApiError


def test_health(svc):
    h = svc.health()
    assert h["status"] == "ok" and h["environment"] == "test"


def test_upload_requires_login(svc):
    with pytest.raises(ApiError) as e:
        svc.request_upload(None, {"contentType": "video/mp4", "sizeBytes": 10})
    assert e.value.status == 401


def test_upload_url_is_scoped_to_new_blob(svc, alice):
    up = svc.request_upload(alice, {"contentType": "video/webm", "sizeBytes": 10})
    assert up["videoUploadUrl"].endswith(f"t-videos/{up['videoId']}.webm?sp=cw&ttl=15")
    assert f"t-thumbnails/{up['videoId']}.jpg" in up["thumbnailUploadUrl"]


def test_create_video_requires_uploaded_file(svc, alice):
    up = svc.request_upload(alice, {"contentType": "video/mp4", "sizeBytes": 10})
    with pytest.raises(ApiError) as e:
        svc.create_video(alice, {"videoId": up["videoId"], "contentType": "video/mp4", "title": "x"})
    assert e.value.code == "upload_missing"


def test_create_video_rejects_oversized_blob_and_deletes_it(svc, alice):
    up = svc.request_upload(alice, {"contentType": "video/mp4", "sizeBytes": 10})
    key = (svc.s.video_blob_container, f"{up['videoId']}.mp4")
    svc.media.blobs[key] = 50 * 1024 * 1024  # client lied about the size
    with pytest.raises(ApiError) as e:
        svc.create_video(alice, {"videoId": up["videoId"], "contentType": "video/mp4", "title": "x"})
    assert e.value.code == "too_large" and key not in svc.media.blobs


def test_new_video_is_hidden_until_processed(svc, alice, bob):
    vid, video, job = upload_and_create(svc, alice)
    assert video["status"] == "processing" and job["videoId"] == vid
    assert svc.list_videos()["items"] == []
    with pytest.raises(ApiError):
        svc.get_video(vid, bob)          # others cannot see it yet
    assert svc.get_video(vid, alice)["isOwner"] is True  # the creator can


def test_worker_enriches_and_publishes(svc, alice):
    vid, _, job = upload_and_create(svc, alice)
    assert svc.process_job(job) == "ready"
    detail = svc.get_video(vid)
    assert detail["tags"] == ["outdoor", "person"]
    assert detail["caption"] == "a person walking outside"
    assert detail["videoUrl"].startswith("https://fake.blob/t-videos/")
    feed = svc.list_videos()
    assert [c["id"] for c in feed["items"]] == [vid]


def test_worker_is_idempotent(svc, alice):
    _, _, job = upload_and_create(svc, alice)
    assert svc.process_job(job) == "ready"
    assert svc.process_job(job) == "skipped"


def test_worker_blocks_harmful_title(svc, alice):
    vid, _, job = upload_and_create(svc, alice, title="something hateful")
    assert svc.process_job(job) == "blocked"
    assert svc.list_videos()["items"] == []


def test_worker_without_thumbnail_still_publishes(svc, alice):
    vid, _, job = upload_and_create(svc, alice, thumb=False)
    assert svc.process_job(job) == "ready"
    assert svc.get_video(vid)["thumbnailUrl"] is None


def test_comments_get_sentiment_and_count(svc, alice, bob):
    vid, _, job = upload_and_create(svc, alice)
    svc.process_job(job)
    c = svc.add_comment(bob, vid, {"text": "I love this!"})
    assert c["sentiment"] == "positive"
    assert svc.list_comments(vid)["items"][0]["text"] == "I love this!"
    assert svc.get_video(vid)["commentCount"] == 1


def test_moderation_blocks_comment(svc, alice, bob):
    vid, _, job = upload_and_create(svc, alice)
    svc.process_job(job)
    with pytest.raises(ApiError) as e:
        svc.add_comment(bob, vid, {"text": "a hateful message"})
    assert e.value.status == 422
    assert svc.list_comments(vid)["items"] == []


def test_rating_average_and_change_of_mind(svc, alice, bob):
    vid, _, job = upload_and_create(svc, alice)
    svc.process_job(job)
    assert svc.rate_video(alice, vid, {"stars": 4})["averageRating"] == 4.0
    r = svc.rate_video(bob, vid, {"stars": 2})
    assert r["averageRating"] == 3.0 and r["ratingCount"] == 2
    r = svc.rate_video(bob, vid, {"stars": 5})          # bob changes his rating
    assert r["averageRating"] == 4.5 and r["ratingCount"] == 2
    assert svc.get_video(vid, bob)["myRating"] == 5


def test_only_creator_can_delete(svc, alice, bob):
    vid, _, job = upload_and_create(svc, alice)
    svc.process_job(job)
    with pytest.raises(ApiError) as e:
        svc.delete_video(bob, vid)
    assert e.value.status == 403
    svc.delete_video(alice, vid)
    assert svc.list_videos()["items"] == []
    assert not any(k[1].startswith(vid) for k in svc.media.blobs)


def test_feed_pagination(svc, alice):
    for i in range(5):
        svc.clock.t += 1
        _, _, job = upload_and_create(svc, alice, title=f"clip {i}")
        svc.process_job(job)
    page1 = svc.list_videos(limit="2")
    assert [c["title"] for c in page1["items"]] == ["clip 4", "clip 3"]
    page2 = svc.list_videos(limit="2", continuation=page1["continuation"])
    assert [c["title"] for c in page2["items"]] == ["clip 2", "clip 1"]


def test_feed_cache_aside(svc, alice):
    svc.feed_cache = TTLCache(60, clock=lambda: 0)
    first = svc.list_videos()
    _, _, job = upload_and_create(svc, alice)
    svc.repo.update_video(job["videoId"], {"status": "ready"})   # bypasses cache invalidation
    assert svc.list_videos() == first                              # served from cache
    assert svc.feed_cache.hits == 1


def test_comment_on_unknown_video_is_404(svc, bob):
    with pytest.raises(ApiError) as e:
        svc.add_comment(bob, "f" * 32, {"text": "hello"})
    assert e.value.status == 404
