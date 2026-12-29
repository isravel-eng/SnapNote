package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

import java.util.List;

/**
 * Parsed JSON response from GET /api/v1/processing/{image_id}
 *
 * Schema mirrors the backend ImageMetadataResponse Pydantic model.
 */
public class MetadataResponse {

    @SerializedName("success")
    public boolean success;

    @SerializedName("status")
    public String status;

    @SerializedName("processing_status")
    public String processingStatus;

    @SerializedName("image_id")
    public String imageId;

    @SerializedName("image")
    public UploadResponse.ImageMetadata image;

    @SerializedName("original")
    public UploadResponse.OriginalMetadata original;

    @SerializedName("outputs")
    public UploadResponse.OutputUrls outputs;

    @SerializedName("warnings")
    public List<String> warnings;
}
