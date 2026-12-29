package com.snapnote.app.network;

import java.io.IOException;
import java.io.InputStream;

/**
 * Streaming upload abstraction so uploads never buffer entire full-resolution photos in memory.
 * Works with Android {@code ContentResolver} URIs as well as local files in JVM tests.
 */
public interface UploadSource {
    String getClientUploadId();
    String getFilename();
    String getMimeType();
    /**
     * Returns byte length if known, or {@code -1L} when unknown.
     */
    long getContentLength();
    InputStream openInputStream() throws IOException;
}
