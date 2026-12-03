# Third-party components

| Component | Use | Licence |
|---|---|---|
| azure-functions (Python) | Functions programming model | MIT |
| azure-cosmos | Cosmos DB SDK | MIT |
| azure-storage-blob | Blob Storage SDK and SAS generation | MIT |
| requests | HTTP calls to Azure AI services | Apache-2.0 |
| pytest, pytest-cov, ruff | Development and CI tooling only (not deployed) | MIT |
| k6 (Grafana Labs) | Load-testing tool, run in CI only (not distributed) | AGPL-3.0 |
| Inter Display font (subset, ExtraBold) | Headings in the web UI; licence in `static/fonts/OFL.txt` | SIL OFL 1.1 |

The web front end uses no third-party JavaScript or CSS libraries; its only third-party asset is the Inter Display font.
The project's own code is released under the MIT licence (see `LICENSE`),
which is compatible with all of the permissive licences above.
