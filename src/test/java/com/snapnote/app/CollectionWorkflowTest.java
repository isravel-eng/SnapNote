package com.snapnote.app;

import com.snapnote.app.data.PendingUploadItem;
import com.snapnote.app.network.CollectionImageDetailResponse;
import com.snapnote.app.network.CollectionProgressResponse;
import com.snapnote.app.network.CollectionRequests;
import com.snapnote.app.network.CollectionResponse;
import com.snapnote.app.network.CollectionUploadResponse;
import com.snapnote.app.network.DownloadResult;
import com.snapnote.app.network.ProcessStartResponse;
import com.snapnote.app.network.SnapNoteApi;
import com.snapnote.app.network.UploadSource;
import com.snapnote.app.repository.CollectionRepository;
import com.snapnote.app.util.CollectionStateHelper;
import com.snapnote.app.util.PreviewDebouncer;

import org.junit.Test;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

import okhttp3.Call;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class CollectionWorkflowTest {

    @Test
    public void partitionSplitsIntoMaxChunksOfTen() {
        List<Integer> items = new ArrayList<>();
        for (int i = 0; i < 25; i++) items.add(i);

        List<List<Integer>> chunks = CollectionRepository.partition(items, 10);
        assertEquals(3, chunks.size());
        assertEquals(10, chunks.get(0).size());
        assertEquals(10, chunks.get(1).size());
        assertEquals(5, chunks.get(2).size());
    }

    @Test
    public void retryRetainsStableClientUploadIdAcrossFailures() {
        PendingUploadItem p1 = PendingUploadItem.create("content://1", "a.jpg", "image/jpeg", 10, 0);
        PendingUploadItem p2 = PendingUploadItem.create("content://2", "b.jpg", "image/jpeg", 10, 1);
        String originalId1 = p1.clientUploadId;
        String originalId2 = p2.clientUploadId;

        List<String> seenFirstAttempt = new ArrayList<>();
        List<String> seenSecondAttempt = new ArrayList<>();

        SnapNoteApi failingApi = new StubApi() {
            @Override
            public CollectionUploadResponse uploadCollectionImages(
                    String collectionId, List<UploadSource> sources) throws IOException {
                for (UploadSource s : sources) seenFirstAttempt.add(s.getClientUploadId());
                throw new IOException("Transient network error");
            }
        };

        CollectionRepository failingRepo = new CollectionRepository(failingApi);
        CollectionRepository.UploadBatchSummary first = failingRepo.uploadPendingInChunks(
                "col_1", Arrays.asList(p1, p2), CollectionWorkflowTest::dummySource, null);
        assertEquals(2, first.failedCount);
        assertEquals(PendingUploadItem.STATUS_FAILED, p1.status);
        assertEquals(PendingUploadItem.STATUS_FAILED, p2.status);

        SnapNoteApi succeedingApi = new StubApi() {
            @Override
            public CollectionUploadResponse uploadCollectionImages(
                    String collectionId, List<UploadSource> sources) {
                CollectionUploadResponse resp = new CollectionUploadResponse();
                resp.results = new ArrayList<>();
                for (int i = 0; i < sources.size(); i++) {
                    UploadSource s = sources.get(i);
                    seenSecondAttempt.add(s.getClientUploadId());
                    CollectionUploadResponse.UploadItemResult r = new CollectionUploadResponse.UploadItemResult();
                    r.clientUploadId = s.getClientUploadId();
                    r.imageId = "img_" + i;
                    r.uploadIndex = i;
                    r.status = "accepted";
                    resp.results.add(r);
                }
                return resp;
            }
        };

        CollectionRepository retryRepo = new CollectionRepository(succeedingApi);
        CollectionRepository.UploadBatchSummary second = retryRepo.uploadPendingInChunks(
                "col_1", Arrays.asList(p1, p2), CollectionWorkflowTest::dummySource, null);
        assertEquals(2, second.acceptedCount);
        assertEquals(0, second.failedCount);
        assertEquals(Arrays.asList(originalId1, originalId2), seenFirstAttempt);
        assertEquals(seenFirstAttempt, seenSecondAttempt);
    }

    @Test
    public void repositoryPreservesServerUploadIndexOverChunkLocalIndex() {
        PendingUploadItem appended = PendingUploadItem.create("content://5", "late.jpg", "image/jpeg", 10, 5);

        SnapNoteApi api = new StubApi() {
            @Override
            public CollectionUploadResponse uploadCollectionImages(
                    String collectionId, List<UploadSource> sources) {
                CollectionUploadResponse resp = new CollectionUploadResponse();
                resp.results = new ArrayList<>();
                CollectionUploadResponse.UploadItemResult r = new CollectionUploadResponse.UploadItemResult();
                r.index = 0; // chunk-local position
                r.clientUploadId = appended.clientUploadId;
                r.status = "accepted";
                r.image = image("img_5", 5, "in_review"); // persistent collection upload_index
                resp.results.add(r);
                return resp;
            }
        };

        CollectionRepository repo = new CollectionRepository(api);
        CollectionRepository.UploadBatchSummary summary = repo.uploadPendingInChunks(
                "col_1", Arrays.asList(appended), CollectionWorkflowTest::dummySource, null);

        assertEquals(1, summary.acceptedCount);
        assertEquals("img_5", appended.serverImageId);
        assertEquals(5, appended.uploadIndex);
    }

    @Test
    public void repositoryUploadsFifteenItemsAcrossTwoChunks() {
        List<PendingUploadItem> fifteen = new ArrayList<>();
        for (int i = 0; i < 15; i++) {
            fifteen.add(PendingUploadItem.create("content://" + i, "f" + i + ".jpg", "image/jpeg", 10, i));
        }
        List<Integer> chunkSizes = new ArrayList<>();
        SnapNoteApi api = new StubApi() {
            @Override
            public CollectionUploadResponse uploadCollectionImages(
                    String collectionId, List<UploadSource> sources) {
                chunkSizes.add(sources.size());
                CollectionUploadResponse resp = new CollectionUploadResponse();
                resp.results = new ArrayList<>();
                for (int i = 0; i < sources.size(); i++) {
                    CollectionUploadResponse.UploadItemResult r = new CollectionUploadResponse.UploadItemResult();
                    r.index = i;
                    r.clientUploadId = sources.get(i).getClientUploadId();
                    r.status = "accepted";
                    r.image = image("img_" + chunkSizes.size() + "_" + i, i, "in_review");
                    resp.results.add(r);
                }
                return resp;
            }
        };

        CollectionRepository.UploadBatchSummary summary =
                new CollectionRepository(api).uploadPendingInChunks(
                        "col_1", fifteen, CollectionWorkflowTest::dummySource, null);
        assertEquals(Arrays.asList(10, 5), chunkSizes);
        assertEquals(15, summary.acceptedCount);
        assertEquals(0, summary.failedCount);
    }

    @Test
    public void sortingAndReviewProgressPreserveUploadIndexOrder() {
        CollectionResponse.CollectionImage i2 = image("id2", 2, "approved");
        CollectionResponse.CollectionImage i0 = image("id0", 0, "pending_review");
        CollectionResponse.CollectionImage i1 = image("id1", 1, "rejected");

        List<CollectionResponse.CollectionImage> sorted =
                CollectionStateHelper.sortByUploadIndex(Arrays.asList(i2, i0, i1));
        assertEquals("id0", sorted.get(0).imageId);
        assertEquals("id1", sorted.get(1).imageId);
        assertEquals("id2", sorted.get(2).imageId);

        assertEquals(2, CollectionStateHelper.countReviewed(sorted));
        assertEquals(1, CollectionStateHelper.countApproved(sorted));
        assertEquals(1, CollectionStateHelper.countRejected(sorted));
        assertEquals(0, CollectionStateHelper.findFirstUnreviewedIndex(sorted));
        assertEquals("Review progress: 2 / 3", CollectionStateHelper.formatReviewProgress(null, sorted));
        assertEquals("Image 1 of 3", CollectionStateHelper.formatImagePosition(0, 3));
        assertEquals("Image 3 of 3", CollectionStateHelper.formatImagePosition(2, 3));
        assertEquals("Image 3 of 3", CollectionStateHelper.formatImagePosition(99, 3));
        assertEquals("Image 0 of 0", CollectionStateHelper.formatImagePosition(0, 0));
    }

    @Test
    public void appendingImagesPreservesExistingApprovalsAndUploadIndices() {
        List<CollectionResponse.CollectionImage> initial = new ArrayList<>();
        initial.add(image("img_a", 0, "approved"));
        initial.add(image("img_b", 1, "rejected"));
        initial.add(image("img_c", 2, "approved"));

        // Backend appends new images at indices 3 and 4 without mutating existing ones.
        List<CollectionResponse.CollectionImage> afterAppend = new ArrayList<>(initial);
        afterAppend.add(image("img_e", 4, "pending_review"));
        afterAppend.add(image("img_d", 3, "pending_review"));

        List<CollectionResponse.CollectionImage> sorted =
                CollectionStateHelper.sortByUploadIndex(afterAppend);

        assertEquals(5, sorted.size());
        assertEquals("img_a", sorted.get(0).imageId);
        assertTrue(sorted.get(0).isApproved());
        assertEquals("img_b", sorted.get(1).imageId);
        assertTrue(sorted.get(1).isRejected());
        assertEquals("img_c", sorted.get(2).imageId);
        assertTrue(sorted.get(2).isApproved());
        assertEquals("img_d", sorted.get(3).imageId);
        assertFalse(sorted.get(3).isReviewed());
        assertEquals("img_e", sorted.get(4).imageId);
        assertFalse(sorted.get(4).isReviewed());

        assertEquals("Review progress: 3 / 5", CollectionStateHelper.formatReviewProgress(null, sorted));
        assertEquals(3, CollectionStateHelper.findFirstUnreviewedIndex(sorted));
    }

    @Test
    public void terminalAndProcessingStatusDetection() {
        assertTrue(CollectionStateHelper.isTerminalStatus("completed"));
        assertTrue(CollectionStateHelper.isTerminalStatus("partially_completed"));
        assertTrue(CollectionStateHelper.isTerminalStatus("failed"));
        assertFalse(CollectionStateHelper.isTerminalStatus("processing"));
        assertFalse(CollectionStateHelper.isTerminalStatus("queued"));
        assertTrue(CollectionStateHelper.isProcessingStatus("queued"));
        assertTrue(CollectionStateHelper.isProcessingStatus("processing"));
        assertTrue(CollectionStateHelper.isReviewableStatus("reviewing"));
        assertFalse(CollectionStateHelper.isReviewableStatus("completed"));
    }

    @Test
    public void previewDebouncerCoalescesRapidCallsAndInvalidatesStaleToken() throws Exception {
        PreviewDebouncer debouncer = new PreviewDebouncer(250L);
        AtomicInteger runs = new AtomicInteger(0);
        AtomicLong executedToken = new AtomicLong(-1);
        CountDownLatch latch = new CountDownLatch(1);

        long t1 = debouncer.schedule(token -> {
            runs.incrementAndGet();
            executedToken.set(token);
            latch.countDown();
        });
        long t2 = debouncer.schedule(token -> {
            runs.incrementAndGet();
            executedToken.set(token);
            latch.countDown();
        });
        long t3 = debouncer.schedule(token -> {
            runs.incrementAndGet();
            executedToken.set(token);
            latch.countDown();
        });

        assertFalse(debouncer.isCurrent(t1));
        assertFalse(debouncer.isCurrent(t2));
        assertTrue(debouncer.isCurrent(t3));

        assertTrue(latch.await(1500, TimeUnit.MILLISECONDS));
        assertEquals(1, runs.get());
        assertEquals(t3, executedToken.get());

        debouncer.invalidate();
        assertFalse(debouncer.isCurrent(t3));
        debouncer.shutdown();
    }

    private static CollectionResponse.CollectionImage image(String id, int uploadIndex, String reviewStatus) {
        CollectionResponse.CollectionImage img = new CollectionResponse.CollectionImage();
        img.imageId = id;
        img.uploadIndex = uploadIndex;
        img.reviewStatus = reviewStatus;
        return img;
    }

    private static UploadSource dummySource(PendingUploadItem item) {
        return new UploadSource() {
            @Override public String getClientUploadId() { return item.clientUploadId; }
            @Override public String getFilename() { return item.filename; }
            @Override public String getMimeType() { return item.mimeType; }
            @Override public long getContentLength() { return 0; }
            @Override public InputStream openInputStream() { return new ByteArrayInputStream(new byte[0]); }
        };
    }

    private abstract static class StubApi implements SnapNoteApi {
        @Override public CollectionResponse createCollection(String name) { return null; }
        @Override public CollectionResponse getCollection(String collectionId) { return null; }
        @Override public CollectionProgressResponse getCollectionProgress(String collectionId) { return null; }
        @Override public CollectionImageDetailResponse getCollectionImage(String c, String i) { return null; }
        @Override public void downloadOriginalImage(String c, String i, OutputStream d) {}
        @Override public void downloadReviewImage(String c, String i, OutputStream d) {}
        @Override public Call createPreviewCall(String c, String i, CollectionRequests.PreviewRequest r) { return null; }
        @Override public void executePreview(Call call, OutputStream dest) {}
        @Override public CollectionImageDetailResponse approveImage(String c, String i, CollectionRequests.ApprovalRequest r) { return null; }
        @Override public CollectionImageDetailResponse rejectImage(String c, String i) { return null; }
        @Override public CollectionResponse finalizeCollection(String c, CollectionRequests.FinalizeRequest r) { return null; }
        @Override public ProcessStartResponse startProcessing(String c) { return null; }
        @Override public DownloadResult downloadPptx(String c, String f, OutputStream d) { return null; }
        @Override public void deleteCollection(String c) {}
        @Override public void downloadUrl(String u, OutputStream d) {}
    }
}
