package com.snapnote.app;

import com.snapnote.app.network.ApiConfig;
import com.snapnote.app.network.ApiException;
import com.snapnote.app.network.CollectionImageDetailResponse;
import com.snapnote.app.network.CollectionProgressResponse;
import com.snapnote.app.network.CollectionRequests;
import com.snapnote.app.network.CollectionResponse;
import com.snapnote.app.network.CollectionUploadResponse;
import com.snapnote.app.network.CornerPoint;
import com.snapnote.app.network.DownloadResult;
import com.snapnote.app.network.OkHttpSnapNoteApi;
import com.snapnote.app.network.ProcessStartResponse;
import com.snapnote.app.network.UploadSource;
import com.snapnote.app.util.CornerLabels;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

import okhttp3.Call;
import okhttp3.OkHttpClient;
import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.MockWebServer;
import okhttp3.mockwebserver.RecordedRequest;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

public class CollectionApiAndModelsTest {

    private MockWebServer     server;
    private OkHttpSnapNoteApi api;

    @Before
    public void setUp() throws IOException {
        server = new MockWebServer();
        server.start();
        api = new OkHttpSnapNoteApi(new OkHttpClient(), server.url("/").toString());
    }

    @After
    public void tearDown() throws IOException {
        server.shutdown();
    }

    @Test
    public void apiConfigUsesBuildConfigBaseUrlAndDefinesThumbnailAndSlideshowConstants() {
        assertEquals(BuildConfig.API_BASE_URL, ApiConfig.BASE_URL);
        assertEquals(ApiConfig.ensureTrailingSlash(BuildConfig.API_BASE_URL), ApiConfig.getBaseUrl());
        assertEquals(
                "api/v1/collections/col_1/images/img_2/thumbnail",
                String.format(ApiConfig.COLLECTION_IMAGE_THUMBNAIL, "col_1", "img_2"));
        assertEquals(4000L, ApiConfig.STAGE_SLIDESHOW_INTERVAL_MS);
    }

    @Test
    public void resolveUrlHandlesRelativeLeadingSlashAndAbsoluteUrls() {
        assertEquals(
                "http://example.com:8000/api/v1/collections/c1",
                ApiConfig.resolveUrl("http://example.com:8000", "/api/v1/collections/c1"));
        assertEquals(
                "http://example.com:8000/api/v1/collections/c1",
                ApiConfig.resolveUrl("http://example.com:8000/", "api/v1/collections/c1"));
        assertEquals(
                "https://cdn.snapnote.test/img.jpg",
                ApiConfig.resolveUrl("http://example.com:8000/", "https://cdn.snapnote.test/img.jpg"));
        assertNull(ApiConfig.resolveUrl("http://example.com:8000/", null));
    }

    @Test
    public void contentDispositionParserSupportsQuotedPlainAndUtf8() {
        assertEquals(
                "Lecture_1.pptx",
                ApiConfig.extractFilenameFromContentDisposition(
                        "attachment; filename=\"Lecture_1.pptx\"", "fallback.pptx"));
        assertEquals(
                "Math Notes.pptx",
                ApiConfig.extractFilenameFromContentDisposition(
                        "attachment; filename*=UTF-8''Math%20Notes.pptx", "fallback.pptx"));
        assertEquals(
                "safe.pptx",
                ApiConfig.extractFilenameFromContentDisposition(
                        "attachment; filename=safe.pptx", "fallback.pptx"));
        assertEquals(
                "fallback.pptx",
                ApiConfig.extractFilenameFromContentDisposition("", "fallback.pptx"));
        assertEquals(
                "dir_file.pptx",
                ApiConfig.extractFilenameFromContentDisposition(
                        "attachment; filename=\"dir/file.pptx\"", "fallback.pptx"));
    }

    @Test
    public void createCollectionPostsToExpectedEndpoint() throws Exception {
        server.enqueue(new MockResponse()
                .setResponseCode(201)
                .setBody("{\"success\":true,\"collection_id\":\"col_123\",\"name\":\"Physics\",\"status\":\"reviewing\",\"collection_revision\":1}"));

        CollectionResponse resp = api.createCollection("Physics");
        RecordedRequest req = server.takeRequest();

        assertEquals("POST", req.getMethod());
        assertEquals("/api/v1/collections", req.getPath());
        assertTrue(req.getBody().readUtf8().contains("\"name\":\"Physics\""));
        assertEquals("col_123", resp.collectionId);
        assertEquals(1, resp.getRevisionOrZero());
    }

    @Test
    public void multipartUploadIncludesClientUploadIdsAndParsesMixedResults() throws Exception {
        server.enqueue(new MockResponse()
                .setResponseCode(200)
                .setBody("{\"success\":true,\"collection_id\":\"col_1\",\"results\":["
                        + "{\"client_upload_id\":\"u-1\",\"image_id\":\"img_1\",\"upload_index\":0,\"status\":\"accepted\"},"
                        + "{\"client_upload_id\":\"u-2\",\"image_id\":\"img_2\",\"upload_index\":1,\"status\":\"duplicate\"},"
                        + "{\"client_upload_id\":\"u-3\",\"status\":\"rejected\",\"message\":\"Bad format\"}"
                        + "]}"));

        UploadSource s1 = memorySource("u-1", "a.jpg", "image/jpeg", "bytes1");
        UploadSource s2 = memorySource("u-2", "b.jpg", "image/jpeg", "bytes2");
        UploadSource s3 = memorySource("u-3", "c.txt", "text/plain", "bytes3");

        CollectionUploadResponse resp = api.uploadCollectionImages("col_1", Arrays.asList(s1, s2, s3));
        RecordedRequest req = server.takeRequest();

        assertEquals("POST", req.getMethod());
        assertEquals("/api/v1/collections/col_1/images", req.getPath());
        String body = req.getBody().readUtf8();
        assertTrue(body.contains("u-1"));
        assertTrue(body.contains("u-2"));
        assertTrue(body.contains("u-3"));
        assertEquals(3, resp.results.size());
        assertEquals("accepted", resp.results.get(0).status);
        assertEquals("duplicate", resp.results.get(1).status);
        assertEquals("rejected", resp.results.get(2).status);
        assertEquals("Bad format", resp.results.get(2).getResolvedMessage());
    }

    @Test
    public void parsesCornerArrayAndObjectFormsAndNullableSegmentedOutput() throws Exception {
        String json = "{"
                + "\"success\":true,\"collection_id\":\"col_9\",\"status\":\"completed\",\"collection_revision\":4,"
                + "\"images\":[{"
                + "  \"image_id\":\"img_9\",\"upload_index\":0,\"review_status\":\"approved\",\"processing_status\":\"completed\","
                + "  \"review_revision\":2,"
                + "  \"detected_corners\":[[10,20],[210,20],[210,120],[10,120]],"
                + "  \"suggested_corners\":[{\"x\":12,\"y\":22},{\"x\":208,\"y\":22},{\"x\":208,\"y\":118},{\"x\":12,\"y\":118}],"
                + "  \"outputs\":{\"original\":\"/o\",\"rectified\":\"/r\",\"enhanced\":\"/e\",\"segmented\":null,\"compressed\":\"/c\"}"
                + "}]}";

        server.enqueue(new MockResponse().setResponseCode(200).setBody(json));
        CollectionResponse resp = api.getCollection("col_9");
        CollectionResponse.CollectionImage img = resp.images.get(0);

        assertEquals(4, img.detectedCorners.size());
        assertEquals(10f, img.detectedCorners.get(0).x, 0.01f);
        assertEquals(20f, img.detectedCorners.get(0).y, 0.01f);
        assertEquals(4, img.suggestedCorners.size());
        assertEquals(12f, img.suggestedCorners.get(0).x, 0.01f);
        assertNull(img.outputs.segmented);
        assertEquals("/c", img.outputs.bestThumbnailUrl());
    }

    @Test
    public void approvalPreviewRejectFinalizeProcessAndDeleteEndpointsMatchContract() throws Exception {
        // Preview
        server.enqueue(new MockResponse().setResponseCode(200).setBody("PREVIEW_JPEG"));
        Call previewCall = api.createPreviewCall(
                "c1", "i1",
                new CollectionRequests.PreviewRequest(
                        Arrays.asList(
                                new CornerPoint(0, 0),
                                new CornerPoint(100, 0),
                                new CornerPoint(100, 80),
                                new CornerPoint(0, 80)),
                        CornerLabels.COORDINATE_SPACE_DECODED_PIXELS));
        ByteArrayOutputStream previewOut = new ByteArrayOutputStream();
        api.executePreview(previewCall, previewOut);
        RecordedRequest prevReq = server.takeRequest();
        assertEquals("POST", prevReq.getMethod());
        assertEquals("/api/v1/collections/c1/images/i1/preview", prevReq.getPath());
        String prevBody = prevReq.getBody().readUtf8();
        assertFalse("PreviewRequest must not send forbidden corner_order", prevBody.contains("corner_order"));
        assertTrue("Corners must serialize as [x, y] pairs", prevBody.contains("[[0.0,0.0],[100.0,0.0],[100.0,80.0],[0.0,80.0]]"));
        assertEquals("PREVIEW_JPEG", previewOut.toString(StandardCharsets.UTF_8.name()));

        // Approve
        server.enqueue(new MockResponse().setResponseCode(200)
                .setBody("{\"success\":true,\"image\":{\"image_id\":\"i1\",\"review_status\":\"approved\"}}"));
        CollectionImageDetailResponse appResp = api.approveImage(
                "c1", "i1", CollectionRequests.ApprovalRequest.withDetectedCorners(1, "req-1"));
        RecordedRequest appReq = server.takeRequest();
        assertEquals("PUT", appReq.getMethod());
        assertEquals("/api/v1/collections/c1/images/i1/approval", appReq.getPath());
        String appBody = appReq.getBody().readUtf8();
        assertTrue(appBody.contains("\"use_detected_corners\":true"));
        assertFalse("ApprovalRequest must not send forbidden corner_order", appBody.contains("corner_order"));
        assertFalse("ApprovalRequest must not send forbidden client_request_id", appBody.contains("client_request_id"));
        assertTrue(appResp.resolvedImage().isApproved());

        // Approve with manual corners
        server.enqueue(new MockResponse().setResponseCode(200)
                .setBody("{\"success\":true,\"image\":{\"image_id\":\"i1\",\"review_status\":\"approved\"}}"));
        api.approveImage(
                "c1", "i1",
                CollectionRequests.ApprovalRequest.withManualCorners(
                        Arrays.asList(
                                new CornerPoint(10, 10),
                                new CornerPoint(90, 10),
                                new CornerPoint(90, 70),
                                new CornerPoint(10, 70)),
                        CornerLabels.COORDINATE_SPACE_DECODED_PIXELS,
                        1));
        RecordedRequest manualAppReq = server.takeRequest();
        String manualAppBody = manualAppReq.getBody().readUtf8();
        assertFalse(manualAppBody.contains("corner_order"));
        assertFalse(manualAppBody.contains("client_request_id"));
        assertTrue(manualAppBody.contains("[[10.0,10.0],[90.0,10.0],[90.0,70.0],[10.0,70.0]]"));

        // Reject
        server.enqueue(new MockResponse().setResponseCode(200)
                .setBody("{\"success\":true,\"image\":{\"image_id\":\"i2\",\"review_status\":\"rejected\"}}"));
        api.rejectImage("c1", "i2");
        RecordedRequest rejReq = server.takeRequest();
        assertEquals("DELETE", rejReq.getMethod());
        assertEquals("/api/v1/collections/c1/images/i2", rejReq.getPath());

        // Finalize
        server.enqueue(new MockResponse().setResponseCode(200)
                .setBody("{\"success\":true,\"collection_id\":\"c1\",\"status\":\"finalized\",\"collection_revision\":5}"));
        api.finalizeCollection("c1", new CollectionRequests.FinalizeRequest(4));
        RecordedRequest finReq = server.takeRequest();
        assertEquals("POST", finReq.getMethod());
        assertEquals("/api/v1/collections/c1/finalize", finReq.getPath());
        String finBody = finReq.getBody().readUtf8();
        assertTrue(finBody.contains("\"unreviewed_policy\":\"error\""));
        assertTrue(finBody.contains("\"expected_revision\":4"));

        // Process (202 Accepted)
        server.enqueue(new MockResponse().setResponseCode(202)
                .setBody("{\"success\":true,\"collection_id\":\"c1\",\"status\":\"queued\"}"));
        ProcessStartResponse started = api.startProcessing("c1");
        RecordedRequest procReq = server.takeRequest();
        assertEquals("POST", procReq.getMethod());
        assertEquals("/api/v1/collections/c1/process", procReq.getPath());
        assertTrue(Boolean.TRUE.equals(started.accepted));
        assertEquals("queued", started.status);

        // Progress
        server.enqueue(new MockResponse().setResponseCode(200)
                .setBody("{\"collection_id\":\"c1\",\"status\":\"processing\",\"total\":5,\"completed\":2,\"failed\":1,\"queued\":1,\"processing\":1,\"rejected\":0,\"percentage\":60}"));
        CollectionProgressResponse prog = api.getCollectionProgress("c1");
        RecordedRequest progReq = server.takeRequest();
        assertEquals("GET", progReq.getMethod());
        assertEquals("/api/v1/collections/c1/progress", progReq.getPath());
        assertEquals(60, prog.getPercentageInt());
        assertEquals(2, prog.getCompletedCount());
        assertEquals(1, prog.getFailedCount());

        // Delete collection
        server.enqueue(new MockResponse().setResponseCode(204));
        api.deleteCollection("c1");
        RecordedRequest delReq = server.takeRequest();
        assertEquals("DELETE", delReq.getMethod());
        assertEquals("/api/v1/collections/c1", delReq.getPath());
    }

    @Test
    public void downloadPptxReadsFilenameAndPartialExportHeaders() throws Exception {
        server.enqueue(new MockResponse()
                .setResponseCode(200)
                .addHeader("Content-Type", ApiConfig.MIME_PPTX)
                .addHeader("Content-Disposition", "attachment; filename=\"NotesDeck.pptx\"")
                .addHeader(ApiConfig.HEADER_EXPORT_PARTIAL, "true")
                .addHeader(ApiConfig.HEADER_EXPORT_EXCLUDED, "2")
                .setBody("PK_FAKE_PPTX_BYTES"));

        ByteArrayOutputStream dest = new ByteArrayOutputStream();
        DownloadResult result = api.downloadPptx("c1", "fallback.pptx", dest);
        RecordedRequest req = server.takeRequest();

        assertEquals("GET", req.getMethod());
        assertEquals("/api/v1/collections/c1/download/pptx", req.getPath());
        assertEquals("NotesDeck.pptx", result.filename);
        assertTrue(result.exportPartial);
        assertEquals(2, result.excludedCount);
        assertEquals("PK_FAKE_PPTX_BYTES", dest.toString(StandardCharsets.UTF_8.name()));
    }

    @Test
    public void parsesStandardErrorEnvelopeForUnreviewedImages() throws Exception {
        server.enqueue(new MockResponse()
                .setResponseCode(409)
                .setBody("{\"success\":false,\"error\":{\"code\":\"UNREVIEWED_IMAGES\",\"message\":\"2 images remain unreviewed\",\"details\":{\"unreviewed_image_ids\":[\"img_2\",\"img_4\"]}}}"));
        try {
            api.finalizeCollection("c1", new CollectionRequests.FinalizeRequest(2));
            fail("Expected ApiException");
        } catch (ApiException e) {
            assertEquals(409, e.getHttpCode());
            assertTrue(e.isUnreviewedImages());
            assertEquals(Arrays.asList("img_2", "img_4"), e.getUnreviewedImageIds());
        }
    }

    @Test
    public void parsesAllDocumentedErrorCodesWithoutCrashing() {
        ApiException noApproved = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 409, "{\"success\":false,\"error\":{\"code\":\"NO_APPROVED_IMAGES\",\"message\":\"none\"}}");
        assertTrue(noApproved.isNoApprovedImages());

        ApiException noCorners = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 400, "{\"success\":false,\"error\":{\"code\":\"NO_DETECTED_CORNERS\",\"message\":\"none\"}}");
        assertTrue(noCorners.isNoDetectedCorners());

        ApiException revConflict = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 409, "{\"success\":false,\"error\":{\"code\":\"REVISION_CONFLICT\",\"message\":\"stale\"}}");
        assertTrue(revConflict.isRevisionConflict());

        ApiException notReviewable = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 409, "{\"success\":false,\"error\":{\"code\":\"COLLECTION_NOT_REVIEWABLE\",\"message\":\"closed\"}}");
        assertTrue(notReviewable.isNotReviewable());

        ApiException exportIncomplete = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 409, "{\"success\":false,\"error\":{\"code\":\"EXPORT_INCOMPLETE\",\"message\":\"partial\"}}");
        assertTrue(exportIncomplete.isExportIncomplete());

        ApiException noExportable = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 404, "{\"success\":false,\"error\":{\"code\":\"NO_EXPORTABLE_IMAGES\",\"message\":\"empty\"}}");
        assertTrue(noExportable.isNoExportableImages());

        ApiException cornerErr = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 400, "{\"success\":false,\"error\":{\"code\":\"CORNER_SELF_INTERSECTING\",\"message\":\"crossed\"}}");
        assertTrue(cornerErr.isCornerValidationError());

        ApiException fastapi422 = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 422, "{\"detail\":[{\"msg\":\"Field required\"}]}");
        assertEquals("Field required", fastapi422.getUserMessage());

        ApiException server500 = OkHttpSnapNoteApi.parseErrorBody(
                api.getGson(), 500, "<html>Internal Server Error</html>");
        assertFalse(server500.getUserMessage().contains("<html>"));
    }

    @Test
    public void parsesLiveBackend201Accepted200DuplicateAndMixedUploadResponses() throws Exception {
        String liveAccepted201 = "{\"success\":true,\"collection_id\":\"77e86bcaa10847cf8be219a3ae81658a\","
                + "\"revision\":2,\"results\":[{\"index\":0,\"client_upload_id\":\"cid-diag-001\","
                + "\"filename\":\"diag1.jpg\",\"status\":\"accepted\",\"image\":{"
                + "\"image_id\":\"0a197c72b5d74aad9085041531ee70bf\",\"upload_index\":0,\"display_position\":1,"
                + "\"client_upload_id\":\"cid-diag-001\",\"original_filename\":\"diag1.jpg\","
                + "\"review_status\":\"in_review\",\"processing_status\":\"not_started\","
                + "\"review_revision\":1,\"manual_corners_used\":false,"
                + "\"original\":{\"image_id\":\"0a197c72b5d74aad9085041531ee70bf\",\"original_filename\":\"diag1.jpg\","
                + "\"format\":\"JPEG\",\"extension\":\"jpg\",\"width\":120,\"height\":120,\"channels\":3,\"size_bytes\":1906,\"raw_image_size_bytes\":43200},"
                + "\"review\":{\"coordinate_space\":\"decoded_pixels\",\"corner_order\":[\"top_left\",\"top_right\",\"bottom_right\",\"bottom_left\"],"
                + "\"decoded\":{\"width\":120,\"height\":120},"
                + "\"review_image\":{\"url\":\"/api/v1/collections/77e86bcaa10847cf8be219a3ae81658a/images/0a197c72b5d74aad9085041531ee70bf/review-image\",\"width\":120,\"height\":120,\"scale\":1.0},"
                + "\"detection\":{\"status\":\"detected\",\"score\":0.516,\"area_ratio\":0.7224,\"confidence\":\"high\",\"method\":\"canny_contour_quad\",\"detector_version\":\"rectify.canny-quad.v1\",\"warning\":null},"
                + "\"detected_corners\":[[10.0,9.0],[111.0,10.0],[110.0,111.0],[9.0,110.0]],"
                + "\"suggested_corners\":[[10.0,9.0],[111.0,10.0],[110.0,111.0],[9.0,110.0]],"
                + "\"suggested_corners_source\":\"auto_detected\",\"requires_manual_adjustment\":false,"
                + "\"approved_corners\":null,\"corners_source\":null,\"corners_user_adjusted\":false,\"reviewed_at\":null,"
                + "\"preview_url\":\"/api/v1/collections/77e86bcaa10847cf8be219a3ae81658a/images/0a197c72b5d74aad9085041531ee70bf/preview\"},"
                + "\"variants\":[\"original\"],"
                + "\"outputs\":{\"original\":\"/api/v1/collections/77e86bcaa10847cf8be219a3ae81658a/images/0a197c72b5d74aad9085041531ee70bf/original\",\"rectified\":null,\"enhanced\":null,\"segmented\":null,\"compressed\":null},"
                + "\"thumbnail_url\":\"/api/v1/collections/77e86bcaa10847cf8be219a3ae81658a/images/0a197c72b5d74aad9085041531ee70bf/thumbnail\","
                + "\"metrics\":null,\"warnings\":[],\"error\":null,\"timeline\":null,\"stages\":null},\"error\":null}],"
                + "\"counts\":{\"uploaded\":1,\"in_review\":1,\"approved\":0,\"rejected\":0,\"queued\":0,\"processing\":0,\"completed\":0,\"failed\":0},"
                + "\"review_progress\":{\"reviewed\":0,\"total\":1,\"label\":\"0 / 1 images reviewed\",\"all_reviewed\":false}}";

        server.enqueue(new MockResponse().setResponseCode(201)
                .addHeader("Content-Type", "application/json")
                .setBody(liveAccepted201));

        CollectionUploadResponse accepted = api.uploadCollectionImages(
                "77e86bcaa10847cf8be219a3ae81658a",
                Arrays.asList(memorySource("cid-diag-001", "diag1.jpg", "image/jpeg", "jpegdata")));
        RecordedRequest uploadReq = server.takeRequest();
        assertEquals("POST", uploadReq.getMethod());
        assertEquals("/api/v1/collections/77e86bcaa10847cf8be219a3ae81658a/images", uploadReq.getPath());
        String rawReq = uploadReq.getBody().readUtf8();
        assertTrue(rawReq.contains("name=\"files\""));
        assertTrue(rawReq.contains("name=\"client_upload_ids\""));
        assertTrue(rawReq.contains("cid-diag-001"));

        assertNotNull(accepted);
        assertEquals(Integer.valueOf(2), accepted.collectionRevision);
        assertEquals(1, accepted.results.size());
        CollectionUploadResponse.UploadItemResult item = accepted.results.get(0);
        assertEquals("accepted", item.status);
        assertEquals(Integer.valueOf(0), item.index);
        assertEquals("0a197c72b5d74aad9085041531ee70bf", item.getResolvedImageId());
        assertEquals(Integer.valueOf(0), item.getResolvedUploadIndex());
        assertNotNull(item.image);
        assertEquals(Arrays.asList("original"), item.image.variants);
        assertNotNull(item.image.outputs);
        assertTrue(item.image.hasUsableDetectedCorners());
        assertEquals(10f, item.image.effectiveDetectedCorners().get(0).x, 0.01f);
        assertEquals("decoded_pixels", item.image.effectiveCoordinateSpace());
        assertEquals(Boolean.FALSE, item.image.effectiveRequiresManualAdjustment());
        assertNotNull(item.image.effectiveReviewImage());
        assertEquals(120, item.image.effectiveDecoded().width);
        assertEquals(
                "/api/v1/collections/77e86bcaa10847cf8be219a3ae81658a/images/0a197c72b5d74aad9085041531ee70bf/thumbnail",
                item.image.resolveThumbnailUrl());
        assertEquals(1, accepted.reviewProgress.total);
        assertEquals(Boolean.FALSE, accepted.reviewProgress.allReviewed);

        // HTTP 200 duplicate
        String liveDuplicate200 = liveAccepted201.replace("\"status\":\"accepted\"", "\"status\":\"duplicate\"");
        server.enqueue(new MockResponse().setResponseCode(200)
                .addHeader("Content-Type", "application/json")
                .setBody(liveDuplicate200));
        CollectionUploadResponse dup = api.uploadCollectionImages(
                "77e86bcaa10847cf8be219a3ae81658a",
                Arrays.asList(memorySource("cid-diag-001", "diag1.jpg", "image/jpeg", "jpegdata")));
        assertEquals("duplicate", dup.results.get(0).status);
        assertEquals("0a197c72b5d74aad9085041531ee70bf", dup.results.get(0).getResolvedImageId());

        // HTTP 201 mixed accepted + rejected
        String liveMixed201 = "{\"success\":true,\"collection_id\":\"c1\",\"revision\":3,\"results\":["
                + "{\"index\":0,\"client_upload_id\":\"u2\",\"filename\":\"ok.jpg\",\"status\":\"accepted\","
                + "\"image\":{\"image_id\":\"img_2\",\"upload_index\":4,\"original_filename\":\"ok.jpg\","
                + "\"review_status\":\"in_review\",\"processing_status\":\"not_started\",\"review_revision\":1,"
                + "\"variants\":[\"original\"],\"outputs\":{\"original\":\"/o\"}}},"
                + "{\"index\":1,\"client_upload_id\":\"ubad\",\"filename\":\"bad.txt\",\"status\":\"rejected\","
                + "\"image\":null,\"error\":{\"code\":\"INVALID_IMAGE\",\"message\":\"Invalid or corrupted image file.\",\"status_code\":400}}"
                + "],\"counts\":{\"uploaded\":2,\"in_review\":2},\"review_progress\":{\"reviewed\":0,\"total\":2,\"label\":\"0 / 2 images reviewed\",\"all_reviewed\":false}}";
        server.enqueue(new MockResponse().setResponseCode(201)
                .addHeader("Content-Type", "application/json")
                .setBody(liveMixed201));
        CollectionUploadResponse mixed = api.uploadCollectionImages(
                "c1",
                Arrays.asList(
                        memorySource("u2", "ok.jpg", "image/jpeg", "jpeg"),
                        memorySource("ubad", "bad.txt", "text/plain", "bad")));
        assertEquals(2, mixed.results.size());
        assertEquals(Integer.valueOf(4), mixed.results.get(0).getResolvedUploadIndex());
        assertEquals("rejected", mixed.results.get(1).status);
        assertNull(mixed.results.get(1).image);
        assertEquals("Invalid or corrupted image file.", mixed.results.get(1).getResolvedMessage());
        assertEquals(Integer.valueOf(400), mixed.results.get(1).error.statusCode);
    }

    @Test
    public void malformedJsonAndMissingOptionalFieldsHandledCleanly() throws Exception {
        // Missing optional fields (no review, no thumbnail_url, no variants)
        server.enqueue(new MockResponse().setResponseCode(201)
                .addHeader("Content-Type", "application/json")
                .setBody("{\"success\":true,\"collection_id\":\"c1\",\"revision\":1,\"results\":[{\"index\":0,\"filename\":\"a.jpg\",\"status\":\"accepted\",\"image\":{\"image_id\":\"i1\",\"upload_index\":0,\"original_filename\":\"a.jpg\",\"review_status\":\"in_review\",\"processing_status\":\"not_started\",\"review_revision\":1,\"outputs\":{}}}]}"));
        CollectionUploadResponse minimal = api.uploadCollectionImages(
                "c1", Arrays.asList(memorySource("u1", "a.jpg", "image/jpeg", "bytes")));
        assertEquals("i1", minimal.results.get(0).getResolvedImageId());
        assertNull(minimal.results.get(0).image.resolveThumbnailUrl());
        assertFalse(minimal.results.get(0).image.hasUsableDetectedCorners());

        // Malformed JSON reports HTTP code & Content-Type
        server.enqueue(new MockResponse().setResponseCode(201)
                .addHeader("Content-Type", "application/json")
                .setBody("{not valid json"));
        try {
            api.uploadCollectionImages("c1", Arrays.asList(memorySource("u1", "a.jpg", "image/jpeg", "bytes")));
            fail("Expected IOException for malformed JSON");
        } catch (IOException e) {
            assertTrue(e.getMessage().contains("HTTP 201"));
            assertTrue(e.getMessage().contains("application/json"));
        }
    }

    @Test
    public void collectionDetailResponseSeparatesVariantsArrayFromOutputsObject() throws Exception {
        String detailJson = "{\"success\":true,\"image\":{\"image_id\":\"i1\",\"upload_index\":0,"
                + "\"original_filename\":\"board.jpg\",\"review_status\":\"in_review\","
                + "\"processing_status\":\"not_started\",\"review_revision\":1,"
                + "\"variants\":[\"original\"],\"outputs\":{\"original\":\"/o\",\"rectified\":null},"
                + "\"thumbnail_url\":\"/t\"}}";
        server.enqueue(new MockResponse().setResponseCode(200)
                .addHeader("Content-Type", "application/json")
                .setBody(detailJson));
        CollectionImageDetailResponse detail = api.getCollectionImage("c1", "i1");
        assertNotNull(detail.resolvedImage());
        assertEquals(Arrays.asList("original"), detail.resolvedImage().variants);
        assertEquals("/o", detail.resolvedImage().outputs.original);
        assertEquals("/t", detail.resolvedImage().resolveThumbnailUrl());
    }

    private static UploadSource memorySource(
            String clientUploadId, String filename, String mimeType, String data) {
        byte[] bytes = data.getBytes(StandardCharsets.UTF_8);
        return new UploadSource() {
            @Override public String getClientUploadId() { return clientUploadId; }
            @Override public String getFilename() { return filename; }
            @Override public String getMimeType() { return mimeType; }
            @Override public long getContentLength() { return bytes.length; }
            @Override public InputStream openInputStream() { return new ByteArrayInputStream(bytes); }
        };
    }
}
