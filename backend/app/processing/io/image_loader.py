
import warnings
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from app.core.constants import SUPPORTED_IMAGE_FORMATS
from app.core.exceptions import SnapNoteError


def decode_image(content: bytes):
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

                if (
                    width > settings.MAX_IMAGE_WIDTH
                    or height > settings.MAX_IMAGE_HEIGHT
                    or width * height > settings.MAX_IMAGE_PIXELS
                ):
                    raise SnapNoteError(
                        "Image dimensions exceed the allowed limits.",
                        status_code=413
                    )

                source.verify()

            with Image.open(BytesIO(content)) as source:
                image = ImageOps.exif_transpose(source)
                image.load()

                rgb_image = image.convert("RGB")

                image_array = np.asarray(
                    rgb_image,
                    dtype=np.uint8
                ).copy()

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
