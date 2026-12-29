# SnapNote — Batch Processing API Examples

| | |
|---|---|
| **Status** | **v1 implemented** — matches the backend implementation and contract. |
| **Companion** | [`batch-processing-implementation-contract.md`](batch-processing-implementation-contract.md) — the authoritative contract; field names, status codes and error codes below match it exactly. |
| **Illustrative data** | Every ID, timestamp, size, metric and revision in this file is **illustrative**. Clients must treat `revision` values as opaque. |

## Conventions used in the examples

- Base URL `http://localhost:8000`, API prefix `/api/v1` (the existing `API_V1_PREFIX`).
- Illustrative IDs (valid 32-character lowercase hex, like the existing `uuid4().hex` IDs):

| Name | Value |
|---|---|
| Collection | `c0ffee00112233445566778899aabbcc` |
| Image 1 | `a1b2c3d4e5f60718293a4b5c6d7e8f01` |
| Image 2 | `a1b2c3d4e5f60718293a4b5c6d7e8f02` |
| Image 3 | `a1b2c3d4e5f60718293a4b5c6d7e8f03` |
| Image 4 | `a1b2c3d4e5f60718293a4b5c6d7e8f04` |
| Image 5 | `a1b2c3d4e5f60718293a4b5c6d7e8f05` |

- Corner order is always `[top_left, top_right, bottom_right, bottom_left]` in `decoded_pixels` (EXIF-upright image, origin top-left, y down).
- On Windows PowerShell 5.1 use `curl.exe` (not the `curl` alias) for the multipart examples.
- `[existing]` marks endpoints that already exist in the repository; everything else is **[PROPOSED]**.

## Storyline used throughout

The user photographs five boards:

| # | File | Format / size | Outcome |
|---:|---|---|---|
| 1 | `board1.jpg` | JPEG 4000×3000 | Detected; user **adjusts** corners; approved |
| 2 | `board2.jpg` | JPEG 4032×3024 | Detected; approved **unchanged** |
| 3 | `blurry.jpg` | JPEG 3024×4032 | **Deleted** by the user |
| 4 | `board4.png` | PNG 3000×2000 | Not detected; user **draws** corners; approved |
| 5 | `board5.webp` | WEBP 2560×1440 | Detected; approved unchanged |

Four images are processed; the PPTX has four slides in the order 1, 2, 4, 5.

## Contents

1. [Create a collection](#1-create-a-collection)
2. [Upload multiple images](#2-upload-multiple-images)
3. [Upload additional images](#3-upload-additional-images)
4. [Retry-safe upload and mixed results](#4-retry-safe-upload-and-mixed-results)
5. [Retrieve image detail, detected corners and the review image](#5-retrieve-image-detail-detected-corners-and-the-review-image)
6. [Rectified preview for adjusted corners](#6-rectified-preview-for-adjusted-corners)
7. [Adjust corners and approve](#7-adjust-corners-and-approve)
8. [Reject (delete) an image](#8-reject-delete-an-image)
9. [Review progress](#9-review-progress)
10. [Finalize the collection](#10-finalize-the-collection)
11. [Start batch processing](#11-start-batch-processing)
12. [Processing progress](#12-processing-progress)
13. [Retrieve the complete collection](#13-retrieve-the-complete-collection)
14. [Individual image metadata](#14-individual-image-metadata)
15. [Individual processing stages](#15-individual-processing-stages)
16. [Thumbnails](#16-thumbnails)
17. [Retry failed images](#17-retry-failed-images)
18. [PowerPoint export](#18-powerpoint-export)
19. [Delete a collection](#19-delete-a-collection)
20. [Error responses](#20-error-responses)
21. [Existing single-image endpoints (unchanged)](#21-existing-single-image-endpoints-unchanged)

---

## 1. Create a collection

**[PROPOSED]** `POST /api/v1/collections`

```bash
curl -X POST http://localhost:8000/api/v1/collections \
  -H "Content-Type: application/json" \
  -d '{"name": "Physics class 14 Dec", "options": {"enable_segmentation": true, "output_format": "JPEG", "compression_quality": 90}}'
```

Body is optional; `{}` or no body uses the configured defaults.

**201 Created**

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "name": "Physics class 14 Dec",
  "status": "created",
  "revision": 1,
  "created_at": "2026-12-14T09:00:00.000+00:00",
  "updated_at": "2026-12-14T09:00:00.000+00:00",
  "finalized_at": null,
  "processing_started_at": null,
  "processing_completed_at": null,
  "options": {"enable_segmentation": true, "output_format": "JPEG", "compression_quality": 90},
  "counts": {"uploaded": 0, "in_review": 0, "approved": 0, "rejected": 0, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 0, "total": 0, "label": "0 / 0 images reviewed", "all_reviewed": false},
  "processing_progress": {"total": 0, "queued": 0, "processing": 0, "in_flight": 0, "completed": 0, "failed": 0, "percent": 0.0, "finished": false},
  "export": {"pptx_available": false, "pptx_url": null, "slide_count": 0, "partial": false, "excluded": []},
  "images": []
}
```

Invalid option example → `400`:

```bash
curl -X POST http://localhost:8000/api/v1/collections -H "Content-Type: application/json" -d '{"options": {"compression_quality": 500}}'
```

```json
{"success": false, "error": {"message": "Invalid processing configuration: Input should be less than or equal to 100", "code": "INVALID_OPTIONS"}}
```

---

## 2. Upload multiple images

**[PROPOSED]** `POST /api/v1/collections/{collection_id}/images` — multipart, repeated `files` parts (1 to 10), optional repeated `client_upload_ids` in the same order.

```bash
curl -X POST http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images \
  -F "files=@board1.jpg;type=image/jpeg" \
  -F "files=@board2.jpg;type=image/jpeg" \
  -F "files=@blurry.jpg;type=image/jpeg" \
  -F "client_upload_ids=5b0f7c3e-0001-4a6e-9d2a-aaaaaaaaaaa1" \
  -F "client_upload_ids=5b0f7c3e-0002-4a6e-9d2a-aaaaaaaaaaa2" \
  -F "client_upload_ids=5b0f7c3e-0003-4a6e-9d2a-aaaaaaaaaaa3"
```

**201 Created** — one result per file, in request order. `upload_index` is the permanent position.

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "revision": 4,
  "results": [
    {
      "index": 0,
      "client_upload_id": "5b0f7c3e-0001-4a6e-9d2a-aaaaaaaaaaa1",
      "filename": "board1.jpg",
      "status": "accepted",
      "image": {
        "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01",
        "upload_index": 0,
        "display_position": 1,
        "client_upload_id": "5b0f7c3e-0001-4a6e-9d2a-aaaaaaaaaaa1",
        "original_filename": "board1.jpg",
        "review_status": "in_review",
        "processing_status": "not_started",
        "review_revision": 1,
        "manual_corners_used": false,
        "original": {
          "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01",
          "original_filename": "board1.jpg",
          "format": "JPEG",
          "extension": "jpg",
          "width": 4000,
          "height": 3000,
          "channels": 3,
          "size_bytes": 3245118,
          "raw_image_size_bytes": 36000000
        },
        "review": {
          "coordinate_space": "decoded_pixels",
          "corner_order": ["top_left", "top_right", "bottom_right", "bottom_left"],
          "decoded": {"width": 4000, "height": 3000},
          "review_image": {
            "url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/review-image",
            "width": 2048,
            "height": 1536,
            "scale": 0.512
          },
          "detection": {
            "status": "detected",
            "score": 0.6095,
            "area_ratio": 0.64,
            "confidence": "high",
            "method": "canny_contour_quad",
            "detector_version": "rectify.canny-quad.v1",
            "warning": null
          },
          "detected_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
          "suggested_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
          "suggested_corners_source": "auto_detected",
          "requires_manual_adjustment": false,
          "approved_corners": null,
          "corners_source": null,
          "corners_user_adjusted": false,
          "reviewed_at": null,
          "preview_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/preview"
        },
        "variants": ["original"],
        "outputs": {
          "original": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/original",
          "rectified": null,
          "enhanced": null,
          "segmented": null,
          "compressed": null
        },
        "thumbnail_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/thumbnail",
        "metrics": null,
        "warnings": [],
        "error": null
      },
      "error": null
    },
    {
      "index": 1,
      "client_upload_id": "5b0f7c3e-0002-4a6e-9d2a-aaaaaaaaaaa2",
      "filename": "board2.jpg",
      "status": "accepted",
      "image": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f02", "upload_index": 1, "display_position": 2, "review_status": "in_review", "processing_status": "not_started", "review_revision": 1, "...": "same structure as image 1, abbreviated here"},
      "error": null
    },
    {
      "index": 2,
      "client_upload_id": "5b0f7c3e-0003-4a6e-9d2a-aaaaaaaaaaa3",
      "filename": "blurry.jpg",
      "status": "accepted",
      "image": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f03", "upload_index": 2, "display_position": 3, "review_status": "in_review", "processing_status": "not_started", "review_revision": 1, "...": "same structure as image 1, abbreviated here"},
      "error": null
    }
  ],
  "counts": {"uploaded": 3, "in_review": 3, "approved": 0, "rejected": 0, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 0, "total": 3, "label": "0 / 3 images reviewed", "all_reviewed": false}
}
```

> The `"...": "…abbreviated…"` members in results 2 and 3 are documentation shorthand, **not** part of the real response, which repeats the full `ImageView` for every accepted image.

Image 4 (not detected) looks like this once it is uploaded (§3). The fallback gives the client four draggable handles:

```json
"detection": {"status": "not_detected", "score": null, "area_ratio": null, "confidence": "none", "method": "canny_contour_quad", "detector_version": "rectify.canny-quad.v1", "warning": "Automatic board boundary detection did not find a reliable four-corner board; original image retained."},
"detected_corners": null,
"suggested_corners": [[0.0, 0.0], [3000.0, 0.0], [3000.0, 2000.0], [0.0, 2000.0]],
"suggested_corners_source": "full_frame_default",
"requires_manual_adjustment": true
```

---

## 3. Upload additional images

The collection is still `reviewing`, so more photographs can be added; they receive the next indices (3 and 4). The earlier images and their order are untouched.

```bash
curl -X POST http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images \
  -F "files=@board4.png;type=image/png" \
  -F "files=@board5.webp;type=image/webp" \
  -F "client_upload_ids=5b0f7c3e-0004-4a6e-9d2a-aaaaaaaaaaa4" \
  -F "client_upload_ids=5b0f7c3e-0005-4a6e-9d2a-aaaaaaaaaaa5"
```

**201 Created** (results abbreviated to the identifying fields; each `image` is a full `ImageView`)

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "revision": 6,
  "results": [
    {"index": 0, "client_upload_id": "5b0f7c3e-0004-4a6e-9d2a-aaaaaaaaaaa4", "filename": "board4.png", "status": "accepted",
     "image": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04", "upload_index": 3, "display_position": 4, "review_status": "in_review"}, "error": null},
    {"index": 1, "client_upload_id": "5b0f7c3e-0005-4a6e-9d2a-aaaaaaaaaaa5", "filename": "board5.webp", "status": "accepted",
     "image": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f05", "upload_index": 4, "display_position": 5, "review_status": "in_review"}, "error": null}
  ],
  "counts": {"uploaded": 5, "in_review": 5, "approved": 0, "rejected": 0, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 0, "total": 5, "label": "0 / 5 images reviewed", "all_reviewed": false}
}
```

---

## 4. Retry-safe upload and mixed results

### 4.1 Replaying an upload (network was lost, client retries)

Re-sending image 4 with the **same** `client_upload_id`:

```bash
curl -X POST http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images \
  -F "files=@board4.png;type=image/png" \
  -F "client_upload_ids=5b0f7c3e-0004-4a6e-9d2a-aaaaaaaaaaa4"
```

**200 OK** — nothing new was stored.

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "revision": 6,
  "results": [
    {"index": 0, "client_upload_id": "5b0f7c3e-0004-4a6e-9d2a-aaaaaaaaaaa4", "filename": "board4.png", "status": "duplicate",
     "image": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04", "upload_index": 3, "display_position": 4, "review_status": "in_review"}, "error": null}
  ],
  "counts": {"uploaded": 5, "in_review": 5, "approved": 0, "rejected": 0, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 0, "total": 5, "label": "0 / 5 images reviewed", "all_reviewed": false}
}
```

### 4.2 Mixed result (separate illustrative collection): one corrupt file among valid ones

**201 Created** — HTTP success because at least one file was accepted; the bad file carries its own error.

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "revision": 3,
  "results": [
    {"index": 0, "client_upload_id": null, "filename": "good1.jpg", "status": "accepted", "image": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f11", "upload_index": 0}, "error": null},
    {"index": 1, "client_upload_id": null, "filename": "broken.jpg", "status": "rejected", "image": null,
     "error": {"code": "INVALID_IMAGE", "message": "Invalid or corrupted image file.", "status_code": 400}},
    {"index": 2, "client_upload_id": null, "filename": "good2.png", "status": "accepted", "image": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f12", "upload_index": 1}, "error": null}
  ],
  "counts": {"uploaded": 2, "in_review": 2, "approved": 0, "rejected": 0, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 0, "total": 2, "label": "0 / 2 images reviewed", "all_reviewed": false}
}
```

Rejected files never consume an `upload_index` that appears in the collection; accepted files keep consecutive request-order positions.

### 4.3 Every file rejected

**415 Unsupported Media Type** (the first rejection's status); per-file results are in `details`.

```json
{
  "success": false,
  "error": {
    "message": "Unsupported image format. Use JPEG, PNG or WEBP.",
    "code": "UNSUPPORTED_FORMAT",
    "details": {
      "results": [
        {"index": 0, "filename": "scan.gif", "status": "rejected",
         "error": {"code": "UNSUPPORTED_FORMAT", "message": "Unsupported image format. Use JPEG, PNG or WEBP.", "status_code": 415}}
      ]
    }
  }
}
```

---

## 5. Retrieve image detail, detected corners and the review image

### 5.1 Image detail

**[PROPOSED]** `GET /api/v1/collections/{collection_id}/images/{image_id}`

```bash
curl http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01
```

**200 OK** — the `review` block (same shape as in §2) tells the client everything needed for the overlay: `detected_corners`, `suggested_corners`, `detection.status`, `requires_manual_adjustment`, `decoded` size and the review image `scale`. Before processing, `timeline` and `stages` are empty:

```json
{
  "success": true,
  "image": {
    "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01",
    "upload_index": 0,
    "display_position": 1,
    "review_status": "in_review",
    "processing_status": "not_started",
    "review_revision": 1,
    "review": {"coordinate_space": "decoded_pixels", "...": "as shown in section 2"},
    "timeline": null,
    "stages": {}
  }
}
```

(`"..."` is documentation shorthand.)

### 5.2 Review image (the picture to draw handles on)

**[PROPOSED]** `GET /api/v1/collections/{collection_id}/images/{image_id}/review-image`

```bash
curl -D - -o review1.jpg http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/review-image
```

```text
HTTP/1.1 200 OK
content-type: image/jpeg
content-length: 412345
x-review-width: 2048
x-review-height: 1536
x-decoded-width: 4000
x-decoded-height: 3000
etag: "a1b2c3d4e5f60718293a4b5c6d7e8f01-1"
cache-control: private, max-age=86400, immutable
```

Coordinate mapping (client-side), using `scale = 0.512`:

| Space | Top-left handle |
|---|---|
| Review-image pixels | `(200.96, 147.46)` |
| Decoded pixels (`÷ scale`) | `(392.5, 288.0)` |
| Normalized (`÷ decoded size`) | `(0.0981, 0.0960)` |

### 5.3 Preserved original (works before processing)

**[PROPOSED]** `GET …/images/{image_id}/original` returns the uploaded bytes unchanged. It still carries EXIF orientation; do not draw corners on it.

```text
HTTP/1.1 200 OK
content-type: image/jpeg
content-disposition: attachment; filename="board1.jpg"
```

---

## 6. Rectified preview for adjusted corners

**[PROPOSED]** `POST …/images/{image_id}/preview?max_edge=1024` — stateless; no state, file or revision changes; no enhancement, segmentation or compression.

```bash
curl -X POST "http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/preview?max_edge=1024" \
  -H "Content-Type: application/json" \
  -o preview1.jpg -D - \
  -d '{"coordinate_space": "decoded_pixels", "corners": [[392.5, 288.0], [3611.0, 301.5], [3598.5, 2712.0], [401.0, 2699.0]]}'
```

```text
HTTP/1.1 200 OK
content-type: image/jpeg
x-preview-width: 1024
x-preview-height: 767
x-final-width: 3218
x-final-height: 2411
x-corners-pixels: [[392.5,288.0],[3611.0,301.5],[3598.5,2712.0],[401.0,2699.0]]
cache-control: no-store
```

`X-Final-Width/Height` is the size `rectified.png` will have after processing. Equivalent request in normalized coordinates (same result):

```json
{"coordinate_space": "normalized", "corners": [[0.098125, 0.096], [0.90275, 0.1005], [0.899625, 0.904], [0.10025, 0.899667]]}
```

---

## 7. Adjust corners and approve

**[PROPOSED]** `PUT …/images/{image_id}/approval`

### 7.1 Approve image 1 with adjusted corners

```bash
curl -X PUT http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/approval \
  -H "Content-Type: application/json" \
  -d '{"coordinate_space": "decoded_pixels", "corners": [[392.5, 288.0], [3611.0, 301.5], [3598.5, 2712.0], [401.0, 2699.0]], "use_detected_corners": false, "expected_review_revision": 1}'
```

**200 OK**

```json
{
  "success": true,
  "idempotent_replay": false,
  "collection_revision": 7,
  "image": {
    "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01",
    "upload_index": 0,
    "display_position": 1,
    "review_status": "approved",
    "processing_status": "not_started",
    "review_revision": 2,
    "manual_corners_used": true,
    "review": {
      "coordinate_space": "decoded_pixels",
      "detected_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
      "approved_corners": [[392.5, 288.0], [3611.0, 301.5], [3598.5, 2712.0], [401.0, 2699.0]],
      "corners_source": "user_adjusted",
      "corners_user_adjusted": true,
      "reviewed_at": "2026-12-14T09:03:10.250+00:00"
    }
  },
  "counts": {"uploaded": 5, "in_review": 4, "approved": 1, "rejected": 0, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 1, "total": 5, "label": "1 / 5 images reviewed", "all_reviewed": false}
}
```

No rectified file was created; `processed/` and `metadata/` are untouched until processing.

### 7.2 Replaying the same approval (network lost, client retries)

Same request, same corners → **200 OK**, `"idempotent_replay": true`, `review_revision` still `2`, collection revision unchanged. The `expected_review_revision: 1` in the original request is not re-checked when the stored corners are identical.

### 7.3 Approve image 2 using the detected corners

```bash
curl -X PUT http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f02/approval \
  -H "Content-Type: application/json" \
  -d '{"use_detected_corners": true}'
```

**200 OK** (abbreviated) — `corners_source` is `auto_detected`, `corners_user_adjusted` is `false`, so the processed metadata will later report `manual_correction: false` although the board was rectified from stored corners.

```json
{
  "success": true,
  "idempotent_replay": false,
  "collection_revision": 8,
  "image": {
    "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f02",
    "review_status": "approved",
    "review_revision": 2,
    "manual_corners_used": false,
    "review": {
      "approved_corners": [[310.0, 240.0], [3720.0, 228.0], [3731.0, 2790.0], [301.0, 2781.0]],
      "corners_source": "auto_detected",
      "corners_user_adjusted": false
    }
  },
  "counts": {"uploaded": 5, "in_review": 3, "approved": 2, "rejected": 0, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 2, "total": 5, "label": "2 / 5 images reviewed", "all_reviewed": false}
}
```

### 7.4 Approve image 4 (detection failed) by drawing corners

```bash
curl -X PUT http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f04/approval \
  -H "Content-Type: application/json" \
  -d '{"coordinate_space": "decoded_pixels", "corners": [[210.0, 160.0], [2790.0, 150.0], [2801.0, 1850.0], [198.0, 1862.0]]}'
```

`corners_source` becomes `user_adjusted`. (`use_detected_corners: true` on this image would return `409 NO_DETECTED_CORNERS`, §20.)

### 7.5 Approve image 5 with detected corners

`{"use_detected_corners": true}` → 200, as in §7.3 (`approved_corners` = `[[180.0,120.0],[2390.0,118.0],[2395.0,1325.0],[175.0,1328.0]]`).

---

## 8. Reject (delete) an image

**[PROPOSED]** `DELETE …/images/{image_id}` — other images, their indices and the collection order are unaffected.

```bash
curl -X DELETE http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f03
```

**200 OK**

```json
{
  "success": true,
  "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f03",
  "review_status": "rejected",
  "collection_revision": 9,
  "counts": {"uploaded": 5, "in_review": 2, "approved": 2, "rejected": 1, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 3, "total": 5, "label": "3 / 5 images reviewed", "all_reviewed": false}
}
```

Repeating the call returns the same 200 body (idempotent). The image remains in the collection as a **tombstone** (`upload_index: 2`, `review_status: "rejected"`, no URLs); its original, review image and thumbnails are purged.

---

## 9. Review progress

**[PROPOSED]** `GET /api/v1/collections/{collection_id}/progress` — after images 1, 2, 3 (deleted), 4 and 5 are all decided, `all_reviewed` is true. Revision numbers follow the storyline: approvals of 4 and 5 bring the revision to 11.

```bash
curl http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/progress
```

**200 OK**

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "status": "reviewing",
  "revision": 11,
  "review_progress": {"reviewed": 5, "total": 5, "label": "5 / 5 images reviewed", "all_reviewed": true},
  "processing_progress": {"total": 4, "queued": 0, "processing": 0, "in_flight": 0, "completed": 0, "failed": 0, "percent": 0.0, "finished": false},
  "counts": {"uploaded": 5, "in_review": 0, "approved": 4, "rejected": 1, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "images": [
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01", "upload_index": 0, "review_status": "approved", "processing_status": "not_started"},
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f02", "upload_index": 1, "review_status": "approved", "processing_status": "not_started"},
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f03", "upload_index": 2, "review_status": "rejected", "processing_status": "skipped"},
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04", "upload_index": 3, "review_status": "approved", "processing_status": "not_started"},
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f05", "upload_index": 4, "review_status": "approved", "processing_status": "not_started"}
  ]
}
```

Approval order (1, 2, 4, 5 in the storyline, but could be any order) never changes `upload_index`.

---

## 10. Finalize the collection

**[PROPOSED]** `POST /api/v1/collections/{collection_id}/finalize`

### 10.1 Success

```bash
curl -X POST http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/finalize \
  -H "Content-Type: application/json" \
  -d '{"expected_revision": 11, "unreviewed_policy": "error"}'
```

**200 OK** — a full `CollectionView` (summary) is returned; abbreviated here:

```json
{
  "success": true,
  "idempotent_replay": false,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "status": "ready_for_processing",
  "revision": 12,
  "finalized_at": "2026-12-14T09:06:40.880+00:00",
  "counts": {"uploaded": 5, "in_review": 0, "approved": 4, "rejected": 1, "queued": 0, "processing": 0, "completed": 0, "failed": 0},
  "review_progress": {"reviewed": 5, "total": 5, "label": "5 / 5 images reviewed", "all_reviewed": true},
  "images": ["... ordered ImageView objects, as in section 13 ..."]
}
```

Repeating the call returns 200 with `"idempotent_replay": true` and the current state. After finalization, uploads, approvals and deletions return `409 COLLECTION_NOT_REVIEWABLE`.

### 10.2 Finalize with undecided images

```json
{
  "success": false,
  "error": {
    "message": "Some images have not been approved or deleted.",
    "code": "UNREVIEWED_IMAGES",
    "details": {"image_ids": ["a1b2c3d4e5f60718293a4b5c6d7e8f05"]}
  }
}
```

HTTP **409**. Only `"unreviewed_policy": "error"` is supported in v1; automatic approval or rejection of unreviewed images is not enabled.

---

## 11. Start batch processing

`POST /api/v1/collections/{collection_id}/process`

```bash
curl -X POST http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/process \
  -H "Content-Type: application/json" -d '{}'
```

**202 Accepted** — returns immediately; processing continues in the background (one worker by default via `BATCH_MAX_WORKERS=1`, configurable).

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "status": "processing",
  "revision": 13,
  "processing_progress": {"total": 4, "queued": 4, "processing": 0, "in_flight": 4, "completed": 0, "failed": 0, "percent": 0.0, "finished": false},
  "counts": {"uploaded": 5, "in_review": 0, "approved": 4, "rejected": 1, "queued": 4, "processing": 0, "completed": 0, "failed": 0},
  "progress_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/progress"
}
```

A second call while `processing` returns **202** with the current progress and starts nothing. Calling `process` before finalize returns `409 COLLECTION_NOT_FINALIZED`.

---

## 12. Processing progress

`GET …/progress` while two images are done, one is running and one is queued (`in_flight == queued + processing`):

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "status": "processing",
  "revision": 18,
  "review_progress": {"reviewed": 5, "total": 5, "label": "5 / 5 images reviewed", "all_reviewed": true},
  "processing_progress": {"total": 4, "queued": 1, "processing": 1, "in_flight": 2, "completed": 2, "failed": 0, "percent": 50.0, "finished": false},
  "counts": {"uploaded": 5, "in_review": 0, "approved": 4, "rejected": 1, "queued": 1, "processing": 1, "completed": 2, "failed": 0},
  "images": [
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01", "upload_index": 0, "review_status": "approved", "processing_status": "completed"},
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f02", "upload_index": 1, "review_status": "approved", "processing_status": "completed"},
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f03", "upload_index": 2, "review_status": "rejected", "processing_status": "skipped"},
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04", "upload_index": 3, "review_status": "approved", "processing_status": "processing"},
    {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f05", "upload_index": 4, "review_status": "approved", "processing_status": "queued"}
  ]
}
```

When the last image finishes: `"status": "completed"`, `"processing_progress": {"total": 4, "queued": 0, "processing": 0, "in_flight": 0, "completed": 4, "failed": 0, "percent": 100.0, "finished": true}`.

---

## 13. Retrieve the complete collection

**[PROPOSED]** `GET /api/v1/collections/{collection_id}` (`?view=summary` is the default; `?view=full` adds each image's `timeline` and `stages`).

```bash
curl http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc
```

**200 OK** — images ordered by `upload_index` regardless of approval or completion order; the rejected image is a tombstone.

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "name": "Physics class 14 Dec",
  "status": "completed",
  "revision": 21,
  "created_at": "2026-12-14T09:00:00.000+00:00",
  "updated_at": "2026-12-14T09:07:35.912+00:00",
  "finalized_at": "2026-12-14T09:06:40.880+00:00",
  "processing_started_at": "2026-12-14T09:07:31.100+00:00",
  "processing_completed_at": "2026-12-14T09:07:35.912+00:00",
  "options": {"enable_segmentation": true, "output_format": "JPEG", "compression_quality": 90},
  "counts": {"uploaded": 5, "in_review": 0, "approved": 4, "rejected": 1, "queued": 0, "processing": 0, "completed": 4, "failed": 0},
  "review_progress": {"reviewed": 5, "total": 5, "label": "5 / 5 images reviewed", "all_reviewed": true},
  "processing_progress": {"total": 4, "queued": 0, "processing": 0, "in_flight": 0, "completed": 4, "failed": 0, "percent": 100.0, "finished": true},
  "export": {
    "pptx_available": true,
    "pptx_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/download/pptx",
    "slide_count": 4,
    "partial": false,
    "excluded": []
  },
  "images": [
    {
      "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01",
      "upload_index": 0,
      "display_position": 1,
      "client_upload_id": "5b0f7c3e-0001-4a6e-9d2a-aaaaaaaaaaa1",
      "original_filename": "board1.jpg",
      "review_status": "approved",
      "processing_status": "completed",
      "review_revision": 2,
      "manual_corners_used": true,
      "original": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01", "original_filename": "board1.jpg", "format": "JPEG", "extension": "jpg", "width": 4000, "height": 3000, "channels": 3, "size_bytes": 3245118, "raw_image_size_bytes": 36000000},
      "review": {
        "coordinate_space": "decoded_pixels",
        "corner_order": ["top_left", "top_right", "bottom_right", "bottom_left"],
        "decoded": {"width": 4000, "height": 3000},
        "review_image": {"url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/review-image", "width": 2048, "height": 1536, "scale": 0.512},
        "detection": {"status": "detected", "score": 0.6095, "area_ratio": 0.64, "confidence": "high", "method": "canny_contour_quad", "detector_version": "rectify.canny-quad.v1", "warning": null},
        "detected_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
        "suggested_corners": [[400.0, 300.0], [3600.0, 300.0], [3600.0, 2700.0], [400.0, 2700.0]],
        "suggested_corners_source": "auto_detected",
        "requires_manual_adjustment": false,
        "approved_corners": [[392.5, 288.0], [3611.0, 301.5], [3598.5, 2712.0], [401.0, 2699.0]],
        "corners_source": "user_adjusted",
        "corners_user_adjusted": true,
        "reviewed_at": "2026-12-14T09:03:10.250+00:00",
        "preview_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/preview"
      },
      "variants": ["original", "rectified", "enhanced", "segmented", "compressed"],
      "outputs": {
        "original": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/original",
        "rectified": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f01/rectified",
        "enhanced": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f01/enhanced",
        "segmented": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f01/segmented",
        "compressed": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f01/compressed"
      },
      "thumbnail_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/thumbnail",
      "metrics": {
        "input_size_bytes": 3245118,
        "raw_image_size_bytes": 36000000,
        "enhanced_raw_size_bytes": 23275794,
        "compressed_size_bytes": 1184220,
        "compression_ratio": 19.655,
        "space_savings_percent": 94.91,
        "compression_ratio_vs_raw": 19.655,
        "compression_ratio_vs_input": 2.7403,
        "space_savings_vs_raw_percent": 94.91,
        "space_savings_vs_input_percent": 63.51,
        "total_duration_ms": 1168.2,
        "stage_durations_ms": {"decode": 118.4, "geometry": 301.2, "enhancement": 402.7, "segmentation": 41.9, "compression": 86.3, "storage": 214.5},
        "board_detected": true,
        "rectification_applied": true,
        "manual_correction": true,
        "original_width": 4000,
        "original_height": 3000,
        "processed_width": 3218,
        "processed_height": 2411
      },
      "warnings": [],
      "error": null
    },
    {
      "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f02",
      "upload_index": 1,
      "display_position": 2,
      "client_upload_id": "5b0f7c3e-0002-4a6e-9d2a-aaaaaaaaaaa2",
      "original_filename": "board2.jpg",
      "review_status": "approved",
      "processing_status": "completed",
      "review_revision": 2,
      "manual_corners_used": false,
      "original": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f02", "original_filename": "board2.jpg", "format": "JPEG", "extension": "jpg", "width": 4032, "height": 3024, "channels": 3, "size_bytes": 2910442, "raw_image_size_bytes": 36578304},
      "review": {
        "coordinate_space": "decoded_pixels",
        "corner_order": ["top_left", "top_right", "bottom_right", "bottom_left"],
        "decoded": {"width": 4032, "height": 3024},
        "review_image": {"url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f02/review-image", "width": 2048, "height": 1536, "scale": 0.5079},
        "detection": {"status": "detected", "score": 0.685, "area_ratio": 0.7153, "confidence": "high", "method": "canny_contour_quad", "detector_version": "rectify.canny-quad.v1", "warning": null},
        "detected_corners": [[310.0, 240.0], [3720.0, 228.0], [3731.0, 2790.0], [301.0, 2781.0]],
        "suggested_corners": [[310.0, 240.0], [3720.0, 228.0], [3731.0, 2790.0], [301.0, 2781.0]],
        "suggested_corners_source": "auto_detected",
        "requires_manual_adjustment": false,
        "approved_corners": [[310.0, 240.0], [3720.0, 228.0], [3731.0, 2790.0], [301.0, 2781.0]],
        "corners_source": "auto_detected",
        "corners_user_adjusted": false,
        "reviewed_at": "2026-12-14T09:03:42.011+00:00",
        "preview_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f02/preview"
      },
      "variants": ["original", "rectified", "enhanced", "segmented", "compressed"],
      "outputs": {
        "original": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f02/original",
        "rectified": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f02/rectified",
        "enhanced": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f02/enhanced",
        "segmented": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f02/segmented",
        "compressed": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f02/compressed"
      },
      "thumbnail_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f02/thumbnail",
      "metrics": {
        "input_size_bytes": 2910442,
        "raw_image_size_bytes": 36578304,
        "enhanced_raw_size_bytes": 26362980,
        "compressed_size_bytes": 1402115,
        "compression_ratio": 18.8023,
        "space_savings_percent": 94.68,
        "compression_ratio_vs_raw": 18.8023,
        "compression_ratio_vs_input": 2.0757,
        "space_savings_vs_raw_percent": 94.68,
        "space_savings_vs_input_percent": 51.83,
        "total_duration_ms": 1214.9,
        "stage_durations_ms": {"decode": 121.0, "geometry": 318.4, "enhancement": 415.3, "segmentation": 44.2, "compression": 92.8, "storage": 223.2},
        "board_detected": true,
        "rectification_applied": true,
        "manual_correction": false,
        "original_width": 4032,
        "original_height": 3024,
        "processed_width": 3430,
        "processed_height": 2562
      },
      "warnings": [],
      "error": null
    },
    {
      "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f03",
      "upload_index": 2,
      "display_position": null,
      "client_upload_id": "5b0f7c3e-0003-4a6e-9d2a-aaaaaaaaaaa3",
      "original_filename": "blurry.jpg",
      "review_status": "rejected",
      "processing_status": "skipped",
      "review_revision": 2,
      "manual_corners_used": false,
      "original": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f03", "original_filename": "blurry.jpg", "format": "JPEG", "extension": "jpg", "width": 3024, "height": 4032, "channels": 3, "size_bytes": 2488812, "raw_image_size_bytes": 36578304},
      "review": null,
      "variants": [],
      "outputs": {"original": null, "rectified": null, "enhanced": null, "segmented": null, "compressed": null},
      "thumbnail_url": null,
      "metrics": null,
      "warnings": [],
      "error": null
    },
    {
      "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04",
      "upload_index": 3,
      "display_position": 3,
      "client_upload_id": "5b0f7c3e-0004-4a6e-9d2a-aaaaaaaaaaa4",
      "original_filename": "board4.png",
      "review_status": "approved",
      "processing_status": "completed",
      "review_revision": 2,
      "manual_corners_used": true,
      "original": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04", "original_filename": "board4.png", "format": "PNG", "extension": "png", "width": 3000, "height": 2000, "channels": 3, "size_bytes": 5402331, "raw_image_size_bytes": 18000000},
      "review": {
        "coordinate_space": "decoded_pixels",
        "corner_order": ["top_left", "top_right", "bottom_right", "bottom_left"],
        "decoded": {"width": 3000, "height": 2000},
        "review_image": {"url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f04/review-image", "width": 2048, "height": 1365, "scale": 0.6827},
        "detection": {"status": "not_detected", "score": null, "area_ratio": null, "confidence": "none", "method": "canny_contour_quad", "detector_version": "rectify.canny-quad.v1", "warning": "Automatic board boundary detection did not find a reliable four-corner board; original image retained."},
        "detected_corners": null,
        "suggested_corners": [[0.0, 0.0], [3000.0, 0.0], [3000.0, 2000.0], [0.0, 2000.0]],
        "suggested_corners_source": "full_frame_default",
        "requires_manual_adjustment": true,
        "approved_corners": [[210.0, 160.0], [2790.0, 150.0], [2801.0, 1850.0], [198.0, 1862.0]],
        "corners_source": "user_adjusted",
        "corners_user_adjusted": true,
        "reviewed_at": "2026-12-14T09:05:20.700+00:00",
        "preview_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f04/preview"
      },
      "variants": ["original", "rectified", "enhanced", "segmented", "compressed"],
      "outputs": {
        "original": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f04/original",
        "rectified": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f04/rectified",
        "enhanced": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f04/enhanced",
        "segmented": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f04/segmented",
        "compressed": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f04/compressed"
      },
      "thumbnail_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f04/thumbnail",
      "metrics": {
        "input_size_bytes": 5402331,
        "raw_image_size_bytes": 18000000,
        "enhanced_raw_size_bytes": 13290918,
        "compressed_size_bytes": 702884,
        "compression_ratio": 18.9091,
        "space_savings_percent": 94.71,
        "compression_ratio_vs_raw": 18.9091,
        "compression_ratio_vs_input": 7.6859,
        "space_savings_vs_raw_percent": 94.71,
        "space_savings_vs_input_percent": 86.99,
        "total_duration_ms": 1033.6,
        "stage_durations_ms": {"decode": 160.7, "geometry": 250.1, "enhancement": 330.5, "segmentation": 36.0, "compression": 64.2, "storage": 192.1},
        "board_detected": true,
        "rectification_applied": true,
        "manual_correction": true,
        "original_width": 3000,
        "original_height": 2000,
        "processed_width": 2603,
        "processed_height": 1702
      },
      "warnings": [],
      "error": null
    },
    {
      "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f05",
      "upload_index": 4,
      "display_position": 4,
      "client_upload_id": "5b0f7c3e-0005-4a6e-9d2a-aaaaaaaaaaa5",
      "original_filename": "board5.webp",
      "review_status": "approved",
      "processing_status": "completed",
      "review_revision": 2,
      "manual_corners_used": false,
      "original": {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f05", "original_filename": "board5.webp", "format": "WEBP", "extension": "webp", "width": 2560, "height": 1440, "channels": 3, "size_bytes": 210889, "raw_image_size_bytes": 11059200},
      "review": {
        "coordinate_space": "decoded_pixels",
        "corner_order": ["top_left", "top_right", "bottom_right", "bottom_left"],
        "decoded": {"width": 2560, "height": 1440},
        "review_image": {"url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f05/review-image", "width": 2048, "height": 1152, "scale": 0.8},
        "detection": {"status": "detected", "score": 0.7236, "area_ratio": 0.7236, "confidence": "high", "method": "canny_contour_quad", "detector_version": "rectify.canny-quad.v1", "warning": null},
        "detected_corners": [[180.0, 120.0], [2390.0, 118.0], [2395.0, 1325.0], [175.0, 1328.0]],
        "suggested_corners": [[180.0, 120.0], [2390.0, 118.0], [2395.0, 1325.0], [175.0, 1328.0]],
        "suggested_corners_source": "auto_detected",
        "requires_manual_adjustment": false,
        "approved_corners": [[180.0, 120.0], [2390.0, 118.0], [2395.0, 1325.0], [175.0, 1328.0]],
        "corners_source": "auto_detected",
        "corners_user_adjusted": false,
        "reviewed_at": "2026-12-14T09:06:02.330+00:00",
        "preview_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f05/preview"
      },
      "variants": ["original", "rectified", "enhanced", "segmented", "compressed"],
      "outputs": {
        "original": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f05/original",
        "rectified": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f05/rectified",
        "enhanced": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f05/enhanced",
        "segmented": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f05/segmented",
        "compressed": "/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f05/compressed"
      },
      "thumbnail_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f05/thumbnail",
      "metrics": {
        "input_size_bytes": 210889,
        "raw_image_size_bytes": 11059200,
        "enhanced_raw_size_bytes": 8045280,
        "compressed_size_bytes": 512347,
        "compression_ratio": 15.7028,
        "space_savings_percent": 93.63,
        "compression_ratio_vs_raw": 15.7028,
        "compression_ratio_vs_input": 0.4116,
        "space_savings_vs_raw_percent": 93.63,
        "space_savings_vs_input_percent": -142.95,
        "total_duration_ms": 702.5,
        "stage_durations_ms": {"decode": 88.1, "geometry": 160.4, "enhancement": 201.9, "segmentation": 22.7, "compression": 40.5, "storage": 121.3},
        "board_detected": true,
        "rectification_applied": true,
        "manual_correction": false,
        "original_width": 2560,
        "original_height": 1440,
        "processed_width": 2220,
        "processed_height": 1208
      },
      "warnings": [],
      "error": null
    }
  ]
}
```

Notes on the example:

- `display_position` (1-based rank among non-rejected images) is a convenience derived on read; `upload_index` is the stored, permanent order.
- Image 5's WEBP input was smaller than its JPEG compressed output, so the `*_vs_input` ratios show growth (`space_savings_vs_input_percent` is negative). This is the existing metric semantics, not an error.
- A rejected image's `review` is `null` and all URLs are `null`: its artifacts were purged, but it remains in `images[]` so counts and positions stay explainable.

### 13.1 Collection with one failed image

Same structure; only differences are shown. Image 4 failed in enhancement; the collection is `partially_completed`:

```json
{
  "status": "partially_completed",
  "counts": {"uploaded": 5, "in_review": 0, "approved": 4, "rejected": 1, "queued": 0, "processing": 0, "completed": 3, "failed": 1},
  "processing_progress": {"total": 4, "queued": 0, "processing": 0, "in_flight": 0, "completed": 3, "failed": 1, "percent": 100.0, "finished": true},
  "export": {
    "pptx_available": true,
    "pptx_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/download/pptx",
    "slide_count": 3,
    "partial": true,
    "excluded": [
      {"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04", "upload_index": 3, "original_filename": "board4.png", "reason": "processing_failed"}
    ]
  }
}
```

and the failed image entry:

```json
{
  "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04",
  "upload_index": 3,
  "review_status": "approved",
  "processing_status": "failed",
  "variants": ["original"],
  "outputs": {"original": "/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f04/original", "rectified": null, "enhanced": null, "segmented": null, "compressed": null},
  "metrics": null,
  "warnings": [],
  "error": {"stage": "enhancement", "message": "Image enhancement failed."}
}
```

---

## 14. Individual image metadata

**[PROPOSED]** `GET /api/v1/collections/{collection_id}/images/{image_id}` — after processing it adds the full `timeline` and `stages` (the same structures the existing single-image metadata endpoint returns).

```bash
curl http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01
```

**200 OK** (fields already shown in §13 are elided as `"…"` documentation shorthand)

```json
{
  "success": true,
  "image": {
    "image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f01",
    "upload_index": 0,
    "review_status": "approved",
    "processing_status": "completed",
    "manual_corners_used": true,
    "…": "all ImageView fields from section 13",
    "timeline": {
      "uploaded_at": "2026-12-14T09:01:12.402+00:00",
      "processing_started_at": "2026-12-14T09:07:31.115+00:00",
      "processing_completed_at": "2026-12-14T09:07:32.283+00:00",
      "total_duration_ms": 1168.2,
      "stages": [
        {"sequence": 1, "stage": "decode", "status": "completed", "started_at": "2026-12-14T09:07:31.115+00:00", "completed_at": "2026-12-14T09:07:31.233+00:00", "duration_ms": 118.4, "error": null, "warning": null, "metadata": {"format": "JPEG", "width": 4000, "height": 3000, "channels": 3, "input_size_bytes": 3245118, "raw_image_size_bytes": 36000000}},
        {"sequence": 2, "stage": "geometry", "status": "completed", "started_at": "2026-12-14T09:07:31.234+00:00", "completed_at": "2026-12-14T09:07:31.535+00:00", "duration_ms": 301.2, "error": null, "warning": null, "metadata": {"board_detected": true, "rectification_applied": true, "manual_correction": true, "corners": [[392.5, 288.0], [3611.0, 301.5], [3598.5, 2712.0], [401.0, 2699.0]], "rectified_width": 3218, "rectified_height": 2411, "warning": null}},
        {"sequence": 3, "stage": "enhancement", "status": "completed", "started_at": "2026-12-14T09:07:31.536+00:00", "completed_at": "2026-12-14T09:07:31.939+00:00", "duration_ms": 402.7, "error": null, "warning": null, "metadata": {}},
        {"sequence": 4, "stage": "segmentation", "status": "completed", "started_at": "2026-12-14T09:07:31.940+00:00", "completed_at": "2026-12-14T09:07:31.982+00:00", "duration_ms": 41.9, "error": null, "warning": null, "metadata": {"enabled": true}},
        {"sequence": 5, "stage": "compression", "status": "completed", "started_at": "2026-12-14T09:07:31.983+00:00", "completed_at": "2026-12-14T09:07:32.069+00:00", "duration_ms": 86.3, "error": null, "warning": null, "metadata": {"format": "JPEG", "quality": 90, "compressed_size_bytes": 1184220}},
        {"sequence": 6, "stage": "storage", "status": "completed", "started_at": "2026-12-14T09:07:32.070+00:00", "completed_at": "2026-12-14T09:07:32.284+00:00", "duration_ms": 214.5, "error": null, "warning": null, "metadata": {"stored_variants": ["original", "rectified", "enhanced", "compressed", "segmented"]}}
      ]
    },
    "stages": {
      "geometry": {"sequence": 2, "status": "completed", "duration_ms": 301.2, "manual_correction": true, "board_detected": true},
      "segmentation": {"sequence": 4, "status": "completed", "duration_ms": 41.9, "enabled": true}
    }
  }
}
```

Notes: `timeline.uploaded_at` is the real upload time (09:01:12), earlier than `processing_started_at`, because the runner passes the stored `uploaded_at` to the pipeline. The geometry stage's `manual_correction` is `true` for image 1 and `false` for images 2 and 5 even though all three were rectified from stored corners (`corners_user_adjusted`). The six stage names and sequence numbers are the existing fixed contract. The timeline durations above are illustrative and intentionally do not sum exactly to `total_duration_ms` (which also covers inter-stage overhead).

The existing legacy metadata route `GET /api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f01` **[existing]** also works for a processed collection image and now additionally contains a `collection` object in its stored JSON that the existing schema ignores.

---

## 15. Individual processing stages

The viewer order is **Original → Rectified → Enhanced → Segmented (if available) → Compressed**. All URLs come from `ImageView.outputs`.

| Stage | URL | Provider |
|---|---|---|
| Original | `/api/v1/collections/{cid}/images/{iid}/original` | **[PROPOSED]** (works before processing) |
| Rectified | `/api/v1/processing/{iid}/rectified` | **[existing]** |
| Enhanced | `/api/v1/processing/{iid}/enhanced` | **[existing]** |
| Segmented | `/api/v1/processing/{iid}/segmented` | **[existing]** (404 when segmentation was disabled or failed; `outputs.segmented` is then `null`) |
| Compressed | `/api/v1/processing/{iid}/compressed` | **[existing]** |

```bash
curl -D - -o rectified1.png http://localhost:8000/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f01/rectified
curl -D - -o compressed1.jpg http://localhost:8000/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f01/compressed
```

```text
HTTP/1.1 200 OK
content-type: image/png
content-disposition: attachment; filename="a1b2c3d4e5f60718293a4b5c6d7e8f01_rectified.png"

HTTP/1.1 200 OK
content-type: image/jpeg
content-disposition: attachment; filename="a1b2c3d4e5f60718293a4b5c6d7e8f01_compressed.jpg"
```

---

## 16. Thumbnails

**[PROPOSED]** `GET …/images/{image_id}/thumbnail?max_edge=320` — built from the compressed image once processed, otherwise from the review image.

```bash
curl -D - -o thumb1.jpg "http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/images/a1b2c3d4e5f60718293a4b5c6d7e8f01/thumbnail?max_edge=320"
```

```text
HTTP/1.1 200 OK
content-type: image/jpeg
cache-control: private, max-age=300
```

For the rejected image the response is `404` with `ASSET_NOT_FOUND`.

---

## 17. Retry failed images

**[PROPOSED]** `POST …/process` with `{"retry_failed": true}` from `partially_completed` or `failed`. Only failed images are re-run; completed outputs are not touched.

```bash
curl -X POST http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/process \
  -H "Content-Type: application/json" -d '{"retry_failed": true}'
```

**202 Accepted**

```json
{
  "success": true,
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "status": "processing",
  "revision": 22,
  "processing_progress": {"total": 4, "queued": 1, "processing": 0, "in_flight": 1, "completed": 3, "failed": 0, "percent": 75.0, "finished": false},
  "counts": {"uploaded": 5, "in_review": 0, "approved": 4, "rejected": 1, "queued": 1, "processing": 0, "completed": 3, "failed": 0},
  "progress_url": "/api/v1/collections/c0ffee00112233445566778899aabbcc/progress"
}
```

If nothing failed: `409 NOTHING_TO_RETRY`.

---

## 18. PowerPoint export

**[PROPOSED]** `GET /api/v1/collections/{collection_id}/download/pptx`

Saving the file:

```bash
curl -D - -o SnapNote_c0ffee00112233445566778899aabbcc.pptx \
  http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/download/pptx
```

```powershell
Invoke-WebRequest -Uri "http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/download/pptx" `
  -OutFile "SnapNote_c0ffee00112233445566778899aabbcc.pptx"
```

### 18.1 Complete collection

```text
HTTP/1.1 200 OK
content-type: application/vnd.openxmlformats-officedocument.presentationml.presentation
content-disposition: attachment; filename="SnapNote_c0ffee00112233445566778899aabbcc.pptx"
x-snapnote-slide-count: 4
x-snapnote-export-partial: false
x-snapnote-excluded-count: 0
```

Slide contents (16:9, one compressed picture per slide, centred, aspect ratio preserved, 0.25 in margin, no cropping):

| Slide | Image | Source file |
|---:|---|---|
| 1 | `a1b2c3d4…8f01` (`board1.jpg`, index 0) | `compressed.jpg` |
| 2 | `a1b2c3d4…8f02` (`board2.jpg`, index 1) | `compressed.jpg` |
| 3 | `a1b2c3d4…8f04` (`board4.png`, index 3) | `compressed.jpg` |
| 4 | `a1b2c3d4…8f05` (`board5.webp`, index 4) | `compressed.jpg` |

Image 3 (deleted) has no slide. Slide order follows `upload_index`, not approval or completion order.

### 18.2 Partial collection (one failed image)

```text
HTTP/1.1 200 OK
content-type: application/vnd.openxmlformats-officedocument.presentationml.presentation
content-disposition: attachment; filename="SnapNote_c0ffee00112233445566778899aabbcc.pptx"
x-snapnote-slide-count: 3
x-snapnote-export-partial: true
x-snapnote-excluded-count: 1
```

The client should already know from `export.partial` / `export.excluded` (§13.1) and warn the user before downloading.

### 18.3 Require a complete export

```bash
curl -i "http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc/download/pptx?require_complete=true"
```

```json
{
  "success": false,
  "error": {
    "message": "Not all approved images were processed successfully.",
    "code": "EXPORT_INCOMPLETE",
    "details": {"excluded": [{"image_id": "a1b2c3d4e5f60718293a4b5c6d7e8f04", "upload_index": 3, "reason": "processing_failed"}]}
  }
}
```

HTTP **409**.

---

## 19. Delete a collection

**[PROPOSED]** `DELETE /api/v1/collections/{collection_id}`

```bash
curl -X DELETE http://localhost:8000/api/v1/collections/c0ffee00112233445566778899aabbcc
```

**200 OK**

```json
{
  "success": true,
  "status": "deleted",
  "collection_id": "c0ffee00112233445566778899aabbcc",
  "deleted_images": 4,
  "message": "Collection and all associated files deleted."
}
```

`deleted_images` counts images that still had artifacts (the already-rejected tombstone has none). Afterwards all `/collections/{id}...` and the member images' `/processing/{image_id}...` routes return 404. A repeated delete returns 404, which clients should treat as success.

Deleting a collection **member** through the legacy route is refused:

```bash
curl -X DELETE http://localhost:8000/api/v1/processing/a1b2c3d4e5f60718293a4b5c6d7e8f01
```

```json
{"success": false, "error": {"message": "Image belongs to a collection; delete it through the collection.", "code": "IMAGE_IN_COLLECTION"}}
```

HTTP **409**.

---

## 20. Error responses

All errors use one envelope. `message` is always present (it is the only field in today's existing errors); `code` and `details` are additive.

```json
{"success": false, "error": {"message": "Human-readable text", "code": "MACHINE_CODE", "details": {}}}
```

| # | Situation | HTTP | `code` | Example `message` |
|---:|---|---:|---|---|
| 1 | Malformed collection ID (`/collections/not-an-id`) | 400 | `INVALID_COLLECTION_ID` | Invalid collection ID. |
| 2 | Unknown collection | 404 | `COLLECTION_NOT_FOUND` | Collection not found. |
| 3 | Image not in this collection | 404 | `IMAGE_NOT_FOUND` | Image not found in this collection. |
| 4 | Upload after finalize | 409 | `COLLECTION_NOT_REVIEWABLE` | Collection is not accepting changes. |
| 5 | More than 10 files in one request | 400 | `TOO_MANY_FILES` | At most 10 files per request. |
| 6 | `client_upload_ids` count ≠ `files` count | 400 | `CLIENT_IDS_MISMATCH` | client_upload_ids must match the number of files. |
| 7 | File over 10 MB (all files rejected) | 413 | `PAYLOAD_TOO_LARGE` | Maximum upload size is 10 MB. |
| 8 | Collection full | 409 | `COLLECTION_FULL` | Collection already contains the maximum number of images. |
| 9 | Aggregate size exceeded | 413 | `COLLECTION_SIZE_LIMIT` | Collection size limit exceeded. |
| 10 | Corners in wrong order | 400 | `CORNER_WRONG_ORDER` | see below |
| 11 | Concave / self-intersecting corners | 400 | `CORNER_NOT_CONVEX` | Corners do not form a convex quadrilateral. |
| 12 | Corner outside the image | 400 | `CORNER_OUT_OF_BOUNDS` | Corner coordinates must lie within the image. |
| 13 | Corners too close / too small | 400 | `CORNER_TOO_CLOSE`, `CORNER_AREA_TOO_SMALL` | Selected area is too small. |
| 14 | Schema error (wrong JSON types) | 422 | `VALIDATION_ERROR` | Request validation failed. |
| 15 | Approve a rejected image | 409 | `IMAGE_REJECTED` | Image was deleted. |
| 16 | `use_detected_corners` without detection | 409 | `NO_DETECTED_CORNERS` | No corners were detected for this image. |
| 17 | `expected_review_revision` stale | 409 | `REVISION_CONFLICT` | The image changed since it was loaded. |
| 18 | Finalize with undecided images | 409 | `UNREVIEWED_IMAGES` | see §10.2 |
| 19 | Finalize with nothing approved | 409 | `NO_APPROVED_IMAGES` | No approved images to process. |
| 20 | Process before finalize | 409 | `COLLECTION_NOT_FINALIZED` | Collection has not been finalized. |
| 21 | Delete while processing | 409 | `COLLECTION_PROCESSING` | Collection is being processed. |
| 22 | Export before processing finished | 409 | `COLLECTION_NOT_READY` | Processing has not finished. |
| 23 | Export with zero completed images | 409 | `NO_EXPORTABLE_IMAGES` | No processed images available to export. |
| 24 | Delete during export build | 409 | `COLLECTION_BUSY` | Collection is busy. |
| 25 | Thumbnail/review image of a rejected image | 404 | `ASSET_NOT_FOUND` | Image asset not found. |
| 26 | Unexpected server error | 500 | — | Internal server error |

### 20.1 Wrong corner order (HTTP 400)

Request body `{"corners": [[400,300],[400,2700],[3600,2700],[3600,300]]}` (counter-clockwise):

```json
{
  "success": false,
  "error": {
    "message": "Corners are not in top-left, top-right, bottom-right, bottom-left order.",
    "code": "CORNER_WRONG_ORDER",
    "details": {"expected_order": ["top_left", "top_right", "bottom_right", "bottom_left"], "coordinate_space": "decoded_pixels"}
  }
}
```

### 20.2 Concave quadrilateral (HTTP 400)

```json
{
  "success": false,
  "error": {
    "message": "Corners do not form a convex quadrilateral.",
    "code": "CORNER_NOT_CONVEX",
    "details": {"coordinate_space": "decoded_pixels"}
  }
}
```

### 20.3 Out of bounds (HTTP 400)

```json
{
  "success": false,
  "error": {
    "message": "Corner coordinates must lie within the image.",
    "code": "CORNER_OUT_OF_BOUNDS",
    "details": {"corner_index": 1, "image_width": 4000, "image_height": 3000, "coordinate_space": "decoded_pixels"}
  }
}
```

### 20.4 Schema error (HTTP 422)

Request body `{"corners": "not-a-list"}`:

```json
{
  "success": false,
  "error": {
    "message": "Request validation failed.",
    "code": "VALIDATION_ERROR",
    "details": {"errors": [{"loc": ["body", "corners"], "msg": "Input should be a valid list", "type": "list_type"}]}
  }
}
```

### 20.5 Revision conflict (HTTP 409)

```json
{
  "success": false,
  "error": {
    "message": "The collection changed since it was loaded.",
    "code": "REVISION_CONFLICT",
    "details": {"current_revision": 12, "expected_revision": 11}
  }
}
```

### 20.6 Export before processing is finished (HTTP 409)

```json
{
  "success": false,
  "error": {
    "message": "Collection processing has not finished.",
    "code": "COLLECTION_NOT_READY",
    "details": {"status": "processing"}
  }
}
```

### 20.7 Internal error (HTTP 500)

```json
{"success": false, "error": {"message": "Internal server error"}}
```

No stack trace, filesystem path or exception text is ever included.

---

## 21. Existing single-image endpoints (unchanged)

The following **[existing]** endpoints keep their current behaviour and response shapes. Collection images are ordinary SnapNote images once processed, so they also work here.

| Method | Path |
|---|---|
| POST | `/api/v1/processing/upload` |
| GET | `/api/v1/processing/{image_id}` |
| GET | `/api/v1/processing/{image_id}/original` |
| GET | `/api/v1/processing/{image_id}/rectified` |
| GET | `/api/v1/processing/{image_id}/enhanced` |
| GET | `/api/v1/processing/{image_id}/segmented` |
| GET | `/api/v1/processing/{image_id}/compressed` |
| GET | `/api/v1/processing/{image_id}/download/image` |
| GET | `/api/v1/processing/{image_id}/download/pdf` |
| DELETE | `/api/v1/processing/{image_id}` (refused with 409 for collection members) |

Existing single-image JPEG and PDF export are retained; the collection-level PPTX is the new **primary** export for multi-image sessions.
