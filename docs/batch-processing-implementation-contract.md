# SnapNote — Batch Processing Implementation Contract

| | |
|---|---|
| **Document status** | v1 implemented — synchronized with the backend implementation |
| **Audit date** | 2026-12-13 |
| **Companion document** | [`batch-processing-api-examples.md`](batch-processing-api-examples.md) |
| **Scope** | Backend only (`backend/`). The Android application is a separate project and was not available. |

## Legend

Every capability in this document carries one of these tags.

| Tag | Meaning |
|---|---|
| **EXISTING** | Verified by reading first-party source code (and, where stated, by executing it). |
| **PROPOSED** | Recommended new design. Does not exist in the repository. |
| **REQUIRED** | Necessary to satisfy the feature set. |
| **OPTIONAL** | Improvement that is not essential. |

Anything marked **PROPOSED** is not implemented. No proposed endpoint, file, function or setting exists yet.

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Project Scope and Audit Boundaries](#2-project-scope-and-audit-boundaries)
3. [Verified Repository and Git State](#3-verified-repository-and-git-state)
4. [Verified Existing Backend Architecture](#4-verified-existing-backend-architecture)
5. [Existing Single-Image API Workflow](#5-existing-single-image-api-workflow)
6. [Existing Processing Pipeline](#6-existing-processing-pipeline)
7. [Rectification and Edge Detection Analysis](#7-rectification-and-edge-detection-analysis)
8. [Gaps Between Existing and Required Behaviour](#8-gaps-between-existing-and-required-behaviour)
9. [Proposed Collection-Based Architecture](#9-proposed-collection-based-architecture)
10. [Domain Models and Data Relationships](#10-domain-models-and-data-relationships)
11. [Collection and Image State Machines](#11-collection-and-image-state-machines)
12. [Storage and Metadata Design](#12-storage-and-metadata-design)
13. [Complete Proposed API Contract](#13-complete-proposed-api-contract)
14. [Rectification Preview and Corner Coordinate Contract](#14-rectification-preview-and-corner-coordinate-contract)
15. [Processing Pipeline Refactoring Strategy](#15-processing-pipeline-refactoring-strategy)
16. [Batch Processing Orchestration](#16-batch-processing-orchestration)
17. [Error Handling and Recovery](#17-error-handling-and-recovery)
18. [Collection Results Retrieval](#18-collection-results-retrieval)
19. [PowerPoint Export Architecture](#19-powerpoint-export-architecture)
20. [Future Android Client Integration Requirements](#20-future-android-client-integration-requirements)
21. [Security and Performance](#21-security-and-performance)
22. [Testing and Acceptance Criteria](#22-testing-and-acceptance-criteria)
23. [File-by-File Implementation Impact](#23-file-by-file-implementation-impact)
24. [Dependencies and Infrastructure Changes](#24-dependencies-and-infrastructure-changes)
25. [Risks and Trade-offs](#25-risks-and-trade-offs)
26. [Unresolved Design Decisions](#26-unresolved-design-decisions)
27. [Phased Implementation Roadmap](#27-phased-implementation-roadmap)
28. [Final Engineering Recommendations](#28-final-engineering-recommendations)

---

## 1. Executive Summary

SnapNote's backend today processes **one image per request, end to end, in one synchronous call**. The new product flow needs many images per session, a human review step between edge detection and enhancement, and a single PowerPoint at the end. The existing code supports roughly half of the needed computer-vision work and none of the session, review or export-collection work.

### 1.1 Headline findings (all verified)

1. **The CV algorithms are reusable; the entry point is not.** `rectify_board()` in `backend/app/processing/geometry/rectify.py` runs detection and perspective warp as one inseparable call. Detection is inline (lines 312–329) and the candidate score computed by `_candidate_score()` is discarded. It must be split into `detect_board_corners()`, a hardened corner validator and a warp function. `rectify_board()` then becomes a thin composition of them. No algorithm is duplicated and existing behaviour is preserved.
2. **Manual-corner validation is too weak for interactive editing.** Executed probes (§7.4) show that a bow-tie (self-intersecting) quadrilateral, a concave quadrilateral and a 3 px-wide sliver are all **accepted** and silently warped. The validator reorders points with `order_points()` instead of rejecting a wrong order, and never checks convexity. A strict validator is **REQUIRED**.
3. **`run_pipeline()` can be reused unchanged in spirit.** A collection-level runner can call it once per approved image, passing the approved corners through `PipelineConfig.manual_corners`. Only three small, backward-compatible keyword additions are needed (§15). A second pipeline must **not** be built.
4. **Nothing is persisted before processing finishes.** The original is saved only in pipeline stage 6 (or in the failure handler). Review needs the original, a normalized review image and detection results stored at upload time.
5. **EXIF orientation affects the coordinate contract.** `decode_image()` applies `ImageOps.exif_transpose`, so all coordinates are in the *oriented* pixel space, while the stored original keeps its EXIF tag. Clients must edit corners on a server-generated, orientation-normalized review image — never on the raw original.
6. **No concurrency control exists.** There are no locks, no background-task mechanism and no worker limit. Single-image uploads run in AnyIO's default thread pool. A measured 12-megapixel image raises resident memory by ~290 MB during processing (§6.5). Batch processing needs a bounded worker pool.
7. **No database is needed.** The existing atomic filesystem storage can hold collection state if (a) per-image review records are the source of truth for membership, (b) a per-collection in-process lock serialises writes and (c) the deployment is constrained to a single Uvicorn worker process (§12.6).
8. **One new dependency is needed: `python-pptx`.** It is not installed and not in `requirements.txt`. It is MIT-licensed and builds on Pillow and lxml (§19.3). It was *not* installed during this audit.
9. **Existing single-image endpoints, JPEG export and PDF export remain valid** for collection images once processed, because the pipeline writes the same `metadata/{image_id}.json` and `processed/{image_id}/…` artifacts.
10. **The test baseline is healthy.** `pytest -q` was executed during this audit: **359 passed, 1 warning in 5.16 s** (Python 3.10.11).

### 1.2 Recommended architecture in one paragraph

Add a **collection layer** beside the existing single-image layer. A new router `/api/v1/collections` exposes create / upload / review / approve / delete / finalize / process / progress / results / PPTX. Upload stores the original and runs **analysis only** (decode → detect corners → build an EXIF-normalized review JPEG). Approval stores the user's four corners and performs **no** image transformation. Finalization locks review. A bounded in-process `ThreadPoolExecutor` then calls the existing `run_pipeline()` once per approved image with the approved corners, so rectification happens **exactly once**, inside the existing geometry stage. Collection and image state live in atomic JSON files under `storage/collections/`. The PPTX is built on demand with `python-pptx`, streamed from a temporary file, and cleaned up by a background task using the temp-file pattern already proven in `export_service.py`.

### 1.3 Key decisions at a glance

| # | Decision | Recommendation | Section |
|---|---|---|---|
| D1 | Upload style | Hybrid: create collection, then `POST /images` accepting 1–10 files per request | §9.2 |
| D2 | Where review state lives | Per-image review records are source of truth; manifest holds collection-level state | §12 |
| D3 | Coordinate space | `decoded_pixels` (EXIF-oriented), with optional `normalized` | §14 |
| D4 | Preview style | Original review image + corner coordinates **and** server-rendered rectified preview | §14.6 |
| D5 | Approval effect | Store corners only; warp once during batch processing | §15.3 |
| D6 | Orchestration | New collection runner calling existing `run_pipeline()` | §15.2 |
| D7 | Execution model | In-process bounded thread pool with persisted state and startup recovery | §16 |
| D8 | PPTX library | `python-pptx`, generated on demand, no persistent cache | §19 |
| D9 | PPTX partial export | Allowed when ≥ 1 image completed; always flagged; `require_complete=true` opt-in | §19.6 |
| D10 | Corner order | Strict `TL, TR, BR, BL`; server rejects instead of reordering | §14.3 |

---

## 2. Project Scope and Audit Boundaries

### 2.1 In scope

- First-party Python source under `backend/app/`.
- First-party tests under `backend/tests/`.
- `backend/requirements.txt`, `backend/.env.example`, `backend/.gitignore`, `backend/pytest.ini`.

### 2.2 Out of scope (by instruction)

- The Android application. Its source is not in this workspace and was **not** searched for, assumed or inspected. §20 is written purely from the proposed backend contract.
- Third-party code, virtual environments (`backend/.venv310/`), caches and build output.
- Jupyter notebooks (research material only; production code imports Python modules only).

### 2.3 Method

| Activity | Performed |
|---|---|
| Read source of API, pipeline, geometry, I/O, storage, schemas, core, validators, services | Yes |
| Read test inventory and the existing manual-corner test | Yes |
| Execute the full test suite (read-only; uses `tmp_path`) | Yes — 359 passed |
| Execute read-only probes against `rectify_board()` with synthetic arrays | Yes (§7.4) |
| Measure timing/memory of CV stages with a synthetic 12 MP image | Yes (§6.5) |
| Install packages, change dependencies, modify environment, modify source | **No** |
| Parallel sub-agents | **No** — see §28.3 |

### 2.4 Assumptions

- A1. The backend runs as **one Uvicorn process** (matches the documented command in `backend/README.md`). Multi-process deployment is called out as a risk (§25).
- A2. There is no user identity. There is no authentication today (§21.1).
- A3. Android is a native client on a trusted network path; browser CORS is irrelevant to it.
- A4. Python 3.10 is the verified interpreter (`Python 3.10.11` ran the suite).

---

## 3. Verified Repository and Git State

Commands were run read-only. No checkout, reset, merge, rebase, commit or push was performed.

| Item | Verified value |
|---|---|
| Working directory | `C:\Users\israv\OneDrive\Desktop\SnapNote-PBL\SnapNote` |
| Current branch | `integration/processing-review` |
| Target branch | `integration/processing-review` — **match** |
| Commit SHA | `361b5adbde028af8103f2746b4c880420e25f07a` |
| Latest commit message | `backend-integration` |
| Relationship to remote | `git status -sb` header: `integration/processing-review...origin/integration/processing-review` (no ahead/behind marker) |
| `docs/` directory before this task | Did not exist (created by this task) |

### 3.1 Working-tree status

All reported changes are **inside `backend/.venv310/`** — tracked virtual-environment metadata:

```text
 M backend/.venv310/Lib/site-packages/pillow-11.2.1.dist-info/{INSTALLER,WHEEL,top_level.txt}
 M backend/.venv310/Lib/site-packages/pydantic_core-2.50.5.dist-info/{INSTALLER,METADATA,RECORD,WHEEL,sboms/pydantic-core.cyclonedx.json}
?? backend/.venv310/Lib/site-packages/pydantic_core-2.50.5.dist-info/REQUESTED
```

`git status` filtered to exclude `backend/.venv310` reported **no modified or untracked first-party files**. All first-party work from earlier sessions (including `export_service.py`) is committed.

### 3.2 Repository hygiene finding

`backend/.venv310/` is **tracked by Git**: `backend/.gitignore` ignores `.venv/` but not `.venv310/`. Package files in a virtual environment should not be versioned. This is outside the scope of this task and was **not** changed. Recommended follow-up: add `.venv*/` to `.gitignore` and `git rm -r --cached backend/.venv310` in a separate, deliberate commit.

### 3.3 Baseline test run (executed)

```text
cd backend
C:\Users\israv\AppData\Local\Programs\Python\Python310\python.exe -m pytest -q --tb=short -p no:cacheprovider
359 passed, 1 warning in 5.16s
```

The single warning is a Starlette/AnyIO deprecation notice in `starlette/testclient.py`, unrelated to SnapNote code.

---

## 4. Verified Existing Backend Architecture

### 4.1 Layer map — EXISTING

```mermaid
flowchart TD
    Client["HTTP client"] --> Main["app/main.py<br/>FastAPI app, lifespan, exception handlers"]
    Main --> Router["app/api/v1/router.py<br/>/api/v1"]
    Router --> Health["endpoints/health.py<br/>GET /health"]
    Router --> Proc["endpoints/processing.py<br/>/processing/*"]
    Proc --> PSvc["services/processing_service.py"]
    Proc --> ESvc["services/export_service.py"]
    PSvc --> Orch["pipeline/orchestrator.py<br/>run_pipeline()"]
    PSvc --> Store["storage/local_storage.py"]
    ESvc --> PSvc
    Orch --> CV["processing/*<br/>io, geometry, enhancement,<br/>segmentation, compression"]
    Orch --> TL["pipeline/timeline.py"]
    Orch --> Res["pipeline/result.py"]
    Orch --> Cfg["pipeline/config.py"]
    Orch --> Store
    Store --> FS[("Local filesystem<br/>storage/")]
```

### 4.2 Files and responsibilities — EXISTING

| Layer | File | Verified responsibility |
|---|---|---|
| App | `backend/app/main.py` | Creates `FastAPI`, runs `initialize_storage()` in `lifespan`, mounts `api_router` at `settings.API_V1_PREFIX`, registers two exception handlers (`SnapNoteError`, `Exception`), defines `GET /`. |
| Router | `backend/app/api/v1/router.py` | Includes `health.router` and `processing.router` (prefix `/processing`). |
| Endpoints | `backend/app/api/v1/endpoints/health.py` | `GET /health` returning `HealthResponse`. |
| Endpoints | `backend/app/api/v1/endpoints/processing.py` | Upload, metadata, variants, export, delete. Every blocking call runs through `run_in_threadpool`. |
| Service | `backend/app/services/processing_service.py` | `build_pipeline_config`, `process_upload`, `get_image_metadata_response`, `get_original_image`, `get_processed_variant`, `delete_image`, `build_output_urls`. |
| Service | `backend/app/services/export_service.py` | `get_image_export` (compressed file passthrough), `generate_pdf_export` (Pillow PDF to a temp file, deleted by `BackgroundTask`). |
| Pipeline | `backend/app/pipeline/orchestrator.py` | `run_pipeline()`; 692 lines; six fixed stages with failure persistence. |
| Pipeline | `backend/app/pipeline/timeline.py` | `TimelineTracker`, `PipelineTimeline`, `PIPELINE_STAGES` (six fixed stages), UTC timestamps, `perf_counter_ns` durations. |
| Pipeline | `backend/app/pipeline/result.py` | Frozen dataclasses `OriginalImageMetadata`, `VariantArtifact`, `PipelineMetrics`, `PipelineResult`. |
| Pipeline | `backend/app/pipeline/config.py` | Frozen Pydantic `PipelineConfig` (`manual_corners`, `enable_segmentation`, `image_format`, `quality`, …). |
| CV | `backend/app/processing/geometry/rectify.py` | `order_points`, `rectify_board`, private detection/scoring/validation/warp helpers. |
| CV | `backend/app/processing/io/image_loader.py` | `decode_image()` → RGB `uint8`, EXIF transpose, format/animation/dimension checks. |
| CV | `backend/app/processing/io/image_encoder.py` | `encode_image()`, `encode_grayscale_png()`. |
| CV | `backend/app/processing/enhancement/enhance.py` | `enhance_image()` (CLAHE → bilateral → unsharp → saturation). |
| CV | `backend/app/processing/segmentation/segment.py` | `segment_and_clean()`, `apply_morphology()`. |
| CV | `backend/app/processing/compression/{jpeg,png,webp}.py` | `compress_jpeg/png/webp` → `CompressionResult`. |
| CV | `backend/app/processing/_validation.py` | `validate_rgb_image`, `validate_grayscale_mask`, `rgb_to_bgr`, `bgr_to_rgb`. |
| Storage | `backend/app/storage/local_storage.py` | Atomic writes, path-containment checks, originals/processed/metadata CRUD. |
| Schemas | `backend/app/schemas/processing.py` | `ImageUploadResponse`, `ImageMetadataResponse`, `PersistedImageMetadata`, `OutputUrlsSchema`, `ProcessingMetricsSchema`, timeline schemas, `ImageDeleteResponse`. |
| Core | `backend/app/core/{config,constants,exceptions,logging}.py` | `Settings`, format maps, `ALLOWED_VARIANTS`, `SnapNoteError(message, status_code)`. |
| Utils | `backend/app/utils/validators.py` | `validate_image_id` (`^[0-9a-f]{32}$`), `validate_upload_size`, `validate_image_dimensions`. |

### 4.3 Cross-cutting facts — EXISTING (verified)

| Fact | Evidence |
|---|---|
| Error envelope is `{"success": false, "error": {"message": "…"}}`; no `code` field. | `main.py` `snapnote_exception_handler`. |
| Only `SnapNoteError` and bare `Exception` have custom handlers. **There is no `RequestValidationError` handler**, so FastAPI's default `422 {"detail": [...]}` escapes the SnapNote envelope for schema errors (for example a missing `file` part). | `main.py`; no handler registered. |
| No authentication, no API key, no `Depends(...)` security. | grep of `app/` for `Depends`, `Security`, `APIKey` found nothing. |
| `ALLOWED_ORIGINS` is defined in `Settings` but **no CORS middleware is installed**. | grep of `app/` for `CORS` found nothing; `.env.example` has `ALLOWED_ORIGINS=*`. |
| No locks, no threading primitives, no `BackgroundTasks` in first-party code except the Starlette `BackgroundTask` used by the PDF export to delete a temp file. | grep for `Lock`, `threading`, `BackgroundTasks`. |
| IDs are `uuid.uuid4().hex` (32 lowercase hex). | `process_upload()`. |
| Status-code conventions: `400` invalid input, `404` not found, `413` too large, `415` unsupported format, `500` internal. | `validators.py`, `image_loader.py`, `processing_service.py`. |
| Output URLs are relative API paths built from `settings.API_V1_PREFIX`. | `build_output_urls()`. |
| `STORAGE_ROOT` default is the **relative** path `storage`, resolved against the process working directory. | `core/config.py`. |
| Starlette 0.46.2 `FileResponse` honours HTTP `Range` / `If-Range`. | `starlette/responses.py` lines 317, 355. |
| `requirements.txt` pins FastAPI 0.115.12, Pillow 11.2.1, numpy 2.2.6, opencv-python-headless 4.11.0.86, python-multipart 0.0.20; `pydantic` is **not pinned** directly (installed: 2.14.4). | `requirements.txt`, `pip list`. |

### 4.4 Settings — EXISTING

| Setting | Default | Used by |
|---|---|---|
| `API_V1_PREFIX` | `/api/v1` | `main.py`, `build_output_urls` |
| `STORAGE_ROOT` | `storage` | `local_storage` |
| `MAX_UPLOAD_SIZE_MB` | 10 | `validate_upload_size`, upload endpoint read cap |
| `MAX_IMAGE_WIDTH` / `MAX_IMAGE_HEIGHT` | 10000 / 10000 | `validate_image_dimensions` |
| `MAX_IMAGE_PIXELS` | 40 000 000 | `validate_image_dimensions` |
| `DEFAULT_OUTPUT_FORMAT` | `JPEG` | `build_pipeline_config` |
| `DEFAULT_COMPRESSION_QUALITY` | 90 | `build_pipeline_config` |
| `DEFAULT_ENABLE_SEGMENTATION` | `true` | `build_pipeline_config` |

---

## 5. Existing Single-Image API Workflow

### 5.1 Endpoint inventory — EXISTING

| Method | Path | Handler | Notes |
|---|---|---|---|
| GET | `/` | `main.root` | Liveness text. |
| GET | `/api/v1/health` | `health_check` | |
| POST | `/api/v1/processing/upload` | `upload_image` | Multipart: `file`, optional `manual_corners` (JSON string), `enable_segmentation`, `output_format`, `compression_quality`. Returns **201** with the full result. |
| GET | `/api/v1/processing/{image_id}` | `retrieve_image_metadata` | Persisted metadata, outputs, timeline, metrics. |
| GET | `/api/v1/processing/{image_id}/original` | `retrieve_original_image` | Needs `metadata/{id}.json`. |
| GET | `/api/v1/processing/{image_id}/rectified` | `retrieve_rectified_image` | PNG. |
| GET | `/api/v1/processing/{image_id}/enhanced` | `retrieve_enhanced_image` | PNG. |
| GET | `/api/v1/processing/{image_id}/segmented` | `retrieve_segmented_image` | Single-channel PNG; 404 when absent. |
| GET | `/api/v1/processing/{image_id}/compressed` | `retrieve_compressed_image` | JPEG by default. |
| GET | `/api/v1/processing/{image_id}/download/image` | `download_image` | Attachment; compressed file as stored. |
| GET | `/api/v1/processing/{image_id}/download/pdf` | `download_pdf` | Image-based single-page PDF from a temp file. |
| GET | `/api/v1/processing/{image_id}/{variant}` | `retrieve_unknown_variant` | Hidden from OpenAPI; delegates to the variant allowlist and returns 400 for unknown names. |
| DELETE | `/api/v1/processing/{image_id}` | `remove_image` | Deletes original, processed directory and metadata. |

Route-order note (**EXISTING**): `/download/image` and `/download/pdf` are declared **before** the `/{image_id}/{variant}` catch-all. A new `/api/v1/collections/...` router has a different first path segment and cannot collide with any of these.

### 5.2 Single-image sequence — EXISTING

```mermaid
sequenceDiagram
    participant C as Client
    participant E as processing.py upload_image
    participant S as processing_service.process_upload
    participant P as orchestrator.run_pipeline
    participant FS as local_storage
    C->>E: POST /processing/upload (multipart)
    E->>E: file.read(max_bytes + 1)
    E->>E: build_pipeline_config(...) (400 on bad options)
    E->>S: run_in_threadpool(process_upload)
    S->>S: image_id = uuid4().hex
    S->>P: run_pipeline(content, filename, image_id, config, metadata_saver)
    P->>P: decode → geometry → enhancement → segmentation → compression
    P->>FS: storage stage: original, rectified, enhanced, segmented?, compressed
    P->>FS: metadata/{image_id}.json
    P-->>S: PipelineResult
    S-->>C: 201 ImageUploadResponse (outputs as API URLs)
```

### 5.3 Behaviours worth knowing — EXISTING

- A **fatal** stage failure (geometry, enhancement, compression, storage) persists the original and a `status: "failed"` metadata record, then re-raises. The HTTP error body contains **only `message`** — the client is never told the `image_id` of the failed record. (Irrelevant to batch because IDs will be allocated before processing, but it means the single-image failure record is unreachable by clients today.)
- A decode failure stores **nothing** and raises 400/413/415.
- The upload endpoint reads the whole file into memory (`await file.read(max_bytes + 1)`), at most 10 MB + 1 byte.

---

## 6. Existing Processing Pipeline

### 6.1 Stage table — EXISTING (`orchestrator.run_pipeline`)

| Seq | Stage | Function | Input | Output | Failure behaviour |
|---:|---|---|---|---|---|
| 1 | `decode` | `decode_image()` + `validate_rgb_image()` | upload bytes | RGB `uint8` `(H,W,3)` C-contiguous, format | `SnapNoteError` re-raised; nothing stored |
| 2 | `geometry` | `rectify_board(decoded, manual_corners=config.manual_corners)` | decoded RGB | rectified RGB + metadata | Fatal; original + failure metadata persisted |
| 3 | `enhancement` | `enhance_image(rectified)` | rectified RGB | enhanced RGB + metadata | Fatal; same |
| 4 | `segmentation` | `segment_and_clean(enhanced, method)` | enhanced RGB | single-channel mask or skipped | **Warning only**; stage `failed`, request continues |
| 5 | `compression` | `_compress_enhanced_image()` | enhanced RGB | bytes + `CompressionResult` | Fatal; same |
| 6 | `storage` | `save_original`, `save_processed` ×3–4, then `metadata_writer` | all artifacts | files + JSON | Fatal; processed dir deleted; original retained when possible |

Segmentation is skipped (`status="skipped"`, sequence 4) when `enable_segmentation` is false.

### 6.2 Contracts — EXISTING

| Contract | Detail |
|---|---|
| Image array | RGB, `np.uint8`, `(H,W,3)`, C-contiguous; OpenCV receives explicit BGR from `rgb_to_bgr()` and results return through `bgr_to_rgb()`. |
| Mask | Single-channel `uint8` `(H,W)`; encoded only as PNG; never compressed. |
| Timeline | Six fixed stages (`PIPELINE_STAGES`), UTC `datetime`, `time.perf_counter_ns()` durations. Statuses: `pending, processing, completed, skipped, failed`. |
| Metrics | `PipelineMetrics`: `input_size_bytes`, `raw_image_size_bytes`, `enhanced_raw_size_bytes`, `compressed_size_bytes`, ratios, savings, `total_duration_ms`, `stage_durations_ms`, geometry flags, dimensions. |
| Storage | `originals/{id}.{ext}`, `processed/{id}/{rectified,enhanced,segmented}.png`, `processed/{id}/compressed.{jpg|png|webp}`, `metadata/{id}.json`. |
| Preservation | Original upload bytes are written verbatim. |

### 6.3 Observations that shape the batch design — EXISTING

| # | Observation | Consequence |
|---|---|---|
| O1 | `run_pipeline()` writes the original **inside stage 6**. Before it returns, no artifact for the image exists on disk. | Review-time persistence needs a new, separate path. |
| O2 | `TimelineTracker.__init__` accepts `uploaded_at`, but `run_pipeline()` never passes it, so `uploaded_at == processing_started_at`. | For collection images the real upload time can be supplied with a one-line change. |
| O3 | `run_pipeline()` takes `metadata_saver` as an injectable callable (default `save_metadata`). | A wrapper can attach a `collection` back-reference to the JSON without changing the function. |
| O4 | `PipelineResult` holds `rectified_image`, `enhanced_image`, `segmented_image` NumPy arrays and the compressed bytes **in memory**. | A batch runner must drop the result reference after summarising it, otherwise memory grows with collection size. |
| O5 | `PipelineConfig` is frozen, validated Pydantic with `manual_corners: BoardCorners | None` (4 finite `(x, y)` tuples). | Approved corners can be passed straight through. |
| O6 | When `manual_corners` is supplied, `rectify_board()` reports `manual_correction=True`, even if those corners were the unmodified auto-detected corners. | A flag is needed to distinguish "user adjusted" from "user accepted detection" (§15.4). |
| O7 | The six stage names are a contract (**Contract C**). | Review/analysis timing must **not** be added as pipeline stages; it gets its own record (§10.4). |

### 6.4 Failure matrix — EXISTING

| Failing stage | Request outcome | Original retained | Failure metadata | Processed files |
|---|---|---|---|---|
| decode | Raises 400/413/415 | No (never stored) | No | None |
| geometry | Raises | Yes | Yes (`status=failed`) | Deleted |
| enhancement | Raises | Yes | Yes | Deleted |
| segmentation | Continues with warning | n/a | in `warnings` | Mask omitted |
| compression | Raises | Yes | Yes | Deleted |
| storage / metadata write | Raises 500 | Yes if saved, else cleaned | Yes if original saved | Deleted |

### 6.5 Measured cost — EXISTING code, synthetic input

Measured on the development machine (Python 3.10.11, OpenCV 4.11, NumPy 2.2.6) by `probe_memory.py` (kept in the conversation scratch area, not in the repository) with a **synthetic 4000×3000 (12 MP, 36 MB raw)** image. A synthetic image compresses far better than a real photograph; use these numbers as **order-of-magnitude** only.

| Step | Wall time | Process working set after step |
|---|---:|---:|
| Baseline (imports + array) | — | 86 MB |
| `rectify_board()` (detect + warp) | 0.24 s | 114 MB (peak so far 223 MB) |
| `enhance_image()` | 0.38 s | 143 MB (peak 373 MB) |
| `segment_and_clean()` | 0.04 s | 151 MB |
| `compress_jpeg()` | 0.08 s | 156 MB |
| PNG encode ×2 | 0.32 s | 158 MB |

- **Peak ≈ 373 MB vs 86 MB baseline**: about **+290 MB ≈ 8× the raw image size** for a 12 MP image.
- Extrapolating linearly to the 40 MP limit (120 MB raw) suggests **≈ 1 GB per concurrent job**. This is an extrapolation, not a measurement.
- A first run that included a noisy-image PNG encode took about 1.5 s for two PNG encodes; real photographs are slower than the synthetic case.

---

## 7. Rectification and Edge Detection Analysis

### 7.1 Algorithm — EXISTING (`rectify.py`)

| Step | Implementation | Parameters |
|---|---|---|
| Colour handling | `rgb_to_bgr()` before OpenCV; `bgr_to_rgb()` after | |
| Grayscale | `cv2.cvtColor(BGR2GRAY)` in `_preprocess_for_board_detection` | |
| Contrast | CLAHE | `clipLimit=2.0`, `tileGridSize=(8,8)` |
| Blur | `cv2.GaussianBlur` | `(5,5)`, σ=0 |
| Edges | `cv2.Canny` over five threshold pairs | `CANNY_THRESHOLD_PAIRS = (20,60),(30,90),(50,150),(70,210),(90,250)` |
| Morphology | `cv2.morphologyEx(MORPH_CLOSE)` | `5×5` ones, 2 iterations |
| Contours | `cv2.findContours(RETR_LIST, CHAIN_APPROX_SIMPLE)` | |
| Area filter | contour area between 2 % and 97 % of image area | |
| Polygon approx. | `cv2.approxPolyDP` at ε·perimeter | `APPROX_EPSILONS = (0.01,0.015,0.02,0.03)` |
| Candidate rule | 4 vertices **and** `cv2.isContourConvex` | |
| Ordering | `order_points()`: TL = min(x+y), BR = max(x+y), TR = min(y−x), BL = max(y−x); fallback sort by y then x | |
| Scoring | `_candidate_score`: `area_ratio × min(ratio/1.4, 1.0)`, where `ratio = avg_width/avg_height`; **rejected (−1) if `ratio < 1.05` or `> 5.0`** | |
| Selection | highest score wins (`_select_best_candidate`) | |
| Warp size | `_compute_warp_dimensions`: width = max(top, bottom edge), height = max(left, right edge) | |
| Warp | `cv2.getPerspectiveTransform` + `cv2.warpPerspective` to `(width, height)`; `validate_image_dimensions()` applied | |
| Fallback | no candidate → unchanged copy, `board_detected=False`, `corners=None`, warning text | |
| Manual path | `_validate_manual_corners()` then `_warp_perspective()`; `manual_correction=True` | |

### 7.2 What `rectify_board()` and `manual_corners` can support today — EXISTING

| Capability | Supported? | Evidence |
|---|---|---|
| Automatic detection of 4 corners | Yes | `_detect_board_candidates` |
| Return the detected corners | Yes (`meta["corners"]`, rounded to 2 dp, TL,TR,BR,BL) | probe output §7.4 |
| Detect **without** warping | **No** | Detection and warp are in one function body. |
| Warp from caller-supplied corners | Yes | `manual_corners` branch |
| Expose a detection confidence/score | **No** | `_select_best_candidate` returns only the points |
| Accept unordered input corners | Yes (reorders silently) | `order_points()` call in `_validate_manual_corners` |
| Reject self-intersecting / concave quads | **No** | probe §7.4 |
| Reject tiny/sliver quads | **No** (only `area > 1.0` and width/height ≥ 2) | probe §7.4 |
| Bounds check | Yes, inclusive `[0,W]×[0,H]` | `_validate_manual_corners` |
| Finite numeric check; reject `bool` | Yes | `_validate_manual_corners` |

**Conclusion.** The existing implementation exposes enough information to *display* detected corners (the `corners` field is returned) and to *re-use* corners for a final warp, but **not** to run detection independently, expose confidence, or safely validate human-edited corners.

### 7.3 Corner coordinate frame — EXISTING

`decode_image()` calls `ImageOps.exif_transpose()` before converting to RGB, and `run_pipeline()` records `original.width/height` from the **decoded (oriented) array** (`orchestrator.py` lines 273–287). Therefore:

- Detected/manual corners are in **oriented pixel coordinates**, origin top-left, x to the right, y down.
- `original.width/height` in API responses are **post-orientation** dimensions.
- The stored original file still carries its EXIF orientation tag. A client that decodes the original with an EXIF-ignoring decoder would draw corners on a differently oriented bitmap.

### 7.4 Executed probes — EXISTING behaviour of `rectify_board(image, manual_corners=…)`

Image: 600×400 synthetic board spanning `x∈[80,520], y∈[50,350]`. Script `probe_rectify.py` (scratch only).

| Input corners | Result | Interpretation |
|---|---|---|
| `[[80,50],[520,50],[520,350],[80,350]]` (valid) | Accepted, 440×300 | OK |
| `[[80,50],[520,350],[520,50],[80,350]]` (bow-tie order) | **Accepted**; silently reordered to a rectangle | Wrong client order is masked |
| `[[80,50],[520,50],[520,350],[300,120]]` (concave) | **Accepted**, 440×300 warp | Distorted output, no error |
| 3 px-wide sliver `[[100,50],[103,50],[103,350],[100,350]]` | **Accepted**, output 300×3 | No minimum size |
| 3-px-high strip across full width | **Accepted**, output 3×600 | Same |
| Corners on the image border `[0,0]…[600,400]` | Accepted | Inclusive bounds |
| 5 points | Rejected, 400 | Count validated |
| String coordinate | Rejected, 400 | Type validated |
| 45° diamond | Accepted, 316×316 | `order_points` handled it |
| `order_points(diamond)` | `[[300,20],[560,200],[300,380],[40,200]]` | OK for this case |
| Auto-detect on the synthetic board | `board_detected=True`, corners `[[80,50],[519,50],[519,349],[80,349]]`, 439×299 | Detection metadata has **no score** |
| 4000×3000 auto detect + warp | 0.24 s | Fast enough for upload-time analysis |

### 7.5 Additional detection characteristics — EXISTING

- **Landscape bias.** `_candidate_score` returns −1 when `average_width/average_height < 1.05` or `> 5.0`. A portrait-oriented document, or a landscape board photographed with the phone rotated so it appears portrait in the oriented image, is **never auto-detected** and falls back to "not detected". This suits whiteboards, but "document boundaries" in the new requirements may include portrait pages. See §26 (U3).
- **Largest-area bias.** Score is dominated by area ratio (up to 97 %), so a whole-frame contour can win over a real board.
- **Deterministic.** There is no randomness; the same bytes give the same corners.
- **No candidate list.** Only the winner is returned.

---

## 8. Gaps Between Existing and Required Behaviour

| # | Requirement | Existing | Gap | Resolution (section) |
|---|---|---|---|---|
| G1 | Group many images in one session | Only independent images | No collection entity, IDs, order or state | §9, §10, §12 |
| G2 | Add more images during review | n/a | Upload endpoint has no collection concept | §13.4 |
| G3 | Detect corners **without** continuing | Detection fused with warp | Need `detect_board_corners()` | §15.1 |
| G4 | Interactive 4-corner edit | `manual_corners` exists on upload only | No review API; weak validation | §13, §14 |
| G5 | Show original + boundary + status | Detection result discarded unless pipeline finishes | Persist analysis at upload | §12 |
| G6 | Rectification preview without enhancement | Not possible | Stateless preview endpoint | §13.8 |
| G7 | Approval gates processing | Pipeline is one call | Approval store + deferred processing | §15 |
| G8 | Reject/delete one image safely | `DELETE /processing/{id}` removes everything and cannot represent a "rejected" tombstone | Tombstoned per-image delete | §11, §13.10 |
| G9 | Stable upload order | n/a | Monotonic `upload_index` | §10 |
| G10 | Batch with controlled concurrency | Unbounded AnyIO thread pool | Bounded runner + recovery | §16 |
| G11 | Per-image error reporting | Single-image error has no `image_id` | Per-image records | §17 |
| G12 | Collection progress and results | n/a | Aggregated view | §13.5, §18 |
| G13 | Thumbnails for a grid | Only full variants | Thumbnail endpoint | §13.14 |
| G14 | One PPTX for the collection | Single-image JPEG/PDF only; no PPTX library | `python-pptx` + export service | §19 |
| G15 | Machine-readable conflict errors | Error envelope has only `message` | Add optional `code`/`details` | §17.1 |
| G16 | Wrap body-validation errors | No `RequestValidationError` handler | Add handler | §17.1 |
| G17 | Guard collection images from legacy delete | `delete_image()` unaware of collections | Back-reference check | §12.5 |
| G18 | Real upload time in timeline | `uploaded_at` never passed | Add keyword | §15.4 |
| G19 | Distinguish "accepted detection" from "user adjusted" | `manual_correction` is true for any `manual_corners` | Add flag | §15.4 |
| G20 | Storage listing/GC | No list/orphan sweep functions | New collection storage module | §12 |

---

## 9. Proposed Collection-Based Architecture

### 9.1 Component diagram — PROPOSED

```mermaid
flowchart TD
    Android["Future Android client"] --> CEP["endpoints/collections.py<br/>/api/v1/collections/*"]
    Android --> PEP["endpoints/processing.py<br/>/api/v1/processing/* (unchanged)"]
    CEP --> CSvc["services/collection_service.py<br/>lifecycle, state machine, views"]
    CEP --> RSvc["services/collection_review_service.py<br/>register uploads, analysis, preview, approve, reject"]
    CEP --> XSvc["services/collection_export_service.py<br/>PPTX"]
    CSvc --> Runner["services/batch_runner.py<br/>bounded ThreadPoolExecutor + recovery"]
    Runner --> Orch["pipeline/orchestrator.py run_pipeline()  (reused)"]
    RSvc --> Rev["pipeline/review.py<br/>analyze_image(), render_preview()"]
    Rev --> Geo["processing/geometry/rectify.py<br/>detect_board_corners(), validate_corner_quad(), warp_to_rectangle()"]
    Orch --> Geo
    CSvc --> CStore["storage/collection_storage.py<br/>manifest, review records, locks"]
    RSvc --> CStore
    XSvc --> CStore
    CStore --> LS["storage/local_storage.py (reused atomic writes)"]
    PEP --> PSvc["services/processing_service.py (reused)"]
    XSvc --> PSvc
```

### 9.2 Upload style — decision **D1**

| Option | Pros | Cons |
|---|---|---|
| A. Create collection, then one upload per image | Simple; per-file retry and progress; matches existing 10 MB per-file model | N round-trips |
| B. One multipart batch call creating the collection | One round-trip | A failure mid-batch is hard to resume; request size up to N×10 MB held in memory by the existing read pattern; collection ID unknown until the end |
| **C. Hybrid (recommended)** | `POST /collections` then `POST /collections/{id}/images` accepting **1 to `UPLOAD_MAX_FILES_PER_REQUEST` files** (default 10) | Slightly more complex response (per-file results) |

**Why C:** a collection ID exists before bytes are sent, retries are per-file (optional `client_upload_ids` make replays idempotent), a camera capture sends one file, a gallery selection sends several, and the per-request cap bounds memory without imposing a limit on the collection. The cap is a safety valve, not a product limit; the product limit is `COLLECTION_MAX_IMAGES` (§21).

Reused: `validate_upload_size`, `decode_image`, `validate_image_dimensions`, `_sanitize_filename` (orchestrator, to be promoted to a shared helper).

### 9.3 Review/approval model — decision **D5**

Approval **records** the corners; it does not transform pixels. The one and only perspective transform happens during batch processing (§15.3).

### 9.4 Processing model — decision **D6/D7**

A collection runner calls the existing `run_pipeline()` per approved image on a bounded worker pool. Rationale and alternatives are in §15.2 and §16.

### 9.5 What stays untouched — EXISTING contract preserved

- All `/api/v1/processing/*` routes, schemas and behaviours.
- The six-stage timeline contract and `PipelineMetrics` structure.
- Variant allowlist `ALLOWED_VARIANTS` and file names `rectified.png`, `enhanced.png`, `segmented.png`, `compressed.{ext}`.
- Existing single-image JPEG/PDF export.

---

## 10. Domain Models and Data Relationships

### 10.1 Entity relationships — PROPOSED

```mermaid
erDiagram
    COLLECTION ||--o{ COLLECTION_IMAGE : "ordered by upload_index"
    COLLECTION_IMAGE ||--|| ORIGINAL : "originals/{image_id}.ext"
    COLLECTION_IMAGE ||--o| REVIEW_ARTIFACTS : "review.jpg"
    COLLECTION_IMAGE ||--o| PROCESSED_IMAGE : "metadata/{image_id}.json + processed/{image_id}/"
    COLLECTION {
        string collection_id PK
        string status
        int revision
        int next_upload_index
        datetime created_at
        datetime finalized_at
        json options
    }
    COLLECTION_IMAGE {
        string image_id PK
        string collection_id FK
        int upload_index
        string client_upload_id
        string review_status
        string processing_status
        int review_revision
        json detection
        json approved_corners
    }
```

- **Collection ↔ image** is one-to-many. An image belongs to exactly one collection for life.
- A collection image **is** a normal SnapNote image: same `image_id` format, same `originals/`, `processed/` and `metadata/` locations. This is what makes the existing variant, JPEG and PDF endpoints keep working for collection images.
- Ordering is a single integer, `upload_index`, assigned under the collection lock from `next_upload_index`. It is **never reused, never renumbered, never changed by approval order**. Gaps are legal (rejected images, crash-reserved indices).

### 10.2 Collection manifest schema — PROPOSED (`collection.json`)

| Field | Type | Description |
|---|---|---|
| `schema_version` | int | `1` |
| `collection_id` | string | 32-hex |
| `name` | string \| null | Optional label, ≤ 100 chars |
| `status` | enum | §11.1 |
| `revision` | int | Increments on every mutation; used for optimistic checks |
| `next_upload_index` | int | Next index to hand out |
| `options` | object | `enable_segmentation`, `output_format`, `compression_quality` (validated via `build_pipeline_config`) |
| `created_at`, `updated_at` | ISO-8601 UTC | |
| `finalized_at` | ISO-8601 \| null | Set on finalize |
| `processing_started_at`, `processing_completed_at` | ISO-8601 \| null | |
| `client_upload_index` | object | `client_upload_id → image_id` (idempotent upload replay) |
| `last_error` | object \| null | Collection-level fault such as a recovery note |

Counts are **never stored**; they are recomputed from the per-image records on every read, so they cannot drift.

### 10.3 Image review record schema — PROPOSED (`images/{image_id}.review.json`)

| Field | Type | Description |
|---|---|---|
| `schema_version` | int | `1` |
| `image_id`, `collection_id` | string | |
| `upload_index` | int | Immutable |
| `client_upload_id` | string \| null | |
| `original_filename` | string | Sanitised (same rule as the existing pipeline) |
| `original` | object | Same shape as existing `OriginalImageMetadataSchema` (reused) |
| `uploaded_at` | ISO-8601 UTC | Real upload time, later passed as `uploaded_at` to the pipeline timeline |
| `review_status` | enum | `in_review`, `approved`, `rejected` |
| `processing_status` | enum | `not_started`, `queued`, `processing`, `completed`, `failed`, `skipped` |
| `review_revision` | int | Starts at 1; +1 on each approval change or rejection |
| `analysis` | object | See §10.4 |
| `approved_corners` | `[[x,y]×4]` \| null | `decoded_pixels`, TL,TR,BR,BL, 2 dp |
| `corners_source` | enum \| null | `auto_detected`, `user_adjusted`, `full_frame_default` |
| `corners_user_adjusted` | bool | True when approved corners differ from detected by more than 1 px on any coordinate |
| `reviewed_at` | ISO \| null | |
| `rejected_at` | ISO \| null | Tombstone marker |
| `processing` | object | `attempt`, `queued_at`, `started_at`, `completed_at`, `error` (`{stage, message}`), `metadata_present` |

### 10.4 Analysis object — PROPOSED

Analysis timing is deliberately **separate** from the six-stage processing timeline (Contract C is unchanged).

```json
{
  "analysis_revision": 1,
  "detector_version": "rectify.canny-quad.v1",
  "analyzed_at": "2026-12-14T09:00:01.120Z",
  "decoded": { "width": 4000, "height": 3000 },
  "review_image": { "width": 2048, "height": 1536, "scale": 0.512, "format": "JPEG", "size_bytes": 412345 },
  "detection": {
    "status": "detected",
    "board_detected": true,
    "method": "canny_contour_quad",
    "score": 0.6095,
    "area_ratio": 0.64,
    "confidence": "high",
    "detected_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
    "suggested_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
    "suggested_corners_source": "auto_detected",
    "requires_manual_adjustment": false,
    "warning": null
  },
  "timings_ms": { "decode": 118.4, "detection": 232.1, "review_image": 46.0, "total": 402.7 }
}
```

`detection.status` ∈ `detected`, `not_detected`, `error`. When not detected, `detected_corners` is `null`, `suggested_corners` is the **full-frame rectangle** and `suggested_corners_source` is `full_frame_default`, so the client always has four handles to drag.

### 10.5 Reused schemas — EXISTING

| Schema (file `backend/app/schemas/processing.py`) | Reuse |
|---|---|
| `OriginalImageMetadataSchema` | Embedded as `original` in every image view |
| `OutputUrlsSchema` | `outputs` in every image view |
| `ProcessingMetricsSchema` | `metrics` once processed |
| `PipelineTimelineSchema`, `StageTimelineSchema` | `timeline` in the full view |
| `ImageUploadMetadata` | Not needed in the new views |
| `PersistedImageMetadata` | Reads `metadata/{image_id}.json`; its default `extra="ignore"` lets an extra `collection` object pass harmlessly (§12.5) |
| `ImageDeleteResponse` | Not reused (collection delete has its own counts) |

New schemas go in a **new** file `backend/app/schemas/collections.py`; `schemas/processing.py` is not modified.

---

## 11. Collection and Image State Machines

Statuses use lowercase snake_case, consistent with the existing vocabulary (`completed`, `failed`, `skipped`, `processing`).

### 11.1 Collection state machine — PROPOSED

The candidate list in the brief (`CREATED`, `UPLOADING`, `REVIEW_PENDING`, `READY_FOR_PROCESSING`, …) is refined: **uploading and review happen at the same time** (the user keeps adding photos while reviewing earlier ones), so `UPLOADING` and `REVIEW_PENDING` collapse into a single `reviewing` state. Whether images are still undecided is expressed by `review_progress`, not by a separate collection state.

```mermaid
stateDiagram-v2
    [*] --> created: POST /collections
    created --> reviewing: first image registered
    created --> [*]: DELETE collection
    reviewing --> reviewing: upload / approve / reject
    reviewing --> ready_for_processing: finalize (all decided, >=1 approved)
    ready_for_processing --> reviewing: reopen (OPTIONAL)
    ready_for_processing --> processing: process
    processing --> completed: all approved images completed
    processing --> partially_completed: >=1 completed and >=1 failed
    processing --> failed: all approved images failed
    partially_completed --> processing: process with retry_failed=true
    failed --> processing: process with retry_failed=true
    completed --> [*]: DELETE collection
    partially_completed --> [*]: DELETE collection
    failed --> [*]: DELETE collection
    reviewing --> [*]: DELETE collection
    ready_for_processing --> [*]: DELETE collection
```

| State | Accepts uploads | Accepts approve/reject | Terminal? | Persisted by |
|---|---|---|---|---|
| `created` | Yes | n/a | No | `collection.json` |
| `reviewing` | Yes | Yes | No | `collection.json` |
| `ready_for_processing` | **No** (409) | **No** (409) | No (can `reopen`, `process`) | `collection.json` |
| `processing` | No | No | No | `collection.json` + per-image status |
| `completed` | No | No | **Yes** (until delete) | `collection.json` |
| `partially_completed` | No | No | Semi-terminal (retry allowed) | `collection.json` |
| `failed` | No | No | Semi-terminal (retry allowed) | `collection.json` |

**Derived completion rule** (computed by the runner when the last approved image leaves `queued`/`processing`): let `A` = approved images, `C` = completed, `F` = failed. `C == |A|` → `completed`; `C ≥ 1 and F ≥ 1` → `partially_completed`; `C == 0` → `failed`.

### 11.2 Image state machine — PROPOSED

Two orthogonal fields (the brief lists review status and processing status separately per image):

```mermaid
stateDiagram-v2
    state "review_status" as RS {
        [*] --> in_review: registered + analysed
        in_review --> approved: PUT approval
        approved --> approved: PUT approval (same or new corners)
        in_review --> rejected: DELETE image
        approved --> rejected: DELETE image
        rejected --> [*]
    }
    state "processing_status" as PS {
        [*] --> not_started
        not_started --> queued: process (approved only)
        queued --> processing: worker picks up
        processing --> completed: pipeline ok
        processing --> failed: pipeline error
        failed --> queued: process retry_failed
        processing --> queued: restart recovery
        not_started --> skipped: rejected
    }
```

| Rule | Detail |
|---|---|
| `rejected` is terminal | Artifacts (original, review image, thumbnails) are purged; a **tombstone** review record (`image_id`, `upload_index`, `original_filename`, `rejected_at`, status fields) is kept so counts and order stay stable. |
| Approval is mutable while the collection is `reviewing` | Re-approving with different corners overwrites them and bumps `review_revision`. |
| `processing_status` only advances after finalize | Before `ready_for_processing`, every image is `not_started` (or `skipped`). |
| Only `approved` images ever reach `queued` | Enforced by the process transition, not by client trust. |

### 11.3 Invalid transitions

| Attempted | Response |
|---|---|
| Upload when status ≠ `created`/`reviewing` | 409 `COLLECTION_NOT_REVIEWABLE` |
| Approve/reject when status ≠ `reviewing` | 409 `COLLECTION_NOT_REVIEWABLE` |
| Approve a `rejected` image | 409 `IMAGE_REJECTED` |
| Finalize with an `in_review` image (policy `error`) | 409 `UNREVIEWED_IMAGES` |
| Finalize with zero approved images | 409 `NO_APPROVED_IMAGES` |
| Process before finalize | 409 `COLLECTION_NOT_FINALIZED` |
| Process with `retry_failed` when nothing failed | 409 `NOTHING_TO_RETRY` |
| Delete image while `processing` | 409 `COLLECTION_PROCESSING` |
| Delete collection while `processing` | 409 `COLLECTION_PROCESSING` |
| Export before a terminal processing state | 409 `COLLECTION_NOT_READY` |
| Any request whose `expected_revision` mismatches | 409 `REVISION_CONFLICT` |

### 11.4 Scenarios — behaviour defined

| Scenario | Behaviour |
|---|---|
| **App closed during review** | All review state is server-side. The client stores only `collection_id`; `GET /collections/{id}` restores order, statuses, detected/approved corners and image URLs. No expiry within `COLLECTION_IDLE_TTL_HOURS`. |
| **Network lost during upload** | The server only registers an image after the file is fully received and analysed. A client retry with the same `client_upload_id` returns the existing image (`status: "duplicate"`), never a second copy. Without a client ID the client should `GET` the collection first to see which uploads landed. |
| **Network lost during approval** | `PUT …/approval` is idempotent. Replaying the same corners returns 200 with `idempotent_replay: true` and no revision bump. |
| **Duplicate approval** | Same corners → no-op (200, flagged). Different corners while `reviewing` → overwrites (200, `review_revision` +1). After finalize → 409. |
| **Duplicate finalize** | Collection already `ready_for_processing`, `processing` or terminal → 200 with the current view and `idempotent_replay: true`. |
| **Image deleted during review** | Image becomes a tombstone; other images and their `upload_index` values are untouched; counts and `review_progress` update; the deleted image is excluded from processing and PPTX. Second delete → 200 idempotent (tombstone exists). |
| **Finalize with unreviewed images** | Only `unreviewed_policy: "error"` is supported in v1 → 409 `UNREVIEWED_IMAGES` listing `image_ids`. Unreviewed images are never automatically approved or rejected. |
| **One image fails processing** | That image → `failed` with `{stage, message}`; others continue; collection ends `partially_completed`. |
| **Service restarts during processing** | Startup recovery (§16.6): images stuck in `processing` are reset to `queued`; `queued` images are re-enqueued; the collection stays `processing` until the runner finishes it. The pipeline is safe to re-run (it clears `processed/{id}/` on failure and overwrites atomically on success). |
| **Collection deleted while export in progress** | Export increments an in-memory `active_exports` counter (under the collection lock, released immediately) while it **builds** the PPTX into a system temp file. A delete arriving during the build gets `409 COLLECTION_BUSY`. After the build the counter is decremented; the download then streams from the temp file, not from storage, so a later delete cannot corrupt it. |

### 11.5 Idempotency and version checks

| Operation | Mechanism | Needed? |
|---|---|---|
| Create collection | None (new random ID each call). A retry after a lost response creates an orphan empty collection, collected by TTL cleanup. | OPTIONAL: `Idempotency-Key` header |
| Upload file | `client_upload_id` per file (stored in manifest index) | **REQUIRED** to be supported; clients should use it |
| Approve (PUT) | Naturally idempotent; optional `expected_review_revision` | Version check OPTIONAL |
| Delete image/collection | Naturally idempotent (tombstone / 404) | — |
| Finalize | Idempotent by state; `expected_revision` guards against finalizing a stale view | **REQUIRED** field support, client use RECOMMENDED |
| Process | Idempotent by state | — |
| Retry failed | Idempotent: second call while `processing` is a no-op | — |

---

## 12. Storage and Metadata Design

### 12.1 Existing storage — EXISTING

Verified in `backend/app/storage/local_storage.py`:

- `_atomic_write(destination, content)`: `NamedTemporaryFile(dir=destination.parent, delete=False)` + `flush` + `os.fsync` + `os.replace`. Atomic per file.
- `_ensure_within_base()` resolves paths and rejects escapes (`SnapNoteError 400`).
- `validate_image_id` is applied in every public function.
- Fixed variant file names; `compressed.{jpg|png|webp}` is searched in that order.
- Missing files return `None` (never raise); deletion is idempotent (`exists()` guarded; `shutil.rmtree`).
- **No** listing function, **no** locking, **no** multi-file transaction.
- `initialize_storage()` creates only `originals/`, `processed/`, `metadata/`.
- `backend/.gitignore` ignores `storage/originals/*`, `storage/processed/*`, `storage/metadata/*` (with `.gitkeep` exceptions) but **not** `storage/collections/`.

### 12.2 Can filesystem storage support collection state? — evaluation

| Concern | Assessment |
|---|---|
| Atomicity of one document | Yes — `_atomic_write` per JSON file. |
| Multi-document consistency | **No transaction.** Mitigated by making per-image records the source of truth and the manifest small and recomputable. |
| Concurrent writers in one process | Real risk: upload handlers run in the thread pool; the batch runner and approvals run concurrently. A per-collection lock is **REQUIRED**. |
| Concurrent writers in several processes | Not safe without OS file locks. Constrained by assumption A1 (single worker). |
| Durability across restarts | Yes — files plus startup recovery. |
| Query needs | Per-collection reads only. No cross-collection queries are required (a list endpoint is deliberately **not** proposed, §21). |
| Scale | ≤ 50 images/collection; reads are 1 manifest + N small JSON files. Acceptable. |

**Recommendation:** keep filesystem storage. A database (SQLite is the least disruptive candidate) is **not required** now. It becomes justified only if the deployment moves to multiple worker processes or requires cross-collection queries (§26, U10).

### 12.3 Proposed layout — PROPOSED

```text
backend/storage/
├── originals/{image_id}.{ext}                         EXISTING, now written at upload time for collection images
├── processed/{image_id}/                              EXISTING, written during batch processing
│   ├── rectified.png
│   ├── enhanced.png
│   ├── segmented.png                                  optional
│   └── compressed.{jpg|png|webp}
├── metadata/{image_id}.json                           EXISTING, written by run_pipeline() at completion/failure
└── collections/                                       NEW
    └── {collection_id}/
        ├── collection.json                            manifest (§10.2)
        ├── images/
        │   └── {image_id}.review.json                 review record (§10.3)
        ├── review/
        │   └── {image_id}.jpg                         EXIF-normalized review image
        └── thumbnails/
            └── {image_id}_{max_edge}.jpg              cached thumbnails
```

Notes:

- No PPTX is stored (§19.7).
- No separate directory is created for "preview" images; the corrected rectified preview is computed on demand and never stored.
- `ALLOWED_VARIANTS` and `FIXED_VARIANT_EXTENSIONS` are **not** extended: review images and thumbnails are collection artifacts, not image variants. This keeps Contract D intact.
- `.gitignore` must gain `storage/collections/*` (+ `.gitkeep` exception).

### 12.4 Write ordering and crash safety — PROPOSED

**Registering an image** (under the collection lock where noted):

1. *(no lock)* validate, decode, analyse and build the review image. A file that fails here is rejected **before** it can consume an index, so rejected files never leave gaps.
2. *(lock)* check the state/limits, look up `client_upload_id`, read the manifest, take `upload_index = next_upload_index`, write the manifest with `next_upload_index + 1` (the `revision` is **not** bumped here; only committed, visible mutations bump it).
3. *(unlock)* `save_original(image_id, ext, bytes)` — existing function.
4. Write `review/{image_id}.jpg`.
5. Write `images/{image_id}.review.json` — **this write makes the image visible**.
6. *(lock)* record `client_upload_id → image_id` in the manifest; if status is `created`, set `reviewing`; bump revision.

Files within one request are handled strictly one after another, so their indices follow request order.

| Crash point | Result | Recovery |
|---|---|---|
| after 2 | Index gap | Harmless (indices need not be contiguous; only order matters). |
| after 3 or 4 | Orphan files, image invisible | Startup/GC sweep removes files not referenced by a review record older than 1 hour (OPTIONAL but recommended). |
| after 5, before 6 | Image visible; `client_upload_id` not indexed; status may still read `created` | Read path derives `reviewing` when ≥ 1 review record exists; a client replay creates one extra image (documented limitation), or step 6 is repeated lazily on next write. |

**Processing an image:** the runner updates `processing_status` in the review record *around* the `run_pipeline()` call; `run_pipeline()` itself writes `processed/` then `metadata/{id}.json` last. The review record only reads `completed` after `metadata/{id}.json` exists.

### 12.5 Back-reference to protect collection images — PROPOSED, REQUIRED (low effort)

Collection images are reachable through the legacy route `DELETE /api/v1/processing/{image_id}`, which would delete files but leave the review record pointing at nothing. Fix:

1. The batch runner passes a `metadata_saver` wrapper to `run_pipeline()` that adds `"collection": {"collection_id": "…", "upload_index": n}` to the metadata JSON. `PersistedImageMetadata` ignores unknown keys.
2. `processing_service.delete_image()` reads that block (it already loads the metadata) and raises `SnapNoteError("Image belongs to a collection; delete it through the collection.", 409)`.

The collection read path must additionally tolerate a missing artifact: an image whose `metadata/{id}.json` is gone is reported `processing_status: "failed"` with error `ARTIFACTS_MISSING`, never a 500.

### 12.6 Concurrency model — PROPOSED

| Mechanism | Detail |
|---|---|
| Per-collection lock | `collection_storage.collection_lock(collection_id)` returns a `threading.RLock` from a registry guarded by a global lock. All manifest and review-record **writes** run inside it. Reads are lock-free (they see whole files because writes are atomic). |
| Lock scope | Held only for read-modify-write of JSON. Never held during decoding, CV work or PPTX building. |
| Export vs delete | PPTX build takes the lock in "shared" fashion by incrementing an `active_exports` counter under the lock; delete refuses (`COLLECTION_BUSY`) while it is non-zero. |
| Revision | Every write increments `revision`. `expected_revision` mismatches are rejected before mutation. |
| Multi-process | **Unsupported.** `backend/README.md` must state "run with a single Uvicorn worker". If multiple workers are ever needed, switch metadata to SQLite or add OS-level file locks. |

---

## 13. Complete Proposed API Contract

**Every endpoint in this section is PROPOSED. None exists in the repository.** Complete JSON instances for each are in [`batch-processing-api-examples.md`](batch-processing-api-examples.md); the examples use exactly the field names defined here.

### 13.1 Conventions — PROPOSED

| Topic | Rule |
|---|---|
| Base path | `{API_V1_PREFIX}/collections`, i.e. `/api/v1/collections`. A new router file is mounted in `api/v1/router.py` beside `/processing`. It cannot collide with `/processing/{image_id}/…` because the first segment differs. |
| IDs | `collection_id` and `image_id` are `uuid4().hex` (32 lowercase hex). Validation reuses the existing regex via a new `validate_collection_id()` (same pattern). Invalid → 400 `INVALID_COLLECTION_ID` / `INVALID_IMAGE_ID`. |
| Content types | Requests: `application/json` or `multipart/form-data`. Responses: `application/json` except the binary endpoints (JPEG, PPTX). |
| Timestamps | ISO-8601 UTC strings with offset (e.g. `2026-12-14T09:00:00.123+00:00`), produced with `timeline.format_utc()`. |
| Blocking work | Every handler calls services through `run_in_threadpool`, exactly like the existing endpoints. Handlers stay thin. |
| URLs | Relative API paths built with `settings.API_V1_PREFIX`; **no host, no filesystem path**. Processed stage URLs reuse the existing `/processing/{image_id}/{variant}` routes (§13.13). The original URL is collection-scoped (needed before processing). |
| Success envelope | `{"success": true, …}` — same as existing responses. |
| Error envelope | `{"success": false, "error": {"message": "…", "code": "…", "details": {…}}}`. `code` and `details` are **additive**: `message` keeps its current meaning, so existing clients stay compatible. Requires adding optional `code`/`details` to `SnapNoteError` and the handler (§17.1). |
| Schema errors | FastAPI body/query type errors return **422** wrapped in the same envelope with `code: "VALIDATION_ERROR"` and `details.errors` (new `RequestValidationError` handler, §17.1). Domain validation errors keep the project's convention of **400**. |
| Caching | JSON responses: `Cache-Control: no-store`. Review image: `private, max-age=86400, immutable` with `ETag`. Thumbnails: `private, max-age=300`. Preview: `no-store`. |
| Authentication | None exists. IDs act as unguessable capability tokens (128-bit random). See §21.1; an optional `X-API-Key` dependency is proposed. |

#### 13.1.1 Status codes

| Code | Use |
|---|---|
| 200 | Successful read, idempotent replay, successful mutation without creation |
| 201 | Collection created; ≥ 1 image newly accepted |
| 202 | Batch processing accepted/started |
| 400 | Invalid ID, invalid option, invalid corners (domain validation), all uploaded files rejected |
| 404 | Unknown collection/image, missing asset |
| 409 | State conflict, revision conflict, limit reached, busy |
| 413 | File too large, aggregate collection size exceeded, warp output too large |
| 415 | Unsupported image format (existing decoder behaviour) |
| 422 | Request body/query schema violation |
| 500 | Unexpected failure |

#### 13.1.2 Error codes — PROPOSED

| `code` | HTTP | Meaning |
|---|---:|---|
| `INVALID_COLLECTION_ID`, `INVALID_IMAGE_ID` | 400 | Malformed ID |
| `COLLECTION_NOT_FOUND`, `IMAGE_NOT_FOUND` | 404 | Unknown ID or image not in this collection |
| `ASSET_NOT_FOUND` | 404 | Review image/original/thumbnail/compressed missing |
| `COLLECTION_NOT_REVIEWABLE` | 409 | Upload/approve/reject outside `created`/`reviewing` |
| `COLLECTION_NOT_FINALIZED` | 409 | Process before finalize |
| `COLLECTION_NOT_READY` | 409 | Export before processing reached a terminal state |
| `COLLECTION_PROCESSING` | 409 | Delete or mutate while processing |
| `COLLECTION_BUSY` | 409 | Export build in progress |
| `COLLECTION_FULL` | 409 | `COLLECTION_MAX_IMAGES` reached |
| `COLLECTION_SIZE_LIMIT` | 413 | `COLLECTION_MAX_TOTAL_BYTES` exceeded |
| `IMAGE_REJECTED` | 409 | Action on a rejected image |
| `UNREVIEWED_IMAGES` | 409 | Finalize with undecided images (`details.image_ids`) |
| `NO_APPROVED_IMAGES` | 409 | Finalize/process with zero approved images |
| `NO_DETECTED_CORNERS` | 409 | `use_detected_corners` but detection failed |
| `NOTHING_TO_RETRY` | 409 | `retry_failed` with no failed image |
| `NO_EXPORTABLE_IMAGES` | 409 | PPTX requested with zero completed images |
| `EXPORT_INCOMPLETE` | 409 | `require_complete=true` and some approved image failed |
| `REVISION_CONFLICT` | 409 | `expected_revision`/`expected_review_revision` mismatch (`details.current_revision`) |
| `INVALID_OPTIONS` | 400 | Invalid collection `options` (from `build_pipeline_config`) |
| `IMAGE_IN_COLLECTION` | 409 | Legacy `DELETE /processing/{image_id}` on a collection member |
| `TOO_MANY_FILES` | 400 | More than `UPLOAD_MAX_FILES_PER_REQUEST` files |
| `CLIENT_IDS_MISMATCH` | 400 | `client_upload_ids` count ≠ `files` count |
| `VALIDATION_ERROR` | 422 | Schema-level error |
| `CORNER_*` | 400 | Corner validation failures (§14.4) |
| existing decoder/validator errors | 400/413/415 | Returned with their current messages; `code` = `INVALID_IMAGE`, `PAYLOAD_TOO_LARGE`, `UNSUPPORTED_FORMAT` |

### 13.2 Endpoint index — PROPOSED

This maps the 20 candidate operations in the brief to a de-duplicated set. Reads of related data share endpoints where the contract stays clear.

| # | Operation required | Method and path | Section | New? |
|---:|---|---|---|---|
| 1 | Create collection | `POST /collections` | 13.3 | New |
| 2 | Add one or multiple images | `POST /collections/{cid}/images` | 13.4 | New |
| 3 | Retrieve collection details; 12. ordered results | `GET /collections/{cid}` | 13.5 | New |
| 8 | Review progress; 11. processing progress | `GET /collections/{cid}/progress` | 13.6 | New |
| 4, 5, 13 | Rectification preview data, detected corners, image metadata | `GET /collections/{cid}/images/{iid}` | 13.7 | New |
| 14 | Original (works before processing) | `GET /collections/{cid}/images/{iid}/original` | 13.7 | New |
| — | Orientation-normalized image for corner editing | `GET /collections/{cid}/images/{iid}/review-image` | 13.7 | New |
| 4 | Rectification preview (corrected corners → image) | `POST /collections/{cid}/images/{iid}/preview` | 13.8 | New |
| 6 | Submit corners and approve | `PUT /collections/{cid}/images/{iid}/approval` | 13.9 | New |
| 7 | Delete/reject an image | `DELETE /collections/{cid}/images/{iid}` | 13.10 | New |
| 9 | Finalize review | `POST /collections/{cid}/finalize` | 13.11 | New |
| — | Re-open review (OPTIONAL) | `POST /collections/{cid}/reopen` | 13.11 | New, OPTIONAL |
| 10 | Start batch processing (+ retry) | `POST /collections/{cid}/process` | 13.12 | New |
| 15–18 | Rectified / enhanced / segmented / compressed | `GET /processing/{image_id}/{variant}` | 13.13 | **EXISTING, reused** |
| — | Grid thumbnail | `GET /collections/{cid}/images/{iid}/thumbnail` | 13.14 | New |
| 19 | PPTX export | `GET /collections/{cid}/download/pptx` | 13.15 | New |
| 20 | Delete collection | `DELETE /collections/{cid}` | 13.16 | New |

Deliberately **not** proposed:

- `GET /collections` (list): there is no user identity, so a list would expose every user's data. Clients persist `collection_id` locally (§21.1).
- Collection-scoped aliases for each stage variant: they would duplicate existing endpoints for no new capability (§13.13).
- A server-rendered overlay image: the client must draw handles anyway (§14.6).
- A separate "approve all" endpoint: the `unreviewed_policy` on finalize covers the common need (OPTIONAL).

Verification that the pattern fits existing conventions: existing endpoints use `{image_id}` as a path parameter, plural resource nouns (`processing`), `GET …/download/{format}` for attachments and `DELETE /{id}` for removal. `GET /collections/{cid}/download/pptx` follows the same `download/{format}` shape as `GET /processing/{image_id}/download/pdf`.

### 13.3 `POST /api/v1/collections` — create a collection

| Item | Contract |
|---|---|
| Purpose | Create an empty collection and fix its processing options. |
| Path/query | none |
| JSON body (optional) | `{"name": string \| null, "options": {"enable_segmentation": bool, "output_format": "JPEG"\|"PNG"\|"WEBP", "compression_quality": int 1–100}}`. Omitted `options` fall back to the existing settings defaults. |
| Validation | `name` ≤ 100 chars after trim. `options` validated by the existing `build_pipeline_config()` (reused; 400 on invalid). |
| 201 | `CollectionView` (summary, `images: []`), §13.5.1. |
| Errors | 400 invalid options; 422 schema; 500 storage failure |
| Idempotency | Not idempotent. A lost response orphans an empty collection, reclaimed by TTL cleanup. OPTIONAL `Idempotency-Key` header. |
| Security | Capability ID returned. |
| Depends on | `build_pipeline_config`, new `collection_service.create_collection`, `collection_storage` |

### 13.4 `POST /api/v1/collections/{collection_id}/images` — add images

| Item | Contract |
|---|---|
| Purpose | Register 1–`UPLOAD_MAX_FILES_PER_REQUEST` photographs; analyse each (decode → detect corners → build review image); return per-file results in the request order. |
| Path | `collection_id` |
| Multipart | `files` (repeated, **required**, 1–10 parts); `client_upload_ids` (repeated, optional; if present, the count must equal `files`) |
| Per-file validation | Non-empty; ≤ `MAX_UPLOAD_SIZE_MB` (reads `limit + 1` bytes like the existing endpoint → 413); decoder rules (JPEG/PNG/WEBP only, non-animated, dimension/pixel limits, EXIF transpose) → 400/413/415; collection not full; aggregate bytes within `COLLECTION_MAX_TOTAL_BYTES`. |
| State rule | Only in `created` or `reviewing`; else 409 `COLLECTION_NOT_REVIEWABLE`. |
| Response shape | `{"success": true, "collection_id", "revision", "results": [ {"index", "client_upload_id", "filename", "status": "accepted"\|"duplicate"\|"rejected", "image": ImageView \| null, "error": {"code","message","status_code"} \| null} ], "counts": Counts, "review_progress": ReviewProgress}` |
| HTTP status | **201** if ≥ 1 file newly accepted (even if others were rejected); **200** if no file was newly accepted but all were duplicates; if **every** file was rejected, the HTTP status equals the first rejection's status and the envelope's `error.details.results` carries the per-file list. |
| Idempotency | Per file via `client_upload_id` (stored in the manifest index). A repeated ID returns the existing image with `status: "duplicate"`. |
| Partial failure | One bad file never discards others; accepted files stay registered. |
| Security | Filenames sanitised with the same rule as the pipeline (basename, ≤ 255 chars, path separators stripped). Content is never executed; only decoded by Pillow with the decompression-bomb warning promoted to an error (existing behaviour). |
| Memory | Each file is read, analysed and released before the next; peak ≈ one file plus its decode. |
| Depends on | `decode_image`, `validate_upload_size`, `detect_board_corners`, `resize_image`, `encode_image`, `save_original`, `collection_storage`, shared `_sanitize_filename` |
| Timing | Measured detection ≈ 0.24 s per 12 MP image (§7.4) plus decode and JPEG; expect ≈ 0.4–0.8 s per image. |

### 13.5 `GET /api/v1/collections/{collection_id}` — collection details and ordered results

This single request returns everything the client needs to resume review or render results.

| Item | Contract |
|---|---|
| Purpose | Collection info, counts, progress, ordered images with variants/URLs/metrics/warnings/errors, and export availability. |
| Path | `collection_id` |
| Query | `view` = `summary` (default) \| `full`. `full` adds each image's `timeline` and `stages` (large). |
| 200 | `CollectionView` §13.5.1 |
| Errors | 400 invalid ID; 404 unknown; 500 corrupt manifest |
| Idempotency | Safe/idempotent |
| Behaviour | Reads manifest + all review records + (for processed images) `metadata/{id}.json` in a consistent order: **ascending `upload_index`** (never completion or approval order). Rejected images are **included as tombstones** so counts and order stay stable. |
| Depends on | `collection_storage`, `processing_service.get_image_metadata` (reused), `build_output_urls` (reused) |

#### 13.5.1 `CollectionView`

| Field | Type | Notes |
|---|---|---|
| `success` | bool | |
| `collection_id` | string | |
| `name` | string \| null | |
| `status` | enum | §11.1 |
| `revision` | int | |
| `created_at`, `updated_at`, `finalized_at`, `processing_started_at`, `processing_completed_at` | string \| null | UTC |
| `options` | object | `enable_segmentation`, `output_format`, `compression_quality` |
| `counts` | `Counts` | below |
| `review_progress` | `ReviewProgress` | below |
| `processing_progress` | `ProcessingProgress` | below |
| `export` | `ExportInfo` | below |
| `images` | `ImageView[]` | ascending `upload_index` |
| `idempotent_replay` | bool | Present only on finalize/process replies |

`Counts`:

| Field | Definition |
|---|---|
| `uploaded` | All review records, **including** rejected |
| `in_review`, `approved`, `rejected` | Counts by `review_status` (rejected = deleted) |
| `queued`, `processing`, `completed`, `failed` | Counts by `processing_status`, approved images only |

`ReviewProgress`:

| Field | Definition |
|---|---|
| `reviewed` | `approved + rejected` |
| `total` | `uploaded` |
| `label` | `"{reviewed} / {total} images reviewed"` (e.g. `"3 / 5 images reviewed"`) |
| `all_reviewed` | `total > 0 and in_review == 0` |

`ProcessingProgress`:

| Field | Definition |
|---|---|
| `total` | `approved` |
| `queued`, `processing` | Approved images currently waiting vs actively running (exposed separately) |
| `in_flight` | `queued + processing` |
| `completed`, `failed` | Counts |
| `percent` | `round((completed + failed) / total × 100, 1)`, `0.0` when `total == 0` |
| `finished` | `total > 0 and in_flight == 0 and (completed + failed) == total` |

`ExportInfo`:

| Field | Definition |
|---|---|
| `pptx_available` | Collection is `completed`/`partially_completed` and ≥ 1 image completed |
| `pptx_url` | `/api/v1/collections/{cid}/download/pptx` or `null` |
| `slide_count` | Number of completed approved images with an existing compressed file |
| `partial` | `true` when any approved image is excluded |
| `excluded` | `[{"image_id","upload_index","original_filename","reason"}]`, reasons: `processing_failed`, `compressed_missing`, `not_processed` |

#### 13.5.2 `ImageView`

| Field | Type | Notes |
|---|---|---|
| `image_id` | string | |
| `upload_index` | int | Stable position, 0-based |
| `display_position` | int \| null | 1-based rank among non-rejected images; `null` for rejected (convenience for UIs; derived, not stored) |
| `client_upload_id` | string \| null | |
| `original_filename` | string | |
| `review_status` | enum | |
| `processing_status` | enum | |
| `review_revision` | int | |
| `manual_corners_used` | bool | `corners_user_adjusted` |
| `original` | `OriginalImageMetadataSchema` | **Reused**; `width`/`height` are post-EXIF-orientation |
| `review` | object | See §14.8: detection, suggested/approved corners, review image info, coordinate space |
| `variants` | string[] | Available now, e.g. `["original","rectified","enhanced","segmented","compressed"]` |
| `outputs` | `OutputUrlsSchema` | **Reused** |
| `thumbnail_url` | string \| null | §13.14 |
| `metrics` | `ProcessingMetricsSchema` \| null | **Reused**, after processing |
| `warnings` | string[] | From pipeline metadata plus review warnings |
| `error` | `{"stage","message"}` \| null | From failed pipeline metadata |
| `timeline`, `stages` | objects | `view=full` only |

### 13.6 `GET /api/v1/collections/{collection_id}/progress` — lightweight polling

| Item | Contract |
|---|---|
| Purpose | Cheap status for review UI and progress bars; avoids transferring URLs and metrics every poll. |
| Query | none |
| 200 | `{"success", "collection_id", "status", "revision", "review_progress", "processing_progress", "counts", "images": [{"image_id","upload_index","review_status","processing_status","error"?: {"stage","message"}}]}` |
| Errors | 400/404 |
| Idempotency | Safe |
| Guidance | Poll at 1–2 s intervals while `status == "processing"`. |

### 13.7 Image detail and review assets

#### `GET /api/v1/collections/{collection_id}/images/{image_id}` — image detail

| Item | Contract |
|---|---|
| Purpose | One `ImageView` with `timeline` and `stages` included (equivalent of the existing metadata endpoint, scoped to the collection). |
| 200 | `ImageView` (full) |
| 404 | Unknown collection, or the image does not belong to it (`IMAGE_NOT_FOUND`) |
| Depends on | `collection_storage`, `processing_service.get_image_metadata_response` (reused) |

#### `GET /api/v1/collections/{collection_id}/images/{image_id}/original` — preserved original

| Item | Contract |
|---|---|
| Purpose | Serve original upload bytes **before and after** processing. (The existing `/processing/{id}/original` needs `metadata/{id}.json`, which does not exist until processing finishes.) |
| 200 | Binary, `Content-Type` from the stored format, `Content-Disposition` filename = sanitised original filename; bytes identical to the upload. |
| 404 | Unknown, rejected (purged) |
| Note | EXIF orientation is **not** applied. Do not draw corners on this image (§14.2). |

#### `GET /api/v1/collections/{collection_id}/images/{image_id}/review-image` — corner-editing image

| Item | Contract |
|---|---|
| Purpose | The image on which the client draws and edits the four corners. |
| 200 | `image/jpeg`, EXIF-normalized (orientation already applied), longest edge ≤ `REVIEW_IMAGE_MAX_EDGE` (default 2048), JPEG quality 85. Headers: `X-Review-Width`, `X-Review-Height`, `X-Decoded-Width`, `X-Decoded-Height`, `ETag: "{image_id}-{analysis_revision}"`, `Cache-Control: private, max-age=86400, immutable`. |
| 404 | Rejected or missing |
| Why not the original? | Orientation consistency, size (≈ 0.4 MB vs up to 10 MB), and a fixed coordinate base (§14.2). |

### 13.8 `POST /api/v1/collections/{collection_id}/images/{image_id}/preview` — rectified preview

| Item | Contract |
|---|---|
| Purpose | Render what the final perspective rectification would look like for **candidate** corners. **Never** runs enhancement, segmentation or compression, never writes a file, never changes any state or revision. |
| Query | `max_edge` int 128–2048, default 1024 |
| JSON body | `{"coordinate_space": "decoded_pixels"\|"normalized" (default "decoded_pixels"), "corners": [[x,y],[x,y],[x,y],[x,y]]}` |
| 200 | `image/jpeg` (quality 85). Headers: `X-Preview-Width/Height`, `X-Final-Width/Height` (size `rectified.png` will have after processing, computed from the same corners in decoded pixels), `X-Corners-Pixels` (compact JSON of the validated corners in decoded pixels, 2 dp), `Cache-Control: no-store`. |
| 400 | `CORNER_*` validation codes (§14.4) |
| 404 | Unknown/rejected image |
| Implementation | Corners are validated in decoded-pixel space (authoritative), scaled by `review.scale`, then warped on the cached **review image** with the same `warp_to_rectangle()` used by final processing. This avoids re-decoding a 10 MB original on every drag; estimated cost 30–80 ms at 2048 px (extrapolated from the measured 0.24 s for a full 12 MP detect + warp, **not** separately measured). |
| Idempotency | Safe; HTTP method is POST only because the corners travel in the body. |
| Client guidance | Debounce requests (≥ 250 ms) while the user drags. |
| Allowed states | Any collection state, as long as the image is not rejected. |

### 13.9 `PUT /api/v1/collections/{collection_id}/images/{image_id}/approval` — approve with corners

| Item | Contract |
|---|---|
| Purpose | Record the user's decision to approve the image with specific corners, or with the detected corners unchanged. **No pixel transformation occurs.** |
| JSON body | `{"coordinate_space": "decoded_pixels"\|"normalized", "corners": [[x,y]×4] \| null, "use_detected_corners": bool (default false), "expected_review_revision": int \| null}` |
| Rule | Exactly one of: `corners` present, or `use_detected_corners == true`. Otherwise 422/400. |
| Validation | Full corner validation (§14.4) unless `use_detected_corners`. With `use_detected_corners` and `detection.status != "detected"` → 409 `NO_DETECTED_CORNERS`. |
| 200 | `{"success": true, "image": ImageView, "review_progress", "counts", "collection_revision", "idempotent_replay": bool}` |
| 404 | Unknown collection/image |
| 409 | `COLLECTION_NOT_REVIEWABLE`, `IMAGE_REJECTED`, `REVISION_CONFLICT`, `NO_DETECTED_CORNERS` |
| Idempotency | PUT replaces the approval. Identical corners and already approved → no write, `idempotent_replay: true` (the `expected_review_revision` check is skipped for an identical replay, so a retry after a lost response never fails with a conflict). Different corners while `reviewing` → overwrite, `review_revision + 1`. |
| Persisted | `review_status = approved`, `approved_corners` (2 dp, TL,TR,BR,BL), `corners_source` (`auto_detected` when equal to detected within 1 px, else `user_adjusted`), `corners_user_adjusted`, `reviewed_at`, `review_revision + 1`. |
| Depends on | `validate_corner_quad` (new), `collection_storage` |

### 13.10 `DELETE /api/v1/collections/{collection_id}/images/{image_id}` — reject/delete one image

| Item | Contract |
|---|---|
| Purpose | Reject an image before processing. Other images are untouched. |
| Behaviour | Under the collection lock: purge `originals/{id}.{ext}`, `review/{id}.jpg`, thumbnails; rewrite the review record as a **tombstone** (`review_status = rejected`, `processing_status = skipped`, `rejected_at`, `upload_index` retained, `approved_corners = null`); bump `review_revision` and collection `revision`. |
| 200 | `{"success": true, "image_id", "review_status": "rejected", "review_progress", "counts", "collection_revision"}` |
| 404 | Unknown collection or an image ID that was never registered |
| 409 | `COLLECTION_NOT_REVIEWABLE` (collection is `ready_for_processing`, `processing` or finished) — the client may `reopen` first |
| Idempotency | Repeating DELETE on a tombstone returns 200 with the same body. |
| Depends on | `delete_original` (existing), `collection_storage` |

### 13.11 `POST /api/v1/collections/{collection_id}/finalize` — lock review

| Item | Contract |
|---|---|
| Purpose | Explicitly end review. Processing does **not** start automatically; it starts with `/process`. |
| JSON body (optional) | `{"expected_revision": int \| null, "unreviewed_policy": "error"}` — default `error` (only `"error"` is accepted in v1) |
| Pre-conditions | status `reviewing`; no `in_review` image; ≥ 1 approved image. |
| Policies | `error` (**REQUIRED**, only v1 policy): 409 `UNREVIEWED_IMAGES` with `details.image_ids`. Automatic approval/rejection policies are not enabled in v1. |
| 200 | `CollectionView` (summary) with `status: "ready_for_processing"`, `finalized_at` set. |
| 409 | `UNREVIEWED_IMAGES`, `NO_APPROVED_IMAGES`, `REVISION_CONFLICT`, `COLLECTION_NOT_REVIEWABLE` (e.g. `created` with zero images) |
| Idempotency | Already `ready_for_processing`, `processing`, or finished → 200 with the current view and `idempotent_replay: true` (revision is ignored in that case). |
| After this | No uploads, approvals or rejections (409 `COLLECTION_NOT_REVIEWABLE`). |

`POST /api/v1/collections/{collection_id}/reopen` (**OPTIONAL**): `ready_for_processing → reviewing`; 200 with the view; 409 from any other state. Provided so a user who taps "back" after finalizing does not have to recreate the collection.

### 13.12 `POST /api/v1/collections/{collection_id}/process` — start batch processing

| Item | Contract |
|---|---|
| Purpose | Queue all approved images and return immediately; processing continues in the background. |
| JSON body (optional) | `{"retry_failed": bool (default false), "expected_revision": int \| null}` |
| Behaviour (first call) | Under the lock: require `ready_for_processing`; set every approved image `not_started → queued`; set collection `processing`, `processing_started_at`; persist; **then** hand the image IDs to the runner. A crash between persist and hand-off is repaired by startup recovery (§16.6). |
| 202 | `{"success": true, "collection_id", "status": "processing", "processing_progress", "counts", "progress_url": "/api/v1/collections/{cid}/progress"}` |
| Retry | Allowed from `partially_completed` or `failed` with `retry_failed: true`: failed images → `queued` (attempt + 1), collection → `processing`. Completed images are never re-run. |
| 409 | `COLLECTION_NOT_FINALIZED`, `NOTHING_TO_RETRY`, `NO_APPROVED_IMAGES`, `REVISION_CONFLICT` |
| Idempotency | Already `processing` → 202 with current progress. Already `completed` (or terminal without `retry_failed`) → 200 with the current progress. Never starts a second run. |
| Depends on | `batch_runner.submit`, `collection_storage` |

### 13.13 Stage variants — EXISTING routes, reused

For every completed collection image the existing endpoints keep working **unchanged**:

| Variant | URL | Status today |
|---|---|---|
| rectified | `GET /api/v1/processing/{image_id}/rectified` | EXISTING |
| enhanced | `GET /api/v1/processing/{image_id}/enhanced` | EXISTING |
| segmented (optional) | `GET /api/v1/processing/{image_id}/segmented` | EXISTING (404 when absent) |
| compressed | `GET /api/v1/processing/{image_id}/compressed` | EXISTING |
| metadata | `GET /api/v1/processing/{image_id}` | EXISTING |
| JPEG/PDF export of one image | `GET /api/v1/processing/{image_id}/download/image|pdf` | EXISTING |

`ImageView.outputs` carries these URLs verbatim (via the existing `build_output_urls()`), except `outputs.original`, which points to the collection-scoped original (§13.7). **Alternative considered:** collection-scoped aliases for each variant (membership check, single URL family). Rejected: it duplicates five working endpoints; the image ID is already an unguessable capability, and §12.5 handles the delete-consistency problem.

### 13.14 `GET /api/v1/collections/{collection_id}/images/{image_id}/thumbnail`

| Item | Contract |
|---|---|
| Purpose | Small JPEG for the results grid, avoiding download of full 1–4 MB compressed images. |
| Query | `max_edge` int 64–1024, default 320 |
| 200 | `image/jpeg` (quality 80). Source = the **compressed** variant when the image is `completed`, otherwise the review image. Cached under `collections/{cid}/thumbnails/{image_id}_{max_edge}.jpg`; invalidated when the image is re-queued. |
| 404 | Rejected, missing source |
| Depends on | Pillow `thumbnail()` (already a dependency), `get_processed_variant` (reused) |

### 13.15 `GET /api/v1/collections/{collection_id}/download/pptx` — export presentation

Fully specified in §19. Summary:

| Item | Contract |
|---|---|
| Purpose | One `.pptx` with the **compressed** image of every approved, successfully processed image, **one per slide, in `upload_index` order**. |
| Query | `require_complete` bool, default `false` |
| 200 | `application/vnd.openxmlformats-officedocument.presentationml.presentation`; `Content-Disposition: attachment; filename="SnapNote_{collection_id}.pptx"`; headers `X-SnapNote-Slide-Count`, `X-SnapNote-Export-Partial` (`true`/`false`), `X-SnapNote-Excluded-Count`. |
| 409 | `COLLECTION_NOT_READY`, `NO_EXPORTABLE_IMAGES`, `EXPORT_INCOMPLETE`, `COLLECTION_BUSY` |
| 404 | Unknown collection |
| 500 | Build failure (generic message, no paths) |

### 13.16 `DELETE /api/v1/collections/{collection_id}` — delete everything

| Item | Contract |
|---|---|
| Purpose | Remove a collection and all associated artifacts. |
| Order | (1) under lock mark `deleting` in the manifest (crash-safe tombstone); (2) for each non-tombstone image: `delete_original`, `delete_processed`, `delete_metadata` (existing functions); (3) remove `collections/{cid}/`. Startup recovery finishes any collection still marked `deleting`. |
| 200 | `{"success": true, "status": "deleted", "collection_id", "deleted_images": int, "message": "Collection and all associated files deleted."}` |
| 404 | Unknown. A client retrying after a lost response treats 404 as success. |
| 409 | `COLLECTION_PROCESSING`, `COLLECTION_BUSY` |

---

## 14. Rectification Preview and Corner Coordinate Contract

### 14.1 Coordinate system — decision **D3**

| Property | Definition |
|---|---|
| Space name | `decoded_pixels` (default, **REQUIRED**); `normalized` (**OPTIONAL**) |
| Origin | Top-left of the **EXIF-oriented** decoded image |
| Axes | x → right, y → down |
| Units | Pixels, floating-point, 2 decimal places retained |
| Range | `0 ≤ x ≤ W`, `0 ≤ y ≤ H` where `W,H` are `analysis.decoded.width/height` (equal to `original.width/height` in responses) |
| Point order | `[top_left, top_right, bottom_right, bottom_left]` — clockwise as displayed |
| Wire format | `[[x, y], [x, y], [x, y], [x, y]]` |
| `normalized` | `x,y ∈ [0,1]`; the server multiplies by `W`,`H` and then applies the identical validation. Responses always include pixel values. |

### 14.2 Dimensions, scaling and EXIF — **REQUIRED** behaviour

- Detection, approval and final rectification all use the **decoded (EXIF-oriented) array**, because `decode_image()` calls `ImageOps.exif_transpose()` (EXISTING, `image_loader.py` line 48).
- The `review-image` is produced from that same array, so it is already upright. A client that draws handles on it needs **no EXIF handling**.
- The review image may be smaller than the decoded image. The API reports `review.review_image.scale = review_width / decoded_width`. A client working in review-image pixels converts with:
  `x_decoded = x_review / scale`, `y_decoded = y_review / scale`.
  Alternatively it sends `coordinate_space: "normalized"` and avoids the conversion entirely.
- Worked example: decoded 4000×3000; review image 2048×1536 (`scale = 0.512`); handle at review pixel `(204.8, 153.6)` → decoded `(400.0, 300.0)` → normalized `(0.1, 0.1)`.
- The raw `/original` file keeps its EXIF tag and must not be used for corner editing.

### 14.3 Corner ordering — decision **D10**

The existing manual path calls `order_points()` and silently reorders anything it receives, which hides client bugs (§7.4). For the collection API the order is **authoritative**: the client declares which corner is which. The server **validates** the order and rejects violations; it does not reorder.

| Option | Pros | Cons |
|---|---|---|
| Lenient (reorder like today) | Tolerates sloppy clients | Masks bugs; the heuristic can mis-order extreme rotations; bow-ties silently "fixed" |
| **Strict (recommended)** | Predictable; handles map 1:1 to the user's drag targets | Client must send the right order (it is naturally right, since a UI has four labelled handles) |

The legacy upload endpoint keeps its lenient behaviour for backward compatibility.

### 14.4 Validation rules — **REQUIRED**

New function `validate_corner_quad(corners, width, height, *, coordinate_space)` in `rectify.py` (superset of today's `_validate_manual_corners`). Applied in this order; first failure wins. All errors are 400 `SnapNoteError` with `code` and `details`.

| # | Rule | Code |
|---:|---|---|
| 1 | Exactly 4 items, each exactly 2 numbers | `CORNER_COUNT_INVALID`, `CORNER_SHAPE_INVALID` |
| 2 | Each value is a real JSON number: not bool, string, null; finite (no NaN/Infinity) | `CORNER_NOT_FINITE` |
| 3 | Convert `normalized` → pixels (values must be in `[0,1]`) | `CORNER_OUT_OF_BOUNDS` |
| 4 | `0 ≤ x ≤ W`, `0 ≤ y ≤ H` (inclusive, no tolerance; clients clamp) | `CORNER_OUT_OF_BOUNDS` |
| 5 | Minimum pairwise distance ≥ `min(CORNER_MIN_EDGE_PX, 0.05 × min(W,H))` (default 20 px) | `CORNER_TOO_CLOSE` |
| 6 | Cross products of consecutive edges `e_i × e_{i+1}` all `> 1.0` px² (y-down frame, clockwise = positive). All negative → counter-clockwise; mixed signs → concave or self-intersecting; zero → collinear | `CORNER_WRONG_ORDER` (all negative), `CORNER_NOT_CONVEX` (mixed), `CORNER_DEGENERATE` (≈ 0) |
| 7 | Quadrilateral area ≥ `CORNER_MIN_AREA_RATIO × W × H` (default 1 %) | `CORNER_AREA_TOO_SMALL` |
| 8 | Every interior angle in `[CORNER_MIN_ANGLE_DEG, 180 − CORNER_MIN_ANGLE_DEG]` (default 25°–155°) | `CORNER_ANGLE_INVALID` |
| 9 | Computed warp size (`_compute_warp_dimensions`) ≥ 2×2 and passes `validate_image_dimensions()` | `CORNER_OUTPUT_TOO_LARGE` (413) or `CORNER_DEGENERATE` |

Rule 6 is the check that rejects every bad case in the §7.4 probe (bow-tie → mixed signs; concave → mixed signs). Rules 5 and 7 reject the sliver cases. Self-intersection is covered because a self-intersecting quadrilateral cannot have all four same-sign cross products.

Error body example (`details` is machine-readable):

```json
{"success": false, "error": {"message": "Corners are not in top-left, top-right, bottom-right, bottom-left order.", "code": "CORNER_WRONG_ORDER", "details": {"expected_order": ["top_left", "top_right", "bottom_right", "bottom_left"], "coordinate_space": "decoded_pixels"}}}
```

Thresholds are configuration (§24), not hard-coded, because they have not been calibrated against real boards (U4).

### 14.5 Detection output safety — **REQUIRED**

`detect_board_corners()` must run its own best candidate through `validate_corner_quad(...)`. If it fails, the result is downgraded to `not_detected` with a warning instead of returning an invalid suggestion. In practice `isContourConvex` + `order_points()` already yields clockwise convex quads for ordinary shapes; the guard covers the rare extreme-rotation fallback branch of `order_points()`.

### 14.6 Preview strategy — decision **D4**

| Approach | What it gives | Trade-offs |
|---|---|---|
| A. Review image + corner coordinates (client draws overlay) | Cheap (one 0.4 MB download), instant handle dragging, works offline between calls | Does not show the true warped result |
| B. Server-rendered rectified preview only | Shows the real result | Cannot be edited directly; a network round-trip per change |
| C. Server-rendered overlay image | Server draws the polygon | Useless for editing (client must draw handles anyway); wastes bandwidth |
| **A + B (recommended)** | Draw/drag locally on the review image; request a rectified preview when the user pauses or taps "preview" | Two endpoints; B needs debouncing |

**Preview and final rectification are independent operations.** Preview is a stateless POST that never creates a file, a revision or a state change. Final rectification happens only in batch processing. The preview uses the same `warp_to_rectangle()` function as processing, so the user sees what will be produced.

### 14.7 Versioning

| Version | Purpose |
|---|---|
| `analysis_revision` (int, starts 1) | Increments only if the image is re-analysed. Included in the review image `ETag`. |
| `detector_version` (string) | Names the detection algorithm build (`rectify.canny-quad.v1`), so stored suggestions can be identified after an algorithm change. |
| `review_revision` (int) | Per-image optimistic concurrency token for approvals. |
| collection `revision` | Collection-wide token for finalize/process. |

### 14.8 `review` block in `ImageView`

```json
"review": {
  "coordinate_space": "decoded_pixels",
  "corner_order": ["top_left", "top_right", "bottom_right", "bottom_left"],
  "decoded": {"width": 4000, "height": 3000},
  "review_image": {"url": "/api/v1/collections/{cid}/images/{iid}/review-image", "width": 2048, "height": 1536, "scale": 0.512},
  "detection": {"status": "detected", "score": 0.6095, "area_ratio": 0.64, "confidence": "high", "method": "canny_contour_quad", "detector_version": "rectify.canny-quad.v1", "warning": null},
  "detected_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
  "suggested_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
  "suggested_corners_source": "auto_detected",
  "requires_manual_adjustment": false,
  "approved_corners": null,
  "corners_source": null,
  "corners_user_adjusted": false,
  "reviewed_at": null,
  "preview_url": "/api/v1/collections/{cid}/images/{iid}/preview"
}
```

`confidence`: `high` / `low` / `none`. A detection is `low` when `area_ratio < DETECTION_LOW_CONFIDENCE_AREA_RATIO` (default 0.10) and `requires_manual_adjustment` is then `true` as a hint; `none` when not detected (and always `requires_manual_adjustment: true`). These thresholds are **uncalibrated** (U4).

### 14.9 Handling unsuccessful detection — **REQUIRED**

1. Detection returns `None` → `detection.status = "not_detected"`, `detected_corners = null`, `suggested_corners` = full frame `[[0,0],[W,0],[W,H],[0,H]]`, `suggested_corners_source = "full_frame_default"`, `requires_manual_adjustment = true`.
2. Unexpected detector exception → `detection.status = "error"`, same fallback, warning recorded, **image is still registered** (analysis failure never blocks upload; the user can still draw corners or accept the full frame).
3. Approving with the full-frame default is valid and is the equivalent of today's "no board → keep original" fallback (`corners_source = "full_frame_default"`; processing runs with these corners, which produce an unmodified-size rectified image).

### 14.10 Prevention of double rectification — **REQUIRED invariants**

1. Approval stores **corners only**; no rectified pixels are stored before processing.
2. `run_pipeline()` always decodes the **original** bytes and runs the geometry stage **once**; its `rectified.png` is the only warped artifact.
3. Preview output is never fed to any pipeline stage.
4. A retry re-runs from the original bytes, never from `rectified.png`.
5. Test: a spy on `warp_to_rectangle` must record exactly one call per processed image (§22).

---

## 15. Processing Pipeline Refactoring Strategy

### 15.1 Seams in the existing `run_pipeline()` — EXISTING

| Lines (`orchestrator.py`) | Block | Observation |
|---|---|---|
| 248–252 | Validate ID, config, upload size | Pure validation |
| 257–299 | Stage 1 decode + `OriginalImageMetadata` | Self-contained; same logic is needed for review-time analysis |
| 307–349 | Stage 2 geometry: `rectify_board(decoded, manual_corners=config.manual_corners)` | The one place where `manual_corners` enters. Approved corners can arrive here with no code change. |
| 351–396 | Stage 3 enhancement | No dependency on how rectification happened |
| 398–431 | Stage 4 segmentation (optional) | Warning-only failure |
| 433–477 | Stage 5 compression | |
| 479–609 | Stage 6 storage (original written here) | Rewrites the original; harmless but redundant for collection images |
| 611–692 | Metrics, `PipelineResult`, metadata write | `metadata_saver` injectable |

### 15.2 Options — decision **D6**

| Option | Description | Assessment |
|---|---|---|
| A. Extend `run_pipeline()` with an approval / pause mechanism | Add review hooks inside the function | Rejected. Mixes a human-in-the-loop wait into a 692-line synchronous function; a pause cannot be expressed without threads or callbacks. |
| **B. Collection runner calls `run_pipeline()` per approved image (recommended)** | Phase A uses new, small analysis functions; Phase C calls the existing pipeline with `manual_corners = approved_corners` | Lowest risk, zero duplicated CV code, preserves Contracts A–D, reuses timeline, metrics, storage and failure persistence. Needs only two tiny additive changes (§15.4). |
| C. Decompose `run_pipeline()` into stage functions and compose both flows | Cleaner long term | Large refactor of working, well-tested code with ~290 lines of repeated failure-handling blocks; not needed for this feature. **OPTIONAL** later. |
| D. Redesign around a job graph/workflow engine | | Over-engineered for a single-node service. Rejected. |

### 15.3 Phase mapping and the "where does the warp happen?" decision — **D5**

| Phase | Work | Existing code reused | New code |
|---|---|---|---|
| **A. Preparation** (upload request) | validate → decode → detect corners → build review image → persist original + review image + review record | `validate_upload_size`, `decode_image`, `validate_rgb_image`, `resize_image`, `encode_image`, `save_original`, `OriginalImageMetadata`, **detection code inside `rectify.py`** | `detect_board_corners()` (extracted), `pipeline/review.py::analyze_image` |
| **B. Approval** | validate corners → store `approved_corners` | `_compute_warp_dimensions`, `validate_image_dimensions` | `validate_corner_quad()`, review-record update |
| **C. Batch** | per approved image: geometry (**single warp**) → enhancement → segmentation → compression → storage → metadata | **entire `run_pipeline()`** | `BatchRunner` |
| **D. Results** | assemble ordered views; build PPTX | `build_output_urls`, `get_processed_variant`, schemas | `collection_service`, `collection_export_service` |

**Recommendation: Phase B stores the corners and does not warp; the only warp happens in Phase C.**

| Alternative | Why not |
|---|---|
| Warp at approval and store `rectified.png` early | Creates a second code path that must feed an already-rectified image into the pipeline while skipping its geometry stage — exactly the double-rectification hazard — and requires a pipeline "start from stage 3" entry that does not exist. |
| Warp at approval and re-warp in Phase C | Doubles work and risks applying the transform twice. |
| **Defer (chosen)** | Approval is a cheap, idempotent JSON write; `run_pipeline()` stays the single owner of rectification; `rectified.png` and the stage timeline stay contract-correct (stage 2 is truly executed during processing). |

### 15.4 Minimal required changes to existing pipeline code — PROPOSED, **REQUIRED**

All are additive with defaults that preserve today's behaviour.

| Change | File | Detail | Reason |
|---|---|---|---|
| `uploaded_at` keyword | `pipeline/orchestrator.py` `run_pipeline(..., uploaded_at: datetime \| None = None)` | Pass to `TimelineTracker(uploaded_at=uploaded_at)` | Timeline reports the real upload time for collection images (gap G18). `TimelineTracker` already supports it. |
| `corners_user_adjusted` field | `pipeline/config.py` `PipelineConfig.corners_user_adjusted: bool = True` | After the geometry stage: `manual_correction = geo_meta["manual_correction"] and config.corners_user_adjusted`; write the corrected value into `geo_meta` before `tracker.complete_stage`, and into `PipelineMetrics.manual_correction` | Distinguish "user adjusted" from "user accepted detection" (O6, gap G19). Default `True` keeps the existing upload behaviour unchanged. |
| `metadata_saver` wrapper | none (parameter already exists) | Runner supplies a wrapper adding the `collection` back-reference | §12.5 |

**OPTIONAL**: an `original_already_stored: bool = False` keyword to skip the redundant atomic rewrite of ≤ 10 MB original bytes. Not recommended initially — it touches the failure handler `_persist_failure_state`, which also writes the original, for little gain.

### 15.5 Geometry module refactor — PROPOSED, **REQUIRED**

`backend/app/processing/geometry/rectify.py`. No algorithm changes; the existing code is moved behind clearer function boundaries.

| New/changed function | Signature | Source of its body |
|---|---|---|
| `detect_board_corners` | `(image_rgb) -> tuple[np.ndarray \| None, dict]` | Lines 312–329 (`_preprocess_for_board_detection` → `_detect_board_candidates` → select) moved verbatim. Returns ordered TL,TR,BR,BL `float32` or `None`, plus `{"score", "area_ratio", "candidate_count", "method", "detector_version"}`. `_select_best_candidate` gains a sibling returning `(points, score)`; the existing return contract of the old one is kept. |
| `validate_corner_quad` | `(corners, width, height, *, coordinate_space="decoded_pixels", reorder=False) -> np.ndarray` | Generalises `_validate_manual_corners` and adds rules 5–8 of §14.4. `reorder=True` calls `order_points` first (legacy lenient path). |
| `compute_output_size` | `(ordered_corners) -> tuple[int, int]` | Public wrapper of `_compute_warp_dimensions`. |
| `warp_to_rectangle` | `(image_rgb, ordered_corners) -> np.ndarray` | `rgb_to_bgr` + `_warp_perspective` + `bgr_to_rgb`. Used by final processing **and** preview. |
| `rectify_board` | **unchanged signature and return contract** | Re-implemented as: manual → `validate_corner_quad(..., reorder=True)` + `warp_to_rectangle`; auto → `detect_board_corners` + `warp_to_rectangle`; unchanged fallback metadata. |

Behavioural guarantees:

- The five rectification tests in `test_cv_integration.py` (`order_points`, synthetic detect+warp, real sample, no-board fallback, manual corners) and the pipeline tests must pass **without modification**.
- A golden test asserts `warp_to_rectangle(img, detect_board_corners(img)[0])` is byte-identical to `rectify_board(img)[0]` for the synthetic scene.
- The legacy manual path (`reorder=True`) additionally rejects **concave** quads and tiny slivers that it silently accepted before (probe, §7.4). This is a deliberate correctness fix needing owner approval (U5); the existing test inputs remain valid.

`geometry/__init__.py` exports the new names. `crop.py`, `resize.py`, `rotate.py` are untouched; `resize_image` is reused for review-image downscaling.

### 15.6 Review module — PROPOSED

New file `backend/app/pipeline/review.py` (orchestration of CV modules; contains no algorithms, matching the rule that orchestration stays outside `processing/`).

```python
@dataclass(frozen=True, slots=True)
class ReviewAnalysis:
    original: OriginalImageMetadata           # reused dataclass
    review_jpeg: bytes
    review_width: int
    review_height: int
    scale: float                              # review_width / decoded_width
    detection: dict[str, Any]                 # §10.4 detection block
    timings_ms: dict[str, float]              # perf_counter_ns based
    warnings: list[str]

def analyze_image(content: bytes, filename: str, image_id: str) -> ReviewAnalysis: ...

def render_rectified_preview(
    review_jpeg: bytes, corners_decoded_px: np.ndarray, decoded_size: tuple[int, int],
    max_edge: int,
) -> tuple[bytes, dict[str, int]]: ...         # JPEG bytes, {"preview_width","preview_height","final_width","final_height"}
```

`analyze_image` steps: `validate_upload_size` → `decode_image` (+ `validate_rgb_image`) → `detect_board_corners` (caught; any exception → `status: "error"` + fallback) → validate the detected quad (§14.5) → downscale with `resize_image(..., interpolation="area")` when `max(W,H) > REVIEW_IMAGE_MAX_EDGE` → `encode_image(..., "JPEG", quality=REVIEW_IMAGE_JPEG_QUALITY)`. Timings use `time.perf_counter_ns()`; `analyzed_at` uses `timeline.utc_now()`.

### 15.7 Timeline and metrics reuse

| Item | Treatment |
|---|---|
| Six-stage timeline (Contract C) | **Unchanged.** Produced by `TimelineTracker` inside `run_pipeline()` for each processed image. |
| Analysis timing | Stored separately in `analysis.timings_ms` (§10.4); **not** added as pipeline stages. |
| Wall-clock vs monotonic | Durations use `perf_counter_ns` (existing rule). Persisted ISO timestamps are for display only; ordering uses `upload_index`, never timestamps. |
| Per-image metrics | Existing `PipelineMetrics` unchanged and returned in `ImageView.metrics`. |
| Collection-level metrics | Derived on read, not stored: sums of `compressed_size_bytes`, `input_size_bytes`, per-image `total_duration_ms`; `wall_clock_ms` from `processing_started_at`/`processing_completed_at` (labelled `duration_source: "wall_clock"` because a monotonic counter cannot survive a restart). **OPTIONAL** block `ProcessingSummary`. |

---

## 16. Batch Processing Orchestration

### 16.1 Execution model options — decision **D7**

Measured cost per 12 MP image is roughly 1–2.5 s of CPU (§6.5). A 50-image collection is therefore 1–2 minutes of work.

| Option | Verdict |
|---|---|
| Synchronous inside `POST /process` | **Rejected.** A 1–2 minute HTTP request will hit mobile and proxy timeouts, cannot report progress, and dies with a dropped connection. |
| FastAPI `BackgroundTasks` | **Rejected.** Runs after the response, in the same thread pool, with no bound, no persistence and no recovery. |
| `asyncio.create_task` | **Rejected.** CPU-bound OpenCV code would need a thread pool anyway; no persistence. |
| **In-process `ThreadPoolExecutor` + persisted per-image state + startup recovery (recommended)** | OpenCV and NumPy release the GIL, so 2 workers give real parallelism; state survives restarts; no new infrastructure; testable with an inline mode. |
| `ProcessPoolExecutor` | Not needed; adds pickling of large arrays and Windows spawn cost. **OPTIONAL** only if GIL contention is measured. |
| Celery / RQ / Redis / broker | **Not justified.** Single node, local filesystem storage, ~1–2 s tasks, no multi-host requirement. Adds operational burden and a second persistence system. |
| SQLite-backed queue | Reasonable later; unnecessary while one process owns all state (U10). |

### 16.2 Runner design — PROPOSED (`services/batch_runner.py`)

```mermaid
sequenceDiagram
    participant C as Client
    participant API as POST /process
    participant S as collection_service
    participant R as BatchRunner (ThreadPoolExecutor)
    participant P as run_pipeline
    participant FS as storage
    C->>API: POST /collections/{cid}/process
    API->>S: start_processing(cid)
    S->>FS: lock: approved images → queued; collection → processing; write
    S->>R: submit(cid) (image_ids ordered by upload_index)
    API-->>C: 202 {status: processing}
    loop each queued image (≤ BATCH_MAX_WORKERS at a time)
        R->>FS: lock: image → processing, started_at
        R->>FS: read original bytes
        R->>P: run_pipeline(bytes, filename, image_id, config(manual_corners=approved), uploaded_at, metadata_saver=wrapper)
        alt success
            P-->>R: PipelineResult
            R->>FS: lock: image → completed (drop result arrays)
        else SnapNoteError or Exception
            R->>FS: read failure metadata error {stage, message}
            R->>FS: lock: image → failed {stage, message}
        end
        R->>FS: lock: if no queued/processing left → set terminal collection status
    end
    C->>API: GET /collections/{cid}/progress (poll)
```

Per-image job rules:

1. Build `PipelineConfig` from the collection options plus `manual_corners = approved_corners` and `corners_user_adjusted = record.corners_user_adjusted`.
2. Call `run_pipeline(content, original_filename, image_id, config, uploaded_at=record.uploaded_at, metadata_saver=wrapper)`.
3. Catch **everything** (`except Exception`): one image's failure never stops the loop and never touches other images' files (each image writes only under its own `image_id`).
4. After the call, keep only a small summary and release the `PipelineResult` (it holds three image arrays — observation O4).
5. On failure, `run_pipeline()` has already deleted partial `processed/{id}/` and written failure metadata with `error: {stage, message}` (EXISTING); the runner copies that into the review record. If no metadata exists (an unexpected early failure), it records `{stage: "unknown", message: "…"}`.

### 16.3 Controlled concurrency

| Setting | Default | Rationale |
|---|---|---|
| `BATCH_MAX_WORKERS` | 1 (configurable) | Measured ≈ +290 MB per concurrent 12 MP job (§6.5). Start with 1 worker in v1 and increase only with memory/load evidence. |
| `BATCH_EXECUTION_MODE` | `threaded` | `inline` runs jobs synchronously on the calling thread for deterministic tests. |
| `BATCH_MAX_INFLIGHT_PIXELS` (**OPTIONAL**) | unset | A pixel-weighted admission control (for example 48 MP in flight) would stop two 40 MP images running together. Worth adding if large images are expected. |
| OpenCV threads (**OPTIONAL**) | unchanged | OpenCV has its own internal thread pool; with N workers consider `cv2.setNumThreads(max(1, cpu_count // N))`. Not verified; measure first. |

The existing single-image upload runs in AnyIO's default pool (up to 40 threads) with **no** bound (EXISTING). A burst of single uploads competes with the runner for CPU and memory; a shared global semaphore is **OPTIONAL**.

### 16.4 Ordering independence

- Submission order is ascending `upload_index`.
- Completion order is whatever the workers produce.
- Every read path sorts by `upload_index`; no result or export logic uses completion time.

### 16.5 Progress

Progress is derived from persisted per-image `processing_status` counts (§13.5.1), so it survives restarts and is identical across polls. There is no in-memory-only progress.

### 16.6 Startup recovery — **REQUIRED**

Run in the app `lifespan` after `initialize_storage()`:

1. Enumerate collection directories (a small new function in `collection_storage`; the existing storage has no listing helper).
2. For `deleting` collections: complete the delete.
3. For `processing` collections: set images in `processing` back to `queued` (record `recovered_at`), re-submit all `queued` images in `upload_index` order. If no `queued`/`processing` remain (crash between the last image and the status write), compute the terminal status.
4. `ready_for_processing` and earlier states need no action.
5. Optional sweep of orphan files (§12.4) and stale `snapnote_*` temp exports.

Re-running an interrupted image is safe: `run_pipeline()` writes variants atomically and replaces any partial result; its failure path removes partial output.

### 16.7 Retry

`POST /process {"retry_failed": true}` re-queues only `failed` images and increments `processing.attempt`. Completed images are never re-run, so retries cannot create duplicate outputs. Thumbnails of re-queued images are invalidated.

### 16.8 Shutdown and disconnects

- Processing is independent of the HTTP connection (202 returned immediately); a client closing the app does not stop it.
- On shutdown, `executor.shutdown(wait=False, cancel_futures=True)`; persisted state plus §16.6 recovery handles whatever was interrupted. `uvicorn --reload` (documented dev command) restarts the process on any file change; recovery makes that safe.

---

## 17. Error Handling and Recovery

### 17.1 Error model changes — PROPOSED, **REQUIRED**

| Change | File | Detail |
|---|---|---|
| `SnapNoteError(message, status_code=500, *, code=None, details=None)` | `core/exceptions.py` | Adds optional attributes; existing call sites untouched. |
| Handler emits `code`/`details` only when set | `main.py` `snapnote_exception_handler` | Existing responses stay byte-identical: `{"success": false, "error": {"message": "…"}}`. |
| `RequestValidationError` handler | `main.py` | Returns the SnapNote envelope with `code: "VALIDATION_ERROR"` and `details.errors`, status **422**. This changes the body of today's default `{"detail": [...]}` 422 for **all** routes (a client-visible change; no existing test asserts 422, verified by grep). Owner approval needed (U6). |
| Error ID safety | all | Never include absolute paths, stack traces or exception reprs. The existing `general_exception_handler` already returns the generic `"Internal server error"`. |

### 17.2 Per-image failure information

`ImageView.error = {"stage": "geometry"|"enhancement"|"compression"|"storage"|"unknown", "message": "…"}`, sourced from the pipeline failure metadata (EXISTING field `error.stage/message`). Segmentation problems appear in `warnings`, never as `error`, matching the existing rule.

### 17.3 Failure and recovery matrix

| Operation | Failure | State afterwards | Client action |
|---|---|---|---|
| Upload file: decode fails | 400/413/415 for that file; nothing stored | Other files unaffected | Show per-file error; offer retake |
| Upload: detection throws | Image registered with `detection.status = "error"`, full-frame suggestion | `in_review` | User draws corners manually |
| Upload: storage write fails | 500 for that file; partial files cleaned; no review record | Not registered | Retry (same `client_upload_id`) |
| Approve: invalid corners | 400 `CORNER_*`; no change | Unchanged | Fix corners |
| Approve: network lost | Unknown | Replay is safe (idempotent) | Repeat the PUT |
| Finalize: unreviewed images | 409 `UNREVIEWED_IMAGES` | `reviewing` | Review/delete remaining |
| Process: one image fails | Image `failed`, others continue | Collection ends `partially_completed` | Show error; `retry_failed` |
| Process: all fail | Collection `failed` | | Show errors; retry or delete |
| Process: server restarts | §16.6 recovery | Continues | Keep polling |
| Metadata JSON unreadable for one image | That image reported `failed` with `ARTIFACTS_MISSING`/`METADATA_INVALID`; the rest of the collection still renders | | Retry or delete |
| Manifest unreadable | 500 `COLLECTION_CORRUPT` (generic message) | Logged server-side | Delete collection |
| Export fails | 500 generic; temp file removed | Unchanged | Retry |
| Delete interrupted | `deleting` marker; startup finishes it | | Treat later 404 as success |

### 17.4 Cleanup rules

| Artifact | Rule |
|---|---|
| Orphan originals/review images without a review record | Remove at startup when older than 1 hour (**OPTIONAL**). |
| Idle collections | Delete collections whose `updated_at` is older than `COLLECTION_IDLE_TTL_HOURS` (default 72) and not `processing` (**OPTIONAL**, startup + periodic). |
| Temp exports | Sweep `snapnote_*.pptx`/`snapnote_*.pdf` in the system temp dir older than 1 hour at startup (**OPTIONAL**, §19.9). |

---

## 18. Collection Results Retrieval

### 18.1 Single request — **REQUIRED**

`GET /api/v1/collections/{collection_id}` returns the whole ordered result (§13.5). The client needs no second request to render the grid, counts, progress and per-image errors.

### 18.2 Assembly algorithm

1. Read `collection.json` (one file). 400/404/500 as defined.
2. Read every `images/*.review.json`, sort by `upload_index`.
3. For each approved image with `processing_status ∈ {completed, failed}` read `metadata/{image_id}.json`; build `outputs` with the existing `build_output_urls()`, `metrics` and `warnings`. If it is missing or invalid, mark that image failed (`ARTIFACTS_MISSING`/`METADATA_INVALID`); never raise for the whole collection.
4. Compute `counts`, `review_progress`, `processing_progress`, `export` from the records.
5. For `view=summary`, omit `timeline` and `stages`.

Cost: 1 + N small JSON reads (+ N for processed images). Acceptable for ≤ 50 images.

### 18.3 Individual image endpoints — are they necessary?

| Need | Endpoint | Verdict |
|---|---|---|
| Full timeline/stages for one image | `GET …/images/{iid}` (§13.7) | **REQUIRED** for the per-image viewer without bloating the grid payload |
| Stage images | existing `/processing/{id}/{variant}` | Reused |
| Original before processing | `…/original` | **REQUIRED** |
| Grid thumbnails | `…/thumbnail` | **REQUIRED** (grid performance) |

### 18.4 Rules

- Order is always `upload_index` ascending.
- Rejected images appear as tombstones (`review_status: "rejected"`, no URLs) so that "uploaded 5 / rejected 1" is explainable and positions never shift.
- Failed images appear with `error`; nothing is silently dropped.
- `outputs.segmented` is `null` when segmentation was disabled or failed (existing behaviour of `build_output_urls`).

---

## 19. PowerPoint Export Architecture

### 19.1 Endpoint

`GET /api/v1/collections/{collection_id}/download/pptx` — **PROPOSED**. Fits the existing convention `GET …/download/{format}` (§13.2).

### 19.2 Selection rules — **REQUIRED**

An image becomes a slide when **all** hold:

1. `review_status == "approved"` (rejected tombstones never qualify).
2. `processing_status == "completed"`.
3. A compressed file exists, found with the existing `get_processed_variant(image_id, "compressed")`.

Slides are emitted in ascending `upload_index`. Selection is taken as a **single snapshot** (list of `(image_id, upload_index, path)`) while the export counter is registered; the build iterates that list only, and `slide_count == len(snapshot)` is asserted. If a snapshot file disappears before it is read, the export **fails** (never silently skips).

### 19.3 Library evaluation — decision **D8**

`python-pptx` is **not installed** (`pip show python-pptx` → *not found*) and **not** in `requirements.txt`. Nothing was installed.

| Candidate | License | Dependencies | Maintenance | Python 3.10 / Pillow 11 / NumPy 2 | Verdict |
|---|---|---|---|---|---|
| **`python-pptx`** | MIT | `lxml`, `Pillow`, `XlsxWriter`, `typing_extensions` | Mature, widely used; release cadence is slow (latest reported `1.0.2`; verify on PyPI before pinning) | Reported to support Python ≥ 3.8 incl. 3.10; requires `Pillow ≥ 3.3.2` (project pins 11.2.1 — compatible); does not use NumPy | **Recommended** |
| Hand-written OOXML (`zipfile` + templates) | n/a | none | Self-maintained | n/a | Rejected: high correctness and compatibility risk, no benefit |
| `aspose-slides` | Commercial | Native | Vendor | n/a | Rejected: licensing cost |
| LibreOffice headless conversion | MPL | Large external binary | Vendor | n/a | Rejected: heavy runtime, deployment complexity |

Facts above that come from web research (`1.0.2`, Python ≥ 3.8, dependency list, MIT) must be re-verified by the implementing agent when it pins the dependency. Pillow compatibility with the existing pin should be confirmed with `pip install --dry-run` or a fresh virtual environment, then the full suite re-run.

**Compatibility caveat to verify:** `python-pptx` embeds supported images (JPEG, PNG, GIF, BMP, TIFF, WMF) as-is without re-encoding. WebP is, to the best of this audit's knowledge, **not** a type it recognises, and PowerPoint's own WebP support depends on the version. The export service must therefore **transcode `compressed.webp` to PNG in memory** (lossless, no second lossy generation) and embed JPEG/PNG directly. This must be confirmed by a test with a WebP-output collection (U8).

### 19.4 Slide design — **REQUIRED**

| Property | Value |
|---|---|
| Slide size | 16:9, 13.333 in × 7.5 in = **12 192 000 × 6 858 000 EMU**, set explicitly (python-pptx's default template is 4:3) |
| Layout | Blank layout of the default template (`slide_layouts[6]`) |
| Content | One picture per slide; no text boxes |
| Margin | 0.25 in (228 600 EMU) on all sides |
| Fit | "Contain": `scale = min(avail_w / img_w, avail_h / img_h)`; width and height both derived from the **same** scale, so aspect ratio is preserved exactly; image centred horizontally and vertically; no cropping; upscaling allowed so small images fill the slide |
| Background | Default (white) |
| Image data | Compressed file bytes embedded unchanged (JPEG/PNG); WebP → PNG transcode |
| Dimensions source | Header read of the compressed file with Pillow (`Image.open(...).size`, no full decode); fall back to `variants.compressed.width/height` from metadata |
| Alt text | `"SnapNote image {display_position}"` (does not leak filenames) — OPTIONAL |
| Document properties | `title = collection name or "SnapNote presentation"`, `author = "SnapNote"` |
| Orientation | Compressed output is produced from an already-upright array and contains no EXIF; PowerPoint ignores EXIF, so no rotation handling is needed (confirm in test) |

### 19.5 Generation flow

```mermaid
sequenceDiagram
    participant C as Client
    participant E as endpoint download_pptx
    participant X as collection_export_service
    participant S as collection_storage
    participant PS as processing_service
    participant T as temp file
    C->>E: GET /collections/{cid}/download/pptx?require_complete=false
    E->>X: run_in_threadpool(build_collection_pptx, cid, require_complete)
    X->>S: validate ID, load collection (404 if missing)
    X->>X: require status completed or partially_completed (else 409 COLLECTION_NOT_READY)
    X->>S: lock: active_exports += 1, snapshot selection
    X->>PS: get_processed_variant(image_id, "compressed") per approved completed image
    X->>X: apply export policy (§19.6)
    X->>T: mkstemp(prefix="snapnote_", suffix=".pptx"); build; save; close
    X->>S: lock: active_exports -= 1 (also in finally)
    X-->>E: (temp_path, filename, slide_count, excluded)
    E-->>C: FileResponse(temp_path, headers..., background=BackgroundTask(os.unlink))
```

Temp-file lifecycle reuses the **verified** pattern in `export_service.generate_pdf_export()`: `tempfile.mkstemp`, write through `os.fdopen`, close before returning (Windows-safe), delete on any failure, and `BackgroundTask(os.unlink, path)` after the response.

### 19.6 Export policy — decision **D9**

| Collection status | Outcome |
|---|---|
| `created`, `reviewing`, `ready_for_processing` | 409 `COLLECTION_NOT_READY` |
| `processing` | 409 `COLLECTION_NOT_READY` |
| `completed` | 200, `X-SnapNote-Export-Partial: false` |
| `partially_completed` | 200 by default (≥ 1 slide), `X-SnapNote-Export-Partial: true`, `X-SnapNote-Excluded-Count: n`; **409 `EXPORT_INCOMPLETE`** when `require_complete=true` |
| `failed` (zero completed) | 409 `NO_EXPORTABLE_IMAGES` |
| Unknown ID | 404 `COLLECTION_NOT_FOUND`; malformed ID 400 |
| Zero approved images | 409 `NO_APPROVED_IMAGES` (cannot occur after a valid finalize) |

**Why partial export is allowed by default:** the user has already approved the images; a single failed photograph should not block getting the other nine slides. Nothing is hidden: the headers, the `export` block (`partial`, `excluded[]` with reasons) in the collection view and the per-image `error` all say what is missing. **Alternative:** always require every approved image to complete — stricter and simpler to reason about, but one persistent failure would block the primary export entirely, forcing the user to delete the failed image first. The `require_complete=true` query parameter gives clients that behaviour on demand. The Android client should read `export.partial` before downloading and warn the user.

### 19.7 Generate on every download vs cache — decision

| Strategy | Assessment |
|---|---|
| **On demand, no persistent cache (recommended)** | Matches the existing PDF export (temp file, deleted afterwards); no invalidation logic for retries, deletions or reprocessing; no duplicated storage. Build cost is I/O-bound reading ≤ 50 compressed files (est. 1–3 s for 20 images; not measured). |
| Generate once and cache under `collections/{cid}/exports/` | Saves repeat builds and could serve repeated downloads, but needs a fingerprint over `(image ids, compressed sizes, mtimes)` and invalidation on retry/delete, and doubles the stored bytes. **OPTIONAL** if profiling shows repeated downloads. |
| Pre-generate on completion | Burns CPU/disk for collections never exported. Rejected. |

Resume note: even if cached, the file would not be byte-stable across rebuilds (zip entry timestamps), so mid-download resume (`Range`) works only against one cached file. Starlette `FileResponse` already supports `Range` (EXISTING, verified), so a future cache gets resume support for free.

### 19.8 Naming and headers

| Item | Value |
|---|---|
| Filename | `SnapNote_{collection_id}.pptx` |
| `Content-Type` | `application/vnd.openxmlformats-officedocument.presentationml.presentation` |
| `Content-Disposition` | `attachment; filename="SnapNote_{collection_id}.pptx"` (same quoting as existing exports) |
| Extra headers | `X-SnapNote-Slide-Count`, `X-SnapNote-Export-Partial`, `X-SnapNote-Excluded-Count` |

### 19.9 Failure handling and large collections

| Situation | Handling |
|---|---|
| Incomplete collection | 409 `COLLECTION_NOT_READY` |
| Failed images | Excluded and reported (partial export) or 409 with `require_complete=true` |
| Missing compressed file for a completed image | Treated as excluded (`compressed_missing`) at **selection** time; a file that vanishes **after** the snapshot fails the export (500 `EXPORT_FAILED`) — never silently skipped |
| Invalid collection ID | 400 |
| Empty collection | 409 |
| Large collection | Image count capped by `COLLECTION_MAX_IMAGES` (default 50). `python-pptx` keeps embedded blobs in memory until `save()`: peak ≈ sum of compressed file sizes. 50 × ~4 MB JPEG (the 12 MP measurement) ≈ 200 MB; PNG/lossless outputs can be several times larger, so PNG-format collections are the main memory/size risk (U7). |
| Memory pressure | Images added sequentially from files; no extra decoded copies except the WebP→PNG transcode (one image at a time). |
| Temp file cleanup | `BackgroundTask(os.unlink)`; failure path deletes immediately. **Risk:** if the client disconnects mid-download Starlette may not run the background task, leaking the temp file (same exposure exists for the current PDF export; to be confirmed with a disconnect test). Mitigation: startup/periodic sweep of stale `snapnote_*` temp files (§17.4). |
| Client disconnect | No server state to repair; the temp file is removed by the task or the sweep. |
| Collection deleted during export | `active_exports` counter blocks the delete with 409 `COLLECTION_BUSY`; after the build the download is independent of storage. |

### 19.10 Backward compatibility of existing exports

`GET /processing/{image_id}/download/image` and `…/download/pdf` stay **unchanged**. They still work for any completed collection image, power the per-image viewer, and are not removed. The collection PPTX becomes the **primary** export in the future client; no justification exists for deleting the single-image exports.

### 19.11 New files for export

| File | Responsibility |
|---|---|
| `backend/app/services/collection_export_service.py` | Selection snapshot, policy, `python-pptx` assembly, temp-file lifecycle. Keeps `export_service.py` (image/PDF) small and unchanged. |
| (shared helper) | `_safe_delete` is currently private to `export_service.py`; either import it or move to `app/utils`. |

---

## 20. Future Android Client Integration Requirements

> **Scope statement.** The Android application's source code is **not** in this workspace and was neither searched for nor inspected. This section is derived only from the functional requirements in the brief and the **proposed** backend contract in §13–§19. It describes what a separate native Android (Java/XML) client will need from the backend. It contains no Android code and makes no claims about the existing app.

### 20.1 End-to-end client flow

```mermaid
sequenceDiagram
    participant U as User
    participant A as Android client
    participant B as SnapNote backend
    U->>A: Select photos / capture photos
    A->>B: POST /collections
    B-->>A: collection_id
    A->>A: persist collection_id locally
    loop each file or chunk (≤ 10 files)
        A->>B: POST /collections/{cid}/images (files, client_upload_ids)
        B-->>A: per-file results with detected corners + review_image URL
    end
    loop each image in upload order
        A->>B: GET review-image (JPEG, upright)
        A->>A: draw polygon from suggested_corners, user drags 4 handles
        opt user pauses or taps Preview
            A->>B: POST …/preview {corners}
            B-->>A: rectified preview JPEG
        end
        alt Approve
            A->>B: PUT …/approval {corners}
        else Delete
            A->>B: DELETE …/images/{iid}
        end
        B-->>A: review_progress ("3 / 5 images reviewed")
    end
    A->>B: POST /collections/{cid}/finalize {expected_revision}
    A->>B: POST /collections/{cid}/process
    B-->>A: 202 processing
    loop every 1–2 s
        A->>B: GET /collections/{cid}/progress
    end
    A->>B: GET /collections/{cid}
    B-->>A: ordered results (URLs, metrics, errors, export info)
    A->>B: GET thumbnails for grid
    U->>A: open an image
    A->>B: GET original / rectified / enhanced / segmented? / compressed
    U->>A: Export
    A->>B: GET /collections/{cid}/download/pptx
    B-->>A: .pptx attachment
```

### 20.2 Interaction-to-contract mapping

| # | Client interaction | Backend contract | Data the backend must expose |
|---:|---|---|---|
| 1 | Create a collection | `POST /collections` | `collection_id`, `options`, `revision` |
| 2 | Select or capture multiple photographs | (client-local) | — |
| 3 | Upload photographs | `POST /collections/{cid}/images` | Per-file `status`, `image_id`, `upload_index`, error `code`; support for `client_upload_ids` |
| 4 | Retrieve rectification previews | `GET …/review-image`, `POST …/preview` | Upright review JPEG; rectified preview JPEG with `X-Final-*` size |
| 5 | Display four-corner boundaries | `ImageView.review` | `suggested_corners`, `detected_corners`, `detection.status/confidence`, `requires_manual_adjustment`, `decoded` and `review_image` sizes + `scale`, `corner_order`, `coordinate_space` |
| 6 | Manual corner adjustment | (client touch UI) → `POST …/preview` | Machine-readable `CORNER_*` errors with `details` |
| 7 | Approve or delete each photograph | `PUT …/approval`, `DELETE …/images/{iid}` | Updated `review_progress`, `counts`, `collection_revision` |
| 8 | Show review progress | `review_progress.label/reviewed/total` | Server-computed label |
| 9 | Allow additional photographs before finalization | `POST …/images` while `reviewing` | `status` field; 409 `COLLECTION_NOT_REVIEWABLE` afterwards |
| 10 | Finalize | `POST …/finalize` | `UNREVIEWED_IMAGES` with `details.image_ids` |
| 11 | Start batch processing | `POST …/process` | 202 + `progress_url` |
| 12 | Display processing progress | `GET …/progress` | `processing_progress.percent`, per-image statuses |
| 13 | Retrieve ordered results | `GET /collections/{cid}` | `images[]` ordered by `upload_index`, counts, `export` |
| 14 | Thumbnail grid | `GET …/thumbnail?max_edge=` | `thumbnail_url` per image |
| 15 | Open one image and see stages | `ImageView.outputs`, `variants`, `GET …/images/{iid}` | URLs for original, rectified, enhanced, segmented (nullable), compressed |
| 16 | Download the complete PPTX | `GET …/download/pptx` | `export.pptx_available/partial/excluded`; attachment headers |

### 20.3 Individual image viewer — required stage list

The viewer keeps the stages **Original → Rectified → Enhanced → Segmented (if available) → Compressed**. `outputs.segmented` is `null` when segmentation was disabled or failed; the client must tolerate its absence. All five URLs are given in `ImageView.outputs`.

### 20.4 Responsibilities

| Backend responsibilities | Android client responsibilities |
|---|---|
| Image decoding, EXIF orientation, corner detection, validation | Camera and document-picker interaction |
| Perspective rectification, enhancement, segmentation, compression | Local image selection and chunking uploads (≤ 10 files per request) |
| Storage of originals, review images and results | Touch-based rectification overlay and corner dragging |
| Review/processing state machines and ordering | Review controls (approve / delete / next) |
| Progress computation and labels | Progress indicators and polling |
| Validation with machine-readable errors | Thumbnail grid and image viewer |
| PPTX generation and partial-export flags | Triggering and saving the PPTX download; warning the user when `export.partial` is true |
| Idempotent endpoints and revisions | Generating `client_upload_id`s, persisting `collection_id`, retry logic |

### 20.5 Client-facing behavioural rules the contract imposes

1. **Draw on the review image, not the original.** Corners are in `decoded_pixels` of the EXIF-upright image. Convert review-pixels to decoded pixels with `1 / scale`, or send `normalized` coordinates.
2. **Send corners as `[top_left, top_right, bottom_right, bottom_left]`.** The server rejects other orders (`CORNER_WRONG_ORDER`) instead of fixing them.
3. **Use `client_upload_id` for every file.** After a network failure, repeat the same request; duplicates are reported, not stored twice.
4. **Re-fetch on `409 REVISION_CONFLICT`.** `GET /collections/{cid}` returns the current revision.
5. **Treat 404 on DELETE as success** (the resource is already gone).
6. **Handle both 400 (domain) and 422 (schema) validation errors**; both use the SnapNote envelope once §17.1 is implemented.
7. **Poll `/progress` every 1–2 s** while `status == "processing"`; stop at `completed`, `partially_completed` or `failed`.
8. **Restore after app restart** by calling `GET /collections/{cid}` with the saved ID: statuses, corners and URLs are all server-side.
9. **Download PPTX as an attachment**; read `X-SnapNote-Export-Partial` and the earlier `export.partial` field. Resume of an interrupted download is not supported (§19.7); restart it.
10. The client should debounce `POST …/preview` while the user drags (≥ 250 ms).
11. The legacy `POST /processing/upload` single-image flow is unchanged and unaffected; the new flow does not use `manual_corners` on it.

---

## 21. Security and Performance

### 21.1 Security posture

| Topic | EXISTING | PROPOSED |
|---|---|---|
| Authentication | None | Collection and image IDs are 128-bit random capabilities. **Do not add a list-collections endpoint** (it would expose everyone's data). Clients store IDs. **OPTIONAL**: an `X-API-Key` FastAPI dependency applied to the `/collections` router (U11). |
| Transport | Not handled by the app | Deploy behind HTTPS. |
| CORS | `ALLOWED_ORIGINS` setting exists, middleware is absent | Irrelevant for a native client; add middleware only if a browser client appears. |
| Path traversal | IDs match `^[0-9a-f]{32}$`; `_ensure_within_base` on every storage path; filenames reduced to a basename | New storage module must reuse the same two checks for `collection_id` and every composed path. |
| Upload content | Pillow decoding with decompression-bomb warning promoted to error; only JPEG/PNG/WEBP; animation rejected | Unchanged; applied per file. |
| Error disclosure | Generic 500 body; messages are user-safe | Keep; `details` must never contain paths or exception text. |

### 21.2 Limits — PROPOSED settings

| Limit | Default | Rationale |
|---|---|---|
| Per-image upload | 10 MB (EXISTING `MAX_UPLOAD_SIZE_MB`) | Unchanged |
| Per-image dimensions | 10 000 × 10 000, 40 MP (EXISTING) | Unchanged |
| Files per upload request | 10 | Bounds request memory (≈ 100 MB worst case with the existing read-into-memory pattern) |
| Images per collection | 50 | Bounds PPTX build memory, processing time (~1–2 min) and storage |
| Collection aggregate bytes | 500 MB | 50 × 10 MB; configurable |
| Idle collection TTL | 72 h | Disk hygiene; U2 |
| Batch workers | 1 (configurable) | Memory (§6.5) |
| Preview `max_edge` | 128–2048 | Bounds CPU per preview |
| Thumbnail `max_edge` | 64–1024 | |

### 21.3 Risk register

| ID | Risk | Impact | Likelihood | Existing mitigation | Proposed mitigation | Priority |
|---|---|---|---|---|---|---|
| R1 | Oversized single upload | Memory/disk | Medium | 10 MB read cap, 413 | Same cap per file | P0 |
| R2 | Unbounded files per request/collection | Memory, disk, long requests | Medium | None | Per-request cap, `COLLECTION_MAX_IMAGES`, aggregate bytes | P0 |
| R3 | Malformed / non-image / unsupported files | Bad data, crashes | High | Pillow verify, format allowlist, 400/415 | Per-file isolation; one bad file never fails the batch | P0 |
| R4 | Decompression bomb / huge dimensions | Memory exhaustion | Low | Warning→error, dimension/pixel caps (also after EXIF transpose) | Unchanged | P0 (kept) |
| R5 | Concurrent processing exhausts memory | OOM/crash | **High** (measured ≈ 8× raw per job; unbounded pool today) | None | `BATCH_MAX_WORKERS=1` (configurable); OPTIONAL pixel budget | P0 |
| R6 | Concurrent updates race on collection state | Lost updates, inconsistent counts | High without locks | None | Per-collection `RLock`, atomic writes, `revision` checks | P0 |
| R7 | Multiple Uvicorn workers corrupt state | Data corruption | Medium (if scaled out) | n/a | Document single-worker constraint; fail-fast startup check is OPTIONAL; SQLite migration trigger U10 | P1 |
| R8 | Crash/restart mid-processing | Stuck `processing` | Medium | Atomic per-file writes | Startup recovery (§16.6) | P0 |
| R9 | One image failure affects batch | Lost work | Medium | Per-image pipeline persistence | Isolated per-image try/except; per-image status; partial success | P0 |
| R10 | Duplicate/retried uploads | Duplicate images | High on mobile networks | None | `client_upload_id` idempotency | P0 |
| R11 | Path traversal via IDs/filenames | Arbitrary file access | Low | Regex IDs + containment checks + basename | Reuse in new module; add traversal tests | P0 |
| R12 | Invalid/degenerate corner input | Distorted or failed rectification | High (accepted today: bow-tie, concave, slivers) | Basic bounds/area checks | `validate_corner_quad` (§14.4) | P0 |
| R13 | EXIF orientation mismatch | Corners applied to wrong orientation | High on phone photos | Decode applies `exif_transpose` | Upright review image + `decoded_pixels` contract | P0 |
| R14 | Temp PPTX/PDF files leak | Disk growth | Medium | `BackgroundTask(os.unlink)` and failure cleanup | Sweep stale `snapnote_*` files | P1 |
| R15 | PPTX build memory (large/PNG collections) | OOM | Medium | None | Image cap; PNG-collection policy U7; sequential embedding | P1 |
| R16 | Interrupted export download | Wasted bandwidth | Medium | `FileResponse` supports Range | Document no resume; OPTIONAL cache | P2 |
| R17 | Long multi-file request timeouts | Failed uploads | Medium | None | ≤ 10 files per request; per-file results; client chunking | P1 |
| R18 | Unauthorised access to a known ID | Data exposure | Low–Medium | None (no auth anywhere) | Random IDs, no list endpoint, OPTIONAL API key | P1 |
| R19 | Disk growth from abandoned collections | Disk exhaustion | Medium | None | TTL cleanup, quotas | P1 |
| R20 | Regression from refactoring `rectify_board` | Breaks existing flow | Medium | 359 passing tests | Behaviour-preserving extraction, golden test, unchanged existing tests | P0 |
| R21 | CPU contention between request pool and runner | Latency spikes | Medium | None | Bounded workers; OPTIONAL shared semaphore | P2 |
| R22 | Legacy delete removes a collection member | Orphan state | Low | n/a | `collection` back-reference guard (§12.5) | P1 |
| R23 | Global 422 envelope change | Client-visible change | Low | n/a | Owner approval U6; additive | P2 |
| R24 | Half-written multi-file state after crash | Orphans | Medium | Atomic single-file writes | Write ordering §12.4 + orphan sweep | P1 |
| R25 | Server restarts under `uvicorn --reload` kill batch jobs | Dev annoyance | High in dev | n/a | Recovery makes it safe | P2 |

### 21.4 Performance expectations (estimates unless marked measured)

| Operation | Estimate | Basis |
|---|---|---|
| Upload analysis, 12 MP | 0.4–0.8 s per image | **Measured** detect+warp 0.24 s (§7.4); decode and JPEG encode estimated |
| Rectified preview | 30–80 ms at 1024–2048 px | Extrapolated; not measured |
| Batch processing, 12 MP | 1–2.5 s per image per worker | **Measured** stage times 0.8 s (synthetic), 1.5 s PNG on noisy input |
| 50-image collection, 2 workers | ~1 min (typical) | Derived |
| PPTX build, 20 images | 1–3 s | Estimated; I/O bound |
| Collection `GET`, 50 images | < 100 ms | Estimated (≈ 100 small JSON reads) |

All estimates must be validated with real photographs during implementation (U4).

---

## 22. Testing and Acceptance Criteria

### 22.1 Existing coverage — verified (359 tests passing)

| Area | Test files (EXISTING) | Coverage notes |
|---|---|---|
| Image contracts | `test_image_contracts.py` | RGB/uint8/contiguity, EXIF post-transpose limits, mask contract |
| Image I/O | `test_image_loader.py`, `test_image_encoder.py` | |
| Geometry | `test_geometry_crop/resize/rotate.py`, `test_cv_integration.py` (rectify) | Detect+warp on a synthetic board, no-board fallback, manual corners (valid, 3 points, collinear, out-of-bounds). **No tests for concave/bow-tie/sliver, no preview, no separate detection.** |
| Enhancement / segmentation / compression | `test_enhancement_*.py`, `test_segmentation_*.py`, `test_compression_*.py`, `test_cv_integration.py` | Adequate |
| Pipeline | `test_pipeline_orchestrator.py`, `test_pipeline_config.py` | Order, hand-off, timeline, no-board, segmentation skipped/failed, fatal failures, storage failure. **No concurrency, no `uploaded_at`, no approval inputs.** |
| Storage | `test_local_storage.py` | Save/get/delete, missing, traversal, allowlists |
| API | `test_processing_upload.py`, `test_processing_extended.py`, `test_processing_lifecycle.py`, `test_api_integration.py`, `test_health.py` | Upload formats, limits, EXIF, byte preservation, metadata, delete, failure metadata, legacy compat |
| Export | `test_export.py` | JPEG/PDF export, headers, cleanup |

Total executed this audit: **359 passed, 1 warning** (Python 3.10.11).

### 22.2 Existing tests requiring modification

| File | Change |
|---|---|
| `tests/conftest.py` | Add a `collection_client` fixture variant: isolated `STORAGE_ROOT`, `BATCH_EXECUTION_MODE=inline`, reset of the lock registry/runner between tests. The existing `client` fixture stays untouched. |
| `tests/test_cv_integration.py` | Keep all existing assertions; **add** golden equivalence, detection-score, strict validation and concave/bow-tie/sliver tests. |
| `tests/test_pipeline_orchestrator.py` | Add tests for `uploaded_at` pass-through and `corners_user_adjusted=False` → `manual_correction=False` while `board_detected=True`. |
| `tests/test_processing_lifecycle.py` | Add: legacy `DELETE /processing/{id}` on a collection member returns 409. |
| `tests/test_local_storage.py` | Add tests for any promoted public atomic-write helper (OPTIONAL). |
| `tests/test_api_integration.py` | No change expected; must still pass (error envelope stays additive). |

### 22.3 New test files — PROPOSED

| File | Purpose |
|---|---|
| `tests/helpers.py` | Shared synthetic-board builders (the same helper is duplicated across three test files today), multi-image generators with distinguishable content, PPTX inspection helpers |
| `tests/test_rectify_review.py` | `detect_board_corners`, `validate_corner_quad`, `warp_to_rectangle`, golden equivalence |
| `tests/test_review_analysis.py` | `analyze_image`, review image, scale, EXIF, detection fallbacks, `render_rectified_preview` |
| `tests/test_collection_storage.py` | Layout, atomic writes, locks, tombstones, traversal, orphan sweep, listing |
| `tests/test_collection_state.py` | Pure transition-table tests |
| `tests/test_collection_lifecycle_api.py` | Create, upload (single/multi), order, revision, finalize, invalid transitions |
| `tests/test_collection_review_api.py` | Review image, preview, approval, rejection, duplicate approval, progress |
| `tests/test_batch_runner.py` | Order, concurrency bound, isolation, partial completion, retry, recovery, inline mode |
| `tests/test_collection_results_api.py` | Ordered results, counts, variant URLs, missing/failed artifacts |
| `tests/test_collection_export_pptx.py` | Slides, order, aspect ratio, policy, headers, cleanup |
| `tests/test_error_envelope.py` | `code`/`details`, 422 wrapping, no path leakage |
| `tests/test_backward_compat.py` | The legacy single-image flow end to end after the refactor |

### 22.4 Critical tests — input, expected output, acceptance

Legend: **E** = existing test, **M** = needs modification, **N** = new.

#### Collection lifecycle

| # | Test | Input | Expected | Acceptance | Type |
|---:|---|---|---|---|---|
| L1 | Create | `POST /collections {}` | 201, 32-hex ID, `status=created`, `counts.uploaded=0`, `images=[]`; `collection.json` exists | Valid ID; manifest on disk; options default | N |
| L2 | Persistence | Create, rebuild app/storage view, `GET` | Same data | Equality of views | N |
| L3 | Multi-upload order | 3 files in one request | `upload_index` 0,1,2 in request order; `results[i].index == i` | Order equals request order | N |
| L4 | Additional upload while reviewing | Upload 2, review, upload 1 more | New image gets index 2; earlier unchanged | Indices stable and monotonic | N |
| L5 | Interleaved uploads | Two threads upload concurrently | Distinct indices, no gaps lost, no overwrites | Set of indices unique; count correct | N |
| L6 | Invalid transitions | Upload after finalize; approve after finalize; process before finalize | 409 with codes in §11.3 | Exact `code` values | N |
| L7 | Idempotent client ID | Same `client_upload_id` twice | Second reply `duplicate`, same `image_id`, one stored original | One file on disk | N |
| L8 | Limits | 51st image; oversize aggregate | 409 `COLLECTION_FULL`; 413 `COLLECTION_SIZE_LIMIT` | Codes and no partial registration | N |
| L9 | Partial multi-upload | 3 files, middle one corrupt | 201; results `accepted, rejected, accepted`; 2 images stored | Others unaffected | N |
| L10 | All files rejected | 2 corrupt files | HTTP of first rejection (400), `details.results` length 2 | Status + details | N |

#### Rectification

| # | Test | Input | Expected | Acceptance | Type |
|---:|---|---|---|---|---|
| C1 | Auto detection | Synthetic board | `status=detected`, corners within 3 px of truth, TL,TR,BR,BL, `score>0` | Tolerance met | N |
| C2 | Missing detection | Uniform image | `not_detected`, `suggested_corners` = full frame, `requires_manual_adjustment=true` | Full frame exact | N |
| C3 | Detector exception | Monkeypatch detector to raise | Image still registered, `status=error`, warning present | Upload returns 201 | N |
| C4 | Golden equivalence | Synthetic scene | `warp_to_rectangle(detect…)` equals `rectify_board()` byte-for-byte | `np.array_equal` | N |
| C5 | Legacy rectify tests | Existing inputs | Unchanged results | All existing cv tests pass **unmodified** | E |
| C6 | Strict validation | Bow-tie, concave, sliver, wrong order, 3 points, NaN, bool, string, out-of-bounds, collinear, tiny angle | 400 with the specific `CORNER_*` code each | One code per case | N |
| C7 | Normalized space | `normalized` corners equal to pixel corners | Same validated corners | Equality within 0.01 px | N |
| C8 | Preview | Valid corners, `max_edge=512` | 200 JPEG, size ≤ 512, `X-Final-*` equals final warp size | Dimensions match; no files created; collection `revision` unchanged | N |
| C9 | Preview invalid corners | Concave | 400 `CORNER_NOT_CONVEX` | No state change | N |
| C10 | EXIF | JPEG with Orientation=6 | Review image upright; `decoded` equals oriented size; corners drawn on review image map to correct content | Pixel check of a marker | N |
| C11 | Scale mapping | 4000×3000 source | `scale = review_w / decoded_w` within 1e-6 | Exact | N |
| C12 | No double rectification | Spy on `warp_to_rectangle` through the batch flow | Called exactly once per processed image; `rectified.png` size equals `X-Final-*` | Count == 1 | N |

#### Approval and review

| # | Test | Expected | Type |
|---:|---|---|---|
| A1 | Approve with corners | 200; `approved_corners` stored; `review_revision` 2; `review_progress` updated; **no** `processed/` or `metadata/{id}.json` created (no processing before finalize) | N |
| A2 | Approve with `use_detected_corners` | Uses detected corners; `corners_user_adjusted=false` | N |
| A3 | `use_detected_corners` without detection | 409 `NO_DETECTED_CORNERS` | N |
| A4 | Duplicate approval (same corners) | 200, `idempotent_replay=true`, revision unchanged | N |
| A5 | Re-approve with new corners | 200, revision +1, new corners stored | N |
| A6 | Reject | 200; tombstone remains; original and review image deleted; other images unaffected; `upload_index` intact | N |
| A7 | Reject twice | 200 both times | N |
| A8 | Approve rejected | 409 `IMAGE_REJECTED` | N |
| A9 | Progress | 5 uploads, 2 approved, 1 rejected → `3 / 5 images reviewed`, `all_reviewed=false` | N |
| A10 | Finalize unreviewed | 409 `UNREVIEWED_IMAGES` with exact IDs | N |
| A11 | Finalize policies | `reject` rejects undecided; `approve_detected` approves detected only | N (OPTIONAL) |
| A12 | Finalize with zero approved | 409 `NO_APPROVED_IMAGES` | N |
| A13 | Duplicate finalize | 200 replay | N |
| A14 | `expected_revision` mismatch | 409 `REVISION_CONFLICT` with `current_revision` | N |
| A15 | Process before finalize | 409 `COLLECTION_NOT_FINALIZED`; nothing queued | N |

#### Batch processing

| # | Test | Expected | Type |
|---:|---|---|---|
| B1 | Multiple approved images | All `completed`; `metadata/{id}.json` and all variants exist for each; collection `completed` | N |
| B2 | Only approved are processed | Rejected image has no `processed/` or metadata | N |
| B3 | Processing order | Submission order = ascending `upload_index` (inline mode records call order) | N |
| B4 | Stable result order | Force reverse completion order; `GET` still returns index order | N |
| B5 | Concurrency bound | Instrument `run_pipeline` with a barrier/counter, 6 images, workers=2 → max concurrent ≤ 2 | N |
| B6 | Failure isolation | Monkeypatch `orchestrator.enhance_image` to fail for one image | That image `failed` with `error.stage="enhancement"`; others `completed`; collection `partially_completed` | N |
| B7 | All fail | Collection `failed` | N |
| B8 | Retry | `retry_failed` re-runs only the failed image; completed outputs untouched (mtime/hash equal); attempt incremented | N |
| B9 | Retry with nothing failed | 409 `NOTHING_TO_RETRY` | N |
| B10 | Duplicate `/process` | Second call returns 202/200 without starting another run (spy count) | N |
| B11 | Restart recovery | Seed a collection `processing` with an image `processing`; call `recover()` | Image re-queued and completed; collection terminal | N |
| B12 | Metadata correctness | Completed image metadata | `manual_correction` equals `corners_user_adjusted`; `timeline.uploaded_at` equals the original upload time; six stages present; `collection` back-reference present | N |
| B13 | Segmentation option | Collection created with `enable_segmentation=false` | Stage 4 `skipped`; `segmented` absent | N |
| B14 | Memory release | Runner keeps no `PipelineResult` references after completion (weakref check) | N |

#### Collection retrieval

| # | Test | Expected | Type |
|---:|---|---|---|
| R1 | Ordering | Images returned by `upload_index` regardless of approval order | N |
| R2 | Counts | uploaded/approved/rejected/completed/failed equal ground truth | N |
| R3 | URLs | `outputs.*` match existing URL pattern; `outputs.original` collection-scoped; every URL returns 200 | N |
| R4 | Missing artifact | Delete one image's `metadata/{id}.json`; `GET` still 200; that image `failed` `ARTIFACTS_MISSING` | N |
| R5 | Failed image | `error` present, `outputs.compressed=null` | N |
| R6 | Summary vs full | `timeline`/`stages` only with `view=full` | N |
| R7 | Thumbnail | 200 JPEG, longest edge ≤ requested; cached file created; invalidated on retry | N |
| R8 | Individual detail | `GET …/images/{iid}` includes timeline and stages | N |

#### PowerPoint

| # | Test | Expected | Type |
|---:|---|---|---|
| P1 | Slide count and order | Upload 5, reject #3 → 4 slides in order 1,2,4,5, verified by matching each slide's picture hash/dominant marker with the compressed file of that image | N |
| P2 | One picture per slide, nothing else | Each slide has exactly one picture shape | N |
| P3 | Compressed variant used | Slide image bytes equal the stored `compressed.jpg` bytes (JPEG outputs) | N |
| P4 | Aspect ratio | `shape.width / shape.height` equals image `w/h` within 0.1 % for landscape, portrait and square images | N |
| P5 | No cropping, within margins | Picture box fully inside slide minus margin; `crop_*` all zero | N |
| P6 | Slide size | 12 192 000 × 6 858 000 EMU | N |
| P7 | Partial export | One image failed → 200, `X-SnapNote-Export-Partial: true`, excluded count 1, slide count = completed | N |
| P8 | `require_complete=true` with failure | 409 `EXPORT_INCOMPLETE` | N |
| P9 | Not ready / empty / all failed | 409 `COLLECTION_NOT_READY` / `NO_EXPORTABLE_IMAGES` | N |
| P10 | Missing compressed file at selection | Image excluded with reason `compressed_missing` | N |
| P11 | Vanishing file after snapshot | Export fails 500; temp file removed | N |
| P12 | WebP output | Collection with `output_format=WEBP` exports with PNG-embedded slides | N |
| P13 | Headers and MIME | Exact content type, `attachment; filename="SnapNote_{cid}.pptx"` | N |
| P14 | Temp cleanup | No `snapnote_*.pptx` left after success or failure | N |
| P15 | Delete during export | Hold build open via monkeypatch; `DELETE` → 409 `COLLECTION_BUSY` | N |
| P16 | Unknown / invalid collection ID | 404 / 400 | N |

#### Backward compatibility

| # | Test | Type |
|---:|---|---|
| X1 | Existing single-image upload (PNG/JPEG/WEBP) | E |
| X2 | Existing metadata retrieval | E |
| X3 | Existing variant retrieval | E |
| X4 | Existing JPEG and PDF export | E (`test_export.py`) |
| X5 | Existing delete of a **non-collection** image | E |
| X6 | Existing pipeline tests | E |
| X7 | Legacy `manual_corners` upload still works after the rectify refactor | E (`test_api_integration.py`) |
| X8 | Legacy delete of a collection member → 409 | N |
| X9 | Existing error body unchanged (`message` only) when no `code` set | N |

### 22.5 Environment note

In an earlier session of this project, `TestClient` tests blocked under a network-restricted Windows sandbox (asyncio `socketpair`), so the full suite was run unrestricted. The baseline run for this audit was also executed unrestricted. Implementers should expect the same.

---

## 23. File-by-File Implementation Impact

Only first-party backend files are listed. No Android files are referenced.

### 23.1 Existing files requiring modification

| Backend file | Existing responsibility | Proposed change | Reason | Priority |
|---|---|---|---|---|
| `backend/app/processing/geometry/rectify.py` | `order_points`, `rectify_board`, private detection/scoring/validation/warp helpers | Extract `detect_board_corners`, `validate_corner_quad`, `compute_output_size`, `warp_to_rectangle`; recompose `rectify_board`; surface candidate score | Separate detection, validation, preview and final warp without duplicating algorithms (§15.5) | P0 |
| `backend/app/processing/geometry/__init__.py` | Re-exports `order_points`, `rectify_board`, crop/resize/rotate | Export the four new functions | Public API | P0 |
| `backend/app/pipeline/orchestrator.py` | `run_pipeline()` and helpers | Add `uploaded_at` keyword; apply `corners_user_adjusted`; make `_sanitize_filename` shareable | §15.4 | P0 |
| `backend/app/pipeline/config.py` | Frozen `PipelineConfig` | Add `corners_user_adjusted: bool = True` | Truthful `manual_correction` | P0 |
| `backend/app/core/exceptions.py` | `SnapNoteError(message, status_code)` | Add optional `code`, `details` | Machine-readable conflicts | P0 |
| `backend/app/main.py` | App, lifespan, two exception handlers | Emit `code`/`details`; add `RequestValidationError` handler; lifespan: init collection storage, start runner, run recovery, stop runner | §16.6, §17.1 | P0 |
| `backend/app/api/v1/router.py` | Includes health and processing routers | Include collections router at `/collections` | New API | P0 |
| `backend/app/core/config.py` | `Settings` | Add collection, review, batch, corner and detection settings (§24) | Configurability | P0 |
| `backend/app/core/constants.py` | Formats, media types, variants | Add status enums/constants, PPTX MIME constant, error-code constants | Shared literals | P1 |
| `backend/app/utils/validators.py` | `validate_image_id`, size, dimensions | Add `validate_collection_id` | ID safety | P0 |
| `backend/app/storage/local_storage.py` | Originals/processed/metadata CRUD, atomic write | Expose a public atomic-write helper; create `collections/` in `initialize_storage()` | Reuse atomic mechanism from the new storage module | P0 |
| `backend/app/services/processing_service.py` | Single-image service | `delete_image()` refuses collection members (409) | §12.5 | P1 |
| `backend/requirements.txt` | Pinned dependencies | Add `python-pptx` (pin verified at implementation) | PPTX export | P1 |
| `backend/.env.example` | Documented settings | Document new settings | Configuration | P0 |
| `backend/.gitignore` | Ignore rules | Add `storage/collections/*` (+ `.gitkeep`); separately `.venv*/` | Avoid committing user data / venv | P1 |

### 23.2 Existing files that can remain unchanged

`backend/app/processing/io/image_loader.py`, `…/io/image_encoder.py`, `…/enhancement/*`, `…/segmentation/*`, `…/compression/*`, `…/geometry/crop.py`, `resize.py`, `rotate.py`, `backend/app/processing/_validation.py`, `backend/app/pipeline/timeline.py`, `backend/app/pipeline/result.py`, `backend/app/schemas/processing.py`, `backend/app/schemas/responses.py`, `backend/app/services/export_service.py`, `backend/app/api/v1/endpoints/processing.py`, `backend/app/api/v1/endpoints/health.py`, `backend/app/core/logging.py`.

### 23.3 New files

| New backend file | Responsibility | Why this location |
|---|---|---|
| `backend/app/api/v1/endpoints/collections.py` | Thin FastAPI handlers for all `/collections` routes; every blocking call via `run_in_threadpool` | Same folder and style as `processing.py` |
| `backend/app/services/collection_service.py` | Create/get/delete collection, finalize/reopen/process transitions, progress and view assembly | Business logic lives in `services/` |
| `backend/app/services/collection_review_service.py` | Register uploads, run analysis, serve review image, preview, approve, reject | Keeps review logic out of the lifecycle service |
| `backend/app/services/batch_runner.py` | Bounded executor, per-image job, recovery, inline mode | Orchestration of background work, no CV code |
| `backend/app/services/collection_export_service.py` | PPTX selection, policy, assembly, temp-file lifecycle | Parallels `export_service.py` |
| `backend/app/services/collection_state.py` | Pure enums and transition validation | Pure logic is trivially unit-testable |
| `backend/app/storage/collection_storage.py` | Manifest/review-record/thumbnail I/O, listing, orphan sweep, lock registry, path validation | Filesystem logic belongs in `storage/` |
| `backend/app/schemas/collections.py` | Pydantic models: `CollectionView`, `ImageView`, requests, progress, errors | Leaves `schemas/processing.py` untouched |
| `backend/app/pipeline/review.py` | `analyze_image`, `render_rectified_preview` orchestration over CV modules | Pipeline package already holds orchestration |

### 23.4 Test and documentation files

| Category | Files |
|---|---|
| Tests requiring modification | `backend/tests/conftest.py`, `test_cv_integration.py`, `test_pipeline_orchestrator.py`, `test_processing_lifecycle.py`, `test_local_storage.py` (optional) |
| New tests | `tests/helpers.py`, `test_rectify_review.py`, `test_review_analysis.py`, `test_collection_storage.py`, `test_collection_state.py`, `test_collection_lifecycle_api.py`, `test_collection_review_api.py`, `test_batch_runner.py`, `test_collection_results_api.py`, `test_collection_export_pptx.py`, `test_error_envelope.py`, `test_backward_compat.py` |
| Documentation requiring modification | `backend/README.md` (endpoints, single-worker constraint, settings). The root `README.md` and `Implementation.md` were not audited and should be reviewed for API statements. |

---

## 24. Dependencies and Infrastructure Changes

### 24.1 Dependencies

| Dependency | Change | Notes |
|---|---|---|
| `python-pptx` | **Add** (pin at implementation; `1.0.2` reported current) | Transitive: `lxml`, `XlsxWriter`, `typing_extensions` (Pillow already present). **Not installed during this audit.** |
| `Pillow 11.2.1`, `numpy 2.2.6`, `opencv-python-headless 4.11.0.86`, `fastapi 0.115.12`, `python-multipart 0.0.20`, `uvicorn 0.34.2` | No change | Verify compatibility with `python-pptx` in a clean environment |
| `pydantic` | Consider pinning (currently unpinned; resolved to 2.14.4) | Reproducibility; optional |
| `pytest`, `httpx` | Currently in the runtime requirements file | Optional split into `requirements-dev.txt` |

### 24.2 Infrastructure

| Item | Decision |
|---|---|
| Database | **None.** Filesystem JSON with atomic writes + locks. |
| Redis / Celery / message broker | **None.** In-process bounded executor. |
| Object storage | **None.** |
| Deployment constraint | **Single Uvicorn worker process** (document in README) |
| Temp storage | System temp dir for PPTX/PDF exports |

### 24.3 New settings — PROPOSED (`core/config.py` + `.env.example`)

| Setting | Default |
|---|---|
| `COLLECTION_MAX_IMAGES` | 50 |
| `COLLECTION_MAX_TOTAL_BYTES` | 524288000 |
| `UPLOAD_MAX_FILES_PER_REQUEST` | 10 |
| `COLLECTION_IDLE_TTL_HOURS` | 72 |
| `REVIEW_IMAGE_MAX_EDGE` | 2048 |
| `REVIEW_IMAGE_JPEG_QUALITY` | 85 |
| `BATCH_MAX_WORKERS` | 1 |
| `BATCH_EXECUTION_MODE` | `threaded` (`inline` for tests) |
| `PREVIEW_DEFAULT_MAX_EDGE` / `PREVIEW_MIN_EDGE` / `PREVIEW_MAX_EDGE` | `1024` / `128` / `2048` |
| `THUMBNAIL_DEFAULT_MAX_EDGE` / `THUMBNAIL_MIN_EDGE` / `THUMBNAIL_MAX_EDGE` | `320` / `64` / `1024` |
| `CORNER_MIN_EDGE_PX` | 20.0 |
| `CORNER_MIN_AREA_RATIO` | 0.01 |
| `CORNER_MIN_ANGLE_DEG` | 25.0 |
| `CORNER_MAX_ASPECT_RATIO` | 20.0 |
| `DETECTION_LOW_CONFIDENCE_AREA_RATIO` | 0.10 |

---

## 25. Risks and Trade-offs

The full risk register with likelihood, impact and mitigation is in §21.3. Design trade-offs:

| Decision | Benefit | Cost / residual risk |
|---|---|---|
| Filesystem state instead of a database | No new infrastructure; reuses atomic writes | No transactions; single-process constraint; manual recovery logic |
| In-process thread pool instead of a queue service | Simple, testable, no ops burden | Jobs die with the process (mitigated by recovery); cannot scale horizontally |
| Approval stores corners only | Idempotent, cheap, no double-warp hazard | Preview is an approximation computed on a downscaled review image; the final warp uses the full-resolution original (differences are sub-pixel at review scale) |
| Strict corner order | Predictable, catches client bugs | Slightly less forgiving than the legacy endpoint |
| Per-image review record as source of truth | No dual-write drift; counts derived | Reads touch N small files |
| Reusing legacy variant URLs | Zero endpoint duplication; backward compatible | Two URL families (`/processing/...` and `/collections/...`) |
| Partial PPTX export allowed by default | One failure does not block the export | Client must surface the partial flag; `require_complete` available |
| On-demand PPTX without cache | No invalidation, no duplicate storage | Rebuild per download; no resume across downloads |
| Review image capped at 2048 px | Fast review, small downloads | Handles are placed on a downscaled image (mapped back via `scale`) |
| Additive error `code`/`details` | Backward compatible | Requires touching the shared exception handler |

Repository-hygiene risk (out of scope here): `backend/.venv310/` is tracked in Git (§3.2).

---

## 26. Unresolved Design Decisions

Each has a recommended default so implementation need not block, but the product owner should confirm.

| ID | Question | Recommended default |
|---|---|---|
| U1 | Maximum images per collection and aggregate size? | 50 images, 500 MB |
| U2 | Idle-collection TTL and whether cleanup is automatic? | 72 h, automatic at startup + periodic |
| U3 | Should automatic detection accept **portrait** quads? Today `_candidate_score` rejects `width/height < 1.05`, so portrait documents and rotated boards are never auto-detected. | Keep landscape-only for whiteboards; add a configurable `allow_portrait` parameter to `detect_board_corners` only if documents are in scope (CV change needs approval) |
| U4 | Calibrate detection confidence thresholds, minimum edge/area/angle on real classroom photographs. | Ship defaults in §24.3; tune with a sample set |
| U5 | Apply stricter validation (reject concave/slivers) to the **legacy** `manual_corners` upload path too? | Yes (correctness), after owner approval |
| U6 | Wrap FastAPI's default 422 in the SnapNote envelope for all routes? | Yes, additive wrapping |
| U7 | PPTX size policy for PNG/lossless collections (very large embedded images). | Warn via `export.estimated_bytes` and cap total embedded bytes; decide threshold |
| U8 | Confirm `python-pptx` WebP handling and PowerPoint WebP support. | Transcode WebP → PNG in memory |
| U9 | Keep finalize and process as two calls or merge? | Two idempotent calls (as contracted); revisit if Android prefers one |
| U10 | Trigger for moving state to SQLite / multi-worker support? | Only when horizontal scale is required |
| U11 | Is an API key needed before release? | Optional `X-API-Key` dependency |
| U12 | May a single image be deleted **after** processing completes (which would change the PPTX)? | No in v1 (409); delete the collection instead |
| U13 | Are `reject` and `approve_detected` finalize policies wanted? | Implement `error` only first |
| U14 | PPTX document title/branding (title slide, logo)? | None — one picture per slide as specified |
| U15 | Cache/resume for PPTX downloads? | Not in v1 |

---

## 27. Phased Implementation Roadmap

```mermaid
flowchart LR
    P1["1 Domain model and collection storage"] --> P2["2 Create and multi-upload"]
    P3["3 Rectify refactor and review analysis"] --> P2
    P2 --> P4["4 Preview, approval, rejection"]
    P3 --> P4
    P4 --> P5["5 Pipeline hooks and approval-gated processing"]
    P5 --> P6["6 Batch runner and collection status"]
    P6 --> P7["7 Collection results"]
    P7 --> P9["9 Integration and backward compatibility"]
    P8["8 PPTX service (needs only completed-image data)"] --> P9
    P6 --> P8
```

| Phase | Scope | Files | Depends on | Deliverables | Tests | Completion criteria | Risks |
|---:|---|---|---|---|---|---|---|
| **1** | Domain model and storage | `schemas/collections.py`, `services/collection_state.py`, `storage/collection_storage.py`, `core/config.py`, `core/constants.py`, `core/exceptions.py`, `utils/validators.py`, `main.py` (error envelope), `.env.example`, `.gitignore` | — | Pydantic models, state tables, manifest/review I/O, lock registry, `code`/`details` errors | `test_collection_state.py`, `test_collection_storage.py`, `test_error_envelope.py` | Transition tables complete; atomic read/write round trip; traversal rejected; no existing test fails | Over-modelling; keep to §10 |
| **2** | Collection creation and multi-upload | `endpoints/collections.py`, `router.py`, `services/collection_service.py`, `services/collection_review_service.py` (registration part) | 1, **3a** (needs `analyze_image`) | `POST /collections`, `POST …/images`, `GET …` basic | `test_collection_lifecycle_api.py` | L1–L10 pass; order stable | Upload memory; concurrent index allocation |
| **3** | Geometry refactor and review analysis (**can start immediately, independent of 1**) | `processing/geometry/rectify.py`, `geometry/__init__.py`, `pipeline/review.py` | — | `detect_board_corners`, `validate_corner_quad`, `warp_to_rectangle`, `analyze_image`, `render_rectified_preview` | `test_rectify_review.py`, `test_review_analysis.py`, **all existing cv tests unchanged** | C1–C11 pass; golden equivalence | Behaviour drift in `rectify_board` |
| **4** | Review API: image detail, review image, preview, approval, rejection, progress | `collection_review_service.py`, `collections.py` | 2, 3 | Endpoints 13.6–13.10 | `test_collection_review_api.py` | A1–A9, C6–C12 (preview parts) pass | Corner threshold tuning (U4) |
| **5** | Finalize and pipeline hooks | `pipeline/orchestrator.py`, `pipeline/config.py`, `collection_service.py` | 4 | `uploaded_at`, `corners_user_adjusted`, finalize/reopen, `process` state transition (queue only) | extended `test_pipeline_orchestrator.py`, A10–A15 | Existing pipeline tests pass unmodified; new tests pass | Touching a large function |
| **6** | Batch runner and collection status | `services/batch_runner.py`, `main.py` lifespan, `processing_service.py` (delete guard) | 5 | Bounded executor, recovery, terminal status, retry, back-reference | `test_batch_runner.py`, B1–B14, X8 | Failure isolation, ordering, recovery verified | Concurrency bugs; memory |
| **7** | Results retrieval | `collection_service.py`, `collections.py` | 6 | `GET /collections/{cid}`, detail, original, thumbnail | `test_collection_results_api.py` | R1–R8 | Read cost |
| **8** | PPTX export (**can be developed in parallel with 3–7** against fixture data) | `services/collection_export_service.py`, `requirements.txt`, `collections.py` | 1 (models) | `GET …/download/pptx` | `test_collection_export_pptx.py` P1–P16 | Slide order/aspect/policy verified by reading the file back with `python-pptx` | Dependency compatibility; WebP |
| **9** | Integration and backward compatibility | `README.md`, docs | 7, 8 | End-to-end suite; docs updated | `test_backward_compat.py`, full `pytest` | 359 baseline tests still pass plus all new tests; manual Uvicorn run through the whole flow | Environment-specific test hangs |

Parallelism: Phase 3 and Phase 1 are independent; Phase 8 needs only the data model from Phase 1 (use handcrafted completed-image fixtures); Phases 4–7 are sequential.

---

## 28. Final Engineering Recommendations

### 28.1 Summary

1. **Add a collection layer next to the existing single-image layer; do not alter existing routes.**
2. **Reuse `run_pipeline()` per approved image.** Add only `uploaded_at` and `corners_user_adjusted`. Do not build a second pipeline.
3. **Split `rectify_board()` into detection, validation and warp functions** with identical behaviour; add the strict validator the executed probes proved necessary.
4. **Edit corners on an upright, server-generated review image** in `decoded_pixels`; send `TL, TR, BR, BL`; the server validates and never reorders.
5. **Approval stores corners; the single warp happens during processing.**
6. **Persist everything as atomic JSON files**, with per-image review records as the source of truth, per-collection locks and `revision` checks; constrain the deployment to one worker.
7. **Run batches on a bounded in-process thread pool** with persisted state and startup recovery; return 202 immediately.
8. **Return the whole ordered result in one request**, with thumbnails and a lightweight progress endpoint.
9. **Build the PPTX on demand with `python-pptx`**, one compressed image per slide in `upload_index` order, partial export allowed but always flagged.
10. **Keep `/processing/*`, JPEG export and PDF export exactly as they are.**

### 28.2 Guardrails for the implementing agent

- Do not change any CV algorithm's output; prove it with the golden test and the unmodified existing tests.
- Do not use timestamps for ordering anywhere.
- Never hold the collection lock during decoding, CV work or PPTX building.
- Never include absolute paths or exception text in any response.
- Do not retain `PipelineResult` objects after summarising them.
- Run the full suite after each phase; the baseline is **359 passed**.
- Pin and verify `python-pptx` in a clean environment before relying on it (including the WebP behaviour).
- Treat all numbers in §6.5 and §21.4 marked as estimates as hypotheses to confirm with real photographs.

### 28.3 Review perspectives and reconciliation

**No parallel sub-agents were used.** Earlier subagents were stopped by a server restart and none were started for this task. The five requested perspectives were performed as sequential analytical passes by one reviewer, then reconciled.

| Pass | Focus | Main conclusions |
|---|---|---|
| 1. FastAPI / API architecture | Endpoints, models, validation, compatibility | New router prefix cannot collide with `/processing`; keep handlers thin with `run_in_threadpool`; error envelope extension must be additive; schema-error wrapping is a global behaviour change needing approval |
| 2. Computer vision | Detection, manual correction, warp | Extract, do not rewrite; probes proved weak validation; landscape bias is a product question; confidence is an uncalibrated heuristic |
| 3. Pipeline and storage | Orchestration, persistence, recovery | Reuse `run_pipeline()`; original is only stored in stage 6 today so review needs its own persistence; filesystem + locks is adequate for one process |
| 4. Batch and PowerPoint | Concurrency, partial failure, PPTX | Bounded pool sized from measured memory; partial-export flags; WebP transcode; temp-file leak window on disconnect |
| 5. Testing and Android integration | Test plan, API usability | Fixture duplication should be consolidated; one-request results and a progress endpoint make the client simple; coordinate conversion is the main client risk |

Disagreements and how they were resolved:

| Topic | View A | View B | Decision |
|---|---|---|---|
| Variant URLs | API pass: collection-scoped aliases give a single URL family and membership checks | Pipeline pass: reuse the five existing routes | **Reuse existing routes**; add only a collection-scoped `original` (needed pre-processing) |
| State store | Storage pass (strict consistency): SQLite | Minimal-disruption pass: JSON files | **JSON files + locks + single worker**; SQLite is the documented escape hatch (U10) |
| Corner ordering | CV pass: leniency helps clients | API pass: strictness catches bugs | **Strict** for collections; lenient legacy path retained |
| Finalize + process | Batch pass: one call is simpler | State-machine pass: separate states allow a reversible finalize | **Two idempotent calls** |
| PPTX caching | PPTX pass: cache for repeat downloads | Simplicity pass: invalidation cost | **On demand, no cache** (OPTIONAL later) |
| Approval effect | Preview pass: store a rectified result for instant display | Pipeline pass: defer warp to avoid double rectification | **Defer**; preview is a stateless endpoint |

### 28.4 Definition of done for the whole feature

- Every endpoint in §13 behaves as specified, with the error codes in §13.1.2.
- The test plan in §22 is implemented; the original 359 tests still pass unmodified (except the additions listed in §22.2); the new tests pass.
- A manual Uvicorn session performs: create → upload five photographs → adjust/approve/delete → finalize → process → poll → view results → download PPTX, with slide order equal to upload order.
- `backend/README.md` documents the new endpoints, settings and the single-worker constraint.
- No existing single-image route, schema or test changed behaviour.
