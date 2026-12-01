import pytest

from vidshare import validation as v
from vidshare.errors import ApiError


def test_clean_text_strips_and_removes_control_chars():
    assert v.clean_text("  hi\x00 there ", field="t", min_len=1, max_len=20) == "hi there"


@pytest.mark.parametrize("value", ["", "   ", None, 5])
def test_clean_text_rejects_empty_or_non_text(value):
    with pytest.raises(ApiError) as e:
        v.clean_text(value, field="title", min_len=1, max_len=10)
    assert e.value.status == 400


def test_clean_text_allows_missing_optional_field():
    assert v.clean_text(None, field="description", min_len=0, max_len=10) == ""


def test_clean_text_too_long():
    with pytest.raises(ApiError):
        v.clean_text("x" * 11, field="t", min_len=1, max_len=10)


def test_video_id_format():
    assert v.video_id("a" * 32) == "a" * 32
    for bad in ["../etc", "A" * 32, "a" * 31, None, 123]:
        with pytest.raises(ApiError):
            v.video_id(bad)


def test_content_type_whitelist():
    assert v.content_type("video/mp4") == "video/mp4"
    with pytest.raises(ApiError):
        v.content_type("application/x-msdownload")


@pytest.mark.parametrize("bad", [0, -1, "100", True, 11 * 1024 * 1024])
def test_size_bytes_limits(bad):
    with pytest.raises(ApiError):
        v.size_bytes(bad, 10 * 1024 * 1024)


@pytest.mark.parametrize("good,expected", [(1, 1), (5, 5)])
def test_stars_valid(good, expected):
    assert v.stars(good) == expected


@pytest.mark.parametrize("bad", [0, 6, 3.5, "4", True, None])
def test_stars_invalid(bad):
    with pytest.raises(ApiError):
        v.stars(bad)


def test_page_limit_clamps_and_parses():
    assert v.page_limit(None) == 12
    assert v.page_limit("5") == 5
    assert v.page_limit("999") == 24
    assert v.page_limit("0") == 1
    with pytest.raises(ApiError):
        v.page_limit("abc")


def test_duration():
    assert v.duration(None) is None
    assert v.duration(12.345) == 12.3
    with pytest.raises(ApiError):
        v.duration(9999)
