package com.snapnote.app.data;

import com.google.gson.annotations.SerializedName;

import java.util.UUID;

/**
 * Local representation of a selected image belonging to the active collection draft/upload queue.
 * Retains a stable {@code clientUploadId} across retries and app restarts to prevent duplicates.
 */
public class PendingUploadItem {

    public static final String STATUS_PENDING   = "pending";
    public static final String STATUS_UPLOADING = "uploading";
    public static final String STATUS_ACCEPTED  = "accepted";
    public static final String STATUS_DUPLICATE = "duplicate";
    public static final String STATUS_REJECTED  = "rejected";
    public static final String STATUS_FAILED    = "failed";

    @SerializedName("client_upload_id")
    public String clientUploadId;

    @SerializedName("uri_string")
    public String uriString;

    @SerializedName("filename")
    public String filename;

    @SerializedName("mime_type")
    public String mimeType;

    @SerializedName("size_bytes")
    public long sizeBytes;

    @SerializedName("upload_index")
    public int uploadIndex;

    @SerializedName("status")
    public String status;

    @SerializedName("server_image_id")
    public String serverImageId;

    @SerializedName("error_message")
    public String errorMessage;

    public PendingUploadItem() {}

    public static PendingUploadItem create(
            String uriString,
            String filename,
            String mimeType,
            long sizeBytes,
            int uploadIndex) {
        PendingUploadItem item = new PendingUploadItem();
        item.clientUploadId = UUID.randomUUID().toString();
        item.uriString      = uriString;
        item.filename       = filename;
        item.mimeType       = mimeType;
        item.sizeBytes      = sizeBytes;
        item.uploadIndex    = uploadIndex;
        item.status         = STATUS_PENDING;
        return item;
    }

    public boolean needsUpload() {
        return STATUS_PENDING.equals(status) || STATUS_FAILED.equals(status);
    }

    public boolean isUploaded() {
        return STATUS_ACCEPTED.equals(status) || STATUS_DUPLICATE.equals(status);
    }

    public boolean canRemoveLocally() {
        return !isUploaded() && !STATUS_UPLOADING.equals(status);
    }
}
