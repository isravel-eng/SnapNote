package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

import java.util.List;

/**
 * Parsed JSON response from POST /api/v1/processing/upload
 *
 * Schema mirrors the backend ImageUploadResponse Pydantic model exactly.
 */
public class UploadResponse {

    @SerializedName("success")
    public boolean success;

    @SerializedName("status")
    public String status;

    @SerializedName("processing_status")
    public String processingStatus;

    @SerializedName("image_id")
    public String imageId;

    @SerializedName("image")
    public ImageMetadata image;

    @SerializedName("original")
    public OriginalMetadata original;

    @SerializedName("outputs")
    public OutputUrls outputs;

    @SerializedName("warnings")
    public List<String> warnings;

    // ---- Nested models ----

    public static class ImageMetadata {
        @SerializedName("image_id")
        public String imageId;

        @SerializedName("original_filename")
        public String originalFilename;

        @SerializedName("format")
        public String format;

        @SerializedName("width")
        public int width;

        @SerializedName("height")
        public int height;

        @SerializedName("size_bytes")
        public long sizeBytes;
    }

    public static class OriginalMetadata {
        @SerializedName("original_filename")
        public String originalFilename;

        @SerializedName("format")
        public String format;

        @SerializedName("width")
        public int width;

        @SerializedName("height")
        public int height;
    }

    public static class OutputUrls {
        @SerializedName("original")
        public String original;

        @SerializedName("rectified")
        public String rectified;

        @SerializedName("enhanced")
        public String enhanced;

        @SerializedName("segmented")
        public String segmented;

        @SerializedName("compressed")
        public String compressed;
    }
}
