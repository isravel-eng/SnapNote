package com.snapnote.app.util;

import com.snapnote.app.network.CornerPoint;

import java.util.ArrayList;
import java.util.List;

/**
 * Pure-Java bidirectional coordinate transformer for the rectification review editor.
 *
 * <p>Handles:
 * <ul>
 *     <li>ImageView padding ({@code left}, {@code top}, {@code right}, {@code bottom})</li>
 *     <li>{@code FIT_CENTER} aspect-preserving scaling &amp; letterboxing offsets</li>
 *     <li>Review-image scale ({@code decoded = review / reviewScale})</li>
 *     <li>Decoded pixel space &harr; normalized {@code [0, 1]} space</li>
 *     <li>Semantic corner ordering {@code TL -> TR -> BR -> BL} (never reorders user corners)</li>
 * </ul>
 */
public final class CoordinateTransformer {

    /**
     * Exact rectangle occupied by the drawn bitmap inside an ImageView using {@code FIT_CENTER}.
     */
    public static final class DisplayRect {
        public final float left;
        public final float top;
        public final float right;
        public final float bottom;
        public final float width;
        public final float height;
        /** Scale factor mapping review-image pixels to view pixels: {@code view = offset + review * viewScale}. */
        public final float viewScale;

        public DisplayRect(float left, float top, float width, float height, float viewScale) {
            this.left      = left;
            this.top       = top;
            this.width     = width;
            this.height    = height;
            this.right     = left + width;
            this.bottom    = top + height;
            this.viewScale = viewScale;
        }

        public float clampViewX(float x) {
            return Math.max(left, Math.min(right, x));
        }

        public float clampViewY(float y) {
            return Math.max(top, Math.min(bottom, y));
        }
    }

    private CoordinateTransformer() {}

    /**
     * Computes the exact displayed bitmap bounds inside a view configured with {@code FIT_CENTER}.
     */
    public static DisplayRect computeFitCenterRect(
            float viewWidth,
            float viewHeight,
            float paddingLeft,
            float paddingTop,
            float paddingRight,
            float paddingBottom,
            float imageWidth,
            float imageHeight) {
        float availW = Math.max(0f, viewWidth - paddingLeft - paddingRight);
        float availH = Math.max(0f, viewHeight - paddingTop - paddingBottom);
        if (availW <= 0f || availH <= 0f || imageWidth <= 0f || imageHeight <= 0f) {
            return new DisplayRect(paddingLeft, paddingTop, 0f, 0f, 1f);
        }
        float scale = Math.min(availW / imageWidth, availH / imageHeight);
        float drawnW = imageWidth * scale;
        float drawnH = imageHeight * scale;
        float left = paddingLeft + (availW - drawnW) * 0.5f;
        float top  = paddingTop  + (availH - drawnH) * 0.5f;
        return new DisplayRect(left, top, drawnW, drawnH, scale);
    }

    // ---- decoded_pixels <-> review_image ----

    public static CornerPoint decodedToReview(CornerPoint decoded, float reviewScale) {
        float safeScale = safeScale(reviewScale);
        return new CornerPoint(decoded.x * safeScale, decoded.y * safeScale);
    }

    public static CornerPoint reviewToDecoded(CornerPoint review, float reviewScale) {
        float safeScale = safeScale(reviewScale);
        return new CornerPoint(review.x / safeScale, review.y / safeScale);
    }

    // ---- view (screen inside ImageView) <-> review_image ----

    public static CornerPoint reviewToView(CornerPoint review, DisplayRect rect) {
        float vx = rect.left + review.x * rect.viewScale;
        float vy = rect.top  + review.y * rect.viewScale;
        return new CornerPoint(vx, vy);
    }

    public static CornerPoint viewToReview(
            float viewX,
            float viewY,
            DisplayRect rect,
            float reviewWidth,
            float reviewHeight) {
        float clampedX = rect.clampViewX(viewX);
        float clampedY = rect.clampViewY(viewY);
        float safeScale = rect.viewScale > 0f ? rect.viewScale : 1f;
        float rx = (clampedX - rect.left) / safeScale;
        float ry = (clampedY - rect.top)  / safeScale;
        rx = clamp(rx, 0f, Math.max(0f, reviewWidth));
        ry = clamp(ry, 0f, Math.max(0f, reviewHeight));
        return new CornerPoint(rx, ry);
    }

    // ---- view <-> decoded_pixels ----

    public static CornerPoint decodedToView(CornerPoint decoded, float reviewScale, DisplayRect rect) {
        return reviewToView(decodedToReview(decoded, reviewScale), rect);
    }

    public static CornerPoint viewToDecoded(
            float viewX,
            float viewY,
            DisplayRect rect,
            float reviewWidth,
            float reviewHeight,
            float reviewScale,
            float decodedWidth,
            float decodedHeight) {
        CornerPoint review = viewToReview(viewX, viewY, rect, reviewWidth, reviewHeight);
        CornerPoint decoded = reviewToDecoded(review, reviewScale);
        float maxW = decodedWidth > 0f ? decodedWidth : (reviewWidth / safeScale(reviewScale));
        float maxH = decodedHeight > 0f ? decodedHeight : (reviewHeight / safeScale(reviewScale));
        return new CornerPoint(clamp(decoded.x, 0f, maxW), clamp(decoded.y, 0f, maxH));
    }

    // ---- decoded_pixels <-> normalized [0, 1] ----

    public static CornerPoint decodedToNormalized(CornerPoint decoded, float decodedWidth, float decodedHeight) {
        if (decodedWidth <= 0f || decodedHeight <= 0f) {
            return new CornerPoint(0f, 0f);
        }
        return new CornerPoint(
                clamp(decoded.x / decodedWidth, 0f, 1f),
                clamp(decoded.y / decodedHeight, 0f, 1f));
    }

    public static CornerPoint normalizedToDecoded(CornerPoint norm, float decodedWidth, float decodedHeight) {
        return new CornerPoint(
                clamp(norm.x * decodedWidth, 0f, Math.max(0f, decodedWidth)),
                clamp(norm.y * decodedHeight, 0f, Math.max(0f, decodedHeight)));
    }

    public static List<CornerPoint> copyCorners(List<CornerPoint> src) {
        List<CornerPoint> out = new ArrayList<>();
        if (src == null) return out;
        for (CornerPoint p : src) {
            if (p != null) out.add(p.copy());
        }
        return out;
    }

    /**
     * Converts incoming server corners (whether {@code decoded_pixels} or {@code normalized})
     * into decoded pixel coordinates, preserving the exact TL, TR, BR, BL order.
     */
    public static List<CornerPoint> toDecodedCorners(
            List<CornerPoint> corners,
            String coordinateSpace,
            float decodedWidth,
            float decodedHeight) {
        List<CornerPoint> out = new ArrayList<>();
        if (corners == null) return out;
        boolean isNormalized = CornerLabels.COORDINATE_SPACE_NORMALIZED.equalsIgnoreCase(coordinateSpace);
        for (CornerPoint p : corners) {
            if (p == null) continue;
            if (isNormalized && decodedWidth > 0f && decodedHeight > 0f) {
                out.add(normalizedToDecoded(p, decodedWidth, decodedHeight));
            } else {
                out.add(p.copy());
            }
        }
        return out;
    }

    /**
     * Creates a default inset quadrilateral in decoded-pixel space in semantic order
     * {@code TL -> TR -> BR -> BL} for manual corner placement when auto-detection fails.
     */
    public static List<CornerPoint> defaultManualQuad(float decodedWidth, float decodedHeight) {
        float w = Math.max(1f, decodedWidth);
        float h = Math.max(1f, decodedHeight);
        float insetX = w * 0.1f;
        float insetY = h * 0.1f;
        List<CornerPoint> quad = new ArrayList<>(4);
        quad.add(new CornerPoint(insetX, insetY));         // TL
        quad.add(new CornerPoint(w - insetX, insetY));     // TR
        quad.add(new CornerPoint(w - insetX, h - insetY)); // BR
        quad.add(new CornerPoint(insetX, h - insetY));     // BL
        return quad;
    }

    /**
     * Validates a 4-corner quadrilateral without reordering points.
     * Returns {@code null} if valid, or a user-facing validation error message.
     */
    public static String validateCorners(
            List<CornerPoint> corners,
            float decodedWidth,
            float decodedHeight) {
        if (corners == null || corners.size() != 4) {
            return "Exactly 4 corners (TL, TR, BR, BL) are required.";
        }
        for (int i = 0; i < 4; i++) {
            CornerPoint p = corners.get(i);
            if (p == null || !p.isFinite()) {
                return "Corner " + CornerLabels.labelFor(i) + " has invalid coordinates.";
            }
            if (decodedWidth > 0f && (p.x < 0f || p.x > decodedWidth)) {
                return "Corner " + CornerLabels.labelFor(i) + " is outside image width.";
            }
            if (decodedHeight > 0f && (p.y < 0f || p.y > decodedHeight)) {
                return "Corner " + CornerLabels.labelFor(i) + " is outside image height.";
            }
        }
        // Check polygon area (shoelace formula) to reject degenerate/collinear quads.
        double area = 0.0;
        for (int i = 0; i < 4; i++) {
            CornerPoint a = corners.get(i);
            CornerPoint b = corners.get((i + 1) % 4);
            area += (double) a.x * b.y - (double) b.x * a.y;
        }
        if (Math.abs(area) * 0.5 < 100.0) {
            return "Selected area is too small. Drag the four corners outward.";
        }
        // Check simple non-self-intersection: diagonals (TL-BR) and (TR-BL) must intersect.
        if (!segmentsIntersect(corners.get(0), corners.get(2), corners.get(1), corners.get(3))) {
            return "Corners cross over each other. Keep order TL, TR, BR, BL.";
        }
        return null;
    }

    private static boolean segmentsIntersect(CornerPoint a, CornerPoint b, CornerPoint c, CornerPoint d) {
        double d1 = cross(c, d, a);
        double d2 = cross(c, d, b);
        double d3 = cross(a, b, c);
        double d4 = cross(a, b, d);
        return ((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0))
                && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0));
    }

    private static double cross(CornerPoint a, CornerPoint b, CornerPoint c) {
        return (double) (b.x - a.x) * (c.y - a.y) - (double) (b.y - a.y) * (c.x - a.x);
    }

    private static float safeScale(float scale) {
        return (Float.isFinite(scale) && scale > 0f) ? scale : 1f;
    }

    private static float clamp(float value, float min, float max) {
        return Math.max(min, Math.min(max, value));
    }
}
