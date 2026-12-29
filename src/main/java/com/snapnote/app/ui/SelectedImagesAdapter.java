package com.snapnote.app.ui;

import android.content.ContentResolver;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.RecyclerView;

import com.snapnote.app.R;
import com.snapnote.app.data.PendingUploadItem;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Displays the ordered list of images selected for upload into a SnapNote collection,
 * showing order index, thumbnail, upload status, error message, and remove button.
 */
public class SelectedImagesAdapter extends RecyclerView.Adapter<SelectedImagesAdapter.ViewHolder> {

    public interface OnRemoveClickListener {
        void onRemove(int position, PendingUploadItem item);
    }

    private final ContentResolver       contentResolver;
    private final OnRemoveClickListener removeListener;
    private final List<PendingUploadItem> items = new ArrayList<>();
    private boolean actionsEnabled = true;

    public SelectedImagesAdapter(ContentResolver contentResolver, OnRemoveClickListener removeListener) {
        this.contentResolver = contentResolver;
        this.removeListener  = removeListener;
    }

    public void submitItems(List<PendingUploadItem> newItems) {
        items.clear();
        if (newItems != null) {
            items.addAll(newItems);
        }
        notifyDataSetChanged();
    }

    public void setActionsEnabled(boolean enabled) {
        this.actionsEnabled = enabled;
        notifyDataSetChanged();
    }

    @NonNull
    @Override
    public ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        View view = LayoutInflater.from(parent.getContext())
                .inflate(R.layout.item_selected_image, parent, false);
        return new ViewHolder(view);
    }

    @Override
    public void onBindViewHolder(@NonNull ViewHolder holder, int position) {
        PendingUploadItem item = items.get(position);
        holder.tvOrder.setText(String.format(Locale.US, "#%d", position + 1));
        holder.tvFilename.setText(item.filename != null ? item.filename : "Image " + (position + 1));

        ImageLoader.get().loadLocalThumbnail(contentResolver, item.uriString, holder.ivThumb, 240);

        String st = item.status != null ? item.status : PendingUploadItem.STATUS_PENDING;
        switch (st) {
            case PendingUploadItem.STATUS_ACCEPTED:
                holder.tvStatus.setText("Uploaded");
                holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_success);
                holder.tvStatus.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_success));
                break;
            case PendingUploadItem.STATUS_DUPLICATE:
                holder.tvStatus.setText("Duplicate");
                holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_warning);
                holder.tvStatus.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_warning));
                break;
            case PendingUploadItem.STATUS_UPLOADING:
                holder.tvStatus.setText("Uploading…");
                holder.tvStatus.setBackgroundResource(R.drawable.bg_stage_badge);
                holder.tvStatus.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_blue));
                break;
            case PendingUploadItem.STATUS_REJECTED:
                holder.tvStatus.setText("Rejected");
                holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_error);
                holder.tvStatus.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_error));
                break;
            case PendingUploadItem.STATUS_FAILED:
                holder.tvStatus.setText("Failed");
                holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_error);
                holder.tvStatus.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_error));
                break;
            default:
                holder.tvStatus.setText("Pending");
                holder.tvStatus.setBackgroundResource(R.drawable.bg_badge_neutral);
                holder.tvStatus.setTextColor(ContextCompat.getColor(holder.itemView.getContext(), R.color.snapnote_text_secondary));
                break;
        }

        if (item.errorMessage != null && !item.errorMessage.trim().isEmpty()) {
            holder.tvError.setVisibility(View.VISIBLE);
            holder.tvError.setText(item.errorMessage);
        } else {
            holder.tvError.setVisibility(View.GONE);
        }

        boolean canRemove = actionsEnabled && item.canRemoveLocally();
        holder.btnRemove.setVisibility(canRemove ? View.VISIBLE : View.INVISIBLE);
        holder.btnRemove.setEnabled(canRemove);
        holder.btnRemove.setOnClickListener(v -> {
            int pos = holder.getBindingAdapterPosition();
            if (pos != RecyclerView.NO_POSITION && removeListener != null) {
                removeListener.onRemove(pos, items.get(pos));
            }
        });
    }

    @Override
    public int getItemCount() {
        return items.size();
    }

    static class ViewHolder extends RecyclerView.ViewHolder {
        final ImageView   ivThumb;
        final TextView    tvOrder;
        final TextView    tvFilename;
        final TextView    tvStatus;
        final TextView    tvError;
        final ImageButton btnRemove;

        ViewHolder(@NonNull View itemView) {
            super(itemView);
            ivThumb    = itemView.findViewById(R.id.ivThumb);
            tvOrder    = itemView.findViewById(R.id.tvOrder);
            tvFilename = itemView.findViewById(R.id.tvFilename);
            tvStatus   = itemView.findViewById(R.id.tvStatus);
            tvError    = itemView.findViewById(R.id.tvError);
            btnRemove  = itemView.findViewById(R.id.btnRemove);
        }
    }
}
