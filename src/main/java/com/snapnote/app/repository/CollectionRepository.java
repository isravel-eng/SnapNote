package com.snapnote.app.repository;

import com.snapnote.app.data.PendingUploadItem;
import com.snapnote.app.network.ApiConfig;
import com.snapnote.app.network.CollectionImageDetailResponse;
import com.snapnote.app.network.CollectionProgressResponse;
import com.snapnote.app.network.CollectionRequests;
import com.snapnote.app.network.CollectionResponse;
import com.snapnote.app.network.CollectionUploadResponse;
import com.snapnote.app.network.DownloadResult;
import com.snapnote.app.network.ProcessStartResponse;
import com.snapnote.app.network.SnapNoteApi;
import com.snapnote.app.network.UploadSource;

import java.io.IOException;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

import okhttp3.Call;

/**
 * Coordinates collection API calls, chunked uploads (&le; 10 files per multipart request),
 * stable {@code client_upload_id} retry semantics, and per-file result reconciliation.
 */
public class CollectionRepository {

    public interface UploadSourceFactory {
        UploadSource create(PendingUploadItem item);
    }

    public interface ChunkProgressListener {
        void onChunkStarted(int chunkIndex, int totalChunks, List<PendingUploadItem> chunkItems);
        void onChunkCompleted(int chunkIndex, int totalChunks, CollectionUploadResponse response);
        void onChunkFailed(int chunkIndex, int totalChunks, IOException error, List<PendingUploadItem> chunkItems);
    }

    public static class UploadBatchSummary {
        public int acceptedCount;
        public int duplicateCount;
        public int rejectedCount;
        public int failedCount;
        public String lastErrorMessage;
        public CollectionResponse.ReviewProgress reviewProgress;
    }

    private final SnapNoteApi api;

    public CollectionRepository(SnapNoteApi api) {
        this.api = api;
    }

    public CollectionResponse createCollection(String name) throws IOException {
        return api.createCollection(name);
    }

    public CollectionResponse getCollection(String collectionId) throws IOException {
        return api.getCollection(collectionId);
    }

    public CollectionProgressResponse getProgress(String collectionId) throws IOException {
        return api.getCollectionProgress(collectionId);
    }

    public CollectionImageDetailResponse getImage(String collectionId, String imageId)
            throws IOException {
        return api.getCollectionImage(collectionId, imageId);
    }

    public void downloadReviewImage(String collectionId, String imageId, OutputStream dest)
            throws IOException {
        api.downloadReviewImage(collectionId, imageId, dest);
    }

    public void downloadUrl(String pathOrUrl, OutputStream dest) throws IOException {
        api.downloadUrl(pathOrUrl, dest);
    }

    public Call createPreviewCall(
            String collectionId,
            String imageId,
            CollectionRequests.PreviewRequest req) {
        return api.createPreviewCall(collectionId, imageId, req);
    }

    public void executePreview(Call call, OutputStream dest) throws IOException {
        api.executePreview(call, dest);
    }

    public CollectionImageDetailResponse approveImage(
            String collectionId,
            String imageId,
            CollectionRequests.ApprovalRequest req) throws IOException {
        return api.approveImage(collectionId, imageId, req);
    }

    public CollectionImageDetailResponse rejectImage(String collectionId, String imageId)
            throws IOException {
        return api.rejectImage(collectionId, imageId);
    }

    public CollectionResponse finalizeCollection(String collectionId, Integer expectedRevision)
            throws IOException {
        return api.finalizeCollection(
                collectionId,
                new CollectionRequests.FinalizeRequest(expectedRevision));
    }

    public ProcessStartResponse startProcessing(String collectionId) throws IOException {
        return api.startProcessing(collectionId);
    }

    public DownloadResult downloadPptx(
            String collectionId,
            String fallbackFilename,
            OutputStream dest) throws IOException {
        return api.downloadPptx(collectionId, fallbackFilename, dest);
    }

    public void deleteCollection(String collectionId) throws IOException {
        api.deleteCollection(collectionId);
    }

    /**
     * Splits {@code pendingItems} into chunks of at most {@link ApiConfig#MAX_UPLOAD_CHUNK} (10)
     * preserving selection order, never regenerating {@code clientUploadId}, and updating each
     * item's status from the backend's accepted/duplicate/rejected response.
     */
    public UploadBatchSummary uploadPendingInChunks(
            String collectionId,
            List<PendingUploadItem> allItems,
            UploadSourceFactory sourceFactory,
            ChunkProgressListener listener) {
        UploadBatchSummary summary = new UploadBatchSummary();
        List<PendingUploadItem> toUpload = new ArrayList<>();
        for (PendingUploadItem item : allItems) {
            if (item != null && item.needsUpload()) {
                toUpload.add(item);
            }
        }
        if (toUpload.isEmpty()) {
            return summary;
        }

        List<List<PendingUploadItem>> chunks = partition(toUpload, ApiConfig.MAX_UPLOAD_CHUNK);
        for (int c = 0; c < chunks.size(); c++) {
            List<PendingUploadItem> chunk = chunks.get(c);
            for (PendingUploadItem item : chunk) {
                item.status = PendingUploadItem.STATUS_UPLOADING;
                item.errorMessage = null;
            }
            if (listener != null) {
                listener.onChunkStarted(c, chunks.size(), chunk);
            }

            List<UploadSource> sources = new ArrayList<>(chunk.size());
            for (PendingUploadItem item : chunk) {
                sources.add(sourceFactory.create(item));
            }

            try {
                CollectionUploadResponse resp = api.uploadCollectionImages(collectionId, sources);
                applyUploadResponse(chunk, resp, summary);
                if (resp != null && resp.reviewProgress != null) {
                    summary.reviewProgress = resp.reviewProgress;
                }
                if (listener != null) {
                    listener.onChunkCompleted(c, chunks.size(), resp);
                }
            } catch (IOException e) {
                summary.failedCount += chunk.size();
                summary.lastErrorMessage = e.getMessage();
                for (PendingUploadItem item : chunk) {
                    item.status = PendingUploadItem.STATUS_FAILED;
                    item.errorMessage = e.getMessage() != null ? e.getMessage() : "Upload failed.";
                }
                if (listener != null) {
                    listener.onChunkFailed(c, chunks.size(), e, chunk);
                }
            }
        }
        return summary;
    }

    /**
     * Pure helper to split upload lists into chunks of at most {@code maxChunkSize}.
     */
    public static <T> List<List<T>> partition(List<T> items, int maxChunkSize) {
        List<List<T>> out = new ArrayList<>();
        if (items == null || items.isEmpty() || maxChunkSize <= 0) {
            return out;
        }
        for (int i = 0; i < items.size(); i += maxChunkSize) {
            out.add(new ArrayList<>(items.subList(i, Math.min(i + maxChunkSize, items.size()))));
        }
        return out;
    }

    private static void applyUploadResponse(
            List<PendingUploadItem> chunk,
            CollectionUploadResponse resp,
            UploadBatchSummary summary) {
        Map<String, CollectionUploadResponse.UploadItemResult> byClientId = new HashMap<>();
        List<CollectionUploadResponse.UploadItemResult> combined = new ArrayList<>();
        if (resp != null) {
            if (resp.results != null) combined.addAll(resp.results);
            if (resp.accepted != null) {
                for (CollectionUploadResponse.UploadItemResult r : resp.accepted) {
                    if (r.status == null) r.status = "accepted";
                    combined.add(r);
                }
            }
            if (resp.duplicates != null) {
                for (CollectionUploadResponse.UploadItemResult r : resp.duplicates) {
                    if (r.status == null) r.status = "duplicate";
                    combined.add(r);
                }
            }
            if (resp.rejected != null) {
                for (CollectionUploadResponse.UploadItemResult r : resp.rejected) {
                    if (r.status == null) r.status = "rejected";
                    combined.add(r);
                }
            }
        }

        for (CollectionUploadResponse.UploadItemResult r : combined) {
            if (r != null && r.clientUploadId != null && !r.clientUploadId.isEmpty()) {
                byClientId.put(r.clientUploadId, r);
            }
        }

        for (int i = 0; i < chunk.size(); i++) {
            PendingUploadItem item = chunk.get(i);
            CollectionUploadResponse.UploadItemResult result = byClientId.get(item.clientUploadId);
            if (result == null && combined.size() == chunk.size()) {
                result = combined.get(i);
            }

            if (result == null) {
                // If backend succeeded without per-item array, mark accepted optimistically only
                // when no explicit rejection list exists.
                if (resp != null && resp.success && combined.isEmpty()) {
                    item.status = PendingUploadItem.STATUS_ACCEPTED;
                    summary.acceptedCount++;
                } else {
                    item.status = PendingUploadItem.STATUS_FAILED;
                    item.errorMessage = "Missing upload result from server.";
                    summary.failedCount++;
                }
                continue;
            }

            String st = result.status != null
                    ? result.status.trim().toLowerCase(Locale.ROOT)
                    : "accepted";
            String resolvedImageId = result.getResolvedImageId();
            if (resolvedImageId != null) {
                item.serverImageId = resolvedImageId;
            }
            Integer resolvedUploadIndex = result.getResolvedUploadIndex();
            if (resolvedUploadIndex != null) {
                item.uploadIndex = resolvedUploadIndex;
            }

            if ("duplicate".equals(st)) {
                item.status = PendingUploadItem.STATUS_DUPLICATE;
                item.errorMessage = null;
                summary.duplicateCount++;
            } else if ("rejected".equals(st) || "error".equals(st) || "failed".equals(st)) {
                item.status = PendingUploadItem.STATUS_REJECTED;
                item.errorMessage = result.getResolvedMessage() != null
                        ? result.getResolvedMessage()
                        : "File was rejected by server.";
                summary.rejectedCount++;
            } else {
                item.status = PendingUploadItem.STATUS_ACCEPTED;
                item.errorMessage = null;
                summary.acceptedCount++;
            }
        }
    }
}
