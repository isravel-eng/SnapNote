import warnings
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.constants import SUPPORTED_IMAGE_FORMATS
from app.core.exceptions import SnapNoteError
from app.utils.validators import validate_image_dimensions


def decode_image(content: bytes) -> tuple[np.ndarray, str]:
    """Decode uploaded image bytes into a C-contiguous RGB uint8 array and format."""
    if not isinstance(content, (bytes, bytearray)) or not content:
        raise SnapNoteError(
            "Invalid or empty image payload.",
            status_code=400
        )

    try:
        with warnings.catch_warnings():
            warnings.simplefilter(
                "error",
                Image.DecompressionBombWarning
            )

            with Image.open(BytesIO(content)) as source:
                image_format = source.format

                if image_format not in SUPPORTED_IMAGE_FORMATS:
                    raise SnapNoteError(
                        "Unsupported image format. Use JPEG, PNG or WEBP.",
                        status_code=415
                    )

                if getattr(source, "is_animated", False):
                    raise SnapNoteError(
                        "Animated images are not supported.",
                        status_code=415
                    )

                width, height = source.size
                validate_image_dimensions(width, height)

                source.verify()

            with Image.open(BytesIO(content)) as source:
                image = ImageOps.exif_transpose(source)
                image.load()

                transposed_width, transposed_height = image.size
                validate_image_dimensions(transposed_width, transposed_height)

                rgb_image = image.convert("RGB")

                image_array = np.ascontiguousarray(
                    np.asarray(rgb_image, dtype=np.uint8)
                )

                return image_array, image_format

    except SnapNoteError:
        raise

    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        ValueError
    ) as exc:
        raise SnapNoteError(
            "Invalid or corrupted image file.",
            status_code=400
        ) from exc
