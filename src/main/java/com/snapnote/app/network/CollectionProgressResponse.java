package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

import java.util.List;

/**
 * Response from {@code GET /api/v1/collections/{collection_id}/progress}.
 */
public class CollectionProgressResponse {

    @SerializedName("success")
    public boolean success = true;

    @SerializedName("collection_id")
    public String collectionId;

    @SerializedName("status")
    public String status;

    @SerializedName(value = "collection_revision", alternate = {"revision"})
    public Integer collectionRevision;

    @SerializedName(value = "percentage", alternate = {"progress_percent", "percent"})
    public Float percentage;

    @SerializedName("total")
    public Integer total;

    @SerializedName("queued")
    public Integer queued;

    @SerializedName("processing")
    public Integer processing;

    @SerializedName("completed")
    public Integer completed;

    @SerializedName("failed")
    public Integer failed;

    @SerializedName("rejected")
    public Integer rejected;

    @SerializedName("counts")
    public CollectionResponse.Counts counts;

    @SerializedName("review_progress")
    public CollectionResponse.ReviewProgress reviewProgress;

    @SerializedName("processing_progress")
    public CollectionResponse.ProcessingProgress processingProgress;

    @SerializedName("images")
    public List<CollectionResponse.CollectionImage> images;

    @SerializedName("export")
    public CollectionResponse.ExportInfo export;

    @SerializedName("warnings")
    public List<String> warnings;

    public int getTotalCount() {
        if (processingProgress != null && processingProgress.total > 0) return processingProgress.total;
        if (counts != null && counts.total > 0) return counts.total;
        return total != null ? total : 0;
    }

    public int getCompletedCount() {
        if (processingProgress != null) return processingProgress.completed;
        if (counts != null) return counts.completed;
        return completed != null ? completed : 0;
    }

    public int getFailedCount() {
        if (processingProgress != null) return processingProgress.failed;
        if (counts != null) return counts.failed;
        return failed != null ? failed : 0;
    }

    public int getQueuedCount() {
        if (processingProgress != null) return processingProgress.queued;
        if (counts != null) return counts.queued;
        return queued != null ? queued : 0;
    }

    public int getProcessingCount() {
        if (processingProgress != null) return processingProgress.processing;
        if (counts != null) return counts.processing;
        return processing != null ? processing : 0;
    }

    public int getRejectedCount() {
        if (processingProgress != null) return processingProgress.rejected;
        if (counts != null) return counts.rejected;
        return rejected != null ? rejected : 0;
    }

    public int getPercentageInt() {
        if (processingProgress != null && processingProgress.percentage != null) {
            return clampPercent(Math.round(processingProgress.percentage));
        }
        if (percentage != null) {
            return clampPercent(Math.round(percentage));
        }
        int activeTotal = getTotalCount() - getRejectedCount();
        if (activeTotal <= 0) return 0;
        return clampPercent(Math.round(((getCompletedCount() + getFailedCount()) * 100f) / activeTotal));
    }

    private static int clampPercent(int value) {
        return Math.max(0, Math.min(100, value));
    }
}
