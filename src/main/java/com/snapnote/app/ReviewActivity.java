package com.snapnote.app;

import android.content.Intent;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.OpenableColumns;
import android.text.TextUtils;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.Button;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.google.android.material.bottomsheet.BottomSheetDialog;
import com.snapnote.app.data.CollectionStore;
import com.snapnote.app.data.ContentUriUploadSource;
import com.snapnote.app.data.PendingUploadItem;
import com.snapnote.app.network.ApiConfig;
import com.snapnote.app.network.ApiException;
import com.snapnote.app.network.CollectionImageDetailResponse;
import com.snapnote.app.network.CollectionRequests;
import com.snapnote.app.network.CollectionResponse;
import com.snapnote.app.network.CornerPoint;
import com.snapnote.app.network.OkHttpSnapNoteApi;
import com.snapnote.app.network.ProcessStartResponse;
import com.snapnote.app.repository.CollectionRepository;
import com.snapnote.app.ui.CollectionReviewThumbAdapter;
import com.snapnote.app.ui.CornerEditorView;
import com.snapnote.app.util.CollectionStateHelper;
import com.snapnote.app.util.CoordinateTransformer;
import com.snapnote.app.util.CornerLabels;
import com.snapnote.app.util.PreviewDebouncer;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

import okhttp3.Call;

/**
 * Interactive rectification review screen for a SnapNote collection.
 *
 * <p>Displays the server's orientation-normalized review image, four draggable corner handles
 * labeled {@code TL}, {@code TR}, {@code BR}, {@code BL}, debounced rectification preview
 * (&ge; 250 ms with stale-response cancellation), approval/rejection, sequential navigation,
 * and finalization + processing launch.
 */
public class ReviewActivity extends AppCompatActivity {

    private TextView                     tvReviewProgress;
    private ImageButton                  btnAddMore;
    private RecyclerView                 rvThumbs;
    private TextView                     tvStatusBanner;
    private CornerEditorView             cornerEditorView;
    private ProgressBar                  progressReviewImage;
    private TextView                     tvImageIndexPill;
    private Button                       btnUseDetected;
    private Button                       btnResetManual;
    private ProgressBar                  progressPreview;
    private ImageView                    ivPreview;
    private TextView                     tvPreviewHint;
    private Button                       btnReject;
    private Button                       btnApprove;
    private Button                       btnPrev;
    private Button                       btnNext;
    private Button                       btnFinalize;

    private CollectionStore              store;
    private CollectionRepository         repository;
    private CollectionReviewThumbAdapter thumbAdapter;
    private PreviewDebouncer             previewDebouncer;

    private final ExecutorService executor    = Executors.newFixedThreadPool(2);
    private final Handler         mainHandler = new Handler(Looper.getMainLooper());
    private final AtomicBoolean   destroyed   = new AtomicBoolean(false);
    private final AtomicBoolean   actionBusy  = new AtomicBoolean(false);

    private String                                  collectionId;
    private CollectionResponse                      currentCollection;
    private List<CollectionResponse.CollectionImage> orderedImages = new ArrayList<>();
    private int                                     currentIndex = 0;
    private boolean                                 userModifiedCurrentCorners = false;
    private boolean                                 isReviewable = true;

    private volatile Call activePreviewCall;
    private final AtomicLong activeImageLoadToken = new AtomicLong(0L);
    private Uri pendingAddCameraUri;
    private boolean hasLoadedOnce = false;

    private final ActivityResultLauncher<Uri> addCameraLauncher =
            registerForActivityResult(new ActivityResultContracts.TakePicture(), captured -> {
                if (Boolean.TRUE.equals(captured) && pendingAddCameraUri != null) {
                    List<Uri> uris = new ArrayList<>();
                    uris.add(pendingAddCameraUri);
                    uploadAddedUris(uris, true);
                }
                pendingAddCameraUri = null;
            });

    private final ActivityResultLauncher<String[]> addMultiPickerLauncher =
            registerForActivityResult(new ActivityResultContracts.OpenMultipleDocuments(), uris -> {
                if (uris == null || uris.isEmpty()) return;
                for (Uri uri : uris) {
                    try {
                        getContentResolver().takePersistableUriPermission(
                                uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    } catch (SecurityException ignored) {
                        // Still readable for immediate upload.
                    }
                }
                uploadAddedUris(uris, false);
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_review);

        store            = new CollectionStore(this);
        repository       = new CollectionRepository(new OkHttpSnapNoteApi());
        previewDebouncer = new PreviewDebouncer(ApiConfig.PREVIEW_DEBOUNCE_MS);

        collectionId = getIntent().getStringExtra(CollectionActivity.EXTRA_COLLECTION_ID);
        if (TextUtils.isEmpty(collectionId)) {
            collectionId = store.getActiveCollectionId();
        }
        if (TextUtils.isEmpty(collectionId)) {
            Toast.makeText(this, R.string.error_missing_image_id, Toast.LENGTH_SHORT).show();
            finish();
            return;
        }

        bindViews();
        loadCollection(null);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (hasLoadedOnce && !actionBusy.get() && !userModifiedCurrentCorners) {
            CollectionResponse.CollectionImage cur = currentImage();
            loadCollection(cur != null ? cur.imageId : null);
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        destroyed.set(true);
        cancelActivePreview();
        previewDebouncer.shutdown();
        executor.shutdownNow();
    }

    private void bindViews() {
        ImageButton btnBack = findViewById(R.id.btnBack);
        btnBack.setOnClickListener(v -> finish());

        tvReviewProgress    = findViewById(R.id.tvReviewProgress);
        btnAddMore          = findViewById(R.id.btnAddMore);
        rvThumbs            = findViewById(R.id.rvThumbs);
        tvStatusBanner      = findViewById(R.id.tvStatusBanner);
        cornerEditorView    = findViewById(R.id.cornerEditorView);
        progressReviewImage = findViewById(R.id.progressReviewImage);
        tvImageIndexPill    = findViewById(R.id.tvImageIndexPill);
        btnUseDetected      = findViewById(R.id.btnUseDetected);
        btnResetManual      = findViewById(R.id.btnResetManual);
        progressPreview     = findViewById(R.id.progressPreview);
        ivPreview           = findViewById(R.id.ivPreview);
        tvPreviewHint       = findViewById(R.id.tvPreviewHint);
        btnReject           = findViewById(R.id.btnReject);
        btnApprove          = findViewById(R.id.btnApprove);
        btnPrev             = findViewById(R.id.btnPrev);
        btnNext             = findViewById(R.id.btnNext);
        btnFinalize         = findViewById(R.id.btnFinalize);

        thumbAdapter = new CollectionReviewThumbAdapter(this::selectImage);
        rvThumbs.setLayoutManager(new LinearLayoutManager(this, LinearLayoutManager.HORIZONTAL, false));
        rvThumbs.setAdapter(thumbAdapter);

        cornerEditorView.setOnCornersChangedListener(new CornerEditorView.OnCornersChangedListener() {
            @Override
            public void onCornersChanged(List<CornerPoint> decodedCorners, boolean fromUser) {
                if (fromUser) {
                    userModifiedCurrentCorners = true;
                    schedulePreview(decodedCorners);
                }
            }

            @Override
            public void onCornerDragEnded(List<CornerPoint> decodedCorners) {
                schedulePreview(decodedCorners);
            }
        });

        btnAddMore.setOnClickListener(v -> showAddImageSheet());

        btnUseDetected.setOnClickListener(v -> applyDetectedCorners());
        btnResetManual.setOnClickListener(v -> resetManualCorners());
        btnApprove.setOnClickListener(v -> approveCurrentImage());
        btnReject.setOnClickListener(v -> rejectCurrentImage());
        btnPrev.setOnClickListener(v -> selectImage(currentIndex - 1));
        btnNext.setOnClickListener(v -> selectImage(currentIndex + 1));
        btnFinalize.setOnClickListener(v -> finalizeAndProcess());
    }

    // ---- Add Image (+ button) bottom sheet ----

    private void showAddImageSheet() {
        if (!isReviewable || actionBusy.get()) {
            if (!isReviewable) {
                showBanner(getString(R.string.collection_not_reviewable), true, false);
            }
            return;
        }
        BottomSheetDialog dialog = new BottomSheetDialog(this);
        View sheet = LayoutInflater.from(this).inflate(R.layout.dialog_add_image_sheet, null);
        Button btnSheetCamera = sheet.findViewById(R.id.btnSheetCamera);
        Button btnSheetUpload = sheet.findViewById(R.id.btnSheetUpload);

        btnSheetCamera.setOnClickListener(v -> {
            dialog.dismiss();
            launchAddCamera();
        });
        btnSheetUpload.setOnClickListener(v -> {
            dialog.dismiss();
            addMultiPickerLauncher.launch(new String[]{"image/*"});
        });

        dialog.setContentView(sheet);
        dialog.show();
    }

    private void launchAddCamera() {
        try {
            File capturesDir = new File(getCacheDir(), "camera_captures");
            if (!capturesDir.exists() && !capturesDir.mkdirs()) {
                showBanner(getString(R.string.error_prepare_camera_file), true, false);
                return;
            }
            File imageFile = new File(capturesDir, "review_add_" + System.currentTimeMillis() + ".jpg");
            Uri uri = FileProvider.getUriForFile(
                    this,
                    getPackageName() + ".fileprovider",
                    imageFile);
            pendingAddCameraUri = uri;
            addCameraLauncher.launch(uri);
        } catch (Exception e) {
            showBanner(getString(R.string.error_prepare_camera_file), true, false);
        }
    }

    private void uploadAddedUris(List<Uri> uris, boolean isCamera) {
        if (uris == null || uris.isEmpty() || !isReviewable || actionBusy.get()) return;

        actionBusy.set(true);
        updateButtons();
        showBanner(getString(R.string.review_adding_images), false, true);

        final int startIndex = orderedImages.size();
        final List<PendingUploadItem> newItems = new ArrayList<>();
        for (int i = 0; i < uris.size(); i++) {
            Uri uri = uris.get(i);
            String filename = isCamera
                    ? ("capture_" + System.currentTimeMillis() + "_" + i + ".jpg")
                    : resolveFilename(uri, startIndex + i + 1);
            String mimeType = isCamera ? "image/jpeg" : resolveMimeType(uri);
            long size = resolveFileSize(uri);
            newItems.add(PendingUploadItem.create(
                    uri.toString(), filename, mimeType, size, startIndex + i));
        }

        final CollectionResponse.CollectionImage cur = currentImage();
        final String keepImageId = cur != null ? cur.imageId : null;

        executor.execute(() -> {
            try {
                CollectionRepository.UploadBatchSummary summary = repository.uploadPendingInChunks(
                        collectionId,
                        newItems,
                        item -> new ContentUriUploadSource(getContentResolver(), item),
                        null);

                CollectionResponse refreshed = repository.getCollection(collectionId);
                int added = summary.acceptedCount + summary.duplicateCount;
                postOnMain(() -> {
                    actionBusy.set(false);
                    if (refreshed != null) {
                        store.setLastKnownStatus(refreshed.status);
                        applyCollection(refreshed, keepImageId);
                    }
                    updateButtons();
                    if (summary.failedCount > 0 || summary.rejectedCount > 0) {
                        String msg = getString(
                                R.string.collection_upload_summary,
                                summary.acceptedCount,
                                summary.duplicateCount,
                                summary.rejectedCount,
                                summary.failedCount);
                        if (!TextUtils.isEmpty(summary.lastErrorMessage)) {
                            msg += " — " + summary.lastErrorMessage;
                        }
                        showBanner(msg, true, false);
                    } else if (added > 0) {
                        Toast.makeText(this,
                                getString(R.string.review_added_images_success, added),
                                Toast.LENGTH_SHORT).show();
                    }
                });
            } catch (ApiException e) {
                postOnMain(() -> {
                    actionBusy.set(false);
                    updateButtons();
                    showBanner(e.getUserMessage(), true, false);
                });
            } catch (IOException e) {
                postOnMain(() -> {
                    actionBusy.set(false);
                    updateButtons();
                    showBanner("Network error while adding image(s).", true, false);
                });
            }
        });
    }

    private String resolveMimeType(Uri uri) {
        String mime = getContentResolver().getType(uri);
        return (mime != null && !mime.isEmpty()) ? mime : "image/jpeg";
    }

    private String resolveFilename(Uri uri, int fallbackNum) {
        try (Cursor c = getContentResolver().query(
                uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                String name = c.getString(0);
                if (!TextUtils.isEmpty(name)) return name;
            }
        } catch (Exception ignored) {}
        String segment = uri.getLastPathSegment();
        return !TextUtils.isEmpty(segment) ? segment : ("image_" + fallbackNum + ".jpg");
    }

    private long resolveFileSize(Uri uri) {
        try (Cursor c = getContentResolver().query(
                uri, new String[]{OpenableColumns.SIZE}, null, null, null)) {
            if (c != null && c.moveToFirst() && !c.isNull(0)) {
                return c.getLong(0);
            }
        } catch (Exception ignored) {}
        return -1L;
    }

    // ---- Load & refresh collection ----

    private void loadCollection(String focusImageId) {
        progressReviewImage.setVisibility(View.VISIBLE);
        executor.execute(() -> {
            try {
                CollectionResponse col = repository.getCollection(collectionId);
                if (col == null || destroyed.get()) return;
                store.setLastKnownStatus(col.status);
                postOnMain(() -> applyCollection(col, focusImageId));
            } catch (ApiException e) {
                postOnMain(() -> {
                    progressReviewImage.setVisibility(View.GONE);
                    showBanner(e.getUserMessage(), true, false);
                });
            } catch (IOException e) {
                postOnMain(() -> {
                    progressReviewImage.setVisibility(View.GONE);
                    showBanner("Network error while loading collection.", true, false);
                });
            }
        });
    }

    private void applyCollection(CollectionResponse col, String focusImageId) {
        hasLoadedOnce     = true;
        currentCollection = col;
        isReviewable      = CollectionStateHelper.isReviewableStatus(col.status);
        orderedImages     = CollectionStateHelper.sortByUploadIndex(col.images);

        if (!isReviewable) {
            showBanner(getString(R.string.collection_not_reviewable), true, false);
        }

        updateProgressHeader();

        if (orderedImages.isEmpty()) {
            progressReviewImage.setVisibility(View.GONE);
            tvImageIndexPill.setText("");
            cornerEditorView.setReviewImageAndMetadata(null, 0, 0, 1, 0, 0);
            updateButtons();
            return;
        }

        int targetIdx = -1;
        if (!TextUtils.isEmpty(focusImageId)) {
            targetIdx = CollectionStateHelper.findIndexByImageId(orderedImages, focusImageId);
        }
        if (targetIdx < 0 && currentIndex >= 0 && currentIndex < orderedImages.size()) {
            targetIdx = currentIndex;
        }
        if (targetIdx < 0) {
            int unreviewed = CollectionStateHelper.findFirstUnreviewedIndex(orderedImages);
            targetIdx = unreviewed >= 0 ? unreviewed : 0;
        }

        selectImage(targetIdx);
    }

    private void selectImage(int index) {
        if (orderedImages.isEmpty() || index < 0 || index >= orderedImages.size()) {
            return;
        }
        currentIndex = index;
        userModifiedCurrentCorners = false;
        cancelActivePreview();
        previewDebouncer.invalidate();
        ivPreview.setImageDrawable(null);
        tvPreviewHint.setVisibility(View.VISIBLE);
        tvPreviewHint.setText(R.string.review_preview_idle);
        progressPreview.setVisibility(View.GONE);

        CollectionResponse.CollectionImage img = orderedImages.get(currentIndex);
        thumbAdapter.submitItems(orderedImages, currentIndex);
        rvThumbs.scrollToPosition(currentIndex);

        tvImageIndexPill.setText(
                CollectionStateHelper.formatImagePosition(currentIndex, orderedImages.size()));
        updateImageBanner(img);
        updateButtons();
        loadReviewImageAndDetail(img);
    }

    private void loadReviewImageAndDetail(CollectionResponse.CollectionImage listImg) {
        final long token = activeImageLoadToken.incrementAndGet();
        progressReviewImage.setVisibility(View.VISIBLE);
        cornerEditorView.setReviewImageAndMetadata(null, 0, 0, 1, 0, 0);

        executor.execute(() -> {
            // Fetch latest image detail if available so review_revision & corners are fresh.
            CollectionResponse.CollectionImage detail = listImg;
            try {
                CollectionImageDetailResponse detailResp =
                        repository.getImage(collectionId, listImg.imageId);
                if (detailResp != null && detailResp.resolvedImage() != null) {
                    detail = detailResp.resolvedImage();
                    if (detail.uploadIndex == 0 && listImg.uploadIndex != 0) {
                        detail.uploadIndex = listImg.uploadIndex;
                    }
                    if (detail.originalFilename == null) {
                        detail.originalFilename = listImg.originalFilename;
                    }
                }
            } catch (Exception ignored) {
                // Fall back to collection list snapshot if detail endpoint isn't needed/fails.
            }

            if (destroyed.get() || activeImageLoadToken.get() != token) return;

            // Download orientation-normalized review image.
            Bitmap bitmap;
            try {
                ByteArrayOutputStream bos = new ByteArrayOutputStream();
                String reviewUrl = detail.resolveReviewImageUrl();
                if (reviewUrl != null) {
                    repository.downloadUrl(reviewUrl, bos);
                } else {
                    repository.downloadReviewImage(collectionId, detail.imageId, bos);
                }
                byte[] bytes = bos.toByteArray();
                bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
            } catch (Exception ignored) {
                bitmap = null;
            }

            if (destroyed.get() || activeImageLoadToken.get() != token) return;

            final CollectionResponse.CollectionImage resolvedDetail = detail;
            final Bitmap resolvedBitmap = bitmap;
            postOnMain(() -> {
                if (activeImageLoadToken.get() != token) return;
                progressReviewImage.setVisibility(View.GONE);
                orderedImages.set(currentIndex, resolvedDetail);
                thumbAdapter.submitItems(orderedImages, currentIndex);

                if (resolvedBitmap == null) {
                    showBanner(getString(R.string.review_image_load_error), true, false);
                    return;
                }

                CollectionResponse.ReviewImageInfo ri = resolvedDetail.effectiveReviewImage();
                CollectionResponse.DecodedInfo dec = resolvedDetail.effectiveDecoded();
                float rW = ri != null && ri.width > 0
                        ? ri.width : resolvedBitmap.getWidth();
                float rH = ri != null && ri.height > 0
                        ? ri.height : resolvedBitmap.getHeight();
                float rScale = ri != null
                        ? ri.getSafeScale() : 1f;
                float dW = dec != null && dec.width > 0
                        ? dec.width : (rW / rScale);
                float dH = dec != null && dec.height > 0
                        ? dec.height : (rH / rScale);

                cornerEditorView.setEditable(isReviewable && !resolvedDetail.isRejected());
                cornerEditorView.setReviewImageAndMetadata(resolvedBitmap, rW, rH, rScale, dW, dH);

                List<CornerPoint> initialCorners = resolveInitialCorners(resolvedDetail, dW, dH);
                cornerEditorView.setDecodedCorners(initialCorners, false);
                updateImageBanner(resolvedDetail);
                updateButtons();

                // Kick off initial preview if valid corners are available and not rejected.
                if (!resolvedDetail.isRejected()
                        && CoordinateTransformer.validateCorners(initialCorners, dW, dH) == null) {
                    schedulePreview(initialCorners);
                }
            });
        });
    }

    private List<CornerPoint> resolveInitialCorners(
            CollectionResponse.CollectionImage img,
            float decodedW,
            float decodedH) {
        String coordSpace = img.effectiveCoordinateSpace();
        if (img.hasUsableApprovedCorners()) {
            return CoordinateTransformer.toDecodedCorners(
                    img.effectiveApprovedCorners(), coordSpace, decodedW, decodedH);
        }
        if (img.hasUsableDetectedCorners()) {
            return CoordinateTransformer.toDecodedCorners(
                    img.effectiveDetectedCorners(), coordSpace, decodedW, decodedH);
        }
        if (img.hasUsableSuggestedCorners()) {
            return CoordinateTransformer.toDecodedCorners(
                    img.effectiveSuggestedCorners(), coordSpace, decodedW, decodedH);
        }
        return CoordinateTransformer.defaultManualQuad(decodedW, decodedH);
    }

    // ---- Corner controls ----

    private void applyDetectedCorners() {
        CollectionResponse.CollectionImage img = currentImage();
        if (img == null || !img.hasUsableDetectedCorners()) {
            showBanner(getString(R.string.review_status_no_detection), false, true);
            return;
        }
        List<CornerPoint> detected = CoordinateTransformer.toDecodedCorners(
                img.effectiveDetectedCorners(),
                img.effectiveCoordinateSpace(),
                cornerEditorView.getDecodedWidth(),
                cornerEditorView.getDecodedHeight());
        userModifiedCurrentCorners = false;
        cornerEditorView.setDecodedCorners(detected, false);
        schedulePreview(detected);
    }

    private void resetManualCorners() {
        List<CornerPoint> quad = CoordinateTransformer.defaultManualQuad(
                cornerEditorView.getDecodedWidth(),
                cornerEditorView.getDecodedHeight());
        userModifiedCurrentCorners = true;
        cornerEditorView.setDecodedCorners(quad, false);
        schedulePreview(quad);
    }

    // ---- Debounced preview ----

    private void schedulePreview(List<CornerPoint> decodedCorners) {
        CollectionResponse.CollectionImage img = currentImage();
        if (img == null || !cornerEditorView.hasFourCorners()) return;

        String localValidation = CoordinateTransformer.validateCorners(
                decodedCorners,
                cornerEditorView.getDecodedWidth(),
                cornerEditorView.getDecodedHeight());
        if (localValidation != null) {
            cornerEditorView.setErrorHighlight(true);
            tvPreviewHint.setVisibility(View.VISIBLE);
            tvPreviewHint.setText(localValidation);
            progressPreview.setVisibility(View.GONE);
            cancelActivePreview();
            previewDebouncer.invalidate();
            return;
        }

        cornerEditorView.setErrorHighlight(false);
        final String imageId = img.imageId;
        final List<CornerPoint> copy = CoordinateTransformer.copyCorners(decodedCorners);

        previewDebouncer.schedule(token -> {
            if (destroyed.get() || !previewDebouncer.isCurrent(token)) return;

            cancelActivePreview();
            postOnMain(() -> {
                if (previewDebouncer.isCurrent(token)) {
                    progressPreview.setVisibility(View.VISIBLE);
                    tvPreviewHint.setText(R.string.review_preview_loading);
                }
            });

            CollectionRequests.PreviewRequest req = new CollectionRequests.PreviewRequest(
                    copy, CornerLabels.COORDINATE_SPACE_DECODED_PIXELS);
            Call call = repository.createPreviewCall(collectionId, imageId, req);
            activePreviewCall = call;

            try {
                ByteArrayOutputStream bos = new ByteArrayOutputStream();
                repository.executePreview(call, bos);
                if (destroyed.get() || !previewDebouncer.isCurrent(token)) return;

                byte[] bytes = bos.toByteArray();
                Bitmap previewBmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
                postOnMain(() -> {
                    if (!previewDebouncer.isCurrent(token)) return;
                    progressPreview.setVisibility(View.GONE);
                    if (previewBmp != null) {
                        ivPreview.setImageBitmap(previewBmp);
                        tvPreviewHint.setVisibility(View.GONE);
                    } else {
                        tvPreviewHint.setVisibility(View.VISIBLE);
                        tvPreviewHint.setText("Preview unavailable.");
                    }
                });
            } catch (ApiException e) {
                if (destroyed.get() || !previewDebouncer.isCurrent(token)) return;
                postOnMain(() -> {
                    if (!previewDebouncer.isCurrent(token)) return;
                    progressPreview.setVisibility(View.GONE);
                    if (e.isCornerValidationError()) {
                        cornerEditorView.setErrorHighlight(true);
                    }
                    tvPreviewHint.setVisibility(View.VISIBLE);
                    tvPreviewHint.setText(e.getUserMessage());
                });
            } catch (IOException e) {
                if (call.isCanceled() || destroyed.get() || !previewDebouncer.isCurrent(token)) {
                    return;
                }
                postOnMain(() -> {
                    if (!previewDebouncer.isCurrent(token)) return;
                    progressPreview.setVisibility(View.GONE);
                    tvPreviewHint.setVisibility(View.VISIBLE);
                    tvPreviewHint.setText("Preview request failed.");
                });
            }
        });
    }

    private void cancelActivePreview() {
        Call call = activePreviewCall;
        if (call != null) {
            call.cancel();
            activePreviewCall = null;
        }
    }

    // ---- Approve / Reject / Finalize ----

    private void approveCurrentImage() {
        CollectionResponse.CollectionImage img = currentImage();
        if (img == null || !isReviewable || actionBusy.get()) return;

        boolean canUseDetected = !userModifiedCurrentCorners
                && img.hasUsableDetectedCorners()
                && !Boolean.TRUE.equals(img.effectiveRequiresManualAdjustment());

        CollectionRequests.ApprovalRequest req;
        String clientReqId = UUID.randomUUID().toString();
        if (canUseDetected) {
            req = CollectionRequests.ApprovalRequest.withDetectedCorners(
                    img.reviewRevision, clientReqId);
        } else {
            List<CornerPoint> corners = cornerEditorView.getDecodedCorners();
            String err = CoordinateTransformer.validateCorners(
                    corners,
                    cornerEditorView.getDecodedWidth(),
                    cornerEditorView.getDecodedHeight());
            if (err != null) {
                cornerEditorView.setErrorHighlight(true);
                showBanner(err, true, false);
                return;
            }
            req = CollectionRequests.ApprovalRequest.withManualCorners(
                    corners,
                    CornerLabels.COORDINATE_SPACE_DECODED_PIXELS,
                    img.reviewRevision,
                    clientReqId);
        }

        actionBusy.set(true);
        updateButtons();

        executor.execute(() -> {
            try {
                CollectionImageDetailResponse resp =
                        repository.approveImage(collectionId, img.imageId, req);
                postOnMain(() -> {
                    actionBusy.set(false);
                    if (resp != null && resp.resolvedImage() != null) {
                        CollectionResponse.CollectionImage updated = resp.resolvedImage();
                        if (updated.uploadIndex == 0 && img.uploadIndex != 0) {
                            updated.uploadIndex = img.uploadIndex;
                        }
                        if (updated.originalFilename == null) {
                            updated.originalFilename = img.originalFilename;
                        }
                        orderedImages.set(currentIndex, updated);
                    } else {
                        img.reviewStatus = "approved";
                    }
                    if (resp != null && resp.collectionRevision != null && currentCollection != null) {
                        currentCollection.collectionRevision = resp.collectionRevision;
                    }
                    if (resp != null && resp.reviewProgress != null && currentCollection != null) {
                        currentCollection.reviewProgress = resp.reviewProgress;
                    } else if (currentCollection != null) {
                        currentCollection.reviewProgress = null;
                    }
                    thumbAdapter.submitItems(orderedImages, currentIndex);
                    updateProgressHeader();
                    updateButtons();
                    Toast.makeText(this, R.string.review_status_approved, Toast.LENGTH_SHORT).show();
                    advanceToNextUnreviewed();
                });
            } catch (ApiException e) {
                postOnMain(() -> {
                    actionBusy.set(false);
                    updateButtons();
                    if (e.isNoDetectedCorners()) {
                        userModifiedCurrentCorners = true;
                        resetManualCorners();
                        showBanner(e.getUserMessage(), false, true);
                    } else if (e.isRevisionConflict()) {
                        showBanner(e.getUserMessage(), false, true);
                        loadCollection(img.imageId);
                    } else if (e.isNotReviewable()) {
                        isReviewable = false;
                        showBanner(e.getUserMessage(), true, false);
                        updateButtons();
                    } else {
                        showBanner(e.getUserMessage(), true, false);
                    }
                });
            } catch (IOException e) {
                postOnMain(() -> {
                    actionBusy.set(false);
                    updateButtons();
                    showBanner("Network error while approving image.", true, false);
                });
            }
        });
    }

    private void rejectCurrentImage() {
        CollectionResponse.CollectionImage img = currentImage();
        if (img == null || !isReviewable || actionBusy.get()) return;

        actionBusy.set(true);
        updateButtons();

        executor.execute(() -> {
            try {
                CollectionImageDetailResponse resp =
                        repository.rejectImage(collectionId, img.imageId);
                postOnMain(() -> {
                    actionBusy.set(false);
                    // Preserve tombstone in upload_index order rather than shifting remaining indices.
                    if (resp != null && resp.resolvedImage() != null) {
                        CollectionResponse.CollectionImage updated = resp.resolvedImage();
                        updated.reviewStatus = "rejected";
                        if (updated.uploadIndex == 0 && img.uploadIndex != 0) {
                            updated.uploadIndex = img.uploadIndex;
                        }
                        if (updated.originalFilename == null) {
                            updated.originalFilename = img.originalFilename;
                        }
                        orderedImages.set(currentIndex, updated);
                    } else {
                        img.reviewStatus = "rejected";
                    }
                    if (resp != null && resp.collectionRevision != null && currentCollection != null) {
                        currentCollection.collectionRevision = resp.collectionRevision;
                    }
                    if (resp != null && resp.reviewProgress != null && currentCollection != null) {
                        currentCollection.reviewProgress = resp.reviewProgress;
                    } else if (currentCollection != null) {
                        currentCollection.reviewProgress = null;
                    }
                    thumbAdapter.submitItems(orderedImages, currentIndex);
                    updateProgressHeader();
                    updateImageBanner(orderedImages.get(currentIndex));
                    cornerEditorView.setEditable(false);
                    updateButtons();
                    advanceToNextUnreviewed();
                });
            } catch (ApiException e) {
                postOnMain(() -> {
                    actionBusy.set(false);
                    updateButtons();
                    if (e.isRevisionConflict()) {
                        showBanner(e.getUserMessage(), false, true);
                        loadCollection(img.imageId);
                    } else {
                        showBanner(e.getUserMessage(), true, false);
                    }
                });
            } catch (IOException e) {
                postOnMain(() -> {
                    actionBusy.set(false);
                    updateButtons();
                    showBanner("Network error while rejecting image.", true, false);
                });
            }
        });
    }

    private void finalizeAndProcess() {
        if (currentCollection == null || actionBusy.get()) return;

        int firstUnreviewed = CollectionStateHelper.findFirstUnreviewedIndex(orderedImages);
        if (firstUnreviewed >= 0) {
            int remaining = orderedImages.size() - CollectionStateHelper.countReviewed(orderedImages);
            showBanner(getString(R.string.review_unreviewed_warning, remaining), true, false);
            selectImage(firstUnreviewed);
            return;
        }
        if (CollectionStateHelper.countApproved(orderedImages) == 0) {
            showBanner("Approve at least one image before finalizing the collection.", true, false);
            return;
        }

        actionBusy.set(true);
        updateButtons();

        final Integer expectedRev = currentCollection.collectionRevision;
        executor.execute(() -> {
            try {
                CollectionResponse finalized =
                        repository.finalizeCollection(collectionId, expectedRev);
                if (finalized != null) {
                    store.setLastKnownStatus(finalized.status);
                }
                ProcessStartResponse started = repository.startProcessing(collectionId);
                if (started != null && !TextUtils.isEmpty(started.status)) {
                    store.setLastKnownStatus(started.status);
                } else {
                    store.setLastKnownStatus("processing");
                }
                postOnMain(() -> {
                    actionBusy.set(false);
                    Intent intent = new Intent(this, CollectionResultsActivity.class);
                    intent.putExtra(CollectionActivity.EXTRA_COLLECTION_ID, collectionId);
                    startActivity(intent);
                    finish();
                });
            } catch (ApiException e) {
                postOnMain(() -> {
                    actionBusy.set(false);
                    updateButtons();
                    if (e.isUnreviewedImages()) {
                        List<String> ids = e.getUnreviewedImageIds();
                        showBanner(e.getUserMessage(), true, false);
                        if (!ids.isEmpty()) {
                            int idx = CollectionStateHelper.findIndexByImageId(orderedImages, ids.get(0));
                            if (idx >= 0) selectImage(idx);
                        }
                    } else if (e.isRevisionConflict()) {
                        showBanner(e.getUserMessage(), false, true);
                        loadCollection(null);
                    } else {
                        showBanner(e.getUserMessage(), true, false);
                    }
                });
            } catch (IOException e) {
                postOnMain(() -> {
                    actionBusy.set(false);
                    updateButtons();
                    showBanner("Network error while starting processing.", true, false);
                });
            }
        });
    }

    private void advanceToNextUnreviewed() {
        int next = CollectionStateHelper.findFirstUnreviewedIndex(orderedImages);
        if (next >= 0 && next != currentIndex) {
            selectImage(next);
        }
    }

    // ---- UI helpers ----

    private CollectionResponse.CollectionImage currentImage() {
        if (currentIndex >= 0 && currentIndex < orderedImages.size()) {
            return orderedImages.get(currentIndex);
        }
        return null;
    }

    private void updateProgressHeader() {
        CollectionResponse.ReviewProgress rp =
                currentCollection != null ? currentCollection.reviewProgress : null;
        tvReviewProgress.setText(CollectionStateHelper.formatReviewProgress(rp, orderedImages));
    }

    private void updateImageBanner(CollectionResponse.CollectionImage img) {
        if (img.isApproved()) {
            showBanner(getString(R.string.review_status_approved), false, false);
        } else if (img.isRejected()) {
            showBanner(getString(R.string.review_status_rejected), true, false);
        } else if (!img.hasUsableDetectedCorners()) {
            showBanner(getString(R.string.review_status_no_detection), false, true);
        } else if (Boolean.TRUE.equals(img.effectiveRequiresManualAdjustment())) {
            showBanner(getString(R.string.review_status_manual_required), false, true);
        } else {
            tvStatusBanner.setBackgroundResource(R.drawable.bg_stage_badge);
            tvStatusBanner.setTextColor(ContextCompat.getColor(this, R.color.snapnote_blue));
            tvStatusBanner.setText(R.string.review_status_auto);
        }
    }

    private void showBanner(String msg, boolean isError, boolean isWarning) {
        tvStatusBanner.setText(msg);
        if (isError) {
            tvStatusBanner.setBackgroundResource(R.drawable.bg_badge_error);
            tvStatusBanner.setTextColor(ContextCompat.getColor(this, R.color.snapnote_error));
        } else if (isWarning) {
            tvStatusBanner.setBackgroundResource(R.drawable.bg_badge_warning);
            tvStatusBanner.setTextColor(ContextCompat.getColor(this, R.color.snapnote_warning));
        } else {
            tvStatusBanner.setBackgroundResource(R.drawable.bg_badge_success);
            tvStatusBanner.setTextColor(ContextCompat.getColor(this, R.color.snapnote_success));
        }
    }

    private void updateButtons() {
        boolean busy = actionBusy.get();
        CollectionResponse.CollectionImage img = currentImage();
        boolean hasImg = img != null;

        btnAddMore.setEnabled(isReviewable && !busy);
        btnAddMore.setAlpha(btnAddMore.isEnabled() ? 1f : 0.45f);
        btnPrev.setEnabled(currentIndex > 0 && !busy);
        btnNext.setEnabled(currentIndex < orderedImages.size() - 1 && !busy);
        btnUseDetected.setEnabled(isReviewable && hasImg && img.hasUsableDetectedCorners() && !busy);
        btnResetManual.setEnabled(isReviewable && hasImg && !img.isRejected() && !busy);
        btnApprove.setEnabled(isReviewable && hasImg && !busy);
        btnReject.setEnabled(isReviewable && hasImg && !img.isRejected() && !busy);
        btnFinalize.setEnabled(isReviewable && !orderedImages.isEmpty() && !busy);

        btnPrev.setAlpha(btnPrev.isEnabled() ? 1f : 0.45f);
        btnNext.setAlpha(btnNext.isEnabled() ? 1f : 0.45f);
        btnUseDetected.setAlpha(btnUseDetected.isEnabled() ? 1f : 0.45f);
        btnResetManual.setAlpha(btnResetManual.isEnabled() ? 1f : 0.45f);
        btnApprove.setAlpha(btnApprove.isEnabled() ? 1f : 0.5f);
        btnReject.setAlpha(btnReject.isEnabled() ? 1f : 0.5f);
        btnFinalize.setAlpha(btnFinalize.isEnabled() ? 1f : 0.5f);
    }

    private void postOnMain(Runnable r) {
        if (!destroyed.get()) mainHandler.post(r);
    }
}
