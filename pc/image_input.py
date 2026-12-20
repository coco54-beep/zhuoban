# -*- coding: utf-8 -*-
"""Prepare local images for vision-capable chat models."""
import base64
from PyQt5.QtCore import Qt, QBuffer, QIODevice
from PyQt5.QtGui import QImage, QColor, QPainter

MAX_SIDE = 1280
MAX_BYTES = 4 * 1024 * 1024


def prepare(source, max_side=MAX_SIDE, max_bytes=MAX_BYTES):
    """Return (data_url_jpeg_base64, preview_qimage) for a path or QImage."""
    img = QImage(source) if isinstance(source, QImage) else QImage(str(source))
    if img.isNull():
        raise ValueError('无法读取这张图片，请换一张 PNG、JPG、WebP 或 BMP 图片。')
    if img.width() > max_side or img.height() > max_side:
        img = img.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    if img.hasAlphaChannel():
        flat = QImage(img.size(), QImage.Format_RGB32)
        flat.fill(QColor('white'))
        painter = QPainter(flat)
        painter.drawImage(0, 0, img)
        painter.end()
        img = flat
    for side, quality in ((max_side, 85), (960, 82), (720, 78), (512, 72)):
        test = img
        if max(test.width(), test.height()) > side:
            test = test.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        ok = test.save(buf, 'JPEG', quality)
        data = bytes(buf.data())
        buf.close()
        if ok and data and len(data) * 4 // 3 + 64 <= max_bytes:
            url = 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii')
            return url, QImage.fromData(data)
    raise ValueError('图片压缩后仍然太大，请换一张小一点的图片。')
