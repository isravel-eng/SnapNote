package com.snapnote.app;


import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.graphics.LinearGradient;
import android.graphics.Shader;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.text.TextUtils;
import android.view.View;
import android.webkit.MimeTypeMap;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.FileProvider;

import com.google.gson.Gson;
import com.snapnote.app.data.CollectionStore;
import com.snapnote.app.network.ApiConfig;
import com.snapnote.app.network.SnapNoteClient;
import com.snapnote.app.network.UploadResponse;
import com.snapnote.app.util.CollectionStateHelper;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import okhttp3.MediaType;
import okhttp3.MultipartBody;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

public class MainActivity extends AppCompatActivity {

    // ---- Intent extra keys ----
    public static final String EXTRA_IMAGE_ID             = "extra_image_id";
    public static final String EXTRA_ORIGINAL_FILENAME    = "extra_original_filename";
    public static final String EXTRA_PROCESSING_STATUS    = "extra_processing_status";
    public static final String EXTRA_HAS_SEGMENTED        = "extra_has_segmented";

    // ---- UI ----
    private TextView    tvBrandTitle;
    private Button      btnCamera;
    private Button      btnUpload;
    private Button      btnResumeCollection;
    private FrameLayout layoutLoading;
    private View        layoutError;
    private TextView    tvErrorMessage;

    // ---- State ----
    private CollectionStore       collectionStore;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler         mainHandler = new Handler(Looper.getMainLooper());
    private Uri                   pendingCameraUri;  // FileProvider URI for in-flight capture

    // ---- Activity Result launchers ----

    private final ActivityResultLauncher<Uri> cameraLauncher =
            registerForActivityResult(new ActivityResultContracts.TakePicture(), captured -> {
                if (Boolean.TRUE.equals(captured) && pendingCameraUri != null) {
                    handleImageUri(pendingCameraUri, true);
                } else {
                    // Cancelled or failed
                    pendingCameraUri = null;
                }
            });

    private final ActivityResultLauncher<String[]> pickerLauncher =
            registerForActivityResult(new ActivityResultContracts.OpenDocument(), uri -> {
                if (uri != null) {
                    // Persist permission safely (some providers do not support persistable grants)
                    try {
                        getContentResolver().takePersistableUriPermission(
                                uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    } catch (SecurityException ignored) {
                        // Still readable for current upload.
                    }
                    handleImageUri(uri, false);
                }
                // null == user cancelled; nothing to do
            });

    // ---- Lifecycle ----

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        collectionStore = new CollectionStore(this);

        bindViews();
        applyBrandGradient();

        btnCamera.setOnClickListener(v -> openUnifiedCollection(CollectionActivity.MODE_CAMERA));
        btnUpload.setOnClickListener(v -> openUnifiedCollection(CollectionActivity.MODE_UPLOAD));
        btnResumeCollection.setOnClickListener(v -> resumeActiveCollection());

        // Retry button inside the error banner
        Button btnRetry = findViewById(R.id.btnRetry);
        if (btnRetry != null) {
            btnRetry.setOnClickListener(v -> hideError());
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        updateResumeCollectionButton();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        executor.shutdownNow();
    }

    // ---- View binding ----

    private void bindViews() {
        tvBrandTitle        = findViewById(R.id.tvBrandTitle);
        btnCamera           = findViewById(R.id.btnCamera);
        btnUpload           = findViewById(R.id.btnUpload);
        btnResumeCollection = findViewById(R.id.btnResumeCollection);
        layoutLoading       = findViewById(R.id.layoutLoading);
        layoutError         = findViewById(R.id.layoutError);
        tvErrorMessage      = findViewById(R.id.tvErrorMessage);
    }

    private void openUnifiedCollection(String launchMode) {
        hideError();
        Intent intent = new Intent(this, CollectionActivity.class);
        if (!TextUtils.isEmpty(launchMode)) {
            intent.putExtra(CollectionActivity.EXTRA_LAUNCH_MODE, launchMode);
        }
        startActivity(intent);
    }

    private void resumeActiveCollection() {
        String id = collectionStore.getActiveCollectionId();
        if (TextUtils.isEmpty(id)) {
            openUnifiedCollection(null);
            return;
        }
        String lastStatus = collectionStore.getLastKnownStatus();
        Class<?> target = (CollectionStateHelper.isProcessingStatus(lastStatus)
                || CollectionStateHelper.isTerminalStatus(lastStatus))
                ? CollectionResultsActivity.class
                : ReviewActivity.class;
        Intent intent = new Intent(this, target);
        intent.putExtra(CollectionActivity.EXTRA_COLLECTION_ID, id);
        startActivity(intent);
    }

    private void updateResumeCollectionButton() {
        if (btnResumeCollection == null || collectionStore == null) return;
        String id = collectionStore.getActiveCollectionId();
        if (!TextUtils.isEmpty(id)) {
            String name = collectionStore.getActiveCollectionName();
            String label = !TextUtils.isEmpty(name) ? name : id;
            btnResumeCollection.setText(getString(R.string.collection_resume_hint, label));
            btnResumeCollection.setVisibility(View.VISIBLE);
        } else {
            btnResumeCollection.setVisibility(View.GONE);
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

    // ---- Camera ----

    private void launchCamera() {
        hideError();
        try {
            File capturesDir = new File(getCacheDir(), "camera_captures");
            if (!capturesDir.exists() && !capturesDir.mkdirs()) {
                showError(getString(R.string.error_prepare_camera_file));
                return;
            }
            File imageFile = new File(capturesDir, "capture_" + System.currentTimeMillis() + ".jpg");
            Uri uri = FileProvider.getUriForFile(
                    this,
                    getPackageName() + ".fileprovider",
                    imageFile
            );
            pendingCameraUri = uri;
            cameraLauncher.launch(uri);
        } catch (Exception e) {
            showError(getString(R.string.error_prepare_camera_file));
        }
    }

    // ---- Document picker ----

    private void launchPicker() {
        hideError();
        pickerLauncher.launch(new String[]{"image/*"});
    }

    // ---- Image handling ----

    private void handleImageUri(Uri uri, boolean isCamera) {
        hideError();
        setInputEnabled(false);
        showLoading(true);

        executor.execute(() -> {
            try {
                // 1. Copy content to a local cache file so we have a readable File/byte[]
                File cachedFile = copyUriToCache(this, uri, isCamera);

                // 2. Size check (10 MB limit)
                if (cachedFile.length() > ApiConfig.MAX_UPLOAD_BYTES) {
                    throw new UploadException(
                            "Image exceeds the 10 MB backend limit (" +
                            cachedFile.length() / (1024 * 1024) + " MB).");
                }

                // 3. Determine MIME type for the multipart part
                String mimeType = resolveMimeType(this, uri, isCamera);
                String filename  = resolveFilename(this, uri, isCamera);

                // 4. Upload
                UploadResponse response = uploadImage(cachedFile, filename, mimeType);

                if (!response.success || TextUtils.isEmpty(response.imageId)) {
                    throw new UploadException("Backend reported failure. Please retry.");
                }

                boolean hasSegmented = response.outputs != null &&
                                       !TextUtils.isEmpty(response.outputs.segmented);
                String originalFilename = (response.original != null &&
                                           !TextUtils.isEmpty(response.original.originalFilename))
                        ? response.original.originalFilename : filename;

                // 5. Navigate to ProcessingActivity
                Intent intent = new Intent(this, ProcessingActivity.class);
                intent.putExtra(EXTRA_IMAGE_ID, response.imageId);
                intent.putExtra(EXTRA_ORIGINAL_FILENAME, originalFilename);
                intent.putExtra(EXTRA_PROCESSING_STATUS, response.processingStatus);
                intent.putExtra(EXTRA_HAS_SEGMENTED, hasSegmented);

                mainHandler.post(() -> {
                    showLoading(false);
                    setInputEnabled(true);
                    startActivity(intent);
                });

            } catch (UploadException e) {
                mainHandler.post(() -> {
                    showLoading(false);
                    setInputEnabled(true);
                    showError(e.getMessage());
                });
            } catch (Exception e) {
                mainHandler.post(() -> {
                    showLoading(false);
                    setInputEnabled(true);
                    showError(getString(R.string.error_generic_upload) + " (" + e.getMessage() + ")");
                });
            }
        });
    }

    // ---- File copy ----

    private static File copyUriToCache(Context ctx, Uri uri, boolean isCamera) throws IOException {
        File uploadsDir = new File(ctx.getCacheDir(), "uploads");
        if (!uploadsDir.exists() && !uploadsDir.mkdirs()) {
            throw new IOException("Could not create uploads cache directory.");
        }

        // For camera, the file is already in cache; we just validate it is readable.
        if (isCamera && "file".equals(uri.getScheme())) {
            String path = uri.getPath();
            if (path != null) {
                File existing = new File(path);
                if (existing.exists() && existing.canRead()) return existing;
            }
        }

        // For content:// URIs (gallery / document picker / camera FileProvider)
        String ext = ".jpg";
        String mime = ctx.getContentResolver().getType(uri);
        if (mime != null) {
            String ext2 = MimeTypeMap.getSingleton().getExtensionFromMimeType(mime);
            if (ext2 != null) ext = "." + ext2;
        }

        File dest = new File(uploadsDir, "upload_" + System.currentTimeMillis() + ext);
        try (InputStream in = ctx.getContentResolver().openInputStream(uri);
             FileOutputStream out = new FileOutputStream(dest)) {
            if (in == null) throw new IOException("Cannot open input stream for URI: " + uri);
            byte[] buf = new byte[8192];
            int read;
            while ((read = in.read(buf)) != -1) {
                out.write(buf, 0, read);
            }
        }
        return dest;
    }

    // ---- MIME / filename helpers ----

    private static String resolveMimeType(Context ctx, Uri uri, boolean isCamera) {
        if (isCamera) return "image/jpeg";
        String mime = ctx.getContentResolver().getType(uri);
        return (mime != null) ? mime : "image/*";
    }

    private static String resolveFilename(Context ctx, Uri uri, boolean isCamera) {
        if (isCamera) return "capture_" + System.currentTimeMillis() + ".jpg";
        // Try OpenableColumns
        try (Cursor cursor = ctx.getContentResolver().query(
                uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) {
                String name = cursor.getString(0);
                if (!TextUtils.isEmpty(name)) return name;
            }
        } catch (Exception ignored) {}
        // Fallback: last path segment
        String segment = uri.getLastPathSegment();
        return (segment != null) ? segment : "image_" + System.currentTimeMillis();
    }

    // ---- Network ----

    private UploadResponse uploadImage(File file, String filename, String mimeType)
            throws IOException, UploadException {

        MediaType mt = MediaType.parse(mimeType);
        if (mt == null) mt = MediaType.parse("image/*");

        RequestBody fileBody = RequestBody.create(file, mt);

        RequestBody body = new MultipartBody.Builder()
                .setType(MultipartBody.FORM)
                .addFormDataPart("file", filename, fileBody)
                .addFormDataPart("enable_segmentation", "true")
                .addFormDataPart("output_format", "JPEG")
                .addFormDataPart("compression_quality", "90")
                .build();

        Request request = new Request.Builder()
                .url(ApiConfig.getBaseUrl() + ApiConfig.UPLOAD_PATH)
                .post(body)
                .build();

        try (Response response = SnapNoteClient.get().newCall(request).execute()) {
            String bodyStr = response.body() != null ? response.body().string() : "";

            if (!response.isSuccessful()) {
                // Try to extract backend error message
                String errMsg = extractBackendError(bodyStr);
                throw new UploadException(
                        "Server error " + response.code() +
                        (TextUtils.isEmpty(errMsg) ? "" : ": " + errMsg));
            }

            try {
                UploadResponse parsed = new Gson().fromJson(bodyStr, UploadResponse.class);
                if (parsed == null) throw new UploadException("Empty response from server.");
                return parsed;
            } catch (Exception e) {
                throw new UploadException("Could not parse server response.");
            }
        }
    }

    private String extractBackendError(String json) {
        // Simple extraction — avoids a full parse when the response is a known error envelope
        if (json == null || json.isEmpty()) return "";
        try {
            // Backend returns {"success":false,"error":{"message":"..."}}
            int idx = json.indexOf("\"message\"");
            if (idx < 0) return "";
            int colon = json.indexOf(':', idx);
            if (colon < 0) return "";
            int q1 = json.indexOf('"', colon + 1);
            if (q1 < 0) return "";
            int q2 = json.indexOf('"', q1 + 1);
            if (q2 < 0) return "";
            return json.substring(q1 + 1, q2);
        } catch (Exception e) {
            return "";
        }
    }

    // ---- UI helpers ----

    private void showLoading(boolean show) {
        layoutLoading.setVisibility(show ? View.VISIBLE : View.GONE);
    }

    private void setInputEnabled(boolean enabled) {
        btnCamera.setEnabled(enabled);
        btnUpload.setEnabled(enabled);
        btnCamera.setAlpha(enabled ? 1f : 0.5f);
        btnUpload.setAlpha(enabled ? 1f : 0.5f);
    }

    private void showError(String message) {
        tvErrorMessage.setText(message);
        layoutError.setVisibility(View.VISIBLE);
    }

    private void hideError() {
        layoutError.setVisibility(View.GONE);
    }

    // ---- Custom exception ----

    private static class UploadException extends Exception {
        UploadException(String message) { super(message); }
    }
}
