import datetime as dt

from vidshare.config import Settings
from vidshare.media import bucketed_expiry


def test_bucketed_expiry_is_stable_within_half_hour():
    a = bucketed_expiry(dt.datetime(2026, 12, 1, 10, 5, 7), 60)
    b = bucketed_expiry(dt.datetime(2026, 12, 1, 10, 29, 59), 60)
    assert a == b == dt.datetime(2026, 12, 1, 11, 30)


def test_settings_prefix_names():
    s = Settings.from_env({"APP_PREFIX": "stg-", "MAX_UPLOAD_MB": "50", "WEBSITE_AUTH_ENABLED": "True"})
    assert s.videos_container == "stg-videos" and s.jobs_queue == "stg-video-jobs"
    assert s.max_upload_bytes == 50 * 1024 * 1024 and s.easy_auth_enabled is True


def test_easy_auth_flag_from_either_setting():
    assert Settings.from_env({}).easy_auth_enabled is False
    assert Settings.from_env({"EASY_AUTH_ENABLED": "true"}).easy_auth_enabled is True
    assert Settings.from_env({"WEBSITE_AUTH_ENABLED": "False", "EASY_AUTH_ENABLED": "no"}).easy_auth_enabled is False
