from typing import Any

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing._validation import validate_rgb_image
from app.processing.enhancement.brightness_contrast import (
    apply_clahe_lab,
    boost_saturation,
)
from app.processing.enhancement.denoise import bilateral_denoise
from app.processing.enhancement.sharpen import unsharp_mask


def _classify_lighting(mean_brightness: float, contrast_std: float) -> str:
    """Classify board illumination using thresholds from enhanced_image.ipynb."""
    if mean_brightness < 85.0:
        return "dark"
    if mean_brightness > 190.0 and contrast_std < 40.0:
        return "washed_out"
    return "moderate"


def enhance_image(
    image_rgb: np.ndarray,
    *,
    clahe_clip_limit: float = 2.0,
    clahe_tile_grid_size: tuple[int, int] = (8, 8),
    bilateral_diameter: int = 5,
    bilateral_sigma_color: float = 50.0,
    bilateral_sigma_space: float = 50.0,
    unsharp_sigma: float = 1.5,
    unsharp_alpha: float = 1.4,
    unsharp_beta: float = -0.4,
    saturation_scale: float = 1.15,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Enhance board image readability using the selected notebook pipeline.

    Sequence extracted from enhanced_image.ipynb:
    1. LAB luminance CLAHE contrast enhancement.
    2. Edge-preserving bilateral denoising.
    3. Gentle unsharp masking.
    4. Subtle HSV saturation boost.
    """
    validated_rgb = validate_rgb_image(image_rgb)

    try:
        input_gray = cv2.cvtColor(validated_rgb, cv2.COLOR_RGB2GRAY)
        input_mean = float(input_gray.mean())
        input_std = float(input_gray.std())
        lighting_observation = _classify_lighting(input_mean, input_std)

        selected_parameters = {
            "contrast": {
                "method": "CLAHE_LAB",
                "clip_limit": float(clahe_clip_limit),
                "tile_grid_size": list(clahe_tile_grid_size),
            },
            "denoise": {
                "method": "bilateral",
                "d": int(bilateral_diameter),
                "sigma_color": float(bilateral_sigma_color),
                "sigma_space": float(bilateral_sigma_space),
            },
            "sharpen": {
                "method": "unsharp_mask",
                "sigma": float(unsharp_sigma),
                "alpha": float(unsharp_alpha),
                "beta": float(unsharp_beta),
            },
            "colour": {
                "method": "hsv_saturation",
                "scale": float(saturation_scale),
            },
            "fft_filtering": "documented_optional_not_applied",
        }

        if input_std < 1e-3:
            output_rgb = np.ascontiguousarray(validated_rgb.copy())
            return output_rgb, {
                "enhancement_applied": False,
                "operations_applied": [],
                "parameters": selected_parameters,
                "diagnostics": {
                    "input_mean_brightness": round(input_mean, 2),
                    "input_contrast_std": round(input_std, 2),
                    "output_mean_brightness": round(input_mean, 2),
                    "output_contrast_std": round(input_std, 2),
                    "lighting_observation": lighting_observation,
                },
                "warning": (
                    "Input image has uniform intensity; enhancement skipped "
                    "to preserve original pixels."
                ),
            }

        step1 = apply_clahe_lab(
            validated_rgb,
            clip_limit=clahe_clip_limit,
            tile_grid_size=clahe_tile_grid_size,
        )
        step2 = bilateral_denoise(
            step1,
            diameter=bilateral_diameter,
            sigma_color=bilateral_sigma_color,
            sigma_space=bilateral_sigma_space,
        )
        step3 = unsharp_mask(
            step2,
            sigma=unsharp_sigma,
            alpha=unsharp_alpha,
            beta=unsharp_beta,
        )
        enhanced_rgb = boost_saturation(step3, scale=saturation_scale)

        output_gray = cv2.cvtColor(enhanced_rgb, cv2.COLOR_RGB2GRAY)
        output_mean = float(output_gray.mean())
        output_std = float(output_gray.std())

        return np.ascontiguousarray(enhanced_rgb), {
            "enhancement_applied": True,
            "operations_applied": [
                "clahe_lab",
                "bilateral_denoise",
                "unsharp_mask",
                "hsv_saturation_boost",
            ],
            "parameters": selected_parameters,
            "diagnostics": {
                "input_mean_brightness": round(input_mean, 2),
                "input_contrast_std": round(input_std, 2),
                "output_mean_brightness": round(output_mean, 2),
                "output_contrast_std": round(output_std, 2),
                "lighting_observation": lighting_observation,
            },
            "warning": None,
        }
    except SnapNoteError:
        raise
    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to enhance image.",
            status_code=500
        ) from exc
