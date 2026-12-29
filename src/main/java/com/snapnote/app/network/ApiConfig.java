package com.snapnote.app.network;

import com.snapnote.app.BuildConfig;

import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Central API configuration for SnapNote backend.
 *
 * <p>Emulator default in Gradle BuildConfig: {@code http://10.0.2.2:8000/}<br>
 * Active LAN physical device target: {@link #BASE_URL}
 */
public final class ApiConfig {

    private static volatile String baseUrlOverride = null;

    private static final Pattern DISPOSITION_UTF8 =
            Pattern.compile("filename\\*\\s*=\\s*UTF-8''([^;\\r\\n]+)", Pattern.CASE_INSENSITIVE);
    private static final Pattern DISPOSITION_QUOTED =
            Pattern.compile("filename\\s*=\\s*\"([^\"]+)\"", Pattern.CASE_INSENSITIVE);
    private static final Pattern DISPOSITION_PLAIN =
            Pattern.compile("filename\\s*=\\s*([^;\\r\\n]+)", Pattern.CASE_INSENSITIVE);

    private ApiConfig() {}

    /**
     * Single source of truth for the backend base URL, backed by Gradle
     * {@code BuildConfig.API_BASE_URL} (currently {@code http://10.254.43.87:8000/};
     * emulator builds can set {@code http://10.0.2.2:8000/} in {@code app/build.gradle.kts}).
     */
    public static final String BASE_URL = BuildConfig.API_BASE_URL;

    // Existing single-image endpoints
    public static final String UPLOAD_PATH         = "api/v1/processing/upload";
    public static final String METADATA_PATH       = "api/v1/processing/%s";
    public static final String ORIGINAL_PATH       = "api/v1/processing/%s/original";
    public static final String RECTIFIED_PATH      = "api/v1/processing/%s/rectified";
    public static final String ENHANCED_PATH       = "api/v1/processing/%s/enhanced";
    public static final String SEGMENTED_PATH      = "api/v1/processing/%s/segmented";
    public static final String COMPRESSED_PATH     = "api/v1/processing/%s/compressed";
    public static final String DOWNLOAD_IMAGE_PATH = "api/v1/processing/%s/download/image";
    public static final String DOWNLOAD_PDF_PATH   = "api/v1/processing/%s/download/pdf";

    // Collection-based multi-image endpoints
    public static final String COLLECTIONS_PATH             = "api/v1/collections";
    public static final String COLLECTION_PATH              = "api/v1/collections/%s";
    public static final String COLLECTION_IMAGES_PATH       = "api/v1/collections/%s/images";
    public static final String COLLECTION_PROGRESS_PATH     = "api/v1/collections/%s/progress";
    public static final String COLLECTION_IMAGE_PATH        = "api/v1/collections/%s/images/%s";
    public static final String COLLECTION_IMAGE_ORIGINAL    = "api/v1/collections/%s/images/%s/original";
    public static final String COLLECTION_IMAGE_REVIEW      = "api/v1/collections/%s/images/%s/review-image";
    public static final String COLLECTION_IMAGE_PREVIEW     = "api/v1/collections/%s/images/%s/preview";
    public static final String COLLECTION_IMAGE_APPROVAL    = "api/v1/collections/%s/images/%s/approval";
    public static final String COLLECTION_IMAGE_THUMBNAIL   = "api/v1/collections/%s/images/%s/thumbnail";
    public static final String COLLECTION_FINALIZE_PATH     = "api/v1/collections/%s/finalize";
    public static final String COLLECTION_PROCESS_PATH      = "api/v1/collections/%s/process";
    public static final String COLLECTION_DOWNLOAD_PPTX     = "api/v1/collections/%s/download/pptx";

    // Headers
    public static final String HEADER_EXPORT_PARTIAL        = "X-SnapNote-Export-Partial";
    public static final String HEADER_EXPORT_EXCLUDED       = "X-SnapNote-Export-Excluded";

    // MIME types
    public static final String MIME_PPTX =
            "application/vnd.openxmlformats-officedocument.presentationml.presentation";

    // Timeouts
    public static final int CONNECT_TIMEOUT_SEC = 15;
    public static final int READ_TIMEOUT_SEC    = 90;
    public static final int WRITE_TIMEOUT_SEC   = 60;

    // Limits & timings
    public static final long MAX_UPLOAD_BYTES     = 10L * 1024 * 1024; // 10 MB
    public static final int  MAX_UPLOAD_CHUNK     = 10;
    public static final long PREVIEW_DEBOUNCE_MS          = 250L;
    public static final long POLL_INTERVAL_MS             = 1500L;
    public static final long STAGE_SLIDESHOW_INTERVAL_MS  = 4000L;

    /**
     * Returns the effective base URL guaranteed to end with a single trailing slash.
     */
    public static String getBaseUrl() {
        String override = baseUrlOverride;
        String raw = (override != null && !override.trim().isEmpty()) ? override : BASE_URL;
        return ensureTrailingSlash(raw.trim());
    }

    /**
     * Optional override for tests or runtime target switching. Pass {@code null} to reset.
     */
    public static void setBaseUrlOverride(String url) {
        baseUrlOverride = (url == null || url.trim().isEmpty()) ? null : ensureTrailingSlash(url.trim());
    }

    public static String ensureTrailingSlash(String url) {
        if (url == null || url.isEmpty()) {
            return "";
        }
        String trimmed = url.trim();
        while (trimmed.endsWith("//")) {
            trimmed = trimmed.substring(0, trimmed.length() - 1);
        }
        return trimmed.endsWith("/") ? trimmed : trimmed + "/";
    }

    /**
     * Resolves a server-returned relative path (with or without leading slash) or an
     * absolute HTTP(S) URL against the configured backend base URL.
     */
    public static String resolveUrl(String pathOrUrl) {
        return resolveUrl(getBaseUrl(), pathOrUrl);
    }

    public static String resolveUrl(String baseUrl, String pathOrUrl) {
        if (pathOrUrl == null) {
            return null;
        }
        String trimmed = pathOrUrl.trim();
        if (trimmed.isEmpty()) {
            return null;
        }
        String lower = trimmed.toLowerCase(Locale.ROOT);
        if (lower.startsWith("http://") || lower.startsWith("https://")) {
            return trimmed;
        }
        String normalizedBase = ensureTrailingSlash(baseUrl);
        if (trimmed.startsWith("/")) {
            return normalizedBase + trimmed.replaceFirst("^/+", "");
        }
        return normalizedBase + trimmed;
    }

    /**
     * Extracts a safe download filename from a Content-Disposition header, supporting
     * both RFC 5987 {@code filename*=UTF-8''...} and plain/quoted {@code filename=...}.
     */
    public static String extractFilenameFromContentDisposition(String header, String fallback) {
        if (header == null || header.trim().isEmpty()) {
            return sanitizeFilename(fallback);
        }
        String candidate = null;
        Matcher utf8 = DISPOSITION_UTF8.matcher(header);
        if (utf8.find()) {
            try {
                candidate = URLDecoder.decode(utf8.group(1).trim(), StandardCharsets.UTF_8.name());
            } catch (Exception ignored) {
                candidate = utf8.group(1).trim();
            }
        }
        if (candidate == null || candidate.trim().isEmpty()) {
            Matcher quoted = DISPOSITION_QUOTED.matcher(header);
            if (quoted.find()) {
                candidate = quoted.group(1).trim();
            }
        }
        if (candidate == null || candidate.trim().isEmpty()) {
            Matcher plain = DISPOSITION_PLAIN.matcher(header);
            if (plain.find()) {
                candidate = plain.group(1).trim();
                if (candidate.startsWith("\"") && candidate.endsWith("\"") && candidate.length() >= 2) {
                    candidate = candidate.substring(1, candidate.length() - 1).trim();
                }
            }
        }
        if (candidate == null || candidate.trim().isEmpty()) {
            return sanitizeFilename(fallback);
        }
        return sanitizeFilename(candidate);
    }

    private static String sanitizeFilename(String name) {
        if (name == null || name.trim().isEmpty()) {
            return "SnapNote_export";
        }
        // Strip path separators or control characters so providers cannot fail or traverse.
        String cleaned = name.trim()
                .replaceAll("[/\\\\:*?\"<>|\\p{Cntrl}]+", "_")
                .replaceAll("^\\.+", "");
        return cleaned.isEmpty() ? "SnapNote_export" : cleaned;
    }
}
