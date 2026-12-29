package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

/**
 * Response from {@code POST /api/v1/collections/{collection_id}/process} (HTTP 202 Accepted).
 */
public class ProcessStartResponse {

    @SerializedName("success")
    public boolean success = true;

    @SerializedName("collection_id")
    public String collectionId;

    @SerializedName("status")
    public String status;

    @SerializedName("message")
    public String message;

    @SerializedName("accepted")
    public Boolean accepted;

    @SerializedName(value = "collection_revision", alternate = {"revision"})
    public Integer collectionRevision;

    @SerializedName("processing_progress")
    public CollectionResponse.ProcessingProgress processingProgress;
}
