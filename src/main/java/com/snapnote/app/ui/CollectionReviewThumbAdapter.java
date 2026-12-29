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
import com.snapnote.app.network.CollectionResponse;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Compact horizontal thumbnail strip used in {@link com.snapnote.app.ReviewActivity} so users
 * can see review status at a glance and jump between uploaded images in upload order.
 */
public class CollectionReviewThumbAdapter
        extends RecyclerView.Adapter<CollectionReviewThumbAdapter.ViewHolder> {

    public interface OnThumbClickListener {
        void onThumbClicked(int position);
    }

    private final OnThumbClickListener listener;
    private final List<CollectionResponse.CollectionImage> items = new ArrayList<>();
    private int selectedIndex = 0;

    public CollectionReviewThumbAdapter(OnThumbClickListener listener) {
        this.listener = listener;
    }

    public void submitItems(List<CollectionResponse.CollectionImage> images, int selectedIndex) {
        items.clear();
        if (images != null) {
            items.addAll(images);
        }
        this.selectedIndex = selectedIndex;
        notifyDataSetChanged();
    }

    @NonNull
    @Override
    public ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        View view = LayoutInflater.from(parent.getContext())
                .inflate(R.layout.item_review_thumb, parent, false);
        return new ViewHolder(view);
    }

    @Override
    public void onBindViewHolder(@NonNull ViewHolder holder, int position) {
        CollectionResponse.CollectionImage img = items.get(position);
        boolean isSelected = (position == selectedIndex);
        holder.borderOverlay.setVisibility(isSelected ? View.VISIBLE : View.GONE);
        holder.tvIndex.setText(String.format(Locale.US, "#%d", img.uploadIndex + 1));

        String thumbUrl = img.resolveReviewImageUrl();
        if (thumbUrl == null && img.outputs != null) {
            thumbUrl = img.outputs.bestThumbnailUrl();
        }
        if (thumbUrl == null) {
            thumbUrl = img.originalUrl;
        }
        ImageLoader.get().loadRemoteThumbnail(thumbUrl, holder.ivThumb, 180, R.drawable.bg_badge_neutral);

        if (img.isApproved()) {
            holder.tvState.setText("OK");
            holder.tvState.setBackgroundResource(R.drawable.bg_badge_success);
            holder.tvState.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_success));
        } else if (img.isRejected()) {
            holder.tvState.setText("Skip");
            holder.tvState.setBackgroundResource(R.drawable.bg_badge_error);
            holder.tvState.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_error));
        } else if (Boolean.TRUE.equals(img.requiresManualAdjustment) || !img.hasUsableDetectedCorners()) {
            holder.tvState.setText("Edit");
            holder.tvState.setBackgroundResource(R.drawable.bg_badge_warning);
            holder.tvState.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_warning));
        } else {
            holder.tvState.setText("New");
            holder.tvState.setBackgroundResource(R.drawable.bg_stage_badge);
            holder.tvState.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_blue));
        }

        holder.itemView.setOnClickListener(v -> {
            int pos = holder.getBindingAdapterPosition();
            if (pos != RecyclerView.NO_POSITION && listener != null) {
                listener.onThumbClicked(pos);
            }
        });
    }

    @Override
    public int getItemCount() {
        return items.size();
    }

    static class ViewHolder extends RecyclerView.ViewHolder {
        final ImageView ivThumb;
        final View      borderOverlay;
        final TextView  tvIndex;
        final TextView  tvState;

        ViewHolder(@NonNull View itemView) {
            super(itemView);
            ivThumb       = itemView.findViewById(R.id.ivThumb);
            borderOverlay = itemView.findViewById(R.id.borderOverlay);
            tvIndex       = itemView.findViewById(R.id.tvIndex);
            tvState       = itemView.findViewById(R.id.tvState);
        }
    }
}
