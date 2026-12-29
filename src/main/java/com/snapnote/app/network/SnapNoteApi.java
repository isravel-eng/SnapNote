package com.snapnote.app.network;

import java.io.IOException;
import java.io.OutputStream;
import java.util.List;

import okhttp3.Call;

/**
 * Interface covering all 14 SnapNote collection-workflow backend endpoints plus streaming
 * image retrieval.
 */
public interface SnapNoteApi {

    CollectionResponse createCollection(String name) throws IOException;

    CollectionUploadResponse uploadCollectionImages(
            String collectionId,
            List<UploadSource> sources) throws IOException;

    CollectionResponse getCollection(String collectionId) throws IOException;

    CollectionProgressResponse getCollectionProgress(String collectionId) throws IOException;

    CollectionImageDetailResponse getCollectionImage(
            String collectionId,
            String imageId) throws IOException;

    void downloadOriginalImage(
            String collectionId,
            String imageId,
            OutputStream dest) throws IOException;

    void downloadReviewImage(
            String collectionId,
            String imageId,
            OutputStream dest) throws IOException;

    /**
     * Builds a cancellable OkHttp {@link Call} for {@code POST .../preview} so callers can
     * cancel superseded preview requests while the user drags corners.
     */
    Call createPreviewCall(
            String collectionId,
            String imageId,
            CollectionRequests.PreviewRequest request);

    /**
     * Executes a rectification preview request and streams the rectified preview image bytes
     * into {@code dest}.
     */
    void executePreview(
            Call call,
            OutputStream dest) throws IOException;

    CollectionImageDetailResponse approveImage(
            String collectionId,
            String imageId,
            CollectionRequests.ApprovalRequest request) throws IOException;

    CollectionImageDetailResponse rejectImage(
            String collectionId,
            String imageId) throws IOException;

    CollectionResponse finalizeCollection(
            String collectionId,
            CollectionRequests.FinalizeRequest request) throws IOException;

    ProcessStartResponse startProcessing(String collectionId) throws IOException;

    DownloadResult downloadPptx(
            String collectionId,
            String fallbackFilename,
            OutputStream dest) throws IOException;

    void deleteCollection(String collectionId) throws IOException;

    /**
     * Downloads any server-returned image URL (relative or absolute) into {@code dest}.
     */
    void downloadUrl(String pathOrUrl, OutputStream dest) throws IOException;
}
