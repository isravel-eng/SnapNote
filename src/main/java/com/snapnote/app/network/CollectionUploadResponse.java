package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

import java.util.List;

/**
 * Response from {@code POST /api/v1/collections/{collection_id}/images}.
 * Supports per-file accepted, duplicate, and rejected statuses.
 */
public class CollectionUploadResponse {

    @SerializedName("success")
    public boolean success = true;

    @SerializedName("collection_id")
    public String collectionId;

    @SerializedName(value = "collection_revision", alternate = {"revision"})
    public Integer collectionRevision;

    @SerializedName(value = "results", alternate = {"items", "files"})
    public List<UploadItemResult> results;

    @SerializedName("accepted")
    public List<UploadItemResult> accepted;

    @SerializedName("duplicates")
    public List<UploadItemResult> duplicates;

    @SerializedName("rejected")
    public List<UploadItemResult> rejected;

    @SerializedName("review_progress")
    public CollectionResponse.ReviewProgress reviewProgress;

    @SerializedName("warnings")
    public List<String> warnings;

    public static class UploadItemResult {
        @SerializedName("index")
        public Integer index;

        @SerializedName("client_upload_id")
        public String clientUploadId;

        @SerializedName("image_id")
        public String imageId;

        @SerializedName(value = "original_filename", alternate = {"filename"})
        public String originalFilename;

        @SerializedName("upload_index")
        public Integer uploadIndex;

        /** Expected values: {@code accepted}, {@code duplicate}, {@code rejected}. */
        @SerializedName("status")
        public String status;

        @SerializedName("message")
        public String message;

        @SerializedName("error")
        public CollectionResponse.ErrorSummary error;

        @SerializedName("image")
        public CollectionResponse.CollectionImage image;

        public String getResolvedImageId() {
            if (imageId != null && !imageId.isEmpty()) {
                return imageId;
            }
            if (image != null && image.imageId != null && !image.imageId.isEmpty()) {
                return image.imageId;
            }
            return null;
        }

        public Integer getResolvedUploadIndex() {
            if (image != null) {
                return image.uploadIndex;
            }
            return uploadIndex;
        }

        public String getResolvedMessage() {
            if (error != null && error.message != null && !error.message.trim().isEmpty()) {
                return error.message;
            }
            return message;
        }
    }
}
