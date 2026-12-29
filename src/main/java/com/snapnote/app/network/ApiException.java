package com.snapnote.app.network;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * Structured exception representing an HTTP or domain-level API error returned by the
 * SnapNote backend.
 */
public class ApiException extends IOException {

    public static final String CODE_UNREVIEWED_IMAGES       = "UNREVIEWED_IMAGES";
    public static final String CODE_NO_APPROVED_IMAGES      = "NO_APPROVED_IMAGES";
    public static final String CODE_NO_DETECTED_CORNERS     = "NO_DETECTED_CORNERS";
    public static final String CODE_REVISION_CONFLICT       = "REVISION_CONFLICT";
    public static final String CODE_NOT_REVIEWABLE          = "COLLECTION_NOT_REVIEWABLE";
    public static final String CODE_EXPORT_INCOMPLETE       = "EXPORT_INCOMPLETE";
    public static final String CODE_NO_EXPORTABLE_IMAGES    = "NO_EXPORTABLE_IMAGES";

    private final int         httpCode;
    private final String      errorCode;
    private final JsonElement details;

    public ApiException(int httpCode, String errorCode, String message, JsonElement details) {
        super(message != null && !message.trim().isEmpty() ? message.trim() : defaultMessageFor(httpCode));
        this.httpCode  = httpCode;
        this.errorCode = errorCode != null ? errorCode.trim() : "";
        this.details   = details;
    }

    public int getHttpCode() {
        return httpCode;
    }

    public String getErrorCode() {
        return errorCode;
    }

    public JsonElement getDetails() {
        return details;
    }

    public boolean isUnreviewedImages() {
        return CODE_UNREVIEWED_IMAGES.equalsIgnoreCase(errorCode);
    }

    public boolean isNoApprovedImages() {
        return CODE_NO_APPROVED_IMAGES.equalsIgnoreCase(errorCode);
    }

    public boolean isNoDetectedCorners() {
        return CODE_NO_DETECTED_CORNERS.equalsIgnoreCase(errorCode);
    }

    public boolean isRevisionConflict() {
        return CODE_REVISION_CONFLICT.equalsIgnoreCase(errorCode);
    }

    public boolean isNotReviewable() {
        return CODE_NOT_REVIEWABLE.equalsIgnoreCase(errorCode);
    }

    public boolean isExportIncomplete() {
        return CODE_EXPORT_INCOMPLETE.equalsIgnoreCase(errorCode);
    }

    public boolean isNoExportableImages() {
        return CODE_NO_EXPORTABLE_IMAGES.equalsIgnoreCase(errorCode);
    }

    public boolean isCornerValidationError() {
        return errorCode.toUpperCase(java.util.Locale.ROOT).startsWith("CORNER_");
    }

    /**
     * Extracts image IDs from {@code error.details.unreviewed_image_ids} when present.
     */
    public List<String> getUnreviewedImageIds() {
        List<String> ids = new ArrayList<>();
        if (details != null && details.isJsonObject()) {
            JsonObject obj = details.getAsJsonObject();
            String[] keys = {"unreviewed_image_ids", "unreviewed_images", "image_ids"};
            for (String key : keys) {
                if (obj.has(key) && obj.get(key).isJsonArray()) {
                    for (JsonElement el : obj.getAsJsonArray(key)) {
                        if (el.isJsonPrimitive()) {
                            ids.add(el.getAsString());
                        } else if (el.isJsonObject() && el.getAsJsonObject().has("image_id")) {
                            ids.add(el.getAsJsonObject().get("image_id").getAsString());
                        }
                    }
                    if (!ids.isEmpty()) {
                        return ids;
                    }
                }
            }
        }
        return ids;
    }

    /**
     * Returns a user-safe message suitable for displaying in UI banners/toasts.
     */
    public String getUserMessage() {
        if (isUnreviewedImages()) {
            return getMessage() != null && !getMessage().isEmpty()
                    ? getMessage()
                    : "Some images still need review before finalizing.";
        }
        if (isNoApprovedImages()) {
            return "Approve at least one image before finalizing the collection.";
        }
        if (isNoDetectedCorners()) {
            return "No automatic corners detected. Place the four corners manually.";
        }
        if (isRevisionConflict()) {
            return "This collection changed on the server. Refreshing latest state.";
        }
        if (isNotReviewable()) {
            return "This collection has already been finalized and can no longer be edited.";
        }
        if (isExportIncomplete()) {
            return "Export is partial because some images could not be included.";
        }
        if (isNoExportableImages()) {
            return "There are no completed approved images to export yet.";
        }
        if (isCornerValidationError()) {
            return getMessage() != null && !getMessage().isEmpty()
                    ? getMessage()
                    : "Adjust the four corners to form a valid quadrilateral inside the image.";
        }
        String msg = getMessage();
        if (msg != null && !msg.trim().isEmpty()) {
            return msg;
        }
        return defaultMessageFor(httpCode);
    }

    private static String defaultMessageFor(int code) {
        switch (code) {
            case 400: return "The request could not be validated (400).";
            case 404: return "The requested collection or image was not found (404).";
            case 409: return "The collection state changed (409). Please refresh and try again.";
            case 413: return "One or more images exceed the maximum allowed size (413).";
            case 415: return "Unsupported image format (415). Use JPEG, PNG, or WEBP.";
            case 422: return "Invalid request data (422).";
            case 500: return "Server error (500). Please try again later.";
            default:  return "Request failed (HTTP " + code + ").";
        }
    }
}
