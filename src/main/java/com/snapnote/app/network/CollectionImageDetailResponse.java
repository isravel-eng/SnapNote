package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

/**
 * Response envelope for single collection-image operations:
 * <ul>
 *     <li>{@code GET /api/v1/collections/{collection_id}/images/{image_id}}</li>
 *     <li>{@code PUT /api/v1/collections/{collection_id}/images/{image_id}/approval}</li>
 *     <li>{@code DELETE /api/v1/collections/{collection_id}/images/{image_id}}</li>
 * </ul>
 */
public class CollectionImageDetailResponse {

    @SerializedName("success")
    public boolean success = true;

    @SerializedName("collection_id")
    public String collectionId;

    @SerializedName(value = "collection_revision", alternate = {"revision"})
    public Integer collectionRevision;

    @SerializedName("idempotent_replay")
    public Boolean idempotentReplay;

    @SerializedName("image")
    public CollectionResponse.CollectionImage image;

    @SerializedName("review_progress")
    public CollectionResponse.ReviewProgress reviewProgress;

    @SerializedName("counts")
    public CollectionResponse.Counts counts;

    // Flat fallback fields if backend returns the image object directly at root.
    @SerializedName("image_id")
    public String imageId;

    @SerializedName("upload_index")
    public Integer uploadIndex;

    @SerializedName("review_status")
    public String reviewStatus;

    @SerializedName("processing_status")
    public String processingStatus;

    @SerializedName("review_revision")
    public Integer reviewRevision;

    @SerializedName("detected_corners")
    public java.util.List<CornerPoint> detectedCorners;

    @SerializedName("suggested_corners")
    public java.util.List<CornerPoint> suggestedCorners;

    @SerializedName("approved_corners")
    public java.util.List<CornerPoint> approvedCorners;

    @SerializedName("coordinate_space")
    public String coordinateSpace;

    @SerializedName("corner_order")
    public java.util.List<String> cornerOrder;

    @SerializedName("requires_manual_adjustment")
    public Boolean requiresManualAdjustment;

    @SerializedName("review_image")
    public CollectionResponse.ReviewImageInfo reviewImage;

    @SerializedName("review_image_url")
    public String reviewImageUrl;

    @SerializedName("original_url")
    public String originalUrl;

    @SerializedName("decoded")
    public CollectionResponse.DecodedInfo decoded;

    @SerializedName("review")
    public CollectionResponse.ReviewMetadata review;

    @SerializedName("thumbnail_url")
    public String thumbnailUrl;

    @SerializedName("variants")
    public java.util.List<String> variants;

    @SerializedName("outputs")
    public CollectionResponse.ImageOutputs outputs;

    @SerializedName("warnings")
    public java.util.List<String> warnings;

    @SerializedName("error")
    public CollectionResponse.ErrorSummary error;

    public CollectionResponse.CollectionImage resolvedImage() {
        if (image != null) {
            return image;
        }
        if (imageId == null) {
            return null;
        }
        CollectionResponse.CollectionImage flat = new CollectionResponse.CollectionImage();
        flat.imageId = imageId;
        flat.collectionId = collectionId;
        flat.uploadIndex = uploadIndex != null ? uploadIndex : 0;
        flat.reviewStatus = reviewStatus;
        flat.processingStatus = processingStatus;
        flat.reviewRevision = reviewRevision;
        flat.review = review;
        flat.detectedCorners = detectedCorners;
        flat.suggestedCorners = suggestedCorners;
        flat.approvedCorners = approvedCorners;
        flat.coordinateSpace = coordinateSpace;
        flat.cornerOrder = cornerOrder;
        flat.requiresManualAdjustment = requiresManualAdjustment;
        flat.reviewImage = reviewImage;
        flat.reviewImageUrl = reviewImageUrl;
        flat.originalUrl = originalUrl;
        flat.thumbnailUrl = thumbnailUrl;
        flat.decoded = decoded;
        flat.variants = variants;
        flat.outputs = outputs;
        flat.warnings = warnings;
        flat.error = error;
        return flat;
    }
}
