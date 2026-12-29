# SnapNote Backend

FastAPI + OpenCV computer vision backend for classroom board capture, perspective rectification, readability enhancement, optional diagnostic segmentation, compression, and local artifact storage.

## Directory Structure

```text
backend/
├── app/
│   ├── main.py                              # FastAPI entrypoint, exception handlers, lifespan storage init
│   ├── api/v1/
│   │   ├── router.py                        # API v1 router (/api/v1)
│   │   └── endpoints/
│   │       ├── health.py                    # GET /api/v1/health
│   │       ├── processing.py                # Single-image upload, metadata, variant retrieval, image/PDF export, delete
│   │       └── collections.py               # Multi-image collections, review/preview/approval, batch processing, PPTX export
│   ├── core/
│   │   ├── config.py                        # Pydantic settings (.env)
│   │   ├── constants.py                     # Formats, extensions, media types, allowlists
│   │   ├── exceptions.py                    # SnapNoteError
│   │   └── logging.py                       # Logging setup
│   ├── pipeline/
│   │   ├── config.py                        # Immutable PipelineConfig (Pydantic)
│   │   ├── orchestrator.py                  # Deterministic 6-stage run_pipeline()
│   │   ├── review.py                        # Review-phase analysis and stateless rectified previews
│   │   ├── result.py                        # PipelineResult, OriginalImageMetadata, VariantArtifact, PipelineMetrics
│   │   └── timeline.py                      # Fixed stage ordering (1..6), UTC timestamps, perf_counter_ns timings
│   ├── processing/
│   │   ├── _validation.py                   # Shared RGB uint8 / grayscale mask validation & RGB<->BGR boundaries
│   │   ├── io/
│   │   │   ├── image_loader.py              # Validated RGB decode + EXIF transpose + dimension/pixel limits
│   │   │   └── image_encoder.py             # RGB JPEG/PNG/WebP encoder + single-channel mask PNG encoder
│   │   ├── geometry/
│   │   │   ├── rectify.py                   # Board detection, TL/TR/BR/BL ordering & perspective warp
│   │   │   ├── crop.py
│   │   │   ├── resize.py
│   │   │   └── rotate.py
│   │   ├── enhancement/
│   │   │   ├── enhance.py                   # Selected enhancement sequence (CLAHE LAB -> Bilateral -> Unsharp -> HSV)
│   │   │   ├── brightness_contrast.py       # Brightness/contrast, LAB CLAHE, HSV saturation boost
│   │   │   ├── denoise.py                   # Non-local means & bilateral denoising
│   │   │   └── sharpen.py                   # Convolution sharpen & Gaussian unsharp masking
│   │   ├── segmentation/
│   │   │   ├── segment.py                   # Optional diagnostic segmentation & morphology cleaning
│   │   │   ├── adaptive.py
│   │   │   ├── otsu.py
│   │   │   └── threshold.py
│   │   └── compression/
│   │       ├── jpeg.py
│   │       ├── png.py
│   │       ├── webp.py
│   │       └── result.py
│   ├── schemas/
│   │   ├── collections.py                   # Collection, review, progress and batch request/response models
│   │   ├── processing.py                    # Single-image request/response Pydantic models
│   │   └── responses.py                     # Health response schema
│   ├── services/
│   │   ├── batch_runner.py                  # Bounded ThreadPoolExecutor batch runner & startup recovery
│   │   ├── collection_export_service.py     # On-demand 16:9 PPTX export (python-pptx) with temp-file cleanup
│   │   ├── collection_review_service.py     # Multi-upload registration, preview, approval and rejection
│   │   ├── collection_service.py            # Collection lifecycle, finalization, ordered results & TTL cleanup
│   │   ├── collection_state.py              # Pure collection/image state transitions and progress math
│   │   ├── export_service.py                # Single-image JPEG and PDF export logic (compressed variant only)
│   │   └── processing_service.py            # Single-image business logic bridging API, pipeline, and storage
│   ├── storage/
│   │   ├── collection_storage.py            # Collection manifests, per-image review records, locks & assets
│   │   └── local_storage.py                 # Atomic local filesystem storage, path-traversal checks, cleanup
│   └── utils/
│       └── validators.py                    # Upload size, UUID image_id, and image dimension validators
├── storage/                                 # Local storage root (originals, processed, metadata)
├── tests/                                   # Unit, contract, pipeline, storage, and API integration tests
├── .env.example
├── pytest.ini
└── requirements.txt
```

## Processing Contracts

- **Image representation**: C-contiguous `np.uint8` 3-channel RGB `(height, width, 3)` throughout the backend. OpenCV functions expecting BGR receive explicitly converted BGR arrays and convert back to RGB at the module boundary.
- **Segmentation mask representation**: Single-channel `np.uint8` `(height, width)` binary mask; encoded only as lossless single-channel PNG (`segmented.png`) and never passed to compression.
- **Upload limits**: Max 10 MB upload size, max `10,000 × 10,000` dimensions, max `40,000,000` pixels; supported upload formats are `JPEG`, `PNG`, and `WEBP`.

### Deterministic Pipeline Execution Sequence

| Sequence | Stage | Behavior |
|---:|---|---|
| 1 | `decode` | Validate bytes/format/limits, apply EXIF orientation, decode to RGB |
| 2 | `geometry` | `rectify_board()` — automatic board detection or `manual_corners`; retains original RGB with warning if no board detected |
| 3 | `enhancement` | `enhance_image()` — LAB CLAHE (`clipLimit=2.0`, `tileGridSize=(8,8)`), bilateral filter (`d=5`, `sigmaColor=50`, `sigmaSpace=50`), unsharp mask (`sigma=1.5`, `alpha=1.4`, `beta=-0.4`), HSV saturation (`×1.15`) |
| 4 | `segmentation` | Optional `segment_and_clean()` (`adaptive` Gaussian `block_size=15, c=5.0` + `3×3` morph close). Skipped (`status="skipped"`) when disabled; errors become warnings without failing the request |
| 5 | `compression` | Compresses the **enhanced full-colour RGB image** (JPEG quality 90 by default) |
| 6 | `storage` | Atomically saves original upload bytes, generated variants (`rectified.png`, `enhanced.png`, optional `segmented.png`, `compressed.jpg`), and JSON metadata (`status="completed"`) |

## Storage Layout

```text
backend/storage/
├── originals/
│   └── {image_id}.{original_extension}
├── processed/
│   └── {image_id}/
│       ├── rectified.png
│       ├── enhanced.png
│       ├── segmented.png          # optional
│       └── compressed.jpg         # or .png / .webp if configured
└── metadata/
    └── {image_id}.json
└── collections/
    └── {collection_id}/
        ├── collection.json        # collection manifest & options
        ├── images/
        │   └── {image_id}.review.json
        ├── review/
        │   └── {image_id}.jpg     # EXIF-upright review image
        └── thumbnails/
            └── {image_id}_{max_edge}.jpg
```

Only relative paths (relative to `STORAGE_ROOT`) are stored in metadata JSON. API responses expose relative API download URLs only.

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Root status check |
| `GET` | `/api/v1/health` | Service health check |
| `POST` | `/api/v1/processing/upload` | Upload image (`file`) and optional `manual_corners`, `enable_segmentation`, `output_format`, `compression_quality` |
| `GET` | `/api/v1/processing/{image_id}` | Retrieve processing metadata, output URLs, timeline, metrics, and stage metadata |
| `GET` | `/api/v1/processing/{image_id}/original` | Download preserved original upload bytes |
| `GET` | `/api/v1/processing/{image_id}/rectified` | Download rectified board PNG |
| `GET` | `/api/v1/processing/{image_id}/enhanced` | Download enhanced full-colour PNG |
| `GET` | `/api/v1/processing/{image_id}/segmented` | Download optional single-channel segmentation PNG |
| `GET` | `/api/v1/processing/{image_id}/compressed` | Download compressed enhanced output (`JPEG` by default) |
| `GET` | `/api/v1/processing/{image_id}/download/image` | **Export** — download the compressed variant as an attachment (`SnapNote_{id}.{ext}`) |
| `GET` | `/api/v1/processing/{image_id}/download/pdf` | **Export** — download a single-page image-based PDF of the compressed variant (`SnapNote_{id}.pdf`) |
| `DELETE` | `/api/v1/processing/{image_id}` | Delete original, all processed variants, and metadata JSON (returns `409` if image belongs to a collection) |
| `POST` | `/api/v1/collections` | Create a new multi-image processing collection |
| `GET` | `/api/v1/collections/{collection_id}` | Retrieve collection state, counts, ordered images (`?view=summary\|full`), and export status |
| `DELETE` | `/api/v1/collections/{collection_id}` | Delete a collection and all associated images and artifacts |
| `POST` | `/api/v1/collections/{collection_id}/images` | Upload 1–10 images (`files`, optional `client_upload_ids`) for corner detection and review |
| `GET` | `/api/v1/collections/{collection_id}/progress` | Poll review and batch-processing progress (`in_flight == queued + processing`) |
| `GET` | `/api/v1/collections/{collection_id}/images/{image_id}` | Retrieve full review, detection, timeline and processing details for one image |
| `GET` | `/api/v1/collections/{collection_id}/images/{image_id}/original` | Download preserved original bytes (available before and after processing) |
| `GET` | `/api/v1/collections/{collection_id}/images/{image_id}/review-image` | Retrieve EXIF-upright JPEG for interactive four-corner editing |
| `POST` | `/api/v1/collections/{collection_id}/images/{image_id}/preview` | Stateless rectified preview JPEG for candidate corners (`TL, TR, BR, BL`) |
| `PUT` | `/api/v1/collections/{collection_id}/images/{image_id}/approval` | Approve an image with detected or manually adjusted corners (no warp yet) |
| `DELETE` | `/api/v1/collections/{collection_id}/images/{image_id}` | Reject an image before finalization while preserving original upload order |
| `GET` | `/api/v1/collections/{collection_id}/images/{image_id}/thumbnail` | Retrieve cached JPEG thumbnail for the gallery grid |
| `POST` | `/api/v1/collections/{collection_id}/finalize` | Lock collection review (requires all images approved or rejected) |
| `POST` | `/api/v1/collections/{collection_id}/process` | Start batch processing for approved images (or retry failed with `{"retry_failed": true}`) |
| `GET` | `/api/v1/collections/{collection_id}/download/pptx` | **Export** — download a 16:9 PowerPoint deck of all completed compressed images in upload order |

### Export Notes

- Both export endpoints serve only the **compressed** variant — the final processing stage the Android app demonstrates.
- The PDF export converts the image using **Pillow only** (no additional PDF library required). The PDF is **image-based** and contains **no searchable text layer**.
- Transparency (RGBA/LA) is composited onto a white background before PDF encoding.
- Temporary PDF files are cleaned up automatically after the HTTP response is sent via a background task. No files are permanently duplicated in the storage directory.
- Internal filesystem paths are never exposed in response headers or bodies.

### Example Upload Request

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/processing/upload" \
  -F "file=@../Snapnote/img5.jpeg" \
  -F "enable_segmentation=true" \
  -F "output_format=JPEG" \
  -F "compression_quality=90"
```

### Export — Manual Verification

#### PowerShell

```powershell
# 1. Upload a sample image and capture the image_id
$resp = Invoke-RestMethod -Method Post `
    -Uri "http://localhost:8000/api/v1/processing/upload" `
    -Form @{ file = Get-Item "..\Snapnote\img5.jpeg" }
$id = $resp.image_id

# 2. Download compressed image
Invoke-WebRequest `
    -Uri "http://localhost:8000/api/v1/processing/$id/download/image" `
    -OutFile "SnapNote_$id.jpg"

# 3. Download image-based PDF
Invoke-WebRequest `
    -Uri "http://localhost:8000/api/v1/processing/$id/download/pdf" `
    -OutFile "SnapNote_$id.pdf"
```

#### curl

```bash
IMAGE_ID="<your_image_id>"

# Download compressed image
curl -OJ "http://localhost:8000/api/v1/processing/$IMAGE_ID/download/image"

# Download image-based PDF
curl -OJ "http://localhost:8000/api/v1/processing/$IMAGE_ID/download/pdf"
```

Expected response headers for both endpoints:

```
HTTP/1.1 200 OK
content-type: image/jpeg          # (or image/png / image/webp for image; application/pdf for PDF)
content-disposition: attachment; filename="SnapNote_<image_id>.jpg"
```

## Local Setup and Running

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # or cp .env.example .env on Unix

uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

> **Single-worker deployment requirement (v1):** Collection persistence uses atomic local JSON files with in-process per-collection locks (`threading.RLock`) and an in-process bounded `ThreadPoolExecutor` (`BATCH_MAX_WORKERS=1` by default). Always run with a **single Uvicorn worker process** (`--workers 1`, the default).

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

## Running Tests

```bash
cd backend
pytest -v
```
