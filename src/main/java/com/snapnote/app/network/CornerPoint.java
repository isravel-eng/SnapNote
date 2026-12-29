package com.snapnote.app.network;

import com.google.gson.annotations.SerializedName;

import java.util.Arrays;
import java.util.List;

/**
 * A single corner point in the SnapNote corner contract.
 * Serialized as JSON pair array {@code [x, y]} by {@link CornerPointTypeAdapter}.
 */
public class CornerPoint {

    @SerializedName("x")
    public float x;

    @SerializedName("y")
    public float y;

    public CornerPoint() {}

    public CornerPoint(float x, float y) {
        this.x = x;
        this.y = y;
    }

    public CornerPoint copy() {
        return new CornerPoint(x, y);
    }

    public float[] toArray() {
        return new float[]{x, y};
    }

    public static CornerPoint fromArray(List<Float> pair) {
        if (pair == null || pair.size() < 2 || pair.get(0) == null || pair.get(1) == null) {
            return null;
        }
        return new CornerPoint(pair.get(0), pair.get(1));
    }

    public static List<Float> toFloatList(CornerPoint point) {
        return Arrays.asList(point.x, point.y);
    }

    public boolean isFinite() {
        return Float.isFinite(x) && Float.isFinite(y);
    }

    @Override
    public String toString() {
        return "(" + x + ", " + y + ")";
    }
}
