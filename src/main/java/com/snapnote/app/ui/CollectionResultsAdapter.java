package com.snapnote.app.ui;

import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.RecyclerView;

import com.snapnote.app.R;
import com.snapnote.app.network.ApiConfig;
import com.snapnote.app.network.CollectionResponse;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Grid adapter displaying collection images strictly in original {@code upload_index} order,
 * reflecting completed, processing, queued, failed, and rejected states plus warnings/errors.
 */
public class CollectionResultsAdapter
        extends RecyclerView.Adapter<CollectionResultsAdapter.ViewHolder> {

    public interface OnResultClickListener {
        void onItemClicked(CollectionResponse.CollectionImage image);
    }

    private final OnResultClickListener listener;
    private final List<CollectionResponse.CollectionImage> items = new ArrayList<>();
    private String collectionId;

    public CollectionResultsAdapter(OnResultClickListener listener) {
        this.listener = listener;
    }

    public void setCollectionId(String collectionId) {
        this.collectionId = collectionId;
    }

    public void submitItems(List<CollectionResponse.CollectionImage> orderedImages) {
        items.clear();
        if (orderedImages != null) {
            items.addAll(orderedImages);
        }
        notifyDataSetChanged();
    }

    @NonNull
    @Override
    public ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        View view = LayoutInflater.from(parent.getContext())
                .inflate(R.layout.item_collection_result, parent, false);
        return new ViewHolder(view);
    }

    @Override
    public void onBindViewHolder(@NonNull ViewHolder holder, int position) {
        CollectionResponse.CollectionImage img = items.get(position);
        holder.tvOrder.setText(String.format(Locale.US, "#%d", img.uploadIndex + 1));
        holder.tvFilename.setText(
                img.originalFilename != null && !img.originalFilename.isEmpty()
                        ? img.originalFilename
                        : ("Image " + (img.uploadIndex + 1)));

        String thumbUrl = img.resolveThumbnailUrl();
        if (thumbUrl == null && img.isProcessingCompleted()
                && collectionId != null && !collectionId.isEmpty()
                && img.imageId != null && !img.imageId.isEmpty()) {
            thumbUrl = String.format(Locale.US, ApiConfig.COLLECTION_IMAGE_THUMBNAIL, collectionId, img.imageId);
        }
        if (thumbUrl == null && img.outputs != null) {
            thumbUrl = img.outputs.bestThumbnailUrl();
        }
        if (thumbUrl == null) {
            thumbUrl = img.resolveReviewImageUrl();
        }
        if (thumbUrl == null) {
            thumbUrl = img.originalUrl;
        }
        ImageLoader.get().loadRemoteThumbnail(thumbUrl, holder.ivThumb, 400, R.drawable.bg_badge_neutral);

        // Status pill
        int ctxError = ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_error);
        int ctxWarn  = ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_warning);
        int ctxOk    = ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_success);
        int ctxBlue  = ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_blue);
        int ctxMuted = ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_text_secondary);

        String procStatus = img.processingStatus != null
                ? img.processingStatus.toLowerCase(Locale.ROOT)
                : "";

        if (img.isRejected()) {
            holder.tvStatus.setText("Rejected");
            holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_neutral);
            holder.tvStatus.setTextColor(ctxMuted);
            holder.itemView.setAlpha(0.6f);
        } else if ("completed".equals(procStatus)) {
            holder.tvStatus.setText("Completed");
            holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_success);
            holder.tvStatus.setTextColor(ctxOk);
            holder.itemView.setAlpha(1f);
        } else if ("failed".equals(procStatus)) {
            holder.tvStatus.setText("Failed");
            holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_error);
            holder.tvStatus.setTextColor(ctxError);
            holder.itemView.setAlpha(0.85f);
        } else if ("processing".equals(procStatus) || "in_progress".equals(procStatus)) {
            holder.tvStatus.setText("Processing…");
            holder.tvStatus.setBackgroundResource(R.drawable.bg_stage_badge);
            holder.tvStatus.setTextColor(ctxBlue);
            holder.itemView.setAlpha(1f);
        } else if ("queued".equals(procStatus)) {
            holder.tvStatus.setText("Queued");
            holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_warning);
            holder.tvStatus.setTextColor(ctxWarn);
            holder.itemView.setAlpha(1f);
        } else {
            holder.tvStatus.setText(img.isApproved() ? "Approved" : "Pending");
            holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_neutral);
            holder.tvStatus.setTextColor(ctxMuted);
            holder.itemView.setAlpha(1f);
        }

        // Warning / error note
        if (img.error != null && img.error.message != null && !img.error.message.trim().isEmpty()) {
            holder.tvNote.setVisibility(View.VISIBLE);
            holder.tvNote.setTextColor(ctxError);
            holder.tvNote.setText(img.error.message);
        } else if (img.warnings != null && !img.warnings.isEmpty()) {
            holder.tvNote.setVisibility(View.VISIBLE);
            holder.tvNote.setTextColor(ctxWarn);
            holder.tvNote.setText(img.warnings.size() + " warning(s)");
        } else {
            holder.tvNote.setVisibility(View.GONE);
        }

        holder.itemView.setOnClickListener(v -> {
            if (listener != null) {
                listener.onItemClicked(img);
            }
        });
    }

    @Override
    public int getItemCount() {
        return items.size();
    }

    static class ViewHolder extends RecyclerView.ViewHolder {
        final ImageView ivThumb;
        final TextView  tvOrder;
        final TextView  tvStatus;
        final TextView  tvFilename;
        final TextView  tvNote;

        ViewHolder(@NonNull View itemView) {
            super(itemView);
            ivThumb    = itemView.findViewById(R.id.ivThumb);
            tvOrder    = itemView.findViewById(R.id.tvOrder);
            tvStatus   = itemView.findViewById(R.id.tvStatus);
            tvFilename = itemView.findViewById(R.id.tvFilename);
            tvNote     = itemView.findViewById(R.id.tvNote);
        }
    }
}
