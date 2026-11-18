# SnapNote — Step-by-step work guide for every team member

This guide follows the agreed four-person split and the SnapNote proposal. Keep one GitHub repository, one `develop` branch, and one feature branch per contributor.

## 1. Final work allocation

| Person | Main responsibility | Owns these outputs |
|---|---|---|
| Thanzil Hussain A | Board geometry and perspective correction | `geometry.py` + geometry notebook |
| Sekar M | Image enhancement, segmentation and morphology | `enhancement.py`, `segmentation.py` + two notebooks |
| Chidroop M J | Python integration, compression, FastAPI and deployment | `pipeline.py`, `compression.py`, API routes and deployment |
| Isravel Y | Android Java application and API client | Android screens, Retrofit client, local save/history and export |

**Important allocation decision:** geometry is one unit; enhancement and segmentation/morphology form the second image-processing unit. Chidroop owns compression because it belongs at the end of the Python processing pipeline. Isravel owns the Android client, not a second Python compression implementation.

## 2. Shared rules — all contributors

1. Work only on your assigned feature branch, created from the latest `develop` branch.
2. Do not rename shared function names, parameters, output keys or API paths without agreement from Chidroop and Isravel.
3. OpenCV images passed between Python modules must be NumPy arrays in **BGR channel order**, normally `uint8`.
4. Processing functions receive an image array. They must not read a hardcoded image path themselves.
5. Processing functions return an output and a metadata dictionary. Keep the original input image unchanged.
6. Jupyter notebooks are for experiments. FastAPI imports `.py` modules only; never import a notebook in the backend.
7. Do not commit `.venv`, personal absolute paths, secrets, `.ipynb_checkpoints`, or large generated result folders.

## 3. Thanzil Hussain A — board detection and perspective correction

**Branch:** `feature/geometry-rectification`

**Files owned:**

```text
backend/notebooks/geometry/01_board_detection_rectification.ipynb
backend/app/processing/geometry.py
backend/tests/test_geometry.py
backend/samples/geometry/       # only small, approved sample images
```

### Step 1 — Experiment in Jupyter Notebook

Create `01_board_detection_rectification.ipynb`. Work through the following sequence using a small set of board photos that includes a front-facing photo and tilted photos. Include a difficult photo with shadows or glare if available.

1. Load the image with OpenCV and display it. Record its width and height. Remember that `cv2.imread()` returns BGR.
2. Convert the image to grayscale for boundary detection. Perform RGB/HSI conversion only where it helps the selected colour analysis; do not label HSV as HSI.
3. Apply Gaussian blur to reduce small noise before edge detection. Compare a small number of kernel choices and keep the one that preserves the board boundary.
4. Apply Canny edge detection. Display the edge map and adjust the two thresholds until the board outline is visible without excessive noise.
5. Find contours and identify a likely four-sided board boundary. Reject contours that clearly do not represent the board.
6. Extract four corner points and order them consistently as top-left, top-right, bottom-right, bottom-left.
7. Calculate the destination rectangle dimensions and apply `cv2.getPerspectiveTransform()` with `cv2.warpPerspective()`.
8. Compare the original and rectified images. Check whether the board is straight and whether writing near the edges is retained.
9. Record the parameter values that worked best and the cases where automatic detection failed. Do not claim successful detection when four reliable corners were not found.

### Step 2 — Move the selected algorithm into Python

Implement the final reusable function in `backend/app/processing/geometry.py`:

```python
def rectify_board(image_bgr, manual_corners=None):
    # 1. Detect the board boundary when manual corners are not supplied.
    # 2. Identify four corners.
    # 3. Order corners: TL, TR, BR, BL.
    # 4. Apply perspective transformation.
    # 5. Return the rectified BGR image and metadata.
    return rectified_image, metadata
```

Use this agreed contract:

- `image_bgr`: input OpenCV image in BGR order.
- `manual_corners`: optional four `[x, y]` points in TL, TR, BR, BL order.
- Return: `(rectified_bgr, metadata)`.
- Metadata must include `board_detected`, `rectification_applied`, and `corners`. Add a short `warning` when automatic detection is uncertain.
- If the board is not detected and no manual corners are given, return an unchanged copy of the input with `board_detected=False` and `rectification_applied=False`. Do not apply a guessed transform.
- If manual corners are supplied, use those corners and mark that manual correction was used in metadata.

Do not put `cv2.imread()`, notebook display code, or hardcoded file paths inside `rectify_board()`.

### Step 3 — Run the function outside Jupyter

Use one sample image to confirm the Python function works independently:

```python
import cv2
from app.processing.geometry import rectify_board

image = cv2.imread("samples/geometry/tilted_board.jpg")
if image is None:
    raise FileNotFoundError("Sample image could not be loaded")

rectified, metadata = rectify_board(image)
print(metadata)
cv2.imwrite("results/rectified.jpg", rectified)
```

The expected result is a saved rectified image when detection succeeds, or the unchanged image plus a clear warning when detection fails.

### Step 4 — Commit and hand over

Commit only the geometry work:

| Deliverable | What it must show |
|---|---|
| Experiment notebook | Detection stages, corner order, warp result and selected parameters |
| `geometry.py` | Reusable `rectify_board()` function |
| `test_geometry.py` | One simple check that the function returns an image and the required metadata |
| Output images | Original and rectified examples from the notebook |
| Short README | Algorithm steps, parameter choices, manual-corner format and known failure cases |

Chidroop must be able to call `rectify_board(image_bgr, manual_corners)` without opening your notebook or changing your code.

## 4. Sekar M — enhancement, segmentation and morphology

**Branch:** `feature/enhancement-segmentation`

**Files owned:**

```text
backend/notebooks/enhancement/01_histogram_and_filters.ipynb
backend/notebooks/segmentation/01_segmentation_morphology.ipynb
backend/app/processing/enhancement.py
backend/app/processing/segmentation.py
backend/tests/test_enhancement.py
backend/tests/test_segmentation.py
```

Use the **rectified image from Thanzil** as the normal input for these experiments. Do not spend time implementing board-corner detection; that belongs to Thanzil.

### Step 1 — Experiment with enhancement in Jupyter

Create `01_histogram_and_filters.ipynb`.

1. Load a rectified board image and inspect its brightness, contrast and colour distribution.
2. Plot or inspect the grayscale histogram. Note whether the image is too dark, washed out or unevenly illuminated.
3. Compare a basic histogram equalization method with CLAHE. Choose the method that improves writing visibility without exaggerating chalk/marker noise or glare.
4. Compare suitable spatial filters for noise reduction, such as Gaussian, median or bilateral filtering. Do not apply every filter in sequence; select the one that best preserves thin writing and diagram lines.
5. Demonstrate one frequency-domain filtering method using the Fourier transform if it provides a useful improvement. Keep it as a documented processing option rather than adding it automatically when it degrades the image.
6. Compare a sharpening method, such as unsharp masking or a Laplacian-based method. Avoid halos around text and board edges.
7. Apply colour enhancement only when it improves marker/chalk visibility. Preserve useful colour information.
8. Combine the chosen operations into one sensible enhancement sequence. Save the final candidate and record the selected parameters.

### Step 2 — Convert enhancement into a Python module

Implement in `backend/app/processing/enhancement.py`:

```python
def enhance_image(image_bgr):
    # 1. Apply the selected contrast/histogram operation.
    # 2. Apply the selected denoising/filtering operation.
    # 3. Apply sharpening or colour enhancement when useful.
    return enhanced_bgr, metadata
```

Agreed contract:

- Input: rectified BGR image.
- Return: `(enhanced_bgr, metadata)`.
- Metadata should state which enhancement operations were applied and include the selected parameters or a warning if enhancement was skipped.
- Keep output as a three-channel BGR image so the next backend stage can process it consistently.

### Step 3 — Experiment with segmentation and morphology in Jupyter

Create `01_segmentation_morphology.ipynb`.

1. Start from the same rectified image, and also inspect the enhanced result where useful.
2. Convert to the appropriate grayscale or colour representation for segmentation.
3. Compare global thresholding, Otsu thresholding and adaptive thresholding. Use the method that best separates writing from the board under the tested lighting condition.
4. Generate a Canny edge map to inspect text, diagram and boundary edges. Use Hough line detection only where it helps demonstrate or extract meaningful line structures.
5. Try region/contour segmentation where it provides a useful result for board content.
6. Apply erosion, dilation, opening and closing separately. Compare the effect of each operation on thin characters and diagram lines.
7. Select only the morphology operation(s) that improve the intended output. Record the kernel size and iteration count.
8. Keep this output as an optional segmentation/morphology result. Do not force a black-and-white result into the main enhanced note if it removes coloured writing or fine details.

### Step 4 — Convert segmentation into a Python module

Implement in `backend/app/processing/segmentation.py`:

```python
def segment_and_clean(image_bgr):
    # 1. Create the selected threshold/edge/region result.
    # 2. Apply selected morphology operations.
    # 3. Return the diagnostic/cleaned result and metadata.
    return segmented_image, metadata
```

Agreed contract:

- Input: rectified or enhanced BGR image, as agreed with Chidroop.
- Return: `(segmented_image, metadata)`.
- Metadata should identify the thresholding and morphology methods used.
- The result may be a diagnostic mask or cleaned image, but its colour/channel format must be documented. Tell Chidroop whether it is three-channel BGR or a single-channel mask.

**Important pipeline decision:** segmentation is an additional academic/diagnostic stage. The default user-facing `enhanced` and `compressed` results must retain the full-colour enhanced image. Do not make compression depend on a binary segmentation mask.

### Step 5 — Run both functions outside Jupyter

Run `enhance_image()` on one rectified BGR image and `segment_and_clean()` on the agreed input. Save their outputs and print their metadata. Confirm that neither function requires notebook variables or a hardcoded image path.

### Step 6 — Commit and hand over

| Deliverable | What it must show |
|---|---|
| Enhancement notebook | Histogram, filter comparisons, sharpening/colour results and selected sequence |
| Segmentation notebook | Threshold, edge/Hough, region and morphology comparisons |
| `enhancement.py` | Reusable `enhance_image()` function |
| `segmentation.py` | Reusable `segment_and_clean()` function |
| Two small test files | One simple function/metadata check for each module |
| Output images | Original rectified, enhanced and optional segmentation examples |
| Short README | Chosen methods, parameter values, channel format and known limitations |

Chidroop must be able to call both functions from `pipeline.py` without opening either notebook.

## 5. Chidroop M J — Python integration, compression, FastAPI and deployment

**Branch:** `feature/fastapi-integration`

**Files owned:**

```text
backend/app/processing/compression.py
backend/app/services/pipeline.py
backend/app/api/routes/health.py
backend/app/api/routes/processing.py
backend/app/api/routes/results.py
backend/app/schemas/response.py
backend/app/config.py
backend/requirements.txt
backend/README.md
```

You do not need a Jupyter notebook for this role. Your task is to connect the Python modules and make them callable by the Android app.

### Step 1 — Prepare and run the shared backend

1. Start from the existing `backend/` starter folder.
2. Create and activate a Python virtual environment.
3. Install `backend/requirements.txt`.
4. Run the existing FastAPI application with Uvicorn.
5. Open `/docs` and confirm the starter API page loads before integrating the real algorithms.

### Step 2 — Freeze the module interfaces with Thanzil and Sekar

Use these functions as the shared contract:

```python
# geometry.py
rectify_board(image_bgr, manual_corners=None) -> (rectified_bgr, metadata)

# enhancement.py
enhance_image(image_bgr) -> (enhanced_bgr, metadata)

# segmentation.py
segment_and_clean(image_bgr) -> (segmented_image, metadata)
```

All contributors must tell you the image channel format and metadata keys. Do not modify their algorithms inside the API route files.

### Step 3 — Implement the compression module

Implement in `backend/app/processing/compression.py`:

```python
def compress_image(image_bgr, quality=88):
    # Encode the full-colour enhanced image as JPEG.
    # Return encoded JPEG bytes.
    return compressed_bytes
```

Use OpenCV JPEG encoding and a configurable quality value. The input should be the enhanced BGR image, not the segmentation mask. Lower quality can reduce file size but may make small writing harder to read, so choose and record one default quality after comparing the output.

### Step 4 — Connect the processing pipeline

Implement/complete `backend/app/services/pipeline.py` in this order:

1. Decode the uploaded image bytes into a BGR image using the shared image-I/O helper.
2. Preserve the exact original upload bytes.
3. Call `rectify_board()` and collect geometry metadata.
4. Call `enhance_image()` with the rectified image and collect enhancement metadata.
5. Call `segment_and_clean()` as a separate optional/diagnostic stage and collect segmentation metadata.
6. Call `compress_image()` on the **enhanced colour image**.
7. Save original, rectified, enhanced and compressed outputs under one result ID. Save the segmentation output only as an optional diagnostic artifact if the team needs it for project review.
8. Calculate the processing time, input/output file sizes, compression ratio, board-detection status and image dimensions.
9. Return one metadata object containing the result ID, output paths, metrics and stage metadata.

Do not reimplement Thanzil's or Sekar's algorithms in `pipeline.py`. The pipeline should only call them in order.

### Step 5 — Expose the API expected by Android

Keep the shared API contract in `docs/API_CONTRACT.md`:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Android checks whether the backend is available |
| POST | `/api/v1/process` | Upload one board photo; optional manual corners |
| GET | `/api/v1/results/{request_id}` | Retrieve processing metadata |
| GET | `/api/v1/results/{request_id}/{variant}` | Retrieve original, rectified, enhanced or compressed image bytes |

The upload field name must be `file`. The optional `manual_corners` field must contain four points in TL, TR, BR, BL order. Do not change endpoint names or JSON keys without informing Isravel.

The process response should contain:

- `request_id` and `status`;
- `outputs` paths for `original`, `rectified`, `enhanced` and `compressed`;
- `metrics` including processing time, board detection, input size, compressed size and compression ratio;
- `stages` metadata from geometry, enhancement and segmentation.

### Step 6 — Verify the API once with a real sample

Use FastAPI `/docs` to upload one valid board photo. Confirm the response contains the agreed fields and that each of the four image URLs returns the correct image. This is the required integration check; do not build a separate large test suite for the project review.

### Step 7 — Deploy and hand over to Isravel

1. Deploy the FastAPI backend to the agreed hosting service.
2. Set the deployed HTTPS base URL.
3. Check `/health` and upload one sample image through `/docs` after deployment.
4. Send Isravel the base URL, endpoint list, request field names and one real JSON response.
5. Explain whether stored result files are temporary. The Android app must download and save results locally if the backend host uses temporary storage.

### Step 8 — Commit and hand over

| Deliverable | What it must show |
|---|---|
| `compression.py` | JPEG encoding of the enhanced image |
| `pipeline.py` | Complete geometry → enhancement → segmentation diagnostics → compression flow |
| FastAPI routes and response schema | Working health, upload, metadata and image-result endpoints |
| `requirements.txt` and `.env.example` | Reproducible dependencies and configuration names, without secrets |
| Backend README | Setup, run command, API URL and deployment details |
| One API response example | Actual field names and output paths for Android integration |

## 6. Isravel Y — Android application using Java and XML

**Branch:** `feature/android-java-client`

**Files owned:** the Android Studio project under `android/`. Do not implement the Python image-processing algorithms again in Java.

### Step 1 — Create the Android project foundation

1. Create the native Android application in Android Studio using **Java** and **XML**.
2. Set up the main app structure using Activities/Fragments, ViewModel and Repository as appropriate.
3. Add the internet permission and configure Retrofit/OkHttp dependencies.
4. Keep the backend base URL in one configuration location so it can be changed from local development to the deployed HTTPS URL.

### Step 2 — Build the image input flow

1. Create the Home screen with **Capture Photo** and **Choose from Gallery** actions.
2. Implement camera capture with CameraX.
3. Implement gallery selection with Android Photo Picker.
4. Keep the selected original photo available in app-private storage. Do not overwrite it with a processed result.

### Step 3 — Build preview and manual corner adjustment

1. Display the selected photo before upload.
2. Provide rotate/crop controls needed for the first version.
3. Allow the user to adjust four board corners when automatic detection may fail.
4. Send adjusted corners to the backend as `manual_corners` in TL, TR, BR, BL order. If the user did not adjust them, omit that field.

### Step 4 — Connect Retrofit to FastAPI

1. Create the Retrofit API interface for `GET /health` and `POST /api/v1/process`.
2. Upload the selected image as multipart field `file`.
3. Parse `request_id`, `outputs`, `metrics` and `stages` from the JSON response.
4. Use the returned output paths with the configured backend base URL to download the original, rectified, enhanced and compressed images.
5. Show a processing state while the request is running and a useful error message if upload or processing fails.

Do not hardcode a local URL into multiple screens. Keep it in one place. The Android emulator can reach a backend running on the development computer through `10.0.2.2`; a physical phone needs a reachable machine address or the deployed HTTPS URL.

### Step 5 — Build the result screen

1. Show the original image and the processed versions: rectified, enhanced and compressed.
2. Provide a clear comparison view so the user can inspect whether the writing and diagrams became more readable.
3. Display the metrics returned by Python, including processing time, board detection and compression ratio.
4. If `board_detected` is false, tell the user to adjust the board corners and retry; do not present the image as successfully rectified.

### Step 6 — Save, share and maintain history

1. Save the selected output image to the device using Android storage APIs.
2. Implement sharing of the selected image.
3. Add PDF export for the chosen processed image/output.
4. Store note metadata and local file references in Room.
5. Build the History screen so a saved note can be reopened without requiring the backend to retain the image.

### Step 7 — Commit and hand over

| Deliverable | What it must show |
|---|---|
| Android Java/XML source | Home, capture/gallery, preview, processing, result and history screens |
| Retrofit API client | Multipart upload and result-image download using the agreed API contract |
| Local storage/history | Original and processed files saved locally; Room metadata |
| Save/share/PDF actions | User can keep and share a processed note |
| Android README | Build/run instructions and the backend base-URL setting |
| Screenshots | Main app flow and original-vs-processed result comparison |

## 7. Integration order — do not wait until every feature is finished

1. Thanzil and Sekar agree on the function signatures and work independently on their notebooks/modules.
2. Chidroop keeps the API running with placeholder modules and integrates each real module as soon as its pull request is accepted.
3. Isravel builds the Android screens and Retrofit client against the agreed API contract while the Python algorithms are being developed.
4. Once the deployed API is ready, Isravel changes the base URL and verifies the full capture → upload → process → result → save flow.

## 8. Exact completion checklist

- [ ] Thanzil: notebook, `geometry.py`, one standalone usage check, outputs and short README.
- [ ] Sekar: two notebooks, `enhancement.py`, `segmentation.py`, one simple usage check per function, outputs and short README.
- [ ] Chidroop: compression, complete pipeline, FastAPI endpoints, one API upload-and-download check, deployed URL and backend README.
- [ ] Isravel: Java/XML screens, CameraX/Photo Picker, Retrofit integration, result comparison, local save/history, share and PDF export.
- [ ] All contributors: pull request merged into `develop`; no unfinished work pushed directly to `main`.
