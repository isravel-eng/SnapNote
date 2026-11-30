
import numpy as np
import cv2

from app.core.exceptions import SnapNoteError

from app.pipeline.config import PipelineConfig
from app.pipeline.result import PipelineResult

from app.processing.compression._validation import (
    validate_image_array,
)

from app.processing.compression import (
    compress_jpeg,
    compress_png,
    compress_webp,
)

from app.processing.geometry.resize import resize_image
from app.processing.geometry.rotate import rotate_image
from app.processing.geometry.crop import crop_image

from app.processing.enhancement import (
    adjust_brightness_contrast,
    sharpen_image,
    denoise_image,
)

from app.processing.segmentation import (
    threshold_image,
    otsu_threshold,
    adaptive_threshold,
)


def run_pipeline(
    image_array: np.ndarray,
    config: PipelineConfig | None = None
) -> PipelineResult:
    """
    Execute the complete image processing pipeline.

    Operation order:
        1. Geometry
        2. Enhancement
        3. Segmentation
        4. Compression

    Input and output image arrays use RGB uint8 format.
    """

    validate_image_array(image_array)

    if config is None:
        config = PipelineConfig()

    if not isinstance(config, PipelineConfig):
        raise SnapNoteError(
            "Expected a PipelineConfig instance.",
            status_code=400
        )

    processed = image_array.copy()

    # --------------------------------------------------
    # 1. GEOMETRY
    # --------------------------------------------------

    if config.resize is not None:
        processed = resize_image(
            processed,
            width=config.resize.width,
            height=config.resize.height,
            interpolation=config.resize.interpolation
        )

    if config.rotate is not None:
        processed = rotate_image(
            processed,
            angle=config.rotate.angle,
            expand=config.rotate.expand,
            interpolation=config.rotate.interpolation,
            fill_color=config.rotate.fill_color
        )

    if config.crop is not None:
        processed = crop_image(
            processed,
            x=config.crop.x,
            y=config.crop.y,
            width=config.crop.width,
            height=config.crop.height
        )

    # --------------------------------------------------
    # 2. ENHANCEMENT
    # --------------------------------------------------

    if config.brightness_contrast is not None:
        processed = adjust_brightness_contrast(
            processed,
            brightness=config.brightness_contrast.brightness,
            contrast=config.brightness_contrast.contrast
        )

    if config.sharpen is not None:
        processed = sharpen_image(
            processed,
            strength=config.sharpen.strength
        )

    if config.denoise is not None:
        processed = denoise_image(
            processed,
            strength=config.denoise.strength,
            color_strength=config.denoise.color_strength,
            template_window_size=config.denoise.template_window_size,
            search_window_size=config.denoise.search_window_size
        )

    # --------------------------------------------------
    # 3. SEGMENTATION
    # --------------------------------------------------

    if config.segmentation is not None:
        segmentation = config.segmentation

        if segmentation.mode == "threshold":
            processed = threshold_image(
                processed,
                threshold=segmentation.threshold,
                max_value=segmentation.max_value,
                threshold_type=segmentation.threshold_type
            )

        elif segmentation.mode == "otsu":
            _, processed = otsu_threshold(
                processed,
                threshold_type=segmentation.threshold_type
            )

        elif segmentation.mode == "adaptive":
            processed = adaptive_threshold(
                processed,
                max_value=segmentation.max_value,
                method=segmentation.adaptive_method,
                block_size=segmentation.block_size,
                c=segmentation.c
            )

        # Convert single-channel mask back to RGB.
        try:
            processed = cv2.cvtColor(
                processed,
                cv2.COLOR_GRAY2RGB
            )
        except cv2.error as exc:
            raise SnapNoteError(
                "Unable to convert segmentation output to RGB.",
                status_code=400
            ) from exc

    # --------------------------------------------------
    # 4. COMPRESSION
    # --------------------------------------------------

    if config.image_format == "JPEG":
        compression_result = compress_jpeg(
            processed,
            quality=config.quality
        )

    elif config.image_format == "PNG":
        compression_result = compress_png(
            processed,
            compression_level=config.png_compression_level
        )

    elif config.image_format == "WEBP":
        compression_result = compress_webp(
            processed,
            quality=config.quality,
            lossless=config.webp_lossless,
            method=config.webp_method
        )

    else:
        raise SnapNoteError(
            "Unsupported compression format.",
            status_code=400
        )

    return PipelineResult(
        image_array=processed,
        encoded_content=compression_result.content,
        image_format=compression_result.image_format
    )
