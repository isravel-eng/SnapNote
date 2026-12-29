package com.snapnote.app.ui;

import android.content.ContentResolver;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.util.LruCache;
import android.widget.ImageView;

import com.snapnote.app.network.ApiConfig;
import com.snapnote.app.network.SnapNoteClient;

import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import okhttp3.Request;
import okhttp3.Response;
import okhttp3.ResponseBody;

/**
 * Lightweight thumbnail loader with bounded LRU memory cache and {@code inSampleSize}
 * downsampling. Reuses the existing {@link SnapNoteClient#get()} OkHttp singleton.
 */
public final class ImageLoader {

    private static volatile ImageLoader instance;

    private final LruCache<String, Bitmap> cache;
    private final ExecutorService          executor = Executors.newFixedThreadPool(3);
    private final Handler                  mainHandler = new Handler(Looper.getMainLooper());

    private ImageLoader() {
        int maxKb = (int) (Runtime.getRuntime().maxMemory() / 1024L);
        int cacheKb = Math.max(4 * 1024, maxKb / 10);
        cache = new LruCache<String, Bitmap>(cacheKb) {
            @Override
            protected int sizeOf(String key, Bitmap value) {
                return value.getByteCount() / 1024;
            }
        };
    }

    public static ImageLoader get() {
        if (instance == null) {
            synchronized (ImageLoader.class) {
                if (instance == null) {
                    instance = new ImageLoader();
                }
            }
        }
        return instance;
    }

    public void loadLocalThumbnail(
            ContentResolver resolver,
            String uriString,
            ImageView target,
            int maxDimPx) {
        if (uriString == null || uriString.trim().isEmpty()) {
            target.setImageDrawable(null);
            return;
        }
        final String key = "local:" + maxDimPx + ":" + uriString;
        target.setTag(key);
        Bitmap cached = cache.get(key);
        if (cached != null && !cached.isRecycled()) {
            target.setImageBitmap(cached);
            return;
        }
        target.setImageDrawable(null);
        executor.execute(() -> {
            Bitmap bmp = decodeLocalSampled(resolver, Uri.parse(uriString), maxDimPx);
            if (bmp != null) {
                cache.put(key, bmp);
            }
            mainHandler.post(() -> {
                if (key.equals(target.getTag())) {
                    target.setImageBitmap(bmp);
                }
            });
        });
    }

    public void loadRemoteThumbnail(
            String pathOrUrl,
            ImageView target,
            int maxDimPx,
            int placeholderResId) {
        String resolved = ApiConfig.resolveUrl(pathOrUrl);
        if (resolved == null) {
            target.setTag(null);
            if (placeholderResId != 0) target.setImageResource(placeholderResId);
            else target.setImageDrawable(null);
            return;
        }
        final String key = "remote:" + maxDimPx + ":" + resolved;
        target.setTag(key);
        Bitmap cached = cache.get(key);
        if (cached != null && !cached.isRecycled()) {
            target.setImageBitmap(cached);
            return;
        }
        if (placeholderResId != 0) target.setImageResource(placeholderResId);
        else target.setImageDrawable(null);

        executor.execute(() -> {
            Bitmap bmp = decodeRemoteSampled(resolved, maxDimPx);
            if (bmp != null) {
                cache.put(key, bmp);
            }
            mainHandler.post(() -> {
                if (key.equals(target.getTag()) && bmp != null) {
                    target.setImageBitmap(bmp);
                }
            });
        });
    }

    public void clearCache() {
        cache.evictAll();
    }

    private static Bitmap decodeLocalSampled(ContentResolver resolver, Uri uri, int maxDim) {
        try {
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            try (InputStream in = resolver.openInputStream(uri)) {
                if (in == null) return null;
                BitmapFactory.decodeStream(in, null, bounds);
            }
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inSampleSize = calculateInSampleSize(bounds.outWidth, bounds.outHeight, maxDim);
            try (InputStream in = resolver.openInputStream(uri)) {
                if (in == null) return null;
                return BitmapFactory.decodeStream(in, null, opts);
            }
        } catch (Exception ignored) {
            return null;
        }
    }

    private static Bitmap decodeRemoteSampled(String url, int maxDim) {
        Request request = new Request.Builder().url(url).get().build();
        try (Response response = SnapNoteClient.get().newCall(request).execute()) {
            if (!response.isSuccessful() || response.body() == null) {
                return null;
            }
            ResponseBody body = response.body();
            byte[] bytes = body.bytes();
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(bytes, 0, bytes.length, bounds);

            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inSampleSize = calculateInSampleSize(bounds.outWidth, bounds.outHeight, maxDim);
            return BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
        } catch (IOException ignored) {
            return null;
        }
    }

    public static int calculateInSampleSize(int rawWidth, int rawHeight, int maxDim) {
        int inSampleSize = 1;
        if (rawWidth <= 0 || rawHeight <= 0 || maxDim <= 0) {
            return inSampleSize;
        }
        int largest = Math.max(rawWidth, rawHeight);
        while ((largest / inSampleSize) > maxDim) {
            inSampleSize *= 2;
        }
        return inSampleSize;
    }
}
