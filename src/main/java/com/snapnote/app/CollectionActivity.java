package com.snapnote.app;

import android.content.Intent;
import android.database.Cursor;
import android.graphics.LinearGradient;
import android.graphics.Shader;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.OpenableColumns;
import android.text.TextUtils;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.snapnote.app.data.CollectionStore;
import com.snapnote.app.data.ContentUriUploadSource;
import com.snapnote.app.data.PendingUploadItem;
import com.snapnote.app.network.ApiException;
import com.snapnote.app.network.CollectionResponse;
import com.snapnote.app.network.CollectionUploadResponse;
import com.snapnote.app.network.OkHttpSnapNoteApi;
import com.snapnote.app.repository.CollectionRepository;
import com.snapnote.app.ui.SelectedImagesAdapter;
import com.snapnote.app.util.CollectionStateHelper;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Collection hub for creating/resuming a multi-image SnapNote session, picking multiple gallery
 * photos, capturing extra camera photos, removing unwanted drafts, and uploading in chunks of
 * up to 10 files with stable {@code client_upload_id} retry semantics.
 */
public class CollectionActivity extends AppCompatActivity {

    public static final String EXTRA_COLLECTION_ID = "extra_collection_id";
    public static final String EXTRA_ADD_MORE      = "extra_add_more";
    public static final String EXTRA_LAUNCH_MODE   = "extra_launch_mode";
    public static final String MODE_CAMERA         = "camera";
    public static final String MODE_UPLOAD         = "upload";

    private TextView     tvBrandTitle;
    private Button       btnNewCollection;
    private EditText     etCollectionName;
    private TextView     tvCollectionMeta;
    private TextView     tvSelectedCount;
    private Button       btnSelectMultiple;
    private Button       btnAddCamera;
    private LinearLayout layoutBanner;
    private ProgressBar  progressBanner;
    private TextView     tvBannerMessage;
    private TextView     tvEmptySelection;
    private RecyclerView rvSelectedImages;
    private Button       btnUploadCollection;
    private LinearLayout layoutSecondaryActions;
    private Button       btnOpenReview;
    private Button       btnOpenResults;

    private CollectionStore         store;
    private CollectionRepository    repository;
    private SelectedImagesAdapter   adapter;

    private final ExecutorService executor    = Executors.newSingleThreadExecutor();
    private final Handler         mainHandler = new Handler(Looper.getMainLooper());
    private final AtomicBoolean   destroyed   = new AtomicBoolean(false);
    private final AtomicBoolean   uploading   = new AtomicBoolean(false);

    private String                  activeCollectionId;
    private String                  lastServerStatus;
    private final List<PendingUploadItem> items = new ArrayList<>();
    private Uri                     pendingCameraUri;
    private int                     serverImageCount = 0;

    // ---- Activity Result launchers ----

    private final ActivityResultLauncher<String[]> multiPickerLauncher =
            registerForActivityResult(new ActivityResultContracts.OpenMultipleDocuments(), uris -> {
                if (uris == null || uris.isEmpty()) return;
                for (Uri uri : uris) {
                    try {
                        getContentResolver().takePersistableUriPermission(
                                uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    } catch (SecurityException ignored) {
                        // Some providers do not grant persistable permissions; still readable now.
                    }
                    appendUri(uri, false);
                }
                persistAndRender();
            });

    private final ActivityResultLauncher<Uri> cameraLauncher =
            registerForActivityResult(new ActivityResultContracts.TakePicture(), captured -> {
                if (Boolean.TRUE.equals(captured) && pendingCameraUri != null) {
                    appendUri(pendingCameraUri, true);
                    persistAndRender();
                    promptCaptureAnotherOrContinue();
                }
                pendingCameraUri = null;
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_collection);

        store      = new CollectionStore(this);
        repository = new CollectionRepository(new OkHttpSnapNoteApi());

        bindViews();
        applyBrandGradient();

        adapter = new SelectedImagesAdapter(getContentResolver(), (pos, item) -> {
            if (uploading.get() || !item.canRemoveLocally()) return;
            items.remove(pos);
            reindexLocalPendingItems();
            persistAndRender();
        });
        rvSelectedImages.setLayoutManager(new LinearLayoutManager(this));
        rvSelectedImages.setAdapter(adapter);

        String passedId = getIntent().getStringExtra(EXTRA_COLLECTION_ID);
        boolean isAddMore = getIntent().getBooleanExtra(EXTRA_ADD_MORE, false);
        String launchMode = getIntent().getStringExtra(EXTRA_LAUNCH_MODE);

        activeCollectionId = !TextUtils.isEmpty(passedId) ? passedId : store.getActiveCollectionId();
        lastServerStatus   = store.getLastKnownStatus();

        // When entering fresh from Home (Camera/Upload) and the stored session is already
        // finalized or terminal, start a new local draft session instead of blocking the user.
        if (TextUtils.isEmpty(passedId) && !isAddMore
                && !TextUtils.isEmpty(activeCollectionId)
                && lastServerStatus != null
                && !CollectionStateHelper.isReviewableStatus(lastServerStatus)) {
            store.clearActiveCollection();
            activeCollectionId = null;
            lastServerStatus   = null;
            serverImageCount   = 0;
        }

        String savedName = store.getActiveCollectionName();
        if (!TextUtils.isEmpty(savedName)) {
            etCollectionName.setText(savedName);
        }

        items.clear();
        items.addAll(store.getPendingItems());
        renderState();

        if (!TextUtils.isEmpty(activeCollectionId)) {
            syncWithServer();
        }

        // Launch camera or multi-document picker automatically once on initial entry.
        if (savedInstanceState == null && !TextUtils.isEmpty(launchMode)) {
            if (MODE_CAMERA.equals(launchMode)) {
                mainHandler.post(this::launchCamera);
            } else if (MODE_UPLOAD.equals(launchMode)) {
                mainHandler.post(this::launchMultiPicker);
            }
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        destroyed.set(true);
        executor.shutdownNow();
    }

    private void bindViews() {
        ImageButton btnBack = findViewById(R.id.btnBack);
        btnBack.setOnClickListener(v -> finish());

        tvBrandTitle           = findViewById(R.id.tvBrandTitle);
        btnNewCollection       = findViewById(R.id.btnNewCollection);
        etCollectionName       = findViewById(R.id.etCollectionName);
        tvCollectionMeta       = findViewById(R.id.tvCollectionMeta);
        tvSelectedCount        = findViewById(R.id.tvSelectedCount);
        btnSelectMultiple      = findViewById(R.id.btnSelectMultiple);
        btnAddCamera           = findViewById(R.id.btnAddCamera);
        layoutBanner           = findViewById(R.id.layoutBanner);
        progressBanner         = findViewById(R.id.progressBanner);
        tvBannerMessage        = findViewById(R.id.tvBannerMessage);
        tvEmptySelection       = findViewById(R.id.tvEmptySelection);
        rvSelectedImages       = findViewById(R.id.rvSelectedImages);
        btnUploadCollection    = findViewById(R.id.btnUploadCollection);
        layoutSecondaryActions = findViewById(R.id.layoutSecondaryActions);
        btnOpenReview          = findViewById(R.id.btnOpenReview);
        btnOpenResults         = findViewById(R.id.btnOpenResults);

        btnSelectMultiple.setOnClickListener(v -> launchMultiPicker());
        btnAddCamera.setOnClickListener(v -> launchCamera());
        btnUploadCollection.setOnClickListener(v -> startUpload());
        btnOpenReview.setOnClickListener(v -> openReview());
        btnOpenResults.setOnClickListener(v -> openResults());
        btnNewCollection.setOnClickListener(v -> resetToNewCollection());
    }

    private void applyBrandGradient() {
        tvBrandTitle.post(() -> {
            float width = tvBrandTitle.getPaint().measureText(tvBrandTitle.getText().toString());
            LinearGradient gradient = new LinearGradient(
                    0, 0, width, 0,
                    new int[]{0xFF111827, 0xFF2563EB},
                    null,
                    Shader.TileMode.CLAMP);
            tvBrandTitle.getPaint().setShader(gradient);
            tvBrandTitle.invalidate();
        });
    }

    // ---- Image selection & camera ----

    private void launchMultiPicker() {
        if (!canModifyCollection()) {
            showBanner(getString(R.string.collection_not_reviewable), true, false);
            return;
        }
        multiPickerLauncher.launch(new String[]{"image/*"});
    }

    private void launchCamera() {
        if (!canModifyCollection()) {
            showBanner(getString(R.string.collection_not_reviewable), true, false);
            return;
        }
        try {
            File capturesDir = new File(getCacheDir(), "camera_captures");
            if (!capturesDir.exists() && !capturesDir.mkdirs()) {
                showBanner(getString(R.string.error_prepare_camera_file), true, false);
                return;
            }
            File imageFile = new File(capturesDir, "batch_" + System.currentTimeMillis() + ".jpg");
            Uri uri = FileProvider.getUriForFile(
                    this,
                    getPackageName() + ".fileprovider",
                    imageFile);
            pendingCameraUri = uri;
            cameraLauncher.launch(uri);
        } catch (Exception e) {
            showBanner(getString(R.string.error_prepare_camera_file), true, false);
        }
    }

    private void promptCaptureAnotherOrContinue() {
        if (destroyed.get() || isFinishing()) return;
        new AlertDialog.Builder(this)
                .setTitle(R.string.camera_capture_another_title)
                .setMessage(getString(R.string.camera_capture_another_msg, items.size()))
                .setNegativeButton(R.string.action_capture_another, (d, w) -> launchCamera())
                .setPositiveButton(R.string.action_continue_upload, (d, w) -> startUpload())
                .setNeutralButton(R.string.action_cancel, null)
                .show();
    }

    private void appendUri(Uri uri, boolean isCamera) {
        String uriStr = uri.toString();
        for (PendingUploadItem existing : items) {
            if (uriStr.equals(existing.uriString)) {
                return; // Avoid accidental duplicate selection of same URI in same queue.
            }
        }
        String filename = isCamera
                ? ("capture_" + System.currentTimeMillis() + ".jpg")
                : resolveFilename(uri);
        String mimeType = isCamera
                ? "image/jpeg"
                : resolveMimeType(uri);
        long size = resolveFileSize(uri);
        int nextIndex = Math.max(serverImageCount, items.size());
        items.add(PendingUploadItem.create(uriStr, filename, mimeType, size, nextIndex));
    }

    private void reindexLocalPendingItems() {
        for (int i = 0; i < items.size(); i++) {
            PendingUploadItem item = items.get(i);
            if (!item.isUploaded()) {
                item.uploadIndex = i;
            }
        }
    }

    private String resolveMimeType(Uri uri) {
        String mime = getContentResolver().getType(uri);
        return (mime != null && !mime.isEmpty()) ? mime : "image/jpeg";
    }

    private String resolveFilename(Uri uri) {
        try (Cursor c = getContentResolver().query(
                uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                String name = c.getString(0);
                if (!TextUtils.isEmpty(name)) return name;
            }
        } catch (Exception ignored) {}
        String segment = uri.getLastPathSegment();
        return !TextUtils.isEmpty(segment) ? segment : ("image_" + (items.size() + 1) + ".jpg");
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

    // ---- Sync active collection ----

    private void syncWithServer() {
        final String id = activeCollectionId;
        if (TextUtils.isEmpty(id)) return;

        showBanner(getString(R.string.collection_syncing), false, true);
        executor.execute(() -> {
            try {
                CollectionResponse resp = repository.getCollection(id);
                if (resp == null || destroyed.get()) return;
                lastServerStatus = resp.status;
                serverImageCount = resp.images != null ? resp.images.size() : 0;
                store.setLastKnownStatus(resp.status);
                if (!TextUtils.isEmpty(resp.name)) {
                    store.setActiveCollectionName(resp.name);
                }

                postOnMain(() -> {
                    hideBanner();
                    if (!TextUtils.isEmpty(resp.name) && TextUtils.isEmpty(etCollectionName.getText())) {
                        etCollectionName.setText(resp.name);
                    }
                    if (!CollectionStateHelper.isReviewableStatus(resp.status)) {
                        showBanner(getString(R.string.collection_not_reviewable), true, false);
                    }
                    renderState();
                });
            } catch (ApiException e) {
                postOnMain(() -> {
                    if (e.getHttpCode() == 404) {
                        store.clearActiveCollection();
                        activeCollectionId = null;
                        lastServerStatus = null;
                        serverImageCount = 0;
                    }
                    showBanner(e.getUserMessage(), true, false);
                    renderState();
                });
            } catch (IOException e) {
                postOnMain(() -> {
                    showBanner("Could not reach server. Local queue preserved for retry.", true, false);
                    renderState();
                });
            }
        });
    }

    // ---- Upload flow ----

    private void startUpload() {
        if (uploading.get()) return;
        if (!canModifyCollection()) {
            showBanner(getString(R.string.collection_not_reviewable), true, false);
            return;
        }
        int pendingCount = countNeedsUpload();
        if (pendingCount == 0) {
            if (!TextUtils.isEmpty(activeCollectionId) && hasUploadedAny()) {
                openReview();
            } else {
                Toast.makeText(this, R.string.collection_empty_selection, Toast.LENGTH_SHORT).show();
            }
            return;
        }

        // Persist name before uploading.
        final String requestedName = getRequestedCollectionName();
        store.setActiveCollectionName(requestedName);

        uploading.set(true);
        setControlsEnabled(false);

        executor.execute(() -> {
            try {
                // Step 1: Create collection if not yet created.
                if (TextUtils.isEmpty(activeCollectionId)) {
                    postOnMain(() -> showBanner(getString(R.string.collection_creating), false, true));
                    CollectionResponse created = repository.createCollection(requestedName);
                    if (created == null || TextUtils.isEmpty(created.collectionId)) {
                        throw new IOException("Server did not return a collection_id.");
                    }
                    activeCollectionId = created.collectionId;
                    lastServerStatus   = created.status;
                    store.setActiveCollectionId(activeCollectionId);
                    store.setLastKnownStatus(lastServerStatus);
                    postOnMain(this::renderState);
                }

                // Step 2: Upload pending/failed items in chunks of <= 10.
                // Each item keeps its original stable client_upload_id across retries!
                final String cid = activeCollectionId;
                final List<PendingUploadItem> snapshot = new ArrayList<>(items);

                CollectionRepository.UploadBatchSummary summary = repository.uploadPendingInChunks(
                        cid,
                        snapshot,
                        item -> new ContentUriUploadSource(getContentResolver(), item),
                        new CollectionRepository.ChunkProgressListener() {
                            @Override
                            public void onChunkStarted(int chunkIndex, int totalChunks, List<PendingUploadItem> chunkItems) {
                                store.savePendingItems(items);
                                postOnMain(() -> {
                                    adapter.submitItems(items);
                                    showBanner(
                                            getString(R.string.collection_upload_progress,
                                                    chunkIndex + 1, totalChunks),
                                            false,
                                            true);
                                });
                            }

                            @Override
                            public void onChunkCompleted(int chunkIndex, int totalChunks, CollectionUploadResponse response) {
                                store.savePendingItems(items);
                                postOnMain(() -> adapter.submitItems(items));
                            }

                            @Override
                            public void onChunkFailed(int chunkIndex, int totalChunks, IOException error, List<PendingUploadItem> chunkItems) {
                                store.savePendingItems(items);
                                postOnMain(() -> adapter.submitItems(items));
                            }
                        });

                store.savePendingItems(items);
                uploading.set(false);

                postOnMain(() -> {
                    setControlsEnabled(true);
                    renderState();
                    String summaryText = getString(
                            R.string.collection_upload_summary,
                            summary.acceptedCount,
                            summary.duplicateCount,
                            summary.rejectedCount,
                            summary.failedCount);
                    boolean hasError = summary.failedCount > 0 || summary.rejectedCount > 0;
                    if (hasError && summary.lastErrorMessage != null && !summary.lastErrorMessage.isEmpty()) {
                        showBanner(summaryText + "\n" + summary.lastErrorMessage, true, false);
                    } else {
                        showBanner(summaryText, hasError, false);
                    }

                    // If all succeeded without failures, either return to Review (add-more)
                    // or open Review directly.
                    if (summary.failedCount == 0
                            && (summary.acceptedCount + summary.duplicateCount) > 0) {
                        if (getIntent().getBooleanExtra(EXTRA_ADD_MORE, false)) {
                            finish();
                        } else {
                            openReview();
                        }
                    }
                });

            } catch (ApiException e) {
                uploading.set(false);
                store.savePendingItems(items);
                postOnMain(() -> {
                    setControlsEnabled(true);
                    showBanner(e.getUserMessage(), true, false);
                    renderState();
                });
            } catch (IOException e) {
                uploading.set(false);
                store.savePendingItems(items);
                postOnMain(() -> {
                    setControlsEnabled(true);
                    showBanner(e.getMessage() != null ? e.getMessage() : "Upload failed. Tap Retry Failed.", true, false);
                    renderState();
                });
            }
        });
    }

    // ---- Navigation ----

    private void openReview() {
        if (TextUtils.isEmpty(activeCollectionId)) return;
        Intent intent = new Intent(this, ReviewActivity.class);
        intent.putExtra(EXTRA_COLLECTION_ID, activeCollectionId);
        startActivity(intent);
    }

    private void openResults() {
        if (TextUtils.isEmpty(activeCollectionId)) return;
        Intent intent = new Intent(this, CollectionResultsActivity.class);
        intent.putExtra(EXTRA_COLLECTION_ID, activeCollectionId);
        startActivity(intent);
    }

    private void resetToNewCollection() {
        if (uploading.get()) return;
        store.clearActiveCollection();
        activeCollectionId = null;
        lastServerStatus   = null;
        serverImageCount   = 0;
        items.clear();
        etCollectionName.setText("");
        hideBanner();
        renderState();
    }

    // ---- UI helpers ----

    private void persistAndRender() {
        store.savePendingItems(items);
        renderState();
    }

    private void renderState() {
        boolean hasCollection = !TextUtils.isEmpty(activeCollectionId);
        boolean reviewable = canModifyCollection();
        boolean hasItems = !items.isEmpty();
        int needsUpload = countNeedsUpload();
        int failedCount = countFailed();

        btnNewCollection.setVisibility(hasCollection ? View.VISIBLE : View.GONE);
        if (hasCollection) {
            tvCollectionMeta.setText(getString(R.string.collection_id_label, activeCollectionId));
        } else {
            tvCollectionMeta.setText(R.string.collection_add_more_hint);
        }
        tvSelectedCount.setText(getString(R.string.collection_selected_count, items.size()));

        tvEmptySelection.setVisibility(hasItems ? View.GONE : View.VISIBLE);
        rvSelectedImages.setVisibility(hasItems ? View.VISIBLE : View.GONE);
        adapter.submitItems(items);
        adapter.setActionsEnabled(!uploading.get() && reviewable);

        etCollectionName.setEnabled(!hasCollection && !uploading.get());
        btnSelectMultiple.setEnabled(reviewable && !uploading.get());
        btnAddCamera.setEnabled(reviewable && !uploading.get());
        btnSelectMultiple.setAlpha(btnSelectMultiple.isEnabled() ? 1f : 0.5f);
        btnAddCamera.setAlpha(btnAddCamera.isEnabled() ? 1f : 0.5f);

        if (failedCount > 0) {
            btnUploadCollection.setText(R.string.action_retry_failed);
        } else {
            btnUploadCollection.setText(R.string.action_upload_collection);
        }
        btnUploadCollection.setEnabled(reviewable && needsUpload > 0 && !uploading.get());
        btnUploadCollection.setAlpha(btnUploadCollection.isEnabled() ? 1f : 0.5f);

        boolean showSecondary = hasCollection && (hasUploadedAny() || serverImageCount > 0);
        layoutSecondaryActions.setVisibility(showSecondary ? View.VISIBLE : View.GONE);
        btnOpenReview.setEnabled(showSecondary && reviewable && !uploading.get());
        btnOpenReview.setAlpha(btnOpenReview.isEnabled() ? 1f : 0.5f);
        btnOpenResults.setEnabled(showSecondary && !uploading.get());
    }

    private void setControlsEnabled(boolean enabled) {
        btnSelectMultiple.setEnabled(enabled);
        btnAddCamera.setEnabled(enabled);
        btnUploadCollection.setEnabled(enabled);
        btnNewCollection.setEnabled(enabled);
        adapter.setActionsEnabled(enabled);
    }

    private void showBanner(String message, boolean isError, boolean showSpinner) {
        layoutBanner.setVisibility(View.VISIBLE);
        progressBanner.setVisibility(showSpinner ? View.VISIBLE : View.GONE);
        tvBannerMessage.setText(message);
        if (isError) {
            layoutBanner.setBackgroundResource(R.drawable.bg_badge_error);
            tvBannerMessage.setTextColor(ContextCompat.getColor(this, R.color.snapnote_error));
        } else if (showSpinner) {
            layoutBanner.setBackgroundResource(R.drawable.bg_stage_badge);
            tvBannerMessage.setTextColor(ContextCompat.getColor(this, R.color.snapnote_blue));
        } else {
            layoutBanner.setBackgroundResource(R.drawable.bg_badge_success);
            tvBannerMessage.setTextColor(ContextCompat.getColor(this, R.color.snapnote_success));
        }
    }

    private void hideBanner() {
        layoutBanner.setVisibility(View.GONE);
    }

    private boolean canModifyCollection() {
        return lastServerStatus == null || CollectionStateHelper.isReviewableStatus(lastServerStatus);
    }

    private int countNeedsUpload() {
        int c = 0;
        for (PendingUploadItem item : items) {
            if (item.needsUpload()) c++;
        }
        return c;
    }

    private int countFailed() {
        int c = 0;
        for (PendingUploadItem item : items) {
            if (PendingUploadItem.STATUS_FAILED.equals(item.status)) c++;
        }
        return c;
    }

    private boolean hasUploadedAny() {
        for (PendingUploadItem item : items) {
            if (item.isUploaded()) return true;
        }
        return false;
    }

    private String getRequestedCollectionName() {
        String raw = etCollectionName.getText() != null
                ? etCollectionName.getText().toString().trim()
                : "";
        return raw.isEmpty() ? getString(R.string.collection_name_default) : raw;
    }

    private void postOnMain(Runnable r) {
        if (!destroyed.get()) mainHandler.post(r);
    }
}
