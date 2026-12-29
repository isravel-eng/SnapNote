package com.snapnote.app.util;

import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Pure-Java debouncer with monotonic generation tracking so rapid corner drags emit at most
 * one preview request per debounce window and stale preview responses can be discarded reliably.
 */
public class PreviewDebouncer {

    private final long                     delayMs;
    private final ScheduledExecutorService scheduler;
    private final AtomicLong               generation = new AtomicLong(0);
    private       ScheduledFuture<?>       pendingTask;

    public interface Task {
        void run(long token);
    }

    public PreviewDebouncer(long delayMs) {
        this.delayMs   = Math.max(250L, delayMs);
        this.scheduler = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "snapnote-preview-debounce");
            t.setDaemon(true);
            return t;
        });
    }

    /**
     * Schedules {@code task} to run after the debounce interval, cancelling any previously queued
     * task and returning the new generation token.
     */
    public synchronized long schedule(Task task) {
        if (pendingTask != null) {
            pendingTask.cancel(false);
        }
        final long token = generation.incrementAndGet();
        pendingTask = scheduler.schedule(() -> {
            if (isCurrent(token)) {
                task.run(token);
            }
        }, delayMs, TimeUnit.MILLISECONDS);
        return token;
    }

    /**
     * Invalidates any pending or in-flight preview token.
     */
    public synchronized long invalidate() {
        if (pendingTask != null) {
            pendingTask.cancel(false);
            pendingTask = null;
        }
        return generation.incrementAndGet();
    }

    public boolean isCurrent(long token) {
        return generation.get() == token;
    }

    public long currentToken() {
        return generation.get();
    }

    public void shutdown() {
        invalidate();
        scheduler.shutdownNow();
    }
}
