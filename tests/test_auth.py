import base64
import json

from vidshare.auth import get_user


def _principal(claims):
    return base64.b64encode(json.dumps({"auth_typ": "github", "claims": claims}).encode()).decode()


def test_easy_auth_headers_are_used_when_enabled():
    headers = {"X-MS-CLIENT-PRINCIPAL-ID": "42", "X-MS-CLIENT-PRINCIPAL-NAME": "alice", "X-MS-CLIENT-PRINCIPAL-IDP": "github"}
    user = get_user(headers, easy_auth_enabled=True)
    assert user.id == "github:42" and user.name == "alice" and user.provider == "github"


def test_principal_claims_fallback():
    claims = [
        {"typ": "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier", "val": "7"},
        {"typ": "urn:github:login", "val": "carol"},
    ]
    user = get_user({"x-ms-client-principal": _principal(claims), "x-ms-client-principal-idp": "github"},
                    easy_auth_enabled=True)
    assert user.id == "github:7" and user.name == "carol"


def test_spoofed_headers_ignored_when_easy_auth_disabled():
    headers = {"X-MS-CLIENT-PRINCIPAL-ID": "42", "X-MS-CLIENT-PRINCIPAL-NAME": "mallory"}
    assert get_user(headers, easy_auth_enabled=False) is None


def test_dev_header_only_when_allowed():
    assert get_user({"X-Dev-User": "9:dev"}, easy_auth_enabled=False) is None
    user = get_user({"X-Dev-User": "9:dev"}, easy_auth_enabled=False, allow_dev_auth=True)
    assert user.id == "dev:9"


def test_garbage_principal_is_anonymous():
    assert get_user({"x-ms-client-principal": "%%%"}, easy_auth_enabled=True) is None
