package com.snapnote.app.network;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.List;

import okhttp3.Call;
import okhttp3.MediaType;
import okhttp3.MultipartBody;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import okhttp3.ResponseBody;
import okio.BufferedSink;
import okio.Okio;
import okio.Source;

/**
 * OkHttp + Gson implementation of {@link SnapNoteApi}, reusing the existing
 * {@link SnapNoteClient#get()} singleton.
 */
public class OkHttpSnapNoteApi implements SnapNoteApi {

    private static final MediaType JSON_MEDIA_TYPE = MediaType.parse("application/json; charset=utf-8");
    private static final int STREAM_BUFFER_SIZE = 16 * 1024;

    private final OkHttpClient client;
    private final Gson         gson;
    private final String       fixedBaseUrl; // null => dynamically read ApiConfig.getBaseUrl()

    public OkHttpSnapNoteApi() {
        this(SnapNoteClient.get(), null);
    }

    public OkHttpSnapNoteApi(OkHttpClient client, String baseUrl) {
        this.client       = client != null ? client : SnapNoteClient.get();
        this.fixedBaseUrl = (baseUrl != null && !baseUrl.trim().isEmpty())
                ? ApiConfig.ensureTrailingSlash(baseUrl)
                : null;
        this.gson = createGson();
    }

    public static Gson createGson() {
        return new GsonBuilder()
                .registerTypeAdapter(CornerPoint.class, new CornerPointTypeAdapter())
                .create();
    }

    public Gson getGson() {
        return gson;
    }

    private String baseUrl() {
        return fixedBaseUrl != null ? fixedBaseUrl : ApiConfig.getBaseUrl();
    }

    private String urlFor(String relativePath) {
        return ApiConfig.resolveUrl(baseUrl(), relativePath);
    }

    @Override
    public CollectionResponse createCollection(String name) throws IOException {
        String payload = gson.toJson(new CollectionRequests.CreateCollectionRequest(name));
        Request request = new Request.Builder()
                .url(urlFor(ApiConfig.COLLECTIONS_PATH))
                .post(RequestBody.create(payload, JSON_MEDIA_TYPE))
                .build();
        CollectionResponse resp = executeJson(request, CollectionResponse.class);
        return resp != null ? resp.normalized() : null;
    }

    @Override
    public CollectionUploadResponse uploadCollectionImages(
            String collectionId,
            List<UploadSource> sources) throws IOException {
        if (sources == null || sources.isEmpty()) {
            throw new IllegalArgumentException("At least one image source is required.");
        }
        if (sources.size() > ApiConfig.MAX_UPLOAD_CHUNK) {
            throw new IllegalArgumentException(
                    "Chunk exceeds backend limit of " + ApiConfig.MAX_UPLOAD_CHUNK + " images.");
        }

        MultipartBody.Builder bodyBuilder = new MultipartBody.Builder().setType(MultipartBody.FORM);
        for (UploadSource src : sources) {
            MediaType mt = MediaType.parse(
                    src.getMimeType() != null && !src.getMimeType().isEmpty()
                            ? src.getMimeType()
                            : "application/octet-stream");
            RequestBody fileBody = streamingRequestBody(src, mt);
            bodyBuilder.addFormDataPart("files", src.getFilename(), fileBody);
            if (src.getClientUploadId() != null && !src.getClientUploadId().isEmpty()) {
                bodyBuilder.addFormDataPart("client_upload_ids", src.getClientUploadId());
            }
        }

        String path = String.format(ApiConfig.COLLECTION_IMAGES_PATH, collectionId);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .post(bodyBuilder.build())
                .build();

        return executeJson(request, CollectionUploadResponse.class);
    }

    @Override
    public CollectionResponse getCollection(String collectionId) throws IOException {
        String path = String.format(ApiConfig.COLLECTION_PATH, collectionId);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .get()
                .build();
        CollectionResponse resp = executeJson(request, CollectionResponse.class);
        return resp != null ? resp.normalized() : null;
    }

    @Override
    public CollectionProgressResponse getCollectionProgress(String collectionId) throws IOException {
        String path = String.format(ApiConfig.COLLECTION_PROGRESS_PATH, collectionId);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .get()
                .build();
        return executeJson(request, CollectionProgressResponse.class);
    }

    @Override
    public CollectionImageDetailResponse getCollectionImage(String collectionId, String imageId)
            throws IOException {
        String path = String.format(ApiConfig.COLLECTION_IMAGE_PATH, collectionId, imageId);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .get()
                .build();
        return executeJson(request, CollectionImageDetailResponse.class);
    }

    @Override
    public void downloadOriginalImage(String collectionId, String imageId, OutputStream dest)
            throws IOException {
        String path = String.format(ApiConfig.COLLECTION_IMAGE_ORIGINAL, collectionId, imageId);
        downloadUrl(path, dest);
    }

    @Override
    public void downloadReviewImage(String collectionId, String imageId, OutputStream dest)
            throws IOException {
        String path = String.format(ApiConfig.COLLECTION_IMAGE_REVIEW, collectionId, imageId);
        downloadUrl(path, dest);
    }

    @Override
    public Call createPreviewCall(
            String collectionId,
            String imageId,
            CollectionRequests.PreviewRequest req) {
        String path = String.format(ApiConfig.COLLECTION_IMAGE_PREVIEW, collectionId, imageId);
        String payload = gson.toJson(req);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .post(RequestBody.create(payload, JSON_MEDIA_TYPE))
                .build();
        return client.newCall(request);
    }

    @Override
    public void executePreview(Call call, OutputStream dest) throws IOException {
        try (Response response = call.execute()) {
            if (!response.isSuccessful()) {
                throw parseError(response);
            }
            ResponseBody body = response.body();
            if (body == null) {
                throw new IOException("Empty preview response body.");
            }
            streamBody(body, dest);
        }
    }

    @Override
    public CollectionImageDetailResponse approveImage(
            String collectionId,
            String imageId,
            CollectionRequests.ApprovalRequest req) throws IOException {
        String path = String.format(ApiConfig.COLLECTION_IMAGE_APPROVAL, collectionId, imageId);
        String payload = gson.toJson(req);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .put(RequestBody.create(payload, JSON_MEDIA_TYPE))
                .build();
        return executeJson(request, CollectionImageDetailResponse.class);
    }

    @Override
    public CollectionImageDetailResponse rejectImage(String collectionId, String imageId)
            throws IOException {
        String path = String.format(ApiConfig.COLLECTION_IMAGE_PATH, collectionId, imageId);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .delete()
                .build();
        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw parseError(response);
            }
            if (response.code() == 204 || response.body() == null) {
                return new CollectionImageDetailResponse();
            }
            String bodyStr = response.body().string();
            if (bodyStr.trim().isEmpty()) {
                return new CollectionImageDetailResponse();
            }
            return gson.fromJson(bodyStr, CollectionImageDetailResponse.class);
        }
    }

    @Override
    public CollectionResponse finalizeCollection(
            String collectionId,
            CollectionRequests.FinalizeRequest req) throws IOException {
        String path = String.format(ApiConfig.COLLECTION_FINALIZE_PATH, collectionId);
        String payload = gson.toJson(req);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .post(RequestBody.create(payload, JSON_MEDIA_TYPE))
                .build();
        CollectionResponse resp = executeJson(request, CollectionResponse.class);
        return resp != null ? resp.normalized() : null;
    }

    @Override
    public ProcessStartResponse startProcessing(String collectionId) throws IOException {
        String path = String.format(ApiConfig.COLLECTION_PROCESS_PATH, collectionId);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .post(RequestBody.create("", JSON_MEDIA_TYPE))
                .build();
        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw parseError(response);
            }
            String bodyStr = response.body() != null ? response.body().string() : "";
            ProcessStartResponse parsed = bodyStr.trim().isEmpty()
                    ? new ProcessStartResponse()
                    : gson.fromJson(bodyStr, ProcessStartResponse.class);
            if (parsed == null) {
                parsed = new ProcessStartResponse();
            }
            if (response.code() == 202 && parsed.accepted == null) {
                parsed.accepted = true;
            }
            return parsed;
        }
    }

    @Override
    public DownloadResult downloadPptx(
            String collectionId,
            String fallbackFilename,
            OutputStream dest) throws IOException {
        String path = String.format(ApiConfig.COLLECTION_DOWNLOAD_PPTX, collectionId);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .get()
                .build();
        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw parseError(response);
            }
            ResponseBody body = response.body();
            if (body == null) {
                throw new IOException("Empty PPTX response body.");
            }
            String contentDisposition = response.header("Content-Disposition");
            String filename = ApiConfig.extractFilenameFromContentDisposition(
                    contentDisposition, fallbackFilename);
            String contentType = response.header("Content-Type");
            if (contentType == null || contentType.trim().isEmpty()) {
                contentType = ApiConfig.MIME_PPTX;
            }
            String partialHeader = response.header(ApiConfig.HEADER_EXPORT_PARTIAL);
            boolean partial = "true".equalsIgnoreCase(partialHeader)
                    || "1".equals(partialHeader)
                    || "yes".equalsIgnoreCase(partialHeader);
            int excludedCount = 0;
            String excludedHeader = response.header(ApiConfig.HEADER_EXPORT_EXCLUDED);
            if (excludedHeader != null && !excludedHeader.trim().isEmpty()) {
                try {
                    excludedCount = Integer.parseInt(excludedHeader.trim());
                } catch (NumberFormatException ignored) {
                    // Header may list IDs comma-separated instead of an integer count.
                    String[] parts = excludedHeader.split(",");
                    int count = 0;
                    for (String p : parts) {
                        if (!p.trim().isEmpty()) count++;
                    }
                    excludedCount = count;
                }
            }
            long written = streamBody(body, dest);
            return new DownloadResult(filename, contentType, partial, excludedCount, written);
        }
    }

    @Override
    public void deleteCollection(String collectionId) throws IOException {
        String path = String.format(ApiConfig.COLLECTION_PATH, collectionId);
        Request request = new Request.Builder()
                .url(urlFor(path))
                .delete()
                .build();
        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw parseError(response);
            }
        }
    }

    @Override
    public void downloadUrl(String pathOrUrl, OutputStream dest) throws IOException {
        String resolved = ApiConfig.resolveUrl(baseUrl(), pathOrUrl);
        if (resolved == null) {
            throw new IOException("Image URL is unavailable.");
        }
        Request request = new Request.Builder().url(resolved).get().build();
        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw parseError(response);
            }
            ResponseBody body = response.body();
            if (body == null) {
                throw new IOException("Empty response body for " + resolved);
            }
            streamBody(body, dest);
        }
    }

    // ---- Helpers ----

    private <T> T executeJson(Request request, Class<T> type) throws IOException {
        try (Response response = client.newCall(request).execute()) {
            int code = response.code();
            String contentType = response.header("Content-Type", "unknown");
            if (!response.isSuccessful()) {
                throw parseError(response);
            }
            ResponseBody body = response.body();
            if (body == null) {
                throw new IOException("Empty response body from server (HTTP " + code + ").");
            }
            String bodyStr = body.string();
            if (bodyStr.trim().isEmpty()) {
                throw new IOException("Empty JSON response from server (HTTP " + code + ").");
            }
            try {
                return gson.fromJson(bodyStr, type);
            } catch (Exception e) {
                String msg = "Could not parse server response (HTTP " + code
                        + ", " + contentType + ", "
                        + e.getClass().getSimpleName() + ": " + e.getMessage() + ").";
                throw new IOException(msg, e);
            }
        }
    }

    private ApiException parseError(Response response) throws IOException {
        int code = response.code();
        String raw = "";
        if (response.body() != null) {
            try {
                raw = response.body().string();
            } catch (IOException ignored) {
                raw = "";
            }
        }
        return parseErrorBody(gson, code, raw);
    }

    /**
     * Public static helper so unit tests can verify error envelope parsing directly.
     */
    public static ApiException parseErrorBody(Gson gson, int httpCode, String rawBody) {
        String errorCode = "";
        String message = null;
        JsonElement details = null;
        if (rawBody != null && !rawBody.trim().isEmpty()) {
            try {
                ApiErrorResponse envelope = gson.fromJson(rawBody, ApiErrorResponse.class);
                if (envelope != null && envelope.error != null) {
                    errorCode = envelope.error.code != null ? envelope.error.code : "";
                    message   = envelope.error.message;
                    details   = envelope.error.details;
                    if ("VALIDATION_ERROR".equals(errorCode)
                            && details != null && details.isJsonObject()
                            && details.getAsJsonObject().has("errors")
                            && details.getAsJsonObject().get("errors").isJsonArray()
                            && details.getAsJsonObject().getAsJsonArray("errors").size() > 0) {
                        JsonElement first = details.getAsJsonObject().getAsJsonArray("errors").get(0);
                        if (first.isJsonObject() && first.getAsJsonObject().has("msg")) {
                            String detailMsg = first.getAsJsonObject().get("msg").getAsString();
                            String loc = first.getAsJsonObject().has("loc")
                                    ? first.getAsJsonObject().get("loc").toString()
                                    : "";
                            message = (message != null ? message + " " : "")
                                    + (loc.isEmpty() ? detailMsg : (loc + ": " + detailMsg));
                        }
                    }
                } else if (envelope != null && envelope.detail != null) {
                    if (envelope.detail.isJsonPrimitive()) {
                        message = envelope.detail.getAsString();
                    } else if (envelope.detail.isJsonArray() && envelope.detail.getAsJsonArray().size() > 0) {
                        JsonElement first = envelope.detail.getAsJsonArray().get(0);
                        if (first.isJsonObject() && first.getAsJsonObject().has("msg")) {
                            message = first.getAsJsonObject().get("msg").getAsString();
                        }
                    }
                }
            } catch (Exception ignored) {
                // Never leak raw HTML or JSON stack traces to end users.
            }
        }
        return new ApiException(httpCode, errorCode, message, details);
    }

    private static long streamBody(ResponseBody body, OutputStream dest) throws IOException {
        long total = 0L;
        byte[] buffer = new byte[STREAM_BUFFER_SIZE];
        try (InputStream in = body.byteStream()) {
            int read;
            while ((read = in.read(buffer)) != -1) {
                dest.write(buffer, 0, read);
                total += read;
            }
            dest.flush();
        }
        return total;
    }

    private static RequestBody streamingRequestBody(UploadSource src, MediaType mediaType) {
        return new RequestBody() {
            @Override
            public MediaType contentType() {
                return mediaType;
            }

            @Override
            public long contentLength() {
                return src.getContentLength();
            }

            @Override
            public void writeTo(BufferedSink sink) throws IOException {
                try (InputStream in = src.openInputStream()) {
                    if (in == null) {
                        throw new IOException("Cannot open input stream for " + src.getFilename());
                    }
                    try (Source okioSource = Okio.source(in)) {
                        sink.writeAll(okioSource);
                    }
                }
            }
        };
    }
}
