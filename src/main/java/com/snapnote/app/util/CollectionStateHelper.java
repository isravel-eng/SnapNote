package com.snapnote.app.util;

import com.snapnote.app.network.CollectionResponse;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;

/**
 * Pure-Java helper methods for collection status checks, upload-order sorting,
 * and review progress calculations.
 */
public final class CollectionStateHelper {

    private CollectionStateHelper() {}

    public static boolean isTerminalStatus(String status) {
        if (status == null) return false;
        String s = status.trim().toLowerCase(Locale.ROOT);
        return "completed".equals(s)
                || "partially_completed".equals(s)
                || "failed".equals(s);
    }

    public static boolean isProcessingStatus(String status) {
        if (status == null) return false;
        String s = status.trim().toLowerCase(Locale.ROOT);
        return "queued".equals(s)
                || "processing".equals(s)
                || "in_progress".equals(s);
    }

    public static boolean isReviewableStatus(String status) {
        if (status == null) return true;
        String s = status.trim().toLowerCase(Locale.ROOT);
        return "draft".equals(s)
                || "created".equals(s)
                || "uploading".equals(s)
                || "reviewing".equals(s)
                || "pending_review".equals(s)
                || "open".equals(s);
    }

    public static boolean isFinalizedStatus(String status) {
        if (status == null) return false;
        String s = status.trim().toLowerCase(Locale.ROOT);
        return "finalized".equals(s)
                || isProcessingStatus(s)
                || isTerminalStatus(s);
    }

    /**
     * Returns a new list sorted strictly by original {@code upload_index} ascending.
     */
    public static List<CollectionResponse.CollectionImage> sortByUploadIndex(
            List<CollectionResponse.CollectionImage> images) {
        List<CollectionResponse.CollectionImage> copy = new ArrayList<>();
        if (images != null) {
            for (CollectionResponse.CollectionImage img : images) {
                if (img != null) copy.add(img);
            }
        }
        Collections.sort(copy, Comparator.comparingInt(a -> a.uploadIndex));
        return copy;
    }

    public static int countReviewed(List<CollectionResponse.CollectionImage> images) {
        if (images == null) return 0;
        int count = 0;
        for (CollectionResponse.CollectionImage img : images) {
            if (img != null && img.isReviewed()) count++;
        }
        return count;
    }

    public static int countApproved(List<CollectionResponse.CollectionImage> images) {
        if (images == null) return 0;
        int count = 0;
        for (CollectionResponse.CollectionImage img : images) {
            if (img != null && img.isApproved()) count++;
        }
        return count;
    }

    public static int countRejected(List<CollectionResponse.CollectionImage> images) {
        if (images == null) return 0;
        int count = 0;
        for (CollectionResponse.CollectionImage img : images) {
            if (img != null && img.isRejected()) count++;
        }
        return count;
    }

    public static int findFirstUnreviewedIndex(List<CollectionResponse.CollectionImage> images) {
        if (images == null) return -1;
        for (int i = 0; i < images.size(); i++) {
            CollectionResponse.CollectionImage img = images.get(i);
            if (img != null && !img.isReviewed()) {
                return i;
            }
        }
        return -1;
    }

    public static int findIndexByImageId(
            List<CollectionResponse.CollectionImage> images,
            String imageId) {
        if (images == null || imageId == null) return -1;
        for (int i = 0; i < images.size(); i++) {
            CollectionResponse.CollectionImage img = images.get(i);
            if (img != null && imageId.equals(img.imageId)) {
                return i;
            }
        }
        return -1;
    }

    public static String formatReviewProgress(
            CollectionResponse.ReviewProgress serverProgress,
            List<CollectionResponse.CollectionImage> images) {
        int total;
        int reviewed;
        if (serverProgress != null && serverProgress.total > 0) {
            total = serverProgress.total;
            reviewed = serverProgress.reviewed;
        } else {
            total = images != null ? images.size() : 0;
            reviewed = countReviewed(images);
        }
        return "Review progress: " + reviewed + " / " + total;
    }

    public static String formatImagePosition(int zeroBasedIndex, int total) {
        if (total <= 0) {
            return "Image 0 of 0";
        }
        int clamped = Math.max(0, Math.min(total - 1, zeroBasedIndex));
        return "Image " + (clamped + 1) + " of " + total;
    }
}
