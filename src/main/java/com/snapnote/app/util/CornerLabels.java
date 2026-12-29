package com.snapnote.app.util;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/**
 * Shared corner ordering and coordinate-space constants matching the SnapNote backend contract.
 */
public final class CornerLabels {

    public static final int TL = 0;
    public static final int TR = 1;
    public static final int BR = 2;
    public static final int BL = 3;

    public static final List<String> ORDER =
            Collections.unmodifiableList(Arrays.asList("TL", "TR", "BR", "BL"));

    public static final String COORDINATE_SPACE_DECODED_PIXELS = "decoded_pixels";
    public static final String COORDINATE_SPACE_NORMALIZED     = "normalized";

    private CornerLabels() {}

    public static String labelFor(int index) {
        if (index >= 0 && index < ORDER.size()) {
            return ORDER.get(index);
        }
        return "?";
    }
}
