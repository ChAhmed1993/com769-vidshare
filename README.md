# VidShare – scalable short-video sharing on Azure

COM769 Scalable Advanced Software Solutions – Coursework 2 · Chaudhary Ahmed Ehsan Tatla (B01055675)

VidShare is a cloud-native web app for sharing short videos. Signed-in users upload clips;
everyone can watch, rate and comment. Uploads are checked and tagged automatically by Azure AI.

## Architecture (Web-Queue-Worker)

```
Browser ──HTTPS──► Azure Functions (Flex Consumption, Python)            Azure AI services
  │  ▲              ├─ static web UI   (GET /)                         ├─ Language: comment sentiment
  │  │              ├─ REST API        (/api/...)  ── Easy Auth (GitHub sign-in)
  │  │              └─ queue worker    (video-jobs) ──────────────────► ├─ Vision: thumbnail tags/caption
  │  │                     │        ▲                                  └─ Content Safety: moderation
  │  │                     ▼        │
  │  │              Cosmos DB (NoSQL, free tier)   Storage queue
  │  │              videos /id · comments /videoId · ratings /videoId
  │  └── SAS URLs ── Blob Storage (private containers: videos, thumbnails)
  └────── direct upload/download with short-lived SAS (valet key pattern)
Application Insights: logs, metrics and traces for every function
GitHub Actions: tests ─► staging ─► k6 smoke test ─► production; nightly tests; manual load tests
```

| Need | Choice | Why (alternatives considered) |
|---|---|---|
| Compute | Azure Functions, Flex Consumption | Event-driven and bursty traffic; scales out per request and to zero; pay per use (W9 "Is Kubernetes the right tool?"). AKS rejected: always-on nodes cost money and add ops work. App Service F1 rejected: no scale-out. |
| Web hosting | Served by the Function App | Static Web Apps was blocked by the subscription's region policy (RequestDisallowedByAzure). |
| Metadata | Cosmos DB for NoSQL | Semi-structured documents, flexible schema, partitioned scale-out (W4). Azure SQL considered: fixed schema, harder to scale writes horizontally. |
| Media | Blob Storage + SAS | Unstructured data; valet-key uploads keep large files off the API (W6). |
| Background work | Storage queue + queue-triggered function | Web-Queue-Worker (W3–4): uploads return fast; AI runs asynchronously with retries and a poison queue. |
| Identity | App Service built-in auth with GitHub | No passwords stored; works without Entra app-registration rights. |
| CI/CD | GitHub Actions + OIDC managed identity | No stored secrets; staging → production promotion (W5). Azure DevOps needed a parallelism grant. |

## Repository layout

```
function_app.py        HTTP routes, queue trigger and static files (thin adapter)
vidshare/              business logic (service.py) and adapters: repo, media, ai, auth, cache
static/                web UI (HTML, CSS, JavaScript – no build step)
tests/                 pytest unit tests (run on every push and nightly)
loadtest/              k6 smoke, average-load, spike and breakpoint tests
infra/                 setup.sh (Cosmos, storage, AI, settings, OIDC) and easyauth.sh
.github/workflows/     ci-cd.yml, nightly.yml, loadtest.yml
tools/devserver.py     run the whole app locally with in-memory fakes
```

## Run locally

```
pip install -r requirements-dev.txt
pytest                       # unit tests
python tools/devserver.py    # http://localhost:8000, fake sign-in and fake AI
```

## Deploy

1. Create the resource group, storage account, Cosmos DB (free tier) and two Flex Consumption
   Function Apps (`vidshare-5675-stg`, `vidshare-5675-prod`) in an allowed region.
2. `GH_REPO=<user>/com769-vidshare bash infra/setup.sh` in Azure Cloud Shell, then add the printed
   values as GitHub Actions **variables** and create the `staging` and `production` environments.
3. Create one GitHub OAuth App per environment and run `infra/easyauth.sh` for each Function App.
4. Push to `main`: the pipeline tests, deploys to staging, smoke-tests it, then deploys to production.

## Service level objectives

* Feed and video API: 95th percentile latency under 500 ms; error rate under 1 %.
* Checked by k6 thresholds in every pipeline run (smoke) and in manual load tests.

## Course materials used

The design choices follow the COM769 lectures and practicals (Ulster University, Blackboard):

| Material | Used for |
|---|---|
| W2 Virtualisation, Containerisation and Serverless Execution | Choosing serverless Azure Functions |
| W2 Hosted Web Endpoints | REST API design (Fielding) and the static web front end |
| W3–W4 Cloud Design Patterns and Architecture I and II | Web-Queue-Worker, queue-based load levelling, caching |
| W3 Hosted Relational Databases; W4 Hosted Document Databases | Choosing Cosmos DB over Azure SQL; partition keys |
| W5 Open-source Licences and Copyright | The MIT licence and the third-party notices |
| W5 Source Control and CI-CD; Week 5 practical | The CI/CD pipeline with a staging step |
| W6 Hosted Storage; Practical Lab 06 | Blob Storage, Storage queues and SAS links |
| W9 Orchestration and Kubernetes | Comparing AKS with serverless compute |
| W10 Resources Monitoring and Load Testing | k6 load tests and Application Insights monitoring |
| Practical 1b Eligible Deployment Locations | Finding the regions the subscription policy allows (France Central) |

The Microsoft Learn, GitHub and k6 documentation pages cited on the references slide were also used.

## Acknowledgement of AI assistance

Other sources. The design and implementation were informed by COM769 lectures and practicals (referenced by week), relevant YouTube tutorials, and the documentation listed above.

Use of AI. Claude AI (Anthropic) assisted with understanding the assignment and rubric, planning, selected UI development, presentation talking points, PowerPoint design and alignment, video editing, and proofreading (grammar, spelling and punctuation). I independently wrote much of the application code and used course lectures, practicals and YouTube tutorials for additional learning. I was responsible for Azure and GitHub configuration, testing, evidence collection and final review. The same statement is included in the repository README.
