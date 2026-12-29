package com.snapnote.app.ui;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.util.AttributeSet;
import android.view.MotionEvent;
import android.view.ViewParent;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.widget.AppCompatImageView;

import com.snapnote.app.network.CornerPoint;
import com.snapnote.app.util.CoordinateTransformer;
import com.snapnote.app.util.CornerLabels;

import java.util.ArrayList;
import java.util.List;

/**
 * Interactive four-corner editor overlay built on {@link AppCompatImageView} with
 * {@link ScaleType#FIT_CENTER}.
 *
 * <p>All corner coordinates stored and emitted by this view are in
 * <strong>EXIF-oriented decoded-image pixel space</strong> in semantic order
 * {@code TL -> TR -> BR -> BL}. Screen touch points are mapped through
 * {@link CoordinateTransformer} accounting for view padding, {@code FIT_CENTER} letterboxing,
 * and {@code review_image.scale}.
 */
public class CornerEditorView extends AppCompatImageView {

    public interface OnCornersChangedListener {
        void onCornersChanged(List<CornerPoint> decodedCorners, boolean fromUser);
        void onCornerDragEnded(List<CornerPoint> decodedCorners);
    }

    private static final float TOUCH_SLOP_DP       = 40f;
    private static final float HANDLE_RADIUS_DP    = 14f;
    private static final float ACTIVE_RING_DP      = 24f;

    private final Paint edgePaint       = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint fillPaint       = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint handleFillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint handleRingPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint activeHaloPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint labelBgPaint    = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint labelTextPaint  = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path  quadPath        = new Path();

    private final float density;
    private final float touchRadiusPx;
    private final float handleRadiusPx;
    private final float activeRingPx;

    private final List<CornerPoint> decodedCorners = new ArrayList<>(4);
    private float reviewWidth   = 0f;
    private float reviewHeight  = 0f;
    private float reviewScale   = 1f;
    private float decodedWidth  = 0f;
    private float decodedHeight = 0f;

    private int     activeHandleIndex = -1;
    private boolean editable          = true;
    private boolean hasImage          = false;
    private boolean errorHighlight    = false;

    private OnCornersChangedListener listener;

    public CornerEditorView(@NonNull Context context) {
        this(context, null);
    }

    public CornerEditorView(@NonNull Context context, @Nullable AttributeSet attrs) {
        this(context, attrs, 0);
    }

    public CornerEditorView(@NonNull Context context, @Nullable AttributeSet attrs, int defStyleAttr) {
        super(context, attrs, defStyleAttr);
        setScaleType(ScaleType.FIT_CENTER);

        density        = context.getResources().getDisplayMetrics().density;
        touchRadiusPx  = TOUCH_SLOP_DP * density;
        handleRadiusPx = HANDLE_RADIUS_DP * density;
        activeRingPx   = ACTIVE_RING_DP * density;

        edgePaint.setStyle(Paint.Style.STROKE);
        edgePaint.setStrokeWidth(2.8f * density);
        edgePaint.setColor(0xFF2563EB);

        fillPaint.setStyle(Paint.Style.FILL);
        fillPaint.setColor(0x282563EB);

        handleFillPaint.setStyle(Paint.Style.FILL);
        handleFillPaint.setColor(0xFF2563EB);

        handleRingPaint.setStyle(Paint.Style.STROKE);
        handleRingPaint.setStrokeWidth(2.5f * density);
        handleRingPaint.setColor(Color.WHITE);

        activeHaloPaint.setStyle(Paint.Style.FILL);
        activeHaloPaint.setColor(0x442563EB);

        labelBgPaint.setStyle(Paint.Style.FILL);
        labelBgPaint.setColor(0xDD111827);

        labelTextPaint.setColor(Color.WHITE);
        labelTextPaint.setTextSize(11f * density);
        labelTextPaint.setFakeBoldText(true);
        labelTextPaint.setTextAlign(Paint.Align.CENTER);
    }

    public void setOnCornersChangedListener(OnCornersChangedListener listener) {
        this.listener = listener;
    }

    public void setEditable(boolean editable) {
        this.editable = editable;
        if (!editable) {
            activeHandleIndex = -1;
        }
        invalidate();
    }

    public void setErrorHighlight(boolean isError) {
        this.errorHighlight = isError;
        int strokeColor = isError ? 0xFFDC2626 : 0xFF2563EB;
        int fillColor   = isError ? 0x28DC2626 : 0x282563EB;
        edgePaint.setColor(strokeColor);
        fillPaint.setColor(fillColor);
        handleFillPaint.setColor(strokeColor);
        invalidate();
    }

    /**
     * Binds the review image bitmap and server coordinate-space metadata.
     */
    public void setReviewImageAndMetadata(
            @Nullable Bitmap bitmap,
            float serverReviewWidth,
            float serverReviewHeight,
            float serverReviewScale,
            float serverDecodedWidth,
            float serverDecodedHeight) {
        setImageBitmap(bitmap);
        this.hasImage = (bitmap != null);
        if (bitmap != null) {
            this.reviewWidth  = serverReviewWidth  > 0f ? serverReviewWidth  : bitmap.getWidth();
            this.reviewHeight = serverReviewHeight > 0f ? serverReviewHeight : bitmap.getHeight();
        } else {
            this.reviewWidth  = serverReviewWidth;
            this.reviewHeight = serverReviewHeight;
        }
        this.reviewScale   = (Float.isFinite(serverReviewScale) && serverReviewScale > 0f)
                ? serverReviewScale
                : 1f;
        this.decodedWidth  = serverDecodedWidth  > 0f ? serverDecodedWidth  : (reviewWidth / this.reviewScale);
        this.decodedHeight = serverDecodedHeight > 0f ? serverDecodedHeight : (reviewHeight / this.reviewScale);
        invalidate();
    }

    /**
     * Sets the four corners in decoded-image pixel space (order: TL, TR, BR, BL).
     */
    public void setDecodedCorners(@Nullable List<CornerPoint> corners, boolean notifyListener) {
        decodedCorners.clear();
        if (corners != null) {
            for (CornerPoint p : corners) {
                if (p != null) {
                    decodedCorners.add(p.copy());
                }
            }
        }
        setErrorHighlight(false);
        invalidate();
        if (notifyListener && listener != null && decodedCorners.size() == 4) {
            listener.onCornersChanged(getDecodedCorners(), false);
        }
    }

    public List<CornerPoint> getDecodedCorners() {
        return CoordinateTransformer.copyCorners(decodedCorners);
    }

    public float getDecodedWidth() {
        return decodedWidth;
    }

    public float getDecodedHeight() {
        return decodedHeight;
    }

    public boolean hasFourCorners() {
        return decodedCorners.size() == 4;
    }

    private CoordinateTransformer.DisplayRect currentDisplayRect() {
        return CoordinateTransformer.computeFitCenterRect(
                getWidth(),
                getHeight(),
                getPaddingLeft(),
                getPaddingTop(),
                getPaddingRight(),
                getPaddingBottom(),
                reviewWidth,
                reviewHeight);
    }

    @Override
    protected void onDraw(@NonNull Canvas canvas) {
        super.onDraw(canvas);
        if (!hasImage || decodedCorners.size() != 4 || reviewWidth <= 0f || reviewHeight <= 0f) {
            return;
        }
        CoordinateTransformer.DisplayRect rect = currentDisplayRect();
        if (rect.width <= 0f || rect.height <= 0f) {
            return;
        }

        List<CornerPoint> viewPts = new ArrayList<>(4);
        for (int i = 0; i < 4; i++) {
            viewPts.add(CoordinateTransformer.decodedToView(decodedCorners.get(i), reviewScale, rect));
        }

        // Quadrilateral fill + border (TL -> TR -> BR -> BL -> TL)
        quadPath.reset();
        quadPath.moveTo(viewPts.get(0).x, viewPts.get(0).y);
        quadPath.lineTo(viewPts.get(1).x, viewPts.get(1).y);
        quadPath.lineTo(viewPts.get(2).x, viewPts.get(2).y);
        quadPath.lineTo(viewPts.get(3).x, viewPts.get(3).y);
        quadPath.close();

        canvas.drawPath(quadPath, fillPaint);
        canvas.drawPath(quadPath, edgePaint);

        // Handles + TL / TR / BR / BL labels
        Paint.FontMetrics fm = labelTextPaint.getFontMetrics();
        float textHalfHeight = (fm.descent - fm.ascent) * 0.5f - fm.descent;

        for (int i = 0; i < 4; i++) {
            CornerPoint vp = viewPts.get(i);
            if (i == activeHandleIndex) {
                canvas.drawCircle(vp.x, vp.y, activeRingPx, activeHaloPaint);
            }
            canvas.drawCircle(vp.x, vp.y, handleRadiusPx, handleFillPaint);
            canvas.drawCircle(vp.x, vp.y, handleRadiusPx, handleRingPaint);

            String label = CornerLabels.labelFor(i);
            float labelW = 28f * density;
            float labelH = 18f * density;
            float offsetY = (i == CornerLabels.TL || i == CornerLabels.TR)
                    ? -(handleRadiusPx + labelH * 0.85f)
                    : (handleRadiusPx + labelH * 0.85f);
            float cx = Math.max(labelW * 0.5f + 4f, Math.min(getWidth() - labelW * 0.5f - 4f, vp.x));
            float cy = Math.max(labelH * 0.5f + 4f, Math.min(getHeight() - labelH * 0.5f - 4f, vp.y + offsetY));
            canvas.drawRoundRect(
                    cx - labelW * 0.5f,
                    cy - labelH * 0.5f,
                    cx + labelW * 0.5f,
                    cy + labelH * 0.5f,
                    6f * density,
                    6f * density,
                    labelBgPaint);
            canvas.drawText(label, cx, cy + textHalfHeight, labelTextPaint);
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (!editable || !hasImage || decodedCorners.size() != 4 || reviewWidth <= 0f || reviewHeight <= 0f) {
            return super.onTouchEvent(event);
        }
        CoordinateTransformer.DisplayRect rect = currentDisplayRect();
        float x = event.getX();
        float y = event.getY();

        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: {
                activeHandleIndex = findNearestHandle(x, y, rect);
                if (activeHandleIndex >= 0) {
                    requestParentDisallowIntercept(true);
                    invalidate();
                    return true;
                }
                return false;
            }
            case MotionEvent.ACTION_MOVE: {
                if (activeHandleIndex >= 0) {
                    CornerPoint updatedDecoded = CoordinateTransformer.viewToDecoded(
                            x, y, rect,
                            reviewWidth, reviewHeight,
                            reviewScale,
                            decodedWidth, decodedHeight);
                    decodedCorners.set(activeHandleIndex, updatedDecoded);
                    if (errorHighlight) {
                        setErrorHighlight(false);
                    }
                    invalidate();
                    if (listener != null) {
                        listener.onCornersChanged(getDecodedCorners(), true);
                    }
                    return true;
                }
                break;
            }
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL: {
                if (activeHandleIndex >= 0) {
                    activeHandleIndex = -1;
                    requestParentDisallowIntercept(false);
                    invalidate();
                    if (listener != null) {
                        listener.onCornerDragEnded(getDecodedCorners());
                    }
                    return true;
                }
                break;
            }
        }
        return super.onTouchEvent(event);
    }

    private int findNearestHandle(float touchX, float touchY, CoordinateTransformer.DisplayRect rect) {
        int bestIndex = -1;
        float bestDist = touchRadiusPx;
        for (int i = 0; i < 4; i++) {
            CornerPoint vp = CoordinateTransformer.decodedToView(decodedCorners.get(i), reviewScale, rect);
            float dx = touchX - vp.x;
            float dy = touchY - vp.y;
            float dist = (float) Math.hypot(dx, dy);
            if (dist <= bestDist) {
                bestDist = dist;
                bestIndex = i;
            }
        }
        return bestIndex;
    }

    private void requestParentDisallowIntercept(boolean disallow) {
        ViewParent parent = getParent();
        if (parent != null) {
            parent.requestDisallowInterceptTouchEvent(disallow);
        }
    }
}
