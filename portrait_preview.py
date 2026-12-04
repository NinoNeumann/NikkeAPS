"""Remove a flat gray matte from a frame while retaining its complete canvas."""

import cv2
import numpy as np
from PySide6.QtGui import QImage, QPixmap


def transparent_gray_matte(picture: QPixmap) -> QPixmap:
    if picture.isNull():
        return picture
    image = picture.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = image.width(), image.height()
    pixels = np.frombuffer(image.bits(), dtype=np.uint8).reshape(height, width, 4)
    # Images with an existing alpha channel keep the transparency they came with.
    if np.any(pixels[:, :, 3] != 255):
        return picture

    rgb = pixels[:, :, :3]
    corners = np.array([rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1]], dtype=np.int16)
    gray = np.median(corners, axis=0).astype(np.int16)
    if gray.max() - gray.min() > 18 or not 38 <= gray.mean() <= 220:
        return picture
    tolerance = 12
    if np.count_nonzero(np.max(np.abs(corners - gray), axis=1) <= tolerance) < 3:
        return picture
    matches = np.max(np.abs(rgb.astype(np.int16) - gray), axis=2) <= tolerance
    perimeter = np.concatenate((matches[0], matches[-1], matches[:, 0], matches[:, -1]))
    if perimeter.mean() < 0.55:
        return picture

    # Connect only the background touching the canvas edge. Enclosed gray
    # details of the portrait are not part of the matte.
    padded = np.pad(matches, 1, constant_values=True).astype(np.uint8)
    _, regions = cv2.connectedComponents(padded, connectivity=4)
    pixels[:, :, 3][regions[1:-1, 1:-1] == regions[0, 0]] = 0
    return QPixmap.fromImage(image)
