package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

import java.util.List;

/**
 * Request body DTOs matching the SnapNote FastAPI collection API schemas
 * (all strictly enforce {@code additionalProperties: false}).
 */
public final class CollectionRequests {

    private CollectionRequests() {}

    public static class CreateCollectionRequest {
        @SerializedName("name")
        public String name;

        public CreateCollectionRequest(String name) {
            this.name = name;
        }
    }

    /**
     * Matches FastAPI {@code PreviewRequest}: only {@code corners} (required, {@code [x, y]}
     * pairs in {@code TL -> TR -> BR -> BL} order) and {@code coordinate_space} are allowed.
     */
    public static class PreviewRequest {
        @SerializedName("corners")
        public List<CornerPoint> corners;

        @SerializedName("coordinate_space")
        public String coordinateSpace;

        public PreviewRequest(List<CornerPoint> corners, String coordinateSpace) {
            this.corners         = corners;
            this.coordinateSpace = coordinateSpace;
        }
    }

    /**
     * Matches FastAPI {@code ApprovalRequest}: only {@code use_detected_corners},
     * {@code corners}, {@code coordinate_space}, and {@code expected_review_revision} are allowed.
     */
    public static class ApprovalRequest {
        @SerializedName("use_detected_corners")
        public Boolean useDetectedCorners;

        @SerializedName("corners")
        public List<CornerPoint> corners;

        @SerializedName("coordinate_space")
        public String coordinateSpace;

        @SerializedName("expected_review_revision")
        public Integer expectedReviewRevision;

        public static ApprovalRequest withDetectedCorners(Integer expectedReviewRevision) {
            ApprovalRequest req = new ApprovalRequest();
            req.useDetectedCorners     = true;
            req.expectedReviewRevision = expectedReviewRevision;
            return req;
        }

        public static ApprovalRequest withDetectedCorners(
                Integer expectedReviewRevision,
                @SuppressWarnings("unused") String ignoredClientRequestId) {
            return withDetectedCorners(expectedReviewRevision);
        }

        public static ApprovalRequest withManualCorners(
                List<CornerPoint> corners,
                String coordinateSpace,
                Integer expectedReviewRevision) {
            ApprovalRequest req = new ApprovalRequest();
            req.useDetectedCorners     = false;
            req.corners                = corners;
            req.coordinateSpace        = coordinateSpace;
            req.expectedReviewRevision = expectedReviewRevision;
            return req;
        }

        public static ApprovalRequest withManualCorners(
                List<CornerPoint> corners,
                String coordinateSpace,
                Integer expectedReviewRevision,
                @SuppressWarnings("unused") String ignoredClientRequestId) {
            return withManualCorners(corners, coordinateSpace, expectedReviewRevision);
        }
    }

    public static class FinalizeRequest {
        @SerializedName("expected_revision")
        public Integer expectedRevision;

        @SerializedName("unreviewed_policy")
        public String unreviewedPolicy;

        public FinalizeRequest(Integer expectedRevision) {
            this.expectedRevision = expectedRevision;
            this.unreviewedPolicy = "error";
        }
    }
}
