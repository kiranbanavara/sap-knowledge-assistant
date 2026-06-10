# SAP Knowledge Assistant

> AI-powered documentation assistant for SAP environments.  
> Ask questions in plain language. Get grounded answers with source citations.  
> ChromaDB by default — swap to SAP HANA Vector in 2 lines of config.

**🚀 Live on SAP BTP:** https://sap-knowledge-assistant-optimistic-kob-bx.cfapps.us10-001.hana.ondemand.com

---

## Live deployment

This project runs in production on **SAP BTP**:

- **Runtime:** Cloud Foundry (us10 trial), Python buildpack, deployed with `cf push`
- **Vector store:** SAP HANA Cloud **Vector Engine** (free tier) — the same code path that runs ChromaDB locally, switched by one env var
- **Credentials:** HANA connection injected via a CF service binding (`VCAP_SERVICES`); LLM keys via app env
- **Auth:** `/chat` and `/ingest` require an `X-API-Key` header (`/health` and the UI shell stay open)
- **Knowledge base UI:** the ⚙️ icon in the app opens a panel to list, upload and delete documents — handy demo: ask a question the bot can't answer, upload the missing guide, ask again

> Note: the trial database auto-stops nightly, so the demo may be briefly unavailable until it is woken up (`scripts/wake_hana.sh`).

---

## The problem this solves

In most SAP-heavy organisations, 60–70% of IT support tickets are repetitive
"how do I do X in SAP" questions. The answers exist in process guides, training
documents, and configuration notes — but users can't find them fast enough.

This assistant puts that knowledge one question away.

**Before:** User can't post a goods receipt → raises a ticket → waits 4 hours  
**After:** User asks the assistant → gets step-by-step guidance in 8 seconds → ticket never raised

---

## Architecture

```
Documents (PDF, DOCX, HTML, Markdown)
  └─→ Loader + Chunker + Metadata tagger
        └─→ Manifest (SHA-256 per file — detects changes, no stale chunks)
              └─→ ChromaDB  ←──── swap to SAP HANA Vector in .env
                    └─→ Retriever (similarity + metadata filter)
                          └─→ Claude Sonnet (grounded, cite sources)
                                └─→ FastAPI  →  Chat UI / Teams / Slack
```

---

## Quick start

```bash
# 1. Clone and install
git clone https://github.com/kiranbanavara/sap-knowledge-assistant
cd sap-knowledge-assistant
pip install -e ".[chroma]"      # local ChromaDB backend

# 2. Configure
cp .env.example .env
# Edit .env — add ANTHROPIC_API_KEY and OPENAI_API_KEY

# 3. Ingest your SAP documents (idempotent — re-run any time)
python scripts/ingest.py sync ./data/sample_docs

# 4. Start the API
uvicorn src.api.main:app --reload

# 5. Ask a question
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "How do I create a purchase requisition?"}'
```

---

## API

When the `API_KEY` env var is set (as on the BTP deployment), `/chat`, `/ingest`
and `/documents` require the `X-API-Key: <key>` header. Locally it defaults to
unset, so everything below works without the header.

### `POST /chat`

```json
{
  "question": "How do I post a goods receipt for a partial delivery?",
  "process_area": "procure-to-pay",   // optional filter
  "language": "en",                   // optional filter: "en" | "de"
  "stream": false
}
```

Response:
```json
{
  "answer": "To post a goods receipt for a partial delivery...",
  "sources": [
    {"source": "goods_receipt_guide.pdf", "page": 3, "score": 0.87}
  ],
  "tokens_used": 842
}
```

### `POST /ingest`

Upload a document (PDF, DOCX, HTML, TXT, MD) to the knowledge base.

```bash
curl -X POST http://localhost:8000/ingest \
  -F "file=@./docs/procurement_guide.pdf" \
  -F "process_area=procure-to-pay"
```

### `GET /health`

```json
{"status": "ok", "vector_store": "chroma", "chunks_indexed": 247}
```

---

## Keeping embeddings in sync with source files

Re-ingesting a changed document is a classic source of retrieval bugs:
the old chunks and new chunks coexist in the vector store, and the
retriever returns whichever scores higher — sometimes the stale one.

The `sync` command solves this with a **document manifest** — a small
`data/manifest.json` that records each file's SHA-256. On every run it
hashes the source folder, diffs against the manifest, and applies
exactly the right operation per file:

| Status on disk | Action in ChromaDB | Manifest update |
|---|---|---|
| **New file** | Embed and store | Add entry |
| **Hash changed** | Delete old chunks (filter by `source=`), re-embed | Update hash |
| **File removed** | Delete old chunks | Remove entry |
| **Unchanged** | Skip | No-op |

```bash
python scripts/ingest.py sync ./data/sample_docs          # first run: everything "new"
python scripts/ingest.py sync ./data/sample_docs          # second run: "unchanged", 0 work
# edit a document, save it
python scripts/ingest.py sync ./data/sample_docs          # "changed": old chunks dropped, re-embedded
```

Manifest shape:

```json
{
  "version": 1,
  "updated_at": "2026-04-17T19:22:32Z",
  "files": {
    "goods_receipt_guide.md": {
      "hash": "20c00cb4...",
      "ingested_at": "2026-04-17T19:22:32Z",
      "chunk_count": 9,
      "process_area": "procure-to-pay"
    }
  }
}
```

The manifest is saved atomically after **every file** — an interrupted
sync leaves the vector store and manifest consistent with each other,
never drifted apart. Commit `data/manifest.json` to git for an audit
trail of what was ingested and when; `data/chroma_db/` stays local
(already in `.gitignore`).

---

## Switching to SAP HANA Vector

For SAP BTP production deployments, switch the vector store in two steps:

```bash
# 1. Install HANA dependencies
pip install ".[hana]"

# 2. Update .env
VECTOR_STORE=hana
HANA_HOST=your-instance.hanacloud.ondemand.com
HANA_USER=DBADMIN
HANA_PASSWORD=your_password
```

No code changes needed. The abstraction layer handles the rest.

### Deploying to SAP BTP Cloud Foundry

The repo ships with everything the deployed instance uses: `manifest.yml`,
`Procfile`, `runtime.txt`, `requirements.txt` (slim `[hana]` install, no
chromadb) and `.cfignore`. The short version:

```bash
# one-time: HANA credentials as a service binding, LLM keys as env vars
cf create-user-provided-service sap-kb-hana-creds \
  -p '{"host": "<hana-host>", "port": "443", "user": "<user>", "password": "<password>"}'

cf push
cf set-env sap-knowledge-assistant ANTHROPIC_API_KEY "<key>"
cf set-env sap-knowledge-assistant OPENAI_API_KEY "<key>"
cf set-env sap-knowledge-assistant API_KEY "<choose-a-key>"   # locks /chat and /ingest
cf restart sap-knowledge-assistant
```

A GitHub Actions workflow (`.github/workflows/deploy-btp.yml`) runs the test
suite and `cf push` on every push to `main` once `CF_USERNAME`/`CF_PASSWORD`
secrets are configured.

---

## Supported document types

| Format | Notes |
|--------|-------|
| PDF | Page-level chunking, page numbers in citations |
| DOCX / DOC | Full document ingestion |
| HTML | Navigation/header/footer stripped automatically |
| Markdown / TXT | Direct ingestion |
| Confluence | Via HTML export (API connector — roadmap) |
| SharePoint | Via HTML/PDF export (Graph API connector — roadmap) |

---

## Language support

German and English are detected automatically at ingestion time.
Filter by language at query time for more precise retrieval:

```json
{"question": "Wie erstelle ich eine Bestellung?", "language": "de"}
```

---

## Deployment options

| Option | Use case |
|--------|----------|
| Local (default) | Demo, development |
| Docker Compose | Self-hosted, on-premise |
| **SAP BTP Cloud Foundry** | **Production, with HANA Vector — this is how the live instance runs** |
| Azure / AWS | If SAP BTP is not available |

---

## Roadmap

- [x] Document freshness tracking (re-ingest on update) — SHA-256 manifest, `sync` command
- [ ] Confluence and SharePoint API connectors
- [ ] MS Teams bot integration
- [ ] Answer quality rating (thumbs up/down per response)
- [ ] Analytics dashboard — most common questions, unanswered queries

---

## About

Built by [Kiran] as part of a portfolio of SAP × AI solutions.  
20 years in SAP (development, architecture, enterprise architecture) — now building the AI layer on top.

→ [LinkedIn](#) · [Other projects](#)

---

## Licence

MIT
