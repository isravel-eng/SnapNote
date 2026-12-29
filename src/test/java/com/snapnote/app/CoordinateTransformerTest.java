package com.snapnote.app;

import com.snapnote.app.network.CornerPoint;
import com.snapnote.app.util.CoordinateTransformer;
import com.snapnote.app.util.CornerLabels;

import org.junit.Test;

import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

public class CoordinateTransformerTest {

    private static final float EPS = 0.01f;

    @Test
    public void decodedAndReviewRoundtrip() {
        CornerPoint decoded = new CornerPoint(1200f, 800f);
        float reviewScale = 0.5f;

        CornerPoint review = CoordinateTransformer.decodedToReview(decoded, reviewScale);
        assertEquals(600f, review.x, EPS);
        assertEquals(400f, review.y, EPS);

        CornerPoint back = CoordinateTransformer.reviewToDecoded(review, reviewScale);
        assertEquals(1200f, back.x, EPS);
        assertEquals(800f, back.y, EPS);
    }

    @Test
    public void fitCenterPortraitImageInWideViewHasHorizontalLetterboxing() {
        // View: 1000 x 800, Image: 500 x 1000 (portrait 1:2)
        // Scale constrained by height: 800 / 1000 = 0.8 -> drawn 400 x 800, centered horizontally (left = 300)
        CoordinateTransformer.DisplayRect rect = CoordinateTransformer.computeFitCenterRect(
                1000f, 800f, 0f, 0f, 0f, 0f, 500f, 1000f);

        assertEquals(300f, rect.left, EPS);
        assertEquals(0f, rect.top, EPS);
        assertEquals(400f, rect.width, EPS);
        assertEquals(800f, rect.height, EPS);
        assertEquals(0.8f, rect.viewScale, EPS);

        // Touch in the left letterbox (x=50) must clamp to image x=0
        CornerPoint clampedLeft = CoordinateTransformer.viewToDecoded(
                50f, 400f, rect, 500f, 1000f, 0.5f, 1000f, 2000f);
        assertEquals(0f, clampedLeft.x, EPS);
        assertEquals(1000f, clampedLeft.y, EPS);

        // Center of view maps to exact center of decoded image (500, 1000)
        CornerPoint center = CoordinateTransformer.viewToDecoded(
                500f, 400f, rect, 500f, 1000f, 0.5f, 1000f, 2000f);
        assertEquals(500f, center.x, EPS);
        assertEquals(1000f, center.y, EPS);
    }

    @Test
    public void fitCenterLandscapeImageInTallViewWithPaddingHasVerticalLetterboxing() {
        // View: 440 x 940, padding: 20 each side -> available 400 x 900
        // Image: 1600 x 800 (2:1) -> scale 400/1600 = 0.25 -> drawn 400 x 200
        // left = 20, top = 20 + (900 - 200)/2 = 370
        CoordinateTransformer.DisplayRect rect = CoordinateTransformer.computeFitCenterRect(
                440f, 940f, 20f, 20f, 20f, 20f, 1600f, 800f);

        assertEquals(20f, rect.left, EPS);
        assertEquals(370f, rect.top, EPS);
        assertEquals(400f, rect.width, EPS);
        assertEquals(200f, rect.height, EPS);

        // Decoded image is 3200 x 1600 (reviewScale = 0.5)
        CornerPoint decodedBR = new CornerPoint(3200f, 1600f);
        CornerPoint viewBR = CoordinateTransformer.decodedToView(decodedBR, 0.5f, rect);
        assertEquals(420f, viewBR.x, EPS);
        assertEquals(570f, viewBR.y, EPS);

        CornerPoint backDecoded = CoordinateTransformer.viewToDecoded(
                viewBR.x, viewBR.y, rect, 1600f, 800f, 0.5f, 3200f, 1600f);
        assertEquals(3200f, backDecoded.x, EPS);
        assertEquals(1600f, backDecoded.y, EPS);
    }

    @Test
    public void normalizedAndDecodedRoundtrip() {
        CornerPoint decoded = new CornerPoint(750f, 300f);
        CornerPoint norm = CoordinateTransformer.decodedToNormalized(decoded, 1000f, 600f);
        assertEquals(0.75f, norm.x, EPS);
        assertEquals(0.5f, norm.y, EPS);

        CornerPoint back = CoordinateTransformer.normalizedToDecoded(norm, 1000f, 600f);
        assertEquals(750f, back.x, EPS);
        assertEquals(300f, back.y, EPS);
    }

    @Test
    public void cornerOrderingLabelsMatchContract() {
        assertEquals(Arrays.asList("TL", "TR", "BR", "BL"), CornerLabels.ORDER);
        assertEquals("TL", CornerLabels.labelFor(0));
        assertEquals("TR", CornerLabels.labelFor(1));
        assertEquals("BR", CornerLabels.labelFor(2));
        assertEquals("BL", CornerLabels.labelFor(3));
    }

    @Test
    public void validateCornersAcceptsValidQuadAndRejectsCrossedOrOutOfBounds() {
        List<CornerPoint> valid = CoordinateTransformer.defaultManualQuad(1000f, 800f);
        assertNull(CoordinateTransformer.validateCorners(valid, 1000f, 800f));

        // Crossed/self-intersecting quad (swap BR and BL)
        List<CornerPoint> crossed = Arrays.asList(
                new CornerPoint(100f, 100f),
                new CornerPoint(900f, 100f),
                new CornerPoint(100f, 700f),
                new CornerPoint(900f, 700f));
        assertNotNull(CoordinateTransformer.validateCorners(crossed, 1000f, 800f));

        // Out of bounds
        List<CornerPoint> oob = Arrays.asList(
                new CornerPoint(-10f, 100f),
                new CornerPoint(900f, 100f),
                new CornerPoint(900f, 700f),
                new CornerPoint(100f, 700f));
        String err = CoordinateTransformer.validateCorners(oob, 1000f, 800f);
        assertNotNull(err);
        assertTrue(err.contains("TL"));

        // Degenerate / tiny area
        List<CornerPoint> tiny = Arrays.asList(
                new CornerPoint(10f, 10f),
                new CornerPoint(12f, 10f),
                new CornerPoint(12f, 12f),
                new CornerPoint(10f, 12f));
        assertNotNull(CoordinateTransformer.validateCorners(tiny, 1000f, 800f));
    }
}
