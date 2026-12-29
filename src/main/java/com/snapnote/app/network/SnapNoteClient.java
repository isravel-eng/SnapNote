package com.snapnote.app.network;

import java.util.concurrent.TimeUnit;

import okhttp3.OkHttpClient;

/**
 * Singleton OkHttpClient configured for SnapNote backend calls.
 */
public final class SnapNoteClient {

    private static volatile OkHttpClient instance;

    private SnapNoteClient() {}

    public static OkHttpClient get() {
        if (instance == null) {
            synchronized (SnapNoteClient.class) {
                if (instance == null) {
                    instance = new OkHttpClient.Builder()
                            .connectTimeout(ApiConfig.CONNECT_TIMEOUT_SEC, TimeUnit.SECONDS)
                            .readTimeout(ApiConfig.READ_TIMEOUT_SEC, TimeUnit.SECONDS)
                            .writeTimeout(ApiConfig.WRITE_TIMEOUT_SEC, TimeUnit.SECONDS)
                            .build();
                }
            }
        }
        return instance;
    }
}
