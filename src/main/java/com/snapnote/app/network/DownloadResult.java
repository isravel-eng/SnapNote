package com.snapnote.app.network;

/**
 * Metadata returned when streaming a binary download (e.g., PPTX export).
 */
public class DownloadResult {

    public final String  filename;
    public final String  contentType;
    public final boolean exportPartial;
    public final int     excludedCount;
    public final long    bytesWritten;

    public DownloadResult(
            String filename,
            String contentType,
            boolean exportPartial,
            int excludedCount,
            long bytesWritten) {
        this.filename      = filename;
        this.contentType   = contentType;
        this.exportPartial = exportPartial;
        this.excludedCount = excludedCount;
        this.bytesWritten  = bytesWritten;
    }
}
