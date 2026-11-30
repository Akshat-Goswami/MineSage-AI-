# Phase 2 document intelligence

## Scope and truthful status

This is a development foundation for document intake and evidence retrieval. It does not perform mining-plan scrutiny, issue compliance conclusions, or provide verified legal advice. The regulatory tables start empty. No IBM circulars or other legal text are bundled or fabricated.

## Start the stack

Copy `.env.example` to `.env`, replace the `SECRET_KEY` and development database password, then run:

```powershell
docker compose up --build
```

The API applies Alembic migrations before startup. `worker` runs the Celery document task process against the shared Redis broker and PostgreSQL database. The API and worker mount the named `documents_data` volume at `/data/documents`. Do not use `docker compose down -v` unless you intend to delete the development database, Redis data, and stored upload originals.

## Upload, extraction, indexing

Project owners and technical reviewers can upload to a project in their own organization; administrators may operate in their own organization. Upload supports PDF and DOCX, checks extension, declared media type, signature/ZIP structure and configured size, assigns a random opaque storage key, calculates SHA-256, and stores the caller filename only as metadata. Project and document IDs are always looked up with organization scope. Originals are immutable: each upload to an existing document creates the next numbered `DocumentVersion` and a separate file object.

An upload returns HTTP 202, creates a queued job, then publishes `documents.process` to Celery. The worker verifies SHA-256, extracts PDF pages with PyMuPDF and DOCX paragraphs/tables with python-docx, records elements and page metadata, chunks with section/page/source-element references, and generates 384-dimensional vectors. Database row locking and Celery delivery IDs prevent independent duplicate deliveries from claiming a running job; late acknowledgement and delivery-ID resume protect work interrupted during embedding. A single development beat scheduler republishes old queued jobs in case the API stopped after its database commit but before sending the Redis message. Page/chunk persistence commits before provider calls, so text remains available when embeddings fail. Retryable jobs are bounded to two automatic retries; a permitted owner/reviewer/admin may manually retry failed or explicitly partial versions. Error responses expose stable codes, not exception strings or filesystem paths.

DOCX has no stable page layout in this implementation; its extracted content is assigned logical page 1. DOCX heading levels are retained in extracted elements and chunks carry a heading path. PDF coordinates are retained at the element level; table extraction is best-effort. Chunk size and overlap are configured by `CHUNK_SIZE` and `CHUNK_OVERLAP`. A table is kept together as one chunk even if it exceeds the target size. OCR is opt-in (`OCR_ENABLED=true`) and uses Tesseract (`TESSERACT_CMD`); Docker installs the Tesseract executable. Pages with little native text are marked as requiring OCR, and OCR-derived pages retain mean word confidence and OCR sample count. When OCR is off those versions remain `partially_processed`; empty OCR output or mean confidence below 50 also remains partial. Confidence is a signal, not validation. The OCR adapter boundary is exercised with a fixture in tests, but real Tesseract runtime accuracy is unverified. OCR has not been verified against representative scans in this environment.

Local embeddings use a deterministic 384-dimensional feature hash (`EMBEDDING_PROVIDER=local_hash`). This is an offline retrieval fallback, not a semantic language model. Set `EMBEDDING_PROVIDER=openai_compatible`, `EMBEDDING_MODEL`, `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, and matching `EMBEDDING_DIMENSIONS=384` to use a compatible embedding service. Provider requests batch 64 passages. Provider failures are retried by the worker; already extracted chunks can still be found lexically. Changing model identifiers does not automatically regenerate old vectors; old vectors are filtered by their model name and an explicit reindex operation is still outstanding.

PostgreSQL retrieval uses a GIN-backed `simple` full-text index plus pgvector cosine ranking, fused by reciprocal rank; provider-unavailable/partial records can still contribute lexical results. Search can be restricted to a document or version. The SQLite endpoint test fallback combines token overlap and vector scores only to exercise API wiring. It is not PostgreSQL behavior verification. Search returns source filename, document/version/chunk IDs, page range, heading path, extraction method, hash and a rank score. All filtering includes organization and project IDs.

## Regulatory source review

Administrators can create a source and version with the official source URL and manually transcribed provisions. New versions are `unverified` and `pending`, and are excluded from retrieval. An administrator approval action records an approval row and makes a version eligible for the separate `/regulatory/provisions/search` endpoint. Before approval, the administrator must independently compare the supplied title, issuer, URL, version, dates, page/section references and all provision text to the authentic official publication. Source identity fields are immutable; add another version to the same source with `source_id`, and link `supersedes_version_id` when applicable. A verified, approved successor suppresses its predecessor from retrieval.

The current intake API stores source URLs and provision metadata but does not upload/store the original regulatory source file or verify the URL/content cryptographically. There is no background web scraping. This workflow is a gated foundation only; do not interpret its admin flag as legal validation. No regulatory content is loaded in a clean database.

## Security and operating limits

- Originals are stored outside the public frontend tree; only authorized API routes stream them.
- Filenames do not become paths; storage keys are generated independently. SHA-256 is checked again in the worker.
- DOCX archives are checked for size, member count and compression ratio. Encrypted PDFs are rejected by extraction; there is no password bypass.
- Uploaded content is untrusted evidence. There is no model/agent in Phase 2, so the application does not execute document text. There is no antivirus scanner yet; a scanner interface/integration remains an operational requirement before accepting untrusted external uploads at production scale. Do not label files malware-free.
- Disk storage is a single shared local volume, not cloud/S3 object storage. Back it up with the database; deleting project rows can orphan local file bytes. Automated garbage collection and S3-compatible storage remain outstanding.
- OCR is optional and provider credentials are never returned through API responses. Worker logs should be treated as operationally sensitive; provider exception details are not stored in the job row.

## API summary

See [API_DOCUMENTATION.md](API_DOCUMENTATION.md) for paths and roles. Use the OpenAPI UI at `http://localhost:8000/docs`. For setup and test status, see [README.md](../README.md) and [PROJECT_STATUS.md](../PROJECT_STATUS.md).
