import math
from typing import Any, Sequence

import cv2
import numpy as np

from app.core.config import settings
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


def _candidate_score(
    candidate: dict[str, Any],
    image_area: int,
    allow_portrait: bool = False
) -> float:
    """Score a quadrilateral candidate using area ratio and aspect ratio.

    The legacy rule (allow_portrait=False) only accepts landscape boards with
    width/height in [1.05, 5.0]. With allow_portrait=True the orientation is
    ignored and only the elongation max(w/h, h/w) is limited to 5.0.
    """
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
    if average_height <= 0.0 or average_width <= 0.0:
        return -1.0

    warp_width, warp_height = _compute_warp_dimensions(points)
    if warp_width < 2 or warp_height < 2:
        return -1.0

    ratio = average_width / average_height
    if allow_portrait:
        aspect = max(ratio, 1.0 / ratio)
        if aspect > 5.0:
            return -1.0
    else:
        if ratio < 1.05 or ratio > 5.0:
            return -1.0
        aspect = ratio

    area_ratio = float(candidate["area"]) / float(image_area)
    shape_score = min(aspect / 1.4, 1.0)
    return area_ratio * shape_score


def _select_best_candidate_scored(
    candidates: list[dict[str, Any]],
    image_area: int,
    allow_portrait: bool = False
) -> tuple[np.ndarray, float, float, int] | None:
    """Return (ordered_points, score, area_ratio, valid_candidate_count) or None."""
    if not candidates:
        return None

    best_score = -1.0
    best_points: np.ndarray | None = None
    best_area = 0.0
    valid_count = 0

    for candidate in candidates:
        score = _candidate_score(candidate, image_area, allow_portrait)
        if score > 0.0:
            valid_count += 1
        if score > best_score:
            best_score = score
            best_points = order_points(candidate["corners"])
            best_area = float(candidate["area"]) / float(image_area)

    if best_score <= 0.0 or best_points is None:
        return None

    return best_points, best_score, best_area, valid_count


def _select_best_candidate(
    candidates: list[dict[str, Any]],
    image_area: int
) -> np.ndarray | None:
    """Select the highest-scoring quadrilateral candidate or return None."""
    selected = _select_best_candidate_scored(candidates, image_area)
    return None if selected is None else selected[0]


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


DETECTOR_METHOD = "canny_contour_quad"
DETECTOR_VERSION = "rectify.canny-quad.v1"
CORNER_ORDER_NAMES: tuple[str, str, str, str] = (
    "top_left",
    "top_right",
    "bottom_right",
    "bottom_left",
)
COORDINATE_SPACES: tuple[str, ...] = ("decoded_pixels", "normalized")


def _corner_error(
    message: str,
    code: str,
    details: dict[str, Any] | None = None,
    status_code: int = 400
) -> SnapNoteError:
    merged: dict[str, Any] = {"expected_order": list(CORNER_ORDER_NAMES)}
    if details:
        merged.update(details)
    return SnapNoteError(message, status_code=status_code, code=code, details=merged)


def detect_board_corners(
    image_rgb: np.ndarray,
    *,
    allow_portrait: bool = True
) -> tuple[np.ndarray | None, dict[str, Any]]:
    """Detect board/document corners without warping the image.

    Returns (corners, meta). ``corners`` is a float32 (4, 2) array ordered
    TL, TR, BR, BL or None when no reliable four-corner quadrilateral exists.
    ``meta`` contains method, detector_version, candidate_count, score and area_ratio.
    """
    validated_rgb = validate_rgb_image(image_rgb)
    image_height, image_width = validated_rgb.shape[:2]
    image_area = image_height * image_width

    meta: dict[str, Any] = {
        "method": DETECTOR_METHOD,
        "detector_version": DETECTOR_VERSION,
        "candidate_count": 0,
        "score": None,
        "area_ratio": None,
    }

    try:
        blurred = _preprocess_for_board_detection(rgb_to_bgr(validated_rgb))
        candidates = _detect_board_candidates(blurred, image_area)
        selected = _select_best_candidate_scored(
            candidates,
            image_area,
            allow_portrait
        )
    except cv2.error as exc:
        raise SnapNoteError(
            "Unexpected OpenCV error during board detection.",
            status_code=500
        ) from exc

    meta["candidate_count"] = len(candidates)
    if selected is None:
        return None, meta

    points, score, area_ratio, _valid_count = selected
    meta["score"] = round(float(score), 4)
    meta["area_ratio"] = round(float(area_ratio), 4)
    return points, meta


def compute_output_size(ordered_corners: Sequence[Sequence[float]] | np.ndarray) -> tuple[int, int]:
    """Return the (width, height) a warp of the TL, TR, BR, BL corners produces."""
    return _compute_warp_dimensions(np.asarray(ordered_corners, dtype=np.float32))


def warp_to_rectangle(
    image_rgb: np.ndarray,
    ordered_corners: Sequence[Sequence[float]] | np.ndarray
) -> np.ndarray:
    """Perspective-warp an RGB image using TL, TR, BR, BL corners (no reordering)."""
    validated_rgb = validate_rgb_image(image_rgb)
    points = np.asarray(ordered_corners, dtype=np.float32)
    if points.shape != (4, 2):
        raise SnapNoteError("Expected exactly four 2D corner points.", status_code=400)
    try:
        warped_bgr = _warp_perspective(rgb_to_bgr(validated_rgb), points)
    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to rectify board using the supplied corners.",
            status_code=400
        ) from exc
    return bgr_to_rgb(warped_bgr)


def validate_corner_quad(
    corners: Any,
    width: int,
    height: int,
    *,
    coordinate_space: str = "decoded_pixels"
) -> np.ndarray:
    """Strictly validate four user corners (TL, TR, BR, BL) and return float32 pixels.

    The supplied order is authoritative: points are never reordered. Raises
    SnapNoteError (400) with a machine-readable ``code`` on any violation.
    """
    if coordinate_space not in COORDINATE_SPACES:
        raise _corner_error(
            "Unsupported coordinate_space. Use 'decoded_pixels' or 'normalized'.",
            "INVALID_COORDINATE_SPACE",
        )

    if isinstance(corners, np.ndarray):
        corners = corners.tolist()
    if not isinstance(corners, (list, tuple)) or len(corners) != 4:
        raise _corner_error(
            "Exactly four corner points are required.",
            "CORNER_COUNT_INVALID",
        )

    parsed: list[list[float]] = []
    for index, point in enumerate(corners):
        if isinstance(point, np.ndarray):
            point = point.tolist()
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise _corner_error(
                "Each corner must be an [x, y] pair.",
                "CORNER_SHAPE_INVALID",
                {"corner_index": index},
            )
        pair: list[float] = []
        for value in point:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float, np.integer, np.floating))
                or not math.isfinite(float(value))
            ):
                raise _corner_error(
                    "Corner coordinates must be finite numbers.",
                    "CORNER_NOT_FINITE",
                    {"corner_index": index},
                )
            pair.append(float(value))
        parsed.append(pair)

    pts = np.asarray(parsed, dtype=np.float64)
    bounds_details = {
        "image_width": int(width),
        "image_height": int(height),
        "coordinate_space": coordinate_space,
    }

    if coordinate_space == "normalized":
        for index, (x, y) in enumerate(pts):
            if x < 0.0 or x > 1.0 or y < 0.0 or y > 1.0:
                raise _corner_error(
                    "Normalized corner coordinates must lie within [0, 1].",
                    "CORNER_OUT_OF_BOUNDS",
                    {"corner_index": index, **bounds_details},
                )
        pts = pts * np.array([float(width), float(height)])
    else:
        for index, (x, y) in enumerate(pts):
            if x < 0.0 or x > float(width) or y < 0.0 or y > float(height):
                raise _corner_error(
                    "Corner coordinates must lie within the image.",
                    "CORNER_OUT_OF_BOUNDS",
                    {"corner_index": index, **bounds_details},
                )

    pts = np.round(pts, 2)

    # Distinct points and minimum separation
    min_edge = min(
        float(settings.CORNER_MIN_EDGE_PX),
        0.05 * float(min(width, height))
    )
    min_distance = float("inf")
    for i in range(4):
        for j in range(i + 1, 4):
            distance = float(np.linalg.norm(pts[i] - pts[j]))
            min_distance = min(min_distance, distance)
            if distance == 0.0:
                raise _corner_error(
                    "Corner points must be distinct.",
                    "CORNER_DUPLICATE",
                    {"corner_indices": [i, j]},
                )
    if min_distance < min_edge:
        raise _corner_error(
            "Corner points are too close together.",
            "CORNER_TOO_CLOSE",
            {"min_distance_px": round(min_distance, 2), "required_px": round(min_edge, 2)},
        )

    # Convexity, winding and self-intersection (y axis points down: clockwise > 0)
    edges = np.roll(pts, -1, axis=0) - pts
    following = np.roll(edges, -1, axis=0)
    cross = edges[:, 0] * following[:, 1] - edges[:, 1] * following[:, 0]
    if bool(np.any(np.abs(cross) <= 1.0)):
        raise _corner_error(
            "Corner points form a degenerate (collinear) quadrilateral.",
            "CORNER_DEGENERATE",
        )
    if bool(np.all(cross < 0)):
        raise _corner_error(
            "Corners are not in top-left, top-right, bottom-right, bottom-left order.",
            "CORNER_WRONG_ORDER",
            {"coordinate_space": coordinate_space},
        )
    if not bool(np.all(cross > 0)):
        raise _corner_error(
            "Corners do not form a convex quadrilateral.",
            "CORNER_NOT_CONVEX",
            {"coordinate_space": coordinate_space},
        )

    # Corner roles: the first two points must be the upper edge, first/last the left edge
    top_mean_y = (pts[0][1] + pts[1][1]) / 2.0
    bottom_mean_y = (pts[2][1] + pts[3][1]) / 2.0
    left_mean_x = (pts[0][0] + pts[3][0]) / 2.0
    right_mean_x = (pts[1][0] + pts[2][0]) / 2.0
    if not (top_mean_y < bottom_mean_y and left_mean_x < right_mean_x):
        raise _corner_error(
            "Corners are not in top-left, top-right, bottom-right, bottom-left order.",
            "CORNER_WRONG_ORDER",
            {"coordinate_space": coordinate_space},
        )

    area = 0.5 * abs(float(
        np.sum(pts[:, 0] * np.roll(pts[:, 1], -1) - np.roll(pts[:, 0], -1) * pts[:, 1])
    ))
    if area < float(settings.CORNER_MIN_AREA_RATIO) * float(width) * float(height):
        raise _corner_error(
            "Selected area is too small.",
            "CORNER_AREA_TOO_SMALL",
            {"area_ratio": round(area / (float(width) * float(height)), 4)},
        )

    min_angle = float(settings.CORNER_MIN_ANGLE_DEG)
    for index in range(4):
        previous_vec = pts[index - 1] - pts[index]
        next_vec = pts[(index + 1) % 4] - pts[index]
        denominator = float(np.linalg.norm(previous_vec) * np.linalg.norm(next_vec))
        cosine = float(np.dot(previous_vec, next_vec)) / denominator
        angle = math.degrees(math.acos(max(-1.0, min(1.0, cosine))))
        if angle < min_angle or angle > 180.0 - min_angle:
            raise _corner_error(
                "Corner angles are too extreme.",
                "CORNER_ANGLE_INVALID",
                {"corner_index": index, "angle_degrees": round(angle, 1)},
            )

    ordered = pts.astype(np.float32)
    out_width, out_height = _compute_warp_dimensions(ordered)
    if out_width < 2 or out_height < 2:
        raise _corner_error(
            "Corners produce invalid board dimensions.",
            "CORNER_DEGENERATE",
        )
    if max(out_width, out_height) / float(min(out_width, out_height)) > float(settings.CORNER_MAX_ASPECT_RATIO):
        raise _corner_error(
            "Selected region is too narrow.",
            "CORNER_SLIVER",
            {"output_width": out_width, "output_height": out_height},
        )
    try:
        validate_image_dimensions(out_width, out_height)
    except SnapNoteError as exc:
        raise _corner_error(
            exc.message,
            "CORNER_OUTPUT_TOO_LARGE",
            status_code=exc.status_code,
        ) from exc

    return ordered


def rectify_board(
    image_rgb: np.ndarray,
    manual_corners: Sequence[Sequence[float]] | np.ndarray | None = None,
    *,
    strict: bool = False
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
        if strict:
            ordered_corners = validate_corner_quad(
                manual_corners,
                image_width,
                image_height
            )
        else:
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
        best_corners, _detection_meta = detect_board_corners(
            validated_rgb,
            allow_portrait=False
        )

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
