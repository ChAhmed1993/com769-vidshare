"""Video and thumbnail storage in Azure Blob Storage, using the Valet Key pattern.

Browsers upload and download media *directly* to/from Blob Storage with
short-lived Shared Access Signature (SAS) URLs. The video bytes never pass
through our Functions, so the API stays small and fast however large the
videos are, and the containers stay private (no anonymous access).
"""

from __future__ import annotations

import datetime as dt
from typing import Protocol


class MediaStore(Protocol):
    def upload_url(self, container: str, blob: str, content_type: str, minutes: int) -> str: ...
    def read_url(self, container: str, blob: str, minutes: int) -> str: ...
    def size(self, container: str, blob: str) -> int | None: ...
    def delete(self, container: str, blob: str) -> None: ...


def bucketed_expiry(now: dt.datetime, minutes: int) -> dt.datetime:
    """Round a read-SAS expiry up to the next 30-minute boundary.

    Every request inside the same half hour then gets an identical URL, so the
    browser (and any CDN) can cache thumbnails instead of re-downloading them.
    """
    end = now + dt.timedelta(minutes=minutes)
    extra = (30 - end.minute % 30) % 30
    return (end + dt.timedelta(minutes=extra)).replace(second=0, microsecond=0)


class FakeMediaStore:
    """In-memory stand-in used by the unit tests."""

    def __init__(self) -> None:
        self.blobs: dict[tuple[str, str], int] = {}

    def upload_url(self, container: str, blob: str, content_type: str, minutes: int) -> str:
        return f"https://fake.blob/{container}/{blob}?sp=cw&ttl={minutes}"

    def read_url(self, container: str, blob: str, minutes: int) -> str:
        return f"https://fake.blob/{container}/{blob}?sp=r"

    def size(self, container: str, blob: str) -> int | None:
        return self.blobs.get((container, blob))

    def delete(self, container: str, blob: str) -> None:
        self.blobs.pop((container, blob), None)


class BlobMediaStore:
    def __init__(self, connection_string: str):
        from azure.storage.blob import BlobServiceClient  # noqa: PLC0415 (lazy import)

        self._service = BlobServiceClient.from_connection_string(connection_string)
        self._account = self._service.account_name
        self._key = self._service.credential.account_key

    def _sas(self, container: str, blob: str, permission, expiry: dt.datetime, **kwargs) -> str:
        from azure.storage.blob import generate_blob_sas  # noqa: PLC0415

        token = generate_blob_sas(
            account_name=self._account,
            container_name=container,
            blob_name=blob,
            account_key=self._key,
            permission=permission,
            expiry=expiry,
            protocol="https",
            **kwargs,
        )
        return f"https://{self._account}.blob.core.windows.net/{container}/{blob}?{token}"

    def upload_url(self, container: str, blob: str, content_type: str, minutes: int) -> str:
        from azure.storage.blob import BlobSasPermissions  # noqa: PLC0415

        now = dt.datetime.now(dt.timezone.utc)
        # create+write only: the holder can upload this one blob, nothing else.
        return self._sas(container, blob, BlobSasPermissions(create=True, write=True),
                         now + dt.timedelta(minutes=minutes), start=now - dt.timedelta(minutes=5))

    def read_url(self, container: str, blob: str, minutes: int) -> str:
        from azure.storage.blob import BlobSasPermissions  # noqa: PLC0415

        now = dt.datetime.now(dt.timezone.utc)
        return self._sas(container, blob, BlobSasPermissions(read=True), bucketed_expiry(now, minutes))

    def size(self, container: str, blob: str) -> int | None:
        from azure.core.exceptions import ResourceNotFoundError  # noqa: PLC0415

        try:
            return self._service.get_blob_client(container, blob).get_blob_properties().size
        except ResourceNotFoundError:
            return None

    def delete(self, container: str, blob: str) -> None:
        from azure.core.exceptions import ResourceNotFoundError  # noqa: PLC0415

        try:
            self._service.get_blob_client(container, blob).delete_blob()
        except ResourceNotFoundError:
            pass
