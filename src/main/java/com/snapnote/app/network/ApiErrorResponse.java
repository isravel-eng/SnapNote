package com.snapnote.app.network;

import com.google.gson.JsonElement;
import com.google.gson.annotations.SerializedName;

/**
 * Standard SnapNote backend error envelope:
 * {@code {"success": false, "error": {"message": "...", "code": "...", "details": {...}}}}
 */
public class ApiErrorResponse {

    @SerializedName("success")
    public boolean success;

    @SerializedName("error")
    public ErrorBody error;

    @SerializedName("detail")
    public JsonElement detail;

    public static class ErrorBody {
        @SerializedName("message")
        public String message;

        @SerializedName("code")
        public String code;

        @SerializedName("details")
        public JsonElement details;
    }
}
