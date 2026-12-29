package com.snapnote.app.data;

import android.content.Context;
import android.content.SharedPreferences;

import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;

import java.lang.reflect.Type;
import java.util.ArrayList;
import java.util.List;

/**
 * Lightweight local persistence using {@link SharedPreferences} + Gson to survive activity
 * recreation, background/foreground transitions, network interruptions, and app restarts.
 */
public class CollectionStore {

    private static final String PREFS_NAME           = "snapnote_collection_store";
    private static final String KEY_COLLECTION_ID    = "active_collection_id";
    private static final String KEY_COLLECTION_NAME  = "active_collection_name";
    private static final String KEY_PENDING_ITEMS    = "pending_upload_items";
    private static final String KEY_LAST_STATUS      = "last_known_status";

    private static final Type ITEMS_LIST_TYPE =
            new TypeToken<List<PendingUploadItem>>() {}.getType();

    private final SharedPreferences prefs;
    private final Gson              gson;

    public CollectionStore(Context context) {
        this.prefs = context.getApplicationContext()
                .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        this.gson = new Gson();
    }

    public synchronized String getActiveCollectionId() {
        return prefs.getString(KEY_COLLECTION_ID, null);
    }

    public synchronized void setActiveCollectionId(String collectionId) {
        prefs.edit().putString(KEY_COLLECTION_ID, collectionId).apply();
    }

    public synchronized String getActiveCollectionName() {
        return prefs.getString(KEY_COLLECTION_NAME, "");
    }

    public synchronized void setActiveCollectionName(String name) {
        prefs.edit().putString(KEY_COLLECTION_NAME, name != null ? name : "").apply();
    }

    public synchronized String getLastKnownStatus() {
        return prefs.getString(KEY_LAST_STATUS, null);
    }

    public synchronized void setLastKnownStatus(String status) {
        prefs.edit().putString(KEY_LAST_STATUS, status).apply();
    }

    public synchronized List<PendingUploadItem> getPendingItems() {
        String json = prefs.getString(KEY_PENDING_ITEMS, null);
        if (json == null || json.trim().isEmpty()) {
            return new ArrayList<>();
        }
        try {
            List<PendingUploadItem> parsed = gson.fromJson(json, ITEMS_LIST_TYPE);
            return parsed != null ? new ArrayList<>(parsed) : new ArrayList<>();
        } catch (Exception ignored) {
            return new ArrayList<>();
        }
    }

    public synchronized void savePendingItems(List<PendingUploadItem> items) {
        String json = gson.toJson(items != null ? items : new ArrayList<>());
        prefs.edit().putString(KEY_PENDING_ITEMS, json).apply();
    }

    public synchronized void clearActiveCollection() {
        prefs.edit()
                .remove(KEY_COLLECTION_ID)
                .remove(KEY_COLLECTION_NAME)
                .remove(KEY_PENDING_ITEMS)
                .remove(KEY_LAST_STATUS)
                .apply();
    }

    public synchronized void clearPendingItemsOnly() {
        prefs.edit().remove(KEY_PENDING_ITEMS).apply();
    }
}
