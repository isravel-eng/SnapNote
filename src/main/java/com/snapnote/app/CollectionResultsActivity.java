package com.snapnote.app;

import android.content.Intent;
import android.graphics.LinearGradient;
import android.graphics.Shader;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Parcelable;
import android.text.TextUtils;
import android.view.View;
import android.widget.Button;
import android.widget.ImageButton;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.recyclerview.widget.GridLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.snapnote.app.data.CollectionStore;
import com.snapnote.app.network.ApiConfig;
import com.snapnote.app.network.ApiException;
import com.snapnote.app.network.CollectionProgressResponse;
import com.snapnote.app.network.CollectionResponse;
import com.snapnote.app.network.DownloadResult;
import com.snapnote.app.network.OkHttpSnapNoteApi;
import com.snapnote.app.repository.CollectionRepository;
import com.snapnote.app.ui.CollectionResultsAdapter;
import com.snapnote.app.util.CollectionStateHelper;

import java.io.IOException;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Displays live batch-processing progress (lifecycle-aware polling every 1.5 s),
 * ordered collection results ({@code upload_index} ascending), navigation to the existing
 * {@link ProcessingActivity} stage viewer, and backend-generated PPTX export with
 * partial-export warnings.
 */
public class CollectionResultsActivity extends AppCompatActivity {

    private static final String STATE_GRID_LAYOUT = "state_grid_layout";

    private TextView     tvBrandTitle;
    private TextView     tvCollectionTitle;
    private TextView     tvCollectionStatus;
    private Button       btnRefresh;
    private TextView     tvProgressHeadline;
    private TextView     tvProgressPercent;
    private ProgressBar  progressBatch;
    private TextView     tvCountsSummary;
    private TextView     tvRejectedSummary;
    private TextView     tvPartialBanner;
    private TextView     tvEmptyResults;
    private RecyclerView rvResults;
    private Button       btnDownloadPptx;
    private Button       btnDeleteCollection;

    private CollectionStore          store;
    private CollectionRepository     repository;
    private CollectionResultsAdapter adapter;

    private final ExecutorService executor    = Executors.newSingleThreadExecutor();
    private final Handler         mainHandler = new Handler(Looper.getMainLooper());
    private final AtomicBoolean   destroyed   = new AtomicBoolean(false);
    private final AtomicBoolean   downloading = new AtomicBoolean(false);

    private String             collectionId;
    private CollectionResponse currentCollection;
    private boolean            isPolling = false;
    private Parcelable         pendingGridState;

    private final Runnable pollRunnable = new Runnable() {
        @Override
        public void run() {
            if (destroyed.get() || !isPolling) return;
            fetchProgressTick();
        }
    };

    private final ActivityResultLauncher<String> savePptxLauncher =
            registerForActivityResult(
                    new ActivityResultContracts.CreateDocument(ApiConfig.MIME_PPTX),
                    uri -> {
                        if (uri == null) {
                            downloading.set(false);
                            btnDownloadPptx.setEnabled(true);
                            btnDownloadPptx.setText(R.string.action_download_pptx);
                            Toast.makeText(this, R.string.download_error_cancelled, Toast.LENGTH_SHORT).show();
                            return;
                        }
                        performPptxDownload(uri);
                    });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_collection_results);

        store      = new CollectionStore(this);
        repository = new CollectionRepository(new OkHttpSnapNoteApi());

        collectionId = getIntent().getStringExtra(CollectionActivity.EXTRA_COLLECTION_ID);
        if (TextUtils.isEmpty(collectionId)) {
            collectionId = store.getActiveCollectionId();
        }
        if (TextUtils.isEmpty(collectionId)) {
            Toast.makeText(this, R.string.error_missing_image_id, Toast.LENGTH_SHORT).show();
            finish();
            return;
        }

        if (savedInstanceState != null) {
            pendingGridState = androidx.core.os.BundleCompat.getParcelable(
                    savedInstanceState, STATE_GRID_LAYOUT, Parcelable.class);
        }

        bindViews();
        applyBrandGradient();
        refreshCollection(true);
    }

    @Override
    protected void onSaveInstanceState(@androidx.annotation.NonNull Bundle outState) {
        super.onSaveInstanceState(outState);
        if (rvResults != null && rvResults.getLayoutManager() != null) {
            outState.putParcelable(STATE_GRID_LAYOUT,
                    rvResults.getLayoutManager().onSaveInstanceState());
        }
    }

    @Override
    protected void onStart() {
        super.onStart();
        if (currentCollection != null && !CollectionStateHelper.isTerminalStatus(currentCollection.status)) {
            startPolling();
        }
    }

    @Override
    protected void onStop() {
        super.onStop();
        stopPolling();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        destroyed.set(true);
        stopPolling();
        executor.shutdownNow();
    }

    private void bindViews() {
        ImageButton btnBack = findViewById(R.id.btnBack);
        btnBack.setOnClickListener(v -> finish());

        tvBrandTitle        = findViewById(R.id.tvBrandTitle);
        tvCollectionTitle   = findViewById(R.id.tvCollectionTitle);
        tvCollectionStatus  = findViewById(R.id.tvCollectionStatus);
        btnRefresh          = findViewById(R.id.btnRefresh);
        tvProgressHeadline  = findViewById(R.id.tvProgressHeadline);
        tvProgressPercent   = findViewById(R.id.tvProgressPercent);
        progressBatch       = findViewById(R.id.progressBatch);
        tvCountsSummary     = findViewById(R.id.tvCountsSummary);
        tvRejectedSummary   = findViewById(R.id.tvRejectedSummary);
        tvPartialBanner     = findViewById(R.id.tvPartialBanner);
        tvEmptyResults      = findViewById(R.id.tvEmptyResults);
        rvResults           = findViewById(R.id.rvResults);
        btnDownloadPptx     = findViewById(R.id.btnDownloadPptx);
        btnDeleteCollection = findViewById(R.id.btnDeleteCollection);

        adapter = new CollectionResultsAdapter(this::openStageViewer);
        adapter.setCollectionId(collectionId);
        int spanCount = getResources().getConfiguration().screenWidthDp >= 600 ? 3 : 2;
        rvResults.setLayoutManager(new GridLayoutManager(this, spanCount));
        rvResults.setAdapter(adapter);

        btnRefresh.setOnClickListener(v -> refreshCollection(true));
        btnDownloadPptx.setOnClickListener(v -> initiatePptxDownload());
        btnDeleteCollection.setOnClickListener(v -> confirmDeleteCollection());
    }

    private void applyBrandGradient() {
        if (tvBrandTitle == null) return;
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

    // ---- Collection loading & lifecycle-aware polling ----

    private void refreshCollection(boolean allowPoll) {
        executor.execute(() -> {
            try {
                CollectionResponse col = repository.getCollection(collectionId);
                if (col == null || destroyed.get()) return;
                store.setLastKnownStatus(col.status);
                postOnMain(() -> {
                    renderCollection(col);
                    if (allowPoll && CollectionStateHelper.isProcessingStatus(col.status)) {
                        startPolling();
                    } else if (CollectionStateHelper.isTerminalStatus(col.status)) {
                        stopPolling();
                    }
                });
            } catch (ApiException e) {
                postOnMain(() -> Toast.makeText(this, e.getUserMessage(), Toast.LENGTH_LONG).show());
            } catch (IOException e) {
                postOnMain(() -> Toast.makeText(this,
                        "Network error while refreshing collection.", Toast.LENGTH_SHORT).show());
            }
        });
    }

    private void startPolling() {
        if (isPolling || destroyed.get()) return;
        isPolling = true;
        mainHandler.removeCallbacks(pollRunnable);
        mainHandler.postDelayed(pollRunnable, ApiConfig.POLL_INTERVAL_MS);
    }

    private void stopPolling() {
        isPolling = false;
        mainHandler.removeCallbacks(pollRunnable);
    }

    private void fetchProgressTick() {
        executor.execute(() -> {
            try {
                CollectionProgressResponse prog = repository.getProgress(collectionId);
                if (prog == null || destroyed.get()) return;
                if (!TextUtils.isEmpty(prog.status)) {
                    store.setLastKnownStatus(prog.status);
                }
                postOnMain(() -> {
                    renderProgress(prog);
                    if (CollectionStateHelper.isTerminalStatus(prog.status)) {
                        stopPolling();
                        // Refresh full collection once terminal so outputs/export metadata are exact.
                        refreshCollection(false);
                    } else if (isPolling) {
                        mainHandler.postDelayed(pollRunnable, ApiConfig.POLL_INTERVAL_MS);
                    }
                });
            } catch (IOException ignored) {
                if (isPolling && !destroyed.get()) {
                    mainHandler.postDelayed(pollRunnable, ApiConfig.POLL_INTERVAL_MS);
                }
            }
        });
    }

    // ---- Rendering ----

    private void renderCollection(CollectionResponse col) {
        currentCollection = col;
        if (!TextUtils.isEmpty(col.name)) {
            tvCollectionTitle.setText(col.name);
        }
        String status = !TextUtils.isEmpty(col.status) ? col.status : "unknown";
        tvCollectionStatus.setText(status);

        List<CollectionResponse.CollectionImage> ordered =
                CollectionStateHelper.sortByUploadIndex(col.images);
        Parcelable layoutState = (pendingGridState != null)
                ? pendingGridState
                : (rvResults.getLayoutManager() != null
                        ? rvResults.getLayoutManager().onSaveInstanceState()
                        : null);
        adapter.submitItems(ordered);
        if (layoutState != null && rvResults.getLayoutManager() != null) {
            rvResults.getLayoutManager().onRestoreInstanceState(layoutState);
            pendingGridState = null;
        }
        tvEmptyResults.setVisibility(ordered.isEmpty() ? View.VISIBLE : View.GONE);
        rvResults.setVisibility(ordered.isEmpty() ? View.GONE : View.VISIBLE);

        // Progress summary
        int total = 0, completed = 0, failed = 0, queued = 0, processing = 0, rejected = 0;
        int pct = 0;
        if (col.processingProgress != null) {
            total      = col.processingProgress.total;
            completed  = col.processingProgress.completed;
            failed     = col.processingProgress.failed;
            queued     = col.processingProgress.queued;
            processing = col.processingProgress.processing;
            rejected   = col.processingProgress.rejected;
            if (col.processingProgress.percentage != null) {
                pct = Math.round(col.processingProgress.percentage);
            }
        } else if (col.counts != null) {
            total      = col.counts.total;
            completed  = col.counts.completed;
            failed     = col.counts.failed;
            queued     = col.counts.queued;
            processing = col.counts.processing;
            rejected   = col.counts.rejected;
        } else {
            total = ordered.size();
            for (CollectionResponse.CollectionImage img : ordered) {
                if (img.isRejected()) rejected++;
                else if (img.isProcessingCompleted()) completed++;
                else if (img.isProcessingFailed()) failed++;
                else if ("processing".equalsIgnoreCase(img.processingStatus)) processing++;
                else if ("queued".equalsIgnoreCase(img.processingStatus)) queued++;
            }
        }
        if (pct == 0 && (total - rejected) > 0) {
            pct = Math.min(100, Math.round(((completed + failed) * 100f) / (total - rejected)));
        }

        updateProgressViews(status, pct, completed, processing, queued, failed, rejected);

        // Partial export / failure warning banner
        int excludedFromExport = col.export != null ? col.export.getExcludedCount() : 0;
        boolean isPartial = (col.export != null && col.export.partial)
                || "partially_completed".equalsIgnoreCase(status)
                || failed > 0;
        if (isPartial) {
            int count = excludedFromExport > 0 ? excludedFromExport : (failed + rejected);
            String msg = (col.export != null && !TextUtils.isEmpty(col.export.warning))
                    ? col.export.warning
                    : getString(R.string.results_partial_banner, count);
            tvPartialBanner.setText(msg);
            tvPartialBanner.setVisibility(View.VISIBLE);
        } else {
            tvPartialBanner.setVisibility(View.GONE);
        }

        btnDownloadPptx.setEnabled(completed > 0 && !downloading.get());
        btnDownloadPptx.setAlpha(btnDownloadPptx.isEnabled() ? 1f : 0.55f);
    }

    private void renderProgress(CollectionProgressResponse prog) {
        String status = !TextUtils.isEmpty(prog.status) ? prog.status : "processing";
        tvCollectionStatus.setText(status);
        updateProgressViews(
                status,
                prog.getPercentageInt(),
                prog.getCompletedCount(),
                prog.getProcessingCount(),
                prog.getQueuedCount(),
                prog.getFailedCount(),
                prog.getRejectedCount());
        if (prog.images != null && !prog.images.isEmpty()) {
            adapter.submitItems(CollectionStateHelper.sortByUploadIndex(prog.images));
        }
    }

    private void updateProgressViews(
            String status,
            int pct,
            int completed,
            int processing,
            int queued,
            int failed,
            int rejected) {
        if (CollectionStateHelper.isTerminalStatus(status)) {
            tvProgressHeadline.setText("Processing finished (" + status + ")");
        } else {
            tvProgressHeadline.setText(R.string.results_polling);
        }
        tvProgressPercent.setText(pct + "%");
        progressBatch.setProgress(Math.max(0, Math.min(100, pct)));
        tvCountsSummary.setText(getString(
                R.string.results_counts_format, completed, processing, queued, failed));
        if (rejected > 0) {
            tvRejectedSummary.setVisibility(View.VISIBLE);
            tvRejectedSummary.setText(getString(R.string.results_rejected_format, rejected));
        } else {
            tvRejectedSummary.setVisibility(View.GONE);
        }
    }

    // ---- Stage viewer integration (reuses existing ProcessingActivity) ----

    private void openStageViewer(CollectionResponse.CollectionImage img) {
        if (img == null || TextUtils.isEmpty(img.imageId)) return;
        if (img.isRejected()) {
            Toast.makeText(this, R.string.review_status_rejected, Toast.LENGTH_SHORT).show();
            return;
        }
        if (img.isProcessingFailed()) {
            String msg = (img.error != null && !TextUtils.isEmpty(img.error.message))
                    ? img.error.message
                    : "Processing failed for this image.";
            Toast.makeText(this, msg, Toast.LENGTH_LONG).show();
            return;
        }
        Intent intent = new Intent(this, ProcessingActivity.class);
        intent.putExtra(MainActivity.EXTRA_IMAGE_ID, img.imageId);
        intent.putExtra(MainActivity.EXTRA_ORIGINAL_FILENAME, img.originalFilename);
        intent.putExtra(MainActivity.EXTRA_PROCESSING_STATUS, img.processingStatus);

        boolean hasSegmented = img.outputs != null && !TextUtils.isEmpty(img.outputs.segmented);
        intent.putExtra(MainActivity.EXTRA_HAS_SEGMENTED, hasSegmented);

        if (img.outputs != null) {
            intent.putExtra(ProcessingActivity.EXTRA_STAGE_URL_ORIGINAL, img.outputs.original);
            intent.putExtra(ProcessingActivity.EXTRA_STAGE_URL_RECTIFIED, img.outputs.rectified);
            intent.putExtra(ProcessingActivity.EXTRA_STAGE_URL_ENHANCED, img.outputs.enhanced);
            intent.putExtra(ProcessingActivity.EXTRA_STAGE_URL_SEGMENTED, img.outputs.segmented);
            intent.putExtra(ProcessingActivity.EXTRA_STAGE_URL_COMPRESSED, img.outputs.compressed);
        }
        if (img.warnings != null && !img.warnings.isEmpty()) {
            intent.putStringArrayListExtra(
                    ProcessingActivity.EXTRA_WARNINGS, new ArrayList<>(img.warnings));
        }
        startActivity(intent);
    }

    // ---- PPTX export ----

    private void initiatePptxDownload() {
        if (downloading.get()) return;
        downloading.set(true);
        btnDownloadPptx.setEnabled(false);
        String fallback = "SnapNote_" + collectionId + ".pptx";
        savePptxLauncher.launch(fallback);
    }

    private void performPptxDownload(Uri destinationUri) {
        btnDownloadPptx.setText(R.string.pptx_saving);
        final String fallback = "SnapNote_" + collectionId + ".pptx";

        executor.execute(() -> {
            DownloadResult result;
            try (OutputStream out = getContentResolver().openOutputStream(destinationUri)) {
                if (out == null) {
                    throw new IOException("Could not open destination output stream.");
                }
                result = repository.downloadPptx(collectionId, fallback, out);
            } catch (ApiException e) {
                tryDeleteUri(destinationUri);
                postOnMain(() -> {
                    resetDownloadButton();
                    Toast.makeText(this, e.getUserMessage(), Toast.LENGTH_LONG).show();
                });
                return;
            } catch (IOException e) {
                tryDeleteUri(destinationUri);
                postOnMain(() -> {
                    resetDownloadButton();
                    Toast.makeText(this, R.string.download_error_network, Toast.LENGTH_LONG).show();
                });
                return;
            }

            boolean metaPartial = currentCollection != null
                    && currentCollection.export != null
                    && currentCollection.export.partial;
            int metaExcluded = currentCollection != null && currentCollection.export != null
                    ? currentCollection.export.getExcludedCount()
                    : 0;

            boolean isPartial = result.exportPartial || metaPartial;
            int excludedCount = result.excludedCount > 0 ? result.excludedCount : metaExcluded;

            postOnMain(() -> {
                resetDownloadButton();
                if (isPartial) {
                    String warn = getString(R.string.pptx_saved_partial, result.filename, excludedCount);
                    tvPartialBanner.setText(warn);
                    tvPartialBanner.setVisibility(View.VISIBLE);
                    Toast.makeText(this, warn, Toast.LENGTH_LONG).show();
                } else {
                    Toast.makeText(this,
                            getString(R.string.pptx_saved_success, result.filename),
                            Toast.LENGTH_LONG).show();
                }
            });
        });
    }

    private void resetDownloadButton() {
        downloading.set(false);
        btnDownloadPptx.setEnabled(true);
        btnDownloadPptx.setText(R.string.action_download_pptx);
    }

    private void tryDeleteUri(Uri uri) {
        try {
            getContentResolver().delete(uri, null, null);
        } catch (Exception ignored) {}
    }

    // ---- Delete collection ----

    private void confirmDeleteCollection() {
        new AlertDialog.Builder(this)
                .setTitle(R.string.pptx_delete_confirm_title)
                .setMessage(R.string.pptx_delete_confirm_msg)
                .setNegativeButton(R.string.action_cancel, null)
                .setPositiveButton(R.string.action_confirm_delete, (d, w) -> deleteCollection())
                .show();
    }

    private void deleteCollection() {
        stopPolling();
        executor.execute(() -> {
            try {
                repository.deleteCollection(collectionId);
                store.clearActiveCollection();
                postOnMain(() -> {
                    Toast.makeText(this, "Collection deleted.", Toast.LENGTH_SHORT).show();
                    finish();
                });
            } catch (ApiException e) {
                postOnMain(() -> Toast.makeText(this, e.getUserMessage(), Toast.LENGTH_LONG).show());
            } catch (IOException e) {
                postOnMain(() -> Toast.makeText(this,
                        "Network error while deleting collection.", Toast.LENGTH_LONG).show());
            }
        });
    }

    private void postOnMain(Runnable r) {
        if (!destroyed.get()) mainHandler.post(r);
    }
}
