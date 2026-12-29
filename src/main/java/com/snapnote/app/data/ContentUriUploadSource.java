package com.snapnote.app.data;

import android.content.ContentResolver;
import android.net.Uri;

import com.snapnote.app.network.UploadSource;

import java.io.IOException;
import java.io.InputStream;

/**
 * {@link UploadSource} backed directly by an Android {@code content://} URI stream,
 * avoiding buffering full-resolution photographs in RAM.
 */
public class ContentUriUploadSource implements UploadSource {

    private final ContentResolver resolver;
    private final PendingUploadItem item;

    public ContentUriUploadSource(ContentResolver resolver, PendingUploadItem item) {
        this.resolver = resolver;
        this.item     = item;
    }

    @Override
    public String getClientUploadId() {
        return item.clientUploadId;
    }

    @Override
    public String getFilename() {
        return item.filename != null && !item.filename.isEmpty()
                ? item.filename
                : "image_" + item.uploadIndex + ".jpg";
    }

    @Override
    public String getMimeType() {
        return item.mimeType != null && !item.mimeType.isEmpty()
                ? item.mimeType
                : "image/jpeg";
    }

    @Override
    public long getContentLength() {
        return item.sizeBytes > 0 ? item.sizeBytes : -1L;
    }

    @Override
    public InputStream openInputStream() throws IOException {
        InputStream in = resolver.openInputStream(Uri.parse(item.uriString));
        if (in == null) {
            throw new IOException("Cannot open image stream for " + getFilename());
        }
        return in;
    }
}
