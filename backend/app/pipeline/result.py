from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class PipelineResult:
    image_array: np.ndarray
    encoded_content: bytes
    image_format: str

    @property
    def width(self) -> int:
        return self.image_array.shape[1]

    @property
    def height(self) -> int:
        return self.image_array.shape[0]

    @property
    def channels(self) -> int:
        return self.image_array.shape[2]

    @property
    def size_bytes(self) -> int:
        return len(self.encoded_content)