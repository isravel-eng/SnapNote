import math
from typing import Any, Sequence

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing._validation import bgr_to_rgb, rgb_to_bgr, validate_rgb_image
from app.utils.validators import validate_image_dimensions


CANNY_THRESHOLD_PAIRS: tuple[tuple[int, int], ...] = (
    (20, 60),
    (30, 90),
    (50, 150),
    (70, 210),
    (90, 250),
)

APPROX_EPSILONS: tuple[float, ...] = (0.01, 0.015, 0.02, 0.03)


def order_points(points: Sequence[Sequence[float]] | np.ndarray) -> np.ndarray:
    """Order four 2D points consistently as TL, TR, BR, BL."""
    pts = np.asarray(points, dtype=np.float32)
    if pts.shape != (4, 2):
        raise SnapNoteError(
            "Expected exactly four 2D corner points.",
            status_code=400
        )

    sums = pts.sum(axis=1)
    differences = np.diff(pts, axis=1).reshape(-1)

    tl_idx = int(np.argmin(sums))
    tr_idx = int(np.argmin(differences))
    br_idx = int(np.argmax(sums))
    bl_idx = int(np.argmax(differences))

    if len({tl_idx, tr_idx, br_idx, bl_idx}) == 4:
        return np.array(
            [pts[tl_idx], pts[tr_idx], pts[br_idx], pts[bl_idx]],
            dtype=np.float32
        )

    # Fallback ordering by vertical position then horizontal position
    sorted_by_y = pts[np.argsort(pts[:, 1])]
    top_two = sorted_by_y[:2]
    bottom_two = sorted_by_y[2:]

    top_ordered = top_two[np.argsort(top_two[:, 0])]
    bottom_ordered = bottom_two[np.argsort(bottom_two[:, 0])]

    return np.array(
        [
            top_ordered[0],
            top_ordered[1],
            bottom_ordered[1],
            bottom_ordered[0],
        ],
        dtype=np.float32
    )


def _preprocess_for_board_detection(image_bgr: np.ndarray) -> np.ndarray:
    """Apply grayscale conversion, CLAHE contrast enhancement, and Gaussian blur."""
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    return cv2.GaussianBlur(enhanced, (5, 5), 0)


def _detect_board_candidates(
    blurred: np.ndarray,
    image_area: int
) -> list[dict[str, Any]]:
    """Find convex four-corner board contour candidates across Canny thresholds."""
    kernel = np.ones((5, 5), np.uint8)
    candidates: list[dict[str, Any]] = []

    for low, high in CANNY_THRESHOLD_PAIRS:
        edges = cv2.Canny(blurred, low, high)
        closed = cv2.morphologyEx(
            edges,
            cv2.MORPH_CLOSE,
            kernel,
            iterations=2
        )
        contours, _ = cv2.findContours(
            closed,
            cv2.RETR_LIST,
            cv2.CHAIN_APPROX_SIMPLE
        )

        for contour in contours:
            area = float(cv2.contourArea(contour))
            if area < image_area * 0.02 or area > image_area * 0.97:
                continue

            perimeter = float(cv2.arcLength(contour, True))
            if perimeter <= 0:
                continue

            for epsilon in APPROX_EPSILONS:
                approx = cv2.approxPolyDP(
                    contour,
                    epsilon * perimeter,
                    True
                )
                if len(approx) == 4 and cv2.isContourConvex(approx):
                    candidates.append({
                        "area": area,
                        "corners": approx.reshape(4, 2).astype(np.float32),
                    })

    return candidates


def _compute_warp_dimensions(points: np.ndarray) -> tuple[int, int]:
    """Compute target width and height from ordered TL, TR, BR, BL corners."""
    tl, tr, br, bl = points
    width = int(max(
        float(np.linalg.norm(br - bl)),
        float(np.linalg.norm(tr - tl)),
    ))
    height = int(max(
        float(np.linalg.norm(tr - br)),
        float(np.linalg.norm(tl - bl)),
    ))
    return width, height


def _candidate_score(candidate: dict[str, Any], image_area: int) -> float:
    """Score a quadrilateral candidate using area ratio and board aspect ratio."""
    points = order_points(candidate["corners"])
    if cv2.contourArea(points) <= 0:
        return -1.0

    tl, tr, br, bl = points
    top = float(np.linalg.norm(tr - tl))
    bottom = float(np.linalg.norm(br - bl))
    left = float(np.linalg.norm(bl - tl))
    right = float(np.linalg.norm(br - tr))

    average_width = (top + bottom) / 2.0
    average_height = (left + right) / 2.0
    if average_height <= 0.0:
        return -1.0

    warp_width, warp_height = _compute_warp_dimensions(points)
    if warp_width < 2 or warp_height < 2:
        return -1.0

    ratio = average_width / average_height
    if ratio < 1.05 or ratio > 5.0:
        return -1.0

    area_ratio = float(candidate["area"]) / float(image_area)
    shape_score = min(ratio / 1.4, 1.0)
    return area_ratio * shape_score


def _select_best_candidate(
    candidates: list[dict[str, Any]],
    image_area: int
) -> np.ndarray | None:
    """Select the highest-scoring quadrilateral candidate or return None."""
    if not candidates:
        return None

    best_score = -1.0
    best_points: np.ndarray | None = None

    for candidate in candidates:
        score = _candidate_score(candidate, image_area)
        if score > best_score:
            best_score = score
            best_points = order_points(candidate["corners"])

    if best_score <= 0.0 or best_points is None:
        return None

    return best_points


def _validate_manual_corners(
    manual_corners: Any,
    image_width: int,
    image_height: int
) -> np.ndarray:
    """Validate and order caller-supplied manual corner coordinates."""
    if not isinstance(manual_corners, (list, tuple, np.ndarray)) or len(manual_corners) != 4:
        raise SnapNoteError(
            "manual_corners must contain exactly four [x, y] points.",
            status_code=400
        )

    parsed: list[list[float]] = []
    for point in manual_corners:
        if not isinstance(point, (list, tuple, np.ndarray)) or len(point) != 2:
            raise SnapNoteError(
                "Each manual corner must be a [x, y] coordinate pair.",
                status_code=400
            )
        x, y = point[0], point[1]
        if (
            isinstance(x, bool)
            or isinstance(y, bool)
            or not isinstance(x, (int, float, np.integer, np.floating))
            or not isinstance(y, (int, float, np.integer, np.floating))
            or not math.isfinite(float(x))
            or not math.isfinite(float(y))
        ):
            raise SnapNoteError(
                "Manual corner coordinates must be finite numbers.",
                status_code=400
            )
        fx, fy = float(x), float(y)
        if fx < 0.0 or fx > float(image_width) or fy < 0.0 or fy > float(image_height):
            raise SnapNoteError(
                "Manual corner coordinates must lie within image bounds.",
                status_code=400
            )
        parsed.append([fx, fy])

    ordered = order_points(parsed)
    if float(cv2.contourArea(ordered)) <= 1.0:
        raise SnapNoteError(
            "Manual corners do not form a valid non-degenerate quadrilateral.",
            status_code=400
        )

    width, height = _compute_warp_dimensions(ordered)
    if width < 2 or height < 2:
        raise SnapNoteError(
            "Manual corners produce invalid board dimensions.",
            status_code=400
        )

    validate_image_dimensions(width, height)
    return ordered


def _warp_perspective(image_bgr: np.ndarray, ordered_points: np.ndarray) -> np.ndarray:
    """Warp the quadrilateral defined by TL, TR, BR, BL points into a flat rectangle."""
    width, height = _compute_warp_dimensions(ordered_points)
    if width < 2 or height < 2:
        raise SnapNoteError(
            "Invalid rectified board dimensions.",
            status_code=400
        )
    validate_image_dimensions(width, height)

    destination = np.array(
        [
            [0, 0],
            [width - 1, 0],
            [width - 1, height - 1],
            [0, height - 1],
        ],
        dtype=np.float32
    )

    matrix = cv2.getPerspectiveTransform(ordered_points, destination)
    return cv2.warpPerspective(image_bgr, matrix, (width, height))


def rectify_board(
    image_rgb: np.ndarray,
    manual_corners: Sequence[Sequence[float]] | np.ndarray | None = None
) -> tuple[np.ndarray, dict[str, Any]]:
    """Detect and perspective-rectify a classroom board in an RGB uint8 image.

    Returns (rectified_rgb, metadata). If automatic detection does not find a
    reliable four-corner board and manual_corners is None, returns an unchanged
    copy of the input image with board_detected=False and rectification_applied=False.
    """
    validated_rgb = validate_rgb_image(image_rgb)
    image_height, image_width = validated_rgb.shape[:2]
    image_area = image_height * image_width

    image_bgr = rgb_to_bgr(validated_rgb)

    if manual_corners is not None:
        ordered_corners = _validate_manual_corners(
            manual_corners,
            image_width,
            image_height
        )
        try:
            warped_bgr = _warp_perspective(image_bgr, ordered_corners)
        except cv2.error as exc:
            raise SnapNoteError(
                "Unable to rectify board using manual corners.",
                status_code=400
            ) from exc

        rectified_rgb = bgr_to_rgb(warped_bgr)
        return rectified_rgb, {
            "board_detected": True,
            "rectification_applied": True,
            "manual_correction": True,
            "corners": [
                [round(float(x), 2), round(float(y), 2)]
                for x, y in ordered_corners
            ],
            "rectified_width": int(rectified_rgb.shape[1]),
            "rectified_height": int(rectified_rgb.shape[0]),
            "warning": None,
        }

    try:
        blurred = _preprocess_for_board_detection(image_bgr)
        candidates = _detect_board_candidates(blurred, image_area)
        best_corners = _select_best_candidate(candidates, image_area)

        if best_corners is None:
            return np.ascontiguousarray(validated_rgb.copy()), {
                "board_detected": False,
                "rectification_applied": False,
                "manual_correction": False,
                "corners": None,
                "rectified_width": int(image_width),
                "rectified_height": int(image_height),
                "warning": (
                    "Automatic board boundary detection did not find a reliable "
                    "four-corner board; original image retained."
                ),
            }

        warped_bgr = _warp_perspective(image_bgr, best_corners)
    except SnapNoteError:
        raise
    except cv2.error as exc:
        raise SnapNoteError(
            "Unexpected OpenCV error during board rectification.",
            status_code=500
        ) from exc

    rectified_rgb = bgr_to_rgb(warped_bgr)
    return rectified_rgb, {
        "board_detected": True,
        "rectification_applied": True,
        "manual_correction": False,
        "corners": [
            [round(float(x), 2), round(float(y), 2)]
            for x, y in best_corners
        ],
        "rectified_width": int(rectified_rgb.shape[1]),
        "rectified_height": int(rectified_rgb.shape[0]),
        "warning": None,
    }
