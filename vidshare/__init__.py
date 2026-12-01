"""VidShare: a scalable, cloud-native short-video sharing service on Azure.

The package is split so that the business logic (``service``) does not depend on
Azure SDKs directly. Azure-specific adapters (Cosmos DB, Blob Storage, Azure AI
services) implement small interfaces, which lets the unit tests run with
in-memory fakes and keeps the code easy to reason about.
"""

__version__ = "1.0.0"
