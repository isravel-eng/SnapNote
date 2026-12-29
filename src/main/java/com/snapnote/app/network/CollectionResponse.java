package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

import java.util.List;

/**
 * Gson model for collection responses from:
 * <ul>
 *     <li>{@code POST /api/v1/collections}</li>
 *     <li>{@code GET /api/v1/collections/{collection_id}}</li>
 *     <li>{@code POST /api/v1/collections/{collection_id}/finalize}</li>
 * </ul>
 */
public class CollectionResponse {

    @SerializedName("success")
    public boolean success = true;

    @SerializedName("collection_id")
    public String collectionId;

    @SerializedName("name")
    public String name;

    @SerializedName("status")
    public String status;

    @SerializedName(value = "collection_revision", alternate = {"revision"})
    public Integer collectionRevision;

    @SerializedName("counts")
    public Counts counts;

    @SerializedName("review_progress")
    public ReviewProgress reviewProgress;

    @SerializedName("processing_progress")
    public ProcessingProgress processingProgress;

    @SerializedName("images")
    public List<CollectionImage> images;

    @SerializedName("export")
    public ExportInfo export;

    @SerializedName("warnings")
    public List<String> warnings;

    @SerializedName("created_at")
    public String createdAt;

    @SerializedName("updated_at")
    public String updatedAt;

    /**
     * Some envelopes wrap the payload inside {@code "collection": {...}}.
     * Call {@link #normalized()} to flatten safely.
     */
    @SerializedName("collection")
    public CollectionResponse collection;

    public CollectionResponse normalized() {
        if (this.collectionId == null && this.collection != null) {
            return this.collection;
        }
        return this;
    }

    public int getRevisionOrZero() {
        return collectionRevision != null ? collectionRevision : 0;
    }

    // ---- Nested models ----

    public static class Counts {
        @SerializedName("total")
        public int total;

        @SerializedName("uploaded")
        public int uploaded;

        @SerializedName(value = "in_review", alternate = {"pending_review"})
        public int pendingReview;

        @SerializedName("approved")
        public int approved;

        @SerializedName("rejected")
        public int rejected;

        @SerializedName("queued")
        public int queued;

        @SerializedName("processing")
        public int processing;

        @SerializedName("completed")
        public int completed;

        @SerializedName("failed")
        public int failed;
    }

    public static class ReviewProgress {
        @SerializedName("total")
        public int total;

        @SerializedName("reviewed")
        public int reviewed;

        @SerializedName("label")
        public String label;

        @SerializedName("all_reviewed")
        public Boolean allReviewed;

        @SerializedName("approved")
        public int approved;

        @SerializedName("rejected")
        public int rejected;

        @SerializedName(value = "remaining", alternate = {"unreviewed", "pending"})
        public int remaining;

        @SerializedName(value = "percentage", alternate = {"percent"})
        public Float percentage;

        @SerializedName("can_finalize")
        public Boolean canFinalize;
    }

    public static class ProcessingProgress {
        @SerializedName("total")
        public int total;

        @SerializedName("queued")
        public int queued;

        @SerializedName("processing")
        public int processing;

        @SerializedName("in_flight")
        public int inFlight;

        @SerializedName("completed")
        public int completed;

        @SerializedName("failed")
        public int failed;

        @SerializedName("rejected")
        public int rejected;

        @SerializedName(value = "percent", alternate = {"percentage", "progress_percent"})
        public Float percentage;

        @SerializedName("finished")
        public Boolean finished;
    }

    public static class ExportInfo {
        @SerializedName("pptx_available")
        public Boolean pptxAvailable;

        @SerializedName("pptx_url")
        public String pptxUrl;

        @SerializedName("slide_count")
        public Integer slideCount;

        @SerializedName("partial")
        public boolean partial;

        @SerializedName("excluded")
        public List<ExcludedImage> excluded;

        @SerializedName("excluded_count")
        public Integer excludedCount;

        @SerializedName("included_count")
        public Integer includedCount;

        @SerializedName("warning")
        public String warning;

        public int getExcludedCount() {
            if (excludedCount != null) {
                return excludedCount;
            }
            return excluded != null ? excluded.size() : 0;
        }
    }

    public static class ExcludedImage {
        @SerializedName("image_id")
        public String imageId;

        @SerializedName("upload_index")
        public Integer uploadIndex;

        @SerializedName("reason")
        public String reason;

        @SerializedName(value = "original_filename", alternate = {"filename"})
        public String filename;
    }

    public static class ReviewImageInfo {
        @SerializedName("url")
        public String url;

        @SerializedName("width")
        public int width;

        @SerializedName("height")
        public int height;

        @SerializedName("scale")
        public float scale = 1f;

        public float getSafeScale() {
            return (Float.isFinite(scale) && scale > 0f) ? scale : 1f;
        }
    }

    public static class DecodedInfo {
        @SerializedName("width")
        public int width;

        @SerializedName("height")
        public int height;
    }

    public static class ImageOutputs {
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

        @SerializedName("thumbnail")
        public String thumbnail;

        public String bestThumbnailUrl() {
            if (thumbnail != null && !thumbnail.trim().isEmpty()) return thumbnail;
            if (compressed != null && !compressed.trim().isEmpty()) return compressed;
            if (enhanced != null && !enhanced.trim().isEmpty()) return enhanced;
            if (rectified != null && !rectified.trim().isEmpty()) return rectified;
            return original;
        }
    }

    public static class DetectionInfo {
        @SerializedName("status")
        public String status;

        @SerializedName("score")
        public Float score;

        @SerializedName("area_ratio")
        public Float areaRatio;

        @SerializedName("confidence")
        public String confidence;

        @SerializedName("method")
        public String method;

        @SerializedName("detector_version")
        public String detectorVersion;

        @SerializedName("warning")
        public String warning;
    }

    public static class ReviewMetadata {
        @SerializedName("coordinate_space")
        public String coordinateSpace;

        @SerializedName("corner_order")
        public List<String> cornerOrder;

        @SerializedName("decoded")
        public DecodedInfo decoded;

        @SerializedName("review_image")
        public ReviewImageInfo reviewImage;

        @SerializedName("detection")
        public DetectionInfo detection;

        @SerializedName("detected_corners")
        public List<CornerPoint> detectedCorners;

        @SerializedName("suggested_corners")
        public List<CornerPoint> suggestedCorners;

        @SerializedName("suggested_corners_source")
        public String suggestedCornersSource;

        @SerializedName("requires_manual_adjustment")
        public Boolean requiresManualAdjustment;

        @SerializedName("approved_corners")
        public List<CornerPoint> approvedCorners;

        @SerializedName("corners_source")
        public String cornersSource;

        @SerializedName("corners_user_adjusted")
        public Boolean cornersUserAdjusted;

        @SerializedName("reviewed_at")
        public String reviewedAt;

        @SerializedName("preview_url")
        public String previewUrl;
    }

    public static class ErrorSummary {
        @SerializedName("code")
        public String code;

        @SerializedName("message")
        public String message;

        @SerializedName("stage")
        public String stage;

        @SerializedName("status_code")
        public Integer statusCode;
    }

    public static class CollectionImage {
        @SerializedName("image_id")
        public String imageId;

        @SerializedName("collection_id")
        public String collectionId;

        @SerializedName("upload_index")
        public int uploadIndex;

        @SerializedName("display_position")
        public Integer displayPosition;

        @SerializedName("client_upload_id")
        public String clientUploadId;

        @SerializedName(value = "original_filename", alternate = {"filename"})
        public String originalFilename;

        @SerializedName("review_status")
        public String reviewStatus;

        @SerializedName("processing_status")
        public String processingStatus;

        @SerializedName("review_revision")
        public Integer reviewRevision;

        @SerializedName("manual_corners_used")
        public Boolean manualCornersUsed;

        /** Nested review object returned by the live FastAPI ImageViewSchema. */
        @SerializedName("review")
        public ReviewMetadata review;

        // Flat optional fields retained for backward compatibility with older/flat payloads.
        @SerializedName("detected_corners")
        public List<CornerPoint> detectedCorners;

        @SerializedName("suggested_corners")
        public List<CornerPoint> suggestedCorners;

        @SerializedName("approved_corners")
        public List<CornerPoint> approvedCorners;

        @SerializedName("coordinate_space")
        public String coordinateSpace;

        @SerializedName("corner_order")
        public List<String> cornerOrder;

        @SerializedName("requires_manual_adjustment")
        public Boolean requiresManualAdjustment;

        @SerializedName("review_image")
        public ReviewImageInfo reviewImage;

        @SerializedName("review_image_url")
        public String reviewImageUrl;

        @SerializedName("original_url")
        public String originalUrl;

        @SerializedName("thumbnail_url")
        public String thumbnailUrl;

        @SerializedName("decoded")
        public DecodedInfo decoded;

        /** Live backend returns available variant names as an array of strings (e.g. ["original"]). */
        @SerializedName("variants")
        public List<String> variants;

        /** Live backend returns output URLs as an object (must NOT alternate with array "variants"). */
        @SerializedName("outputs")
        public ImageOutputs outputs;

        @SerializedName("warnings")
        public List<String> warnings;

        @SerializedName("error")
        public ErrorSummary error;

        public int getReviewRevisionOrZero() {
            return reviewRevision != null ? reviewRevision : 0;
        }

        public List<CornerPoint> effectiveDetectedCorners() {
            if (review != null && review.detectedCorners != null && !review.detectedCorners.isEmpty()) {
                return review.detectedCorners;
            }
            return detectedCorners;
        }

        public List<CornerPoint> effectiveSuggestedCorners() {
            if (review != null && review.suggestedCorners != null && !review.suggestedCorners.isEmpty()) {
                return review.suggestedCorners;
            }
            return suggestedCorners;
        }

        public List<CornerPoint> effectiveApprovedCorners() {
            if (review != null && review.approvedCorners != null && !review.approvedCorners.isEmpty()) {
                return review.approvedCorners;
            }
            return approvedCorners;
        }

        public String effectiveCoordinateSpace() {
            if (review != null && review.coordinateSpace != null && !review.coordinateSpace.trim().isEmpty()) {
                return review.coordinateSpace;
            }
            return coordinateSpace;
        }

        public Boolean effectiveRequiresManualAdjustment() {
            if (review != null && review.requiresManualAdjustment != null) {
                return review.requiresManualAdjustment;
            }
            return requiresManualAdjustment;
        }

        public ReviewImageInfo effectiveReviewImage() {
            if (review != null && review.reviewImage != null) {
                return review.reviewImage;
            }
            return reviewImage;
        }

        public DecodedInfo effectiveDecoded() {
            if (review != null && review.decoded != null) {
                return review.decoded;
            }
            return decoded;
        }

        public boolean hasUsableDetectedCorners() {
            List<CornerPoint> pts = effectiveDetectedCorners();
            return pts != null && pts.size() == 4 && allFinite(pts);
        }

        public boolean hasUsableSuggestedCorners() {
            List<CornerPoint> pts = effectiveSuggestedCorners();
            return pts != null && pts.size() == 4 && allFinite(pts);
        }

        public boolean hasUsableApprovedCorners() {
            List<CornerPoint> pts = effectiveApprovedCorners();
            return pts != null && pts.size() == 4 && allFinite(pts);
        }

        public String resolveReviewImageUrl() {
            ReviewImageInfo ri = effectiveReviewImage();
            if (ri != null && ri.url != null && !ri.url.trim().isEmpty()) {
                return ri.url;
            }
            if (reviewImageUrl != null && !reviewImageUrl.trim().isEmpty()) {
                return reviewImageUrl;
            }
            return null;
        }

        public String resolveThumbnailUrl() {
            if (thumbnailUrl != null && !thumbnailUrl.trim().isEmpty()) {
                return thumbnailUrl;
            }
            if (outputs != null && outputs.thumbnail != null && !outputs.thumbnail.trim().isEmpty()) {
                return outputs.thumbnail;
            }
            return null;
        }

        public boolean isApproved() {
            return "approved".equalsIgnoreCase(reviewStatus);
        }

        public boolean isRejected() {
            return "rejected".equalsIgnoreCase(reviewStatus)
                    || "deleted".equalsIgnoreCase(reviewStatus);
        }

        public boolean isReviewed() {
            return isApproved() || isRejected();
        }

        public boolean isProcessingCompleted() {
            return "completed".equalsIgnoreCase(processingStatus);
        }

        public boolean isProcessingFailed() {
            return "failed".equalsIgnoreCase(processingStatus);
        }

        private static boolean allFinite(List<CornerPoint> pts) {
            for (CornerPoint p : pts) {
                if (p == null || !p.isFinite()) {
                    return false;
                }
            }
            return true;
        }
    }
}
