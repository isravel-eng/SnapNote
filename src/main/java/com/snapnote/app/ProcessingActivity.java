package com.snapnote.app;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ObjectAnimator;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.LinearGradient;
import android.graphics.Shader;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.util.Log;
import android.view.View;
import android.widget.Button;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.cardview.widget.CardView;

import com.google.gson.Gson;
import com.snapnote.app.network.ApiConfig;
import com.snapnote.app.network.MetadataResponse;
import com.snapnote.app.network.SnapNoteClient;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

import okhttp3.Request;
import okhttp3.Response;
import okhttp3.ResponseBody;

public class ProcessingActivity extends AppCompatActivity {

    private static final String TAG = "ProcessingActivity";

    // Optional extras passed from CollectionResultsActivity to reuse server-provided stage URLs
    public static final String EXTRA_STAGE_URL_ORIGINAL   = "extra_stage_url_original";
    public static final String EXTRA_STAGE_URL_RECTIFIED  = "extra_stage_url_rectified";
    public static final String EXTRA_STAGE_URL_ENHANCED   = "extra_stage_url_enhanced";
    public static final String EXTRA_STAGE_URL_SEGMENTED  = "extra_stage_url_segmented";
    public static final String EXTRA_STAGE_URL_COMPRESSED = "extra_stage_url_compressed";
    public static final String EXTRA_WARNINGS             = "extra_warnings";

    // --- Stage model ---
    private static class Stage {
        final String label;
        final String url;
        Bitmap bitmap;

        Stage(String label, String url) {
            this.label = label;
            this.url   = url;
        }
    }

    // ---- Download type enum ----
    private enum DownloadType { IMAGE, PDF }

    // ---- UI ----
    private TextView     tvBrandTitle;
    private TextView     tvStageCounter;
    private TextView     tvStageName;
    private ImageView    ivProcessedImage;
    private ProgressBar  progressImage;
    private TextView     tvImageError;
    private LinearLayout layoutLoadingMetadata;
    private LinearLayout layoutStageNav;
    private Button       btnPrevStage;
    private Button       btnNextStage;
    private Button       btnReplay;
    private Button       btnNewScan;
    private LinearLayout layoutDownloadButtons;
    private Button       btnDownloadImage;
    private Button       btnDownloadPdf;
    private CardView     cardDetails;
    private CardView     cardError;
    private TextView     tvOriginalFilename;
    private TextView     tvProcessingStatus;
    private TextView     tvWarnings;
    private TextView     tvErrorText;

    // ---- State ----
    private final ExecutorService executor    = Executors.newSingleThreadExecutor();
    private final Handler         mainHandler = new Handler(Looper.getMainLooper());
    private final AtomicBoolean   destroyed   = new AtomicBoolean(false);

    private String       imageId;
    private String       originalFilename;
    private String       processingStatus;
    private boolean      uploadReportedSegmented;
    private boolean      processingComplete = false;   // gates download buttons

    // Optional server-provided stage URLs when launched from CollectionResultsActivity
    private String       providedOriginalUrl;
    private String       providedRectifiedUrl;
    private String       providedEnhancedUrl;
    private String       providedSegmentedUrl;
    private String       providedCompressedUrl;
    private List<String> providedWarnings;

    // Tracks which download is pending so the SAF callback knows what to stream
    private volatile DownloadType pendingDownloadType = null;

    private final List<Stage> stages = new ArrayList<>();
    private int               currentStageIndex = 0;
    private boolean           autoPlayActive    = false;

    // Interval each stage image is shown before transitioning to the next (4 seconds)
    private static final long DISPLAY_INTERVAL_MS = ApiConfig.STAGE_SLIDESHOW_INTERVAL_MS;
    private static final int  FADE_DURATION_MS    = 350;

    private final Runnable slideshowRunnable = () -> {
        if (destroyed.get() || !autoPlayActive) return;
        advanceSlideshow();
    };

    // ---- Activity Result launchers ----

    /**
     * SAF launcher for saving an image file.
     * Receives the content:// URI chosen by the user, then streams the backend response into it.
     */
    private final ActivityResultLauncher<String> saveImageLauncher =
            registerForActivityResult(
                    new ActivityResultContracts.CreateDocument("image/jpeg"),
                    uri -> {
                        if (uri == null) {
                            // User cancelled
                            setDownloadButtonsEnabled(true);
                            showToast(getString(R.string.download_error_cancelled));
                            pendingDownloadType = null;
                            return;
                        }
                        performDownload(DownloadType.IMAGE, uri);
                    });

    /**
     * SAF launcher for saving a PDF file.
     */
    private final ActivityResultLauncher<String> savePdfLauncher =
            registerForActivityResult(
                    new ActivityResultContracts.CreateDocument("application/pdf"),
                    uri -> {
                        if (uri == null) {
                            setDownloadButtonsEnabled(true);
                            showToast(getString(R.string.download_error_cancelled));
                            pendingDownloadType = null;
                            return;
                        }
                        performDownload(DownloadType.PDF, uri);
                    });

    // ---- Lifecycle ----

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_processing);

        bindViews();
        applyBrandGradient();

        Intent intent = getIntent();
        imageId                 = intent.getStringExtra(MainActivity.EXTRA_IMAGE_ID);
        originalFilename        = intent.getStringExtra(MainActivity.EXTRA_ORIGINAL_FILENAME);
        processingStatus        = intent.getStringExtra(MainActivity.EXTRA_PROCESSING_STATUS);
        uploadReportedSegmented = intent.getBooleanExtra(MainActivity.EXTRA_HAS_SEGMENTED, false);

        providedOriginalUrl     = intent.getStringExtra(EXTRA_STAGE_URL_ORIGINAL);
        providedRectifiedUrl    = intent.getStringExtra(EXTRA_STAGE_URL_RECTIFIED);
        providedEnhancedUrl     = intent.getStringExtra(EXTRA_STAGE_URL_ENHANCED);
        providedSegmentedUrl    = intent.getStringExtra(EXTRA_STAGE_URL_SEGMENTED);
        providedCompressedUrl   = intent.getStringExtra(EXTRA_STAGE_URL_COMPRESSED);
        providedWarnings        = intent.getStringArrayListExtra(EXTRA_WARNINGS);

        btnReplay.setOnClickListener(v -> startSlideshow());
        btnNewScan.setOnClickListener(v -> finish());
        btnPrevStage.setOnClickListener(v -> showManualStage(currentStageIndex - 1));
        btnNextStage.setOnClickListener(v -> showManualStage(currentStageIndex + 1));
        tvImageError.setOnClickListener(v -> retryCurrentStage());

        btnDownloadImage.setOnClickListener(v -> initiateDownload(DownloadType.IMAGE));
        btnDownloadPdf.setOnClickListener(v -> initiateDownload(DownloadType.PDF));

        if (TextUtils.isEmpty(imageId)) {
            showFatalError(getString(R.string.error_missing_image_id));
            return;
        }

        startLoadingSequence();
    }

    @Override
    protected void onStop() {
        super.onStop();
        stopSlideshowTimer();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        destroyed.set(true);
        stopSlideshowTimer();
        executor.shutdownNow();
    }

    // ---- View binding ----

    private void bindViews() {
        ImageButton btnBack = findViewById(R.id.btnBack);
        if (btnBack != null) {
            btnBack.setOnClickListener(v -> finish());
        }

        tvBrandTitle          = findViewById(R.id.tvBrandTitle);
        tvStageCounter        = findViewById(R.id.tvStageCounter);
        tvStageName           = findViewById(R.id.tvStageName);
        ivProcessedImage      = findViewById(R.id.ivProcessedImage);
        progressImage         = findViewById(R.id.progressImage);
        tvImageError          = findViewById(R.id.tvImageError);
        layoutLoadingMetadata = findViewById(R.id.layoutLoadingMetadata);
        layoutStageNav        = findViewById(R.id.layoutStageNav);
        btnPrevStage          = findViewById(R.id.btnPrevStage);
        btnNextStage          = findViewById(R.id.btnNextStage);
        btnReplay             = findViewById(R.id.btnReplay);
        btnNewScan            = findViewById(R.id.btnNewScan);
        layoutDownloadButtons = findViewById(R.id.layoutDownloadButtons);
        btnDownloadImage      = findViewById(R.id.btnDownloadImage);
        btnDownloadPdf        = findViewById(R.id.btnDownloadPdf);
        cardDetails           = findViewById(R.id.cardDetails);
        cardError             = findViewById(R.id.cardError);
        tvOriginalFilename    = findViewById(R.id.tvOriginalFilename);
        tvProcessingStatus    = findViewById(R.id.tvProcessingStatus);
        tvWarnings            = findViewById(R.id.tvWarnings);
        tvErrorText           = findViewById(R.id.tvErrorText);

        Button btnRetry = findViewById(R.id.btnRetry);
        if (btnRetry != null) {
            btnRetry.setOnClickListener(v -> {
                stages.clear();
                cardError.setVisibility(View.GONE);
                startLoadingSequence();
            });
        }
    }

    // ---- Brand gradient ----

    private void applyBrandGradient() {
        tvBrandTitle.post(() -> {
            float width = tvBrandTitle.getPaint().measureText(tvBrandTitle.getText().toString());
            LinearGradient gradient = new LinearGradient(
                    0, 0, width, 0,
                    new int[]{0xFF111827, 0xFF2563EB},
                    null,
                    Shader.TileMode.CLAMP
            );
            tvBrandTitle.getPaint().setShader(gradient);
            tvBrandTitle.invalidate();
        });
    }

    // ---- Sequence orchestration ----

    private void startLoadingSequence() {
        processingComplete = false;
        setDownloadButtonsVisible(false);
        setLoadingMetadata(true);
        progressImage.setVisibility(View.VISIBLE);
        ivProcessedImage.setImageBitmap(null);
        tvStageCounter.setText("");
        tvStageName.setText("");

        executor.execute(() -> {
            try {
                // 1. Fetch metadata to know which variants exist
                MetadataResponse meta = fetchMetadata();

                // 2. Build stage list from metadata
                List<Stage> stageList = buildStageList(meta);

                if (stageList.isEmpty()) {
                    postOnMain(() -> showFatalError(getString(R.string.error_no_variants_available)));
                    return;
                }

                // 3. Update UI with metadata info
                postOnMain(() -> {
                    setLoadingMetadata(false);
                    populateDetailsCard(meta);
                });

                // 4. Fetch each image sequentially
                for (int i = 0; i < stageList.size(); i++) {
                    if (destroyed.get()) return;
                    Stage stage = stageList.get(i);
                    final int idx   = i;
                    final int total = stageList.size();

                    postOnMain(() -> {
                        tvStageCounter.setText(
                                getString(R.string.stage_counter_format, idx + 1, total));
                        tvStageName.setText(
                                getString(R.string.loading_stage_format,
                                        stage.label, idx + 1, total));
                        progressImage.setVisibility(View.VISIBLE);
                        tvImageError.setVisibility(View.GONE);
                    });

                    stage.bitmap = fetchImageBitmap(stage.url);    // may be null if unavailable

                    if (destroyed.get()) return;
                }

                // 5. All fetched — determine whether compressed output exists
                boolean hasCompressed = false;
                for (Stage s : stageList) {
                    if (s.label.equals(getString(R.string.stage_compressed)) && s.bitmap != null) {
                        hasCompressed = true;
                        break;
                    }
                }
                final boolean compressedReady = hasCompressed;

                // 6. Start the slideshow
                synchronized (ProcessingActivity.this) {
                    stages.clear();
                    stages.addAll(stageList);
                    currentStageIndex = 0;
                }

                postOnMain(() -> {
                    progressImage.setVisibility(View.GONE);
                    layoutStageNav.setVisibility(View.VISIBLE);
                    btnReplay.setVisibility(View.VISIBLE);
                    btnNewScan.setVisibility(View.VISIBLE);

                    // Show download buttons only when processing is complete and
                    // a compressed output was produced
                    if (compressedReady && !TextUtils.isEmpty(imageId)) {
                        processingComplete = true;
                        setDownloadButtonsVisible(true);
                        setDownloadButtonsEnabled(true);
                    }

                    startSlideshow();
                });

            } catch (Exception e) {
                if (!destroyed.get()) {
                    postOnMain(() -> {
                        setLoadingMetadata(false);
                        showFatalError(e.getMessage() != null ? e.getMessage()
                                : getString(R.string.error_generic_upload));
                    });
                }
            }
        });
    }

    // ---- Slideshow (4-second auto-advance, pauses on manual interaction) ----

    private void startSlideshow() {
        stopSlideshowTimer();
        if (stages.isEmpty()) return;
        currentStageIndex = 0;
        autoPlayActive = true;
        renderStageAt(currentStageIndex);
        if (stages.size() > 1) {
            mainHandler.postDelayed(slideshowRunnable, DISPLAY_INTERVAL_MS);
        } else {
            autoPlayActive = false;
        }
    }

    private void advanceSlideshow() {
        if (destroyed.get() || !autoPlayActive) return;
        if (currentStageIndex + 1 >= stages.size()) {
            autoPlayActive = false;
            return;
        }
        currentStageIndex++;
        renderStageAt(currentStageIndex);
        if (currentStageIndex + 1 < stages.size()) {
            mainHandler.postDelayed(slideshowRunnable, DISPLAY_INTERVAL_MS);
        } else {
            autoPlayActive = false;
        }
    }

    private void showManualStage(int targetIndex) {
        if (stages.isEmpty()) return;
        if (targetIndex < 0 || targetIndex >= stages.size()) return;
        stopSlideshowTimer();
        currentStageIndex = targetIndex;
        renderStageAt(currentStageIndex);
    }

    private void stopSlideshowTimer() {
        autoPlayActive = false;
        mainHandler.removeCallbacks(slideshowRunnable);
    }

    private void renderStageAt(int index) {
        if (destroyed.get() || index < 0 || index >= stages.size()) return;
        Stage stage = stages.get(index);
        int total = stages.size();

        tvStageCounter.setText(getString(R.string.stage_counter_format, index + 1, total));
        tvStageName.setText(stage.label);

        if (stage.bitmap != null) {
            tvImageError.setVisibility(View.GONE);
            crossfadeTo(stage.bitmap);
        } else {
            ivProcessedImage.setImageBitmap(null);
            tvImageError.setText(String.format("%s: %s\n%s",
                    stage.label,
                    getString(R.string.value_unknown),
                    getString(R.string.stage_load_retry)));
            tvImageError.setVisibility(View.VISIBLE);
        }

        if (btnPrevStage != null) {
            btnPrevStage.setEnabled(index > 0);
            btnPrevStage.setAlpha(index > 0 ? 1f : 0.45f);
        }
        if (btnNextStage != null) {
            btnNextStage.setEnabled(index < total - 1);
            btnNextStage.setAlpha(index < total - 1 ? 1f : 0.45f);
        }
    }

    private void retryCurrentStage() {
        if (stages.isEmpty()) return;
        stopSlideshowTimer();
        int idx = Math.max(0, Math.min(stages.size() - 1, currentStageIndex));
        Stage stage = stages.get(idx);
        progressImage.setVisibility(View.VISIBLE);
        tvImageError.setVisibility(View.GONE);
        executor.execute(() -> {
            Bitmap bmp = fetchImageBitmap(stage.url);
            if (destroyed.get()) return;
            stage.bitmap = bmp;
            postOnMain(() -> {
                progressImage.setVisibility(View.GONE);
                if (bmp != null) {
                    crossfadeTo(bmp);
                    if (stage.label.equals(getString(R.string.stage_compressed))) {
                        processingComplete = true;
                        setDownloadButtonsVisible(true);
                        setDownloadButtonsEnabled(true);
                    }
                } else {
                    tvImageError.setText(String.format("%s: %s\n%s",
                            stage.label,
                            getString(R.string.value_unknown),
                            getString(R.string.stage_load_retry)));
                    tvImageError.setVisibility(View.VISIBLE);
                }
            });
        });
    }

    // ---- Crossfade ----

    private void crossfadeTo(Bitmap bitmap) {
        ObjectAnimator fadeOut = ObjectAnimator.ofFloat(ivProcessedImage, "alpha", 1f, 0f);
        fadeOut.setDuration(FADE_DURATION_MS);
        fadeOut.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (destroyed.get()) return;
                ivProcessedImage.setImageBitmap(bitmap);
                ObjectAnimator fadeIn = ObjectAnimator.ofFloat(ivProcessedImage, "alpha", 0f, 1f);
                fadeIn.setDuration(FADE_DURATION_MS);
                fadeIn.start();
            }
        });
        fadeOut.start();
    }

    // ======================================================================
    // Download orchestration
    // ======================================================================

    /**
     * Step 1 – validate pre-conditions and launch the system document-save picker.
     * The SAF callback ({@link #saveImageLauncher} / {@link #savePdfLauncher}) carries on once
     * the user selects a destination.
     */
    private void initiateDownload(DownloadType type) {
        if (!processingComplete || TextUtils.isEmpty(imageId)) {
            showToast(getString(R.string.download_error_processing_incomplete));
            return;
        }

        // Prevent double-tap while another download is already in-flight
        if (pendingDownloadType != null) return;

        pendingDownloadType = type;
        setDownloadButtonsEnabled(false);

        String suggestedFilename;
        if (type == DownloadType.IMAGE) {
            suggestedFilename = "SnapNote_" + imageId + ".jpg";
            saveImageLauncher.launch(suggestedFilename);
        } else {
            suggestedFilename = "SnapNote_" + imageId + ".pdf";
            savePdfLauncher.launch(suggestedFilename);
        }
    }

    /**
     * Step 2 – the user has chosen a destination URI; now download from the backend
     * and stream directly into the destination without buffering the full response body.
     */
    private void performDownload(DownloadType type, Uri destinationUri) {
        // Show "Saving…" on the appropriate button immediately
        postOnMain(() -> {
            if (type == DownloadType.IMAGE) {
                btnDownloadImage.setText(getString(R.string.download_saving));
            } else {
                btnDownloadPdf.setText(getString(R.string.download_saving));
            }
        });

        executor.execute(() -> {
            String downloadUrl;
            if (type == DownloadType.IMAGE) {
                downloadUrl = ApiConfig.getBaseUrl() +
                        String.format(ApiConfig.DOWNLOAD_IMAGE_PATH, imageId);
            } else {
                downloadUrl = ApiConfig.getBaseUrl() +
                        String.format(ApiConfig.DOWNLOAD_PDF_PATH, imageId);
            }

            Log.d(TAG, "Starting download [" + type + "] → " + downloadUrl);

            Request request = new Request.Builder().url(downloadUrl).get().build();

            try (Response response = SnapNoteClient.get().newCall(request).execute()) {

                if (!response.isSuccessful()) {
                    final int code = response.code();
                    Log.w(TAG, "Download HTTP error: " + code);
                    // Attempt to delete an empty document we may have created
                    tryDeleteUri(destinationUri);
                    postOnMain(() -> {
                        resetDownloadButton(type);
                        setDownloadButtonsEnabled(true);
                        pendingDownloadType = null;
                        showToast(getString(R.string.download_error_server, code));
                    });
                    return;
                }

                ResponseBody body = response.body();
                if (body == null) {
                    tryDeleteUri(destinationUri);
                    postOnMain(() -> {
                        resetDownloadButton(type);
                        setDownloadButtonsEnabled(true);
                        pendingDownloadType = null;
                        showToast(getString(R.string.download_error_network));
                    });
                    return;
                }

                // Stream response body → ContentResolver OutputStream
                boolean writeSuccess = false;
                try (InputStream in = body.byteStream();
                     OutputStream out = getContentResolver().openOutputStream(destinationUri)) {

                    if (out == null) {
                        throw new IOException("ContentResolver returned null OutputStream for " + destinationUri);
                    }

                    byte[] buf = new byte[16384];
                    int read;
                    while ((read = in.read(buf)) != -1) {
                        if (destroyed.get()) return; // Activity dying — abort silently
                        out.write(buf, 0, read);
                    }
                    out.flush();
                    writeSuccess = true;
                    Log.d(TAG, "Download [" + type + "] complete → " + destinationUri);

                } catch (IOException e) {
                    Log.e(TAG, "Write failed for " + type, e);
                    if (!writeSuccess) {
                        tryDeleteUri(destinationUri);
                    }
                    postOnMain(() -> {
                        resetDownloadButton(type);
                        setDownloadButtonsEnabled(true);
                        pendingDownloadType = null;
                        showToast(getString(R.string.download_error_write));
                    });
                    return;
                }

                // Success
                final String successMsg = (type == DownloadType.IMAGE)
                        ? getString(R.string.download_image_success)
                        : getString(R.string.download_pdf_success);

                postOnMain(() -> {
                    resetDownloadButton(type);
                    setDownloadButtonsEnabled(true);
                    pendingDownloadType = null;
                    showToast(successMsg);
                });

            } catch (IOException e) {
                Log.e(TAG, "Network error during download [" + type + "]", e);
                tryDeleteUri(destinationUri);
                postOnMain(() -> {
                    resetDownloadButton(type);
                    setDownloadButtonsEnabled(true);
                    pendingDownloadType = null;
                    showToast(getString(R.string.download_error_network));
                });
            }
        });
    }

    /**
     * Best-effort deletion of a content URI that may have been created by the SAF picker
     * but was left empty due to a download failure.
     */
    private void tryDeleteUri(Uri uri) {
        try {
            getContentResolver().delete(uri, null, null);
        } catch (Exception ignored) {
            // Not all providers support deletion; swallow silently
        }
    }

    // ---- Network helpers ----

    private MetadataResponse fetchMetadata() throws IOException {
        String url = ApiConfig.getBaseUrl() + String.format(ApiConfig.METADATA_PATH, imageId);
        Request request = new Request.Builder().url(url).get().build();
        try (Response response = SnapNoteClient.get().newCall(request).execute()) {
            String body = response.body() != null ? response.body().string() : "";
            if (!response.isSuccessful()) {
                throw new IOException("Metadata request failed (" + response.code() + ").");
            }
            MetadataResponse meta = new Gson().fromJson(body, MetadataResponse.class);
            if (meta == null) throw new IOException("Empty metadata response.");
            return meta;
        }
    }

    /**
     * Fetch a single image variant from the backend.
     * Returns null (not throws) when the response is 404 (optional variant missing).
     */
    private Bitmap fetchImageBitmap(String url) {
        try {
            Request request = new Request.Builder().url(url).get().build();
            try (Response response = SnapNoteClient.get().newCall(request).execute()) {
                if (response.code() == 404) return null;
                if (!response.isSuccessful()) return null;
                if (response.body() == null) return null;
                try (InputStream is = response.body().byteStream()) {
                    return BitmapFactory.decodeStream(is);
                }
            }
        } catch (Exception e) {
            return null;
        }
    }

    // ---- Stage list construction ----

    private List<Stage> buildStageList(MetadataResponse meta) {
        List<Stage> list = new ArrayList<>();
        String base = ApiConfig.getBaseUrl();

        String originalUrl = firstNonEmpty(
                providedOriginalUrl,
                meta.outputs != null ? meta.outputs.original : null,
                String.format(ApiConfig.ORIGINAL_PATH, imageId));
        list.add(new Stage(
                getString(R.string.stage_original),
                ApiConfig.resolveUrl(base, originalUrl)));

        String rectifiedUrl = firstNonEmpty(
                providedRectifiedUrl,
                meta.outputs != null ? meta.outputs.rectified : null,
                String.format(ApiConfig.RECTIFIED_PATH, imageId));
        list.add(new Stage(
                getString(R.string.stage_rectified),
                ApiConfig.resolveUrl(base, rectifiedUrl)));

        String enhancedUrl = firstNonEmpty(
                providedEnhancedUrl,
                meta.outputs != null ? meta.outputs.enhanced : null,
                String.format(ApiConfig.ENHANCED_PATH, imageId));
        list.add(new Stage(
                getString(R.string.stage_enhanced),
                ApiConfig.resolveUrl(base, enhancedUrl)));

        String segmentedUrl = firstNonEmpty(
                providedSegmentedUrl,
                meta.outputs != null ? meta.outputs.segmented : null,
                null);
        boolean segmentedAvailable = !TextUtils.isEmpty(segmentedUrl) || uploadReportedSegmented;
        if (meta.outputs != null && meta.outputs.segmented == null && TextUtils.isEmpty(providedSegmentedUrl)) {
            segmentedAvailable = false;
        }
        if (segmentedAvailable) {
            String resolvedSeg = !TextUtils.isEmpty(segmentedUrl)
                    ? segmentedUrl
                    : String.format(ApiConfig.SEGMENTED_PATH, imageId);
            list.add(new Stage(
                    getString(R.string.stage_segmented),
                    ApiConfig.resolveUrl(base, resolvedSeg)));
        }

        String compressedUrl = firstNonEmpty(
                providedCompressedUrl,
                meta.outputs != null ? meta.outputs.compressed : null,
                String.format(ApiConfig.COMPRESSED_PATH, imageId));
        list.add(new Stage(
                getString(R.string.stage_compressed),
                ApiConfig.resolveUrl(base, compressedUrl)));

        return list;
    }

    private static String firstNonEmpty(String a, String b, String fallback) {
        if (!TextUtils.isEmpty(a)) return a;
        if (!TextUtils.isEmpty(b)) return b;
        return fallback;
    }

    // ---- UI population ----

    private void populateDetailsCard(MetadataResponse meta) {
        String fname = originalFilename;
        if (meta.original != null && !TextUtils.isEmpty(meta.original.originalFilename)) {
            fname = meta.original.originalFilename;
        }
        if (meta.warnings == null || meta.warnings.isEmpty()) {
            meta.warnings = providedWarnings;
        }
        tvOriginalFilename.setText(TextUtils.isEmpty(fname)
                ? getString(R.string.value_unknown) : fname);

        String status = meta.processingStatus;
        if (TextUtils.isEmpty(status)) status = meta.status;
        if (TextUtils.isEmpty(status)) status = processingStatus;
        tvProcessingStatus.setText(TextUtils.isEmpty(status)
                ? getString(R.string.value_unknown) : status);

        if (meta.warnings != null && !meta.warnings.isEmpty()) {
            tvWarnings.setText(TextUtils.join("\n", meta.warnings));
        } else {
            tvWarnings.setText(getString(R.string.value_none));
        }

        cardDetails.setVisibility(View.VISIBLE);
    }

    // ---- Error states ----

    private void showFatalError(String message) {
        progressImage.setVisibility(View.GONE);
        setLoadingMetadata(false);
        tvErrorText.setText(message);
        cardError.setVisibility(View.VISIBLE);
        btnNewScan.setVisibility(View.VISIBLE);
    }

    private void setLoadingMetadata(boolean loading) {
        layoutLoadingMetadata.setVisibility(loading ? View.VISIBLE : View.GONE);
    }

    // ---- Download button helpers ----

    private void setDownloadButtonsVisible(boolean visible) {
        layoutDownloadButtons.setVisibility(visible ? View.VISIBLE : View.GONE);
    }

    private void setDownloadButtonsEnabled(boolean enabled) {
        btnDownloadImage.setEnabled(enabled);
        btnDownloadPdf.setEnabled(enabled);
        btnDownloadImage.setAlpha(enabled ? 1f : 0.55f);
        btnDownloadPdf.setAlpha(enabled ? 1f : 0.55f);
    }

    /** Restore the button label after a completed or failed download. */
    private void resetDownloadButton(DownloadType type) {
        if (type == DownloadType.IMAGE) {
            btnDownloadImage.setText(getString(R.string.action_download_image));
        } else {
            btnDownloadPdf.setText(getString(R.string.action_download_pdf));
        }
    }

    // ---- Utility ----

    private void showToast(String message) {
        if (!destroyed.get()) {
            Toast.makeText(this, message, Toast.LENGTH_LONG).show();
        }
    }

    private void postOnMain(Runnable r) {
        if (!destroyed.get()) mainHandler.post(r);
    }
}
