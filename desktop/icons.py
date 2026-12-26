"""Regenerate the native app icons from the widget's vector drawing."""

import struct
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QBuffer, QIODevice
from widget import cat_image

if __name__ == "__main__":
    app = QApplication([])
    images = {}
    for size in (16, 32, 48, 64, 128, 256, 512, 1024):
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        cat_image("#6453ca", size).save(buf, "PNG")
        images[size] = bytes(buf.data())
    dest = Path(__file__).parent
    head = struct.pack("<HHH", 0, 1, 6)
    body = b""
    for size, png in list(images.items())[:6]:
        head += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), 102 + len(body)
        )
        body += png
    (dest / "cat.ico").write_bytes(head + body)
    body = b"".join(
        struct.pack(">4sI", name, len(images[n]) + 8) + images[n]
        for n, name in [
            (16, b"icp4"),
            (32, b"icp5"),
            (64, b"icp6"),
            (128, b"ic07"),
            (256, b"ic08"),
            (512, b"ic09"),
            (1024, b"ic10"),
            (32, b"ic11"),
            (64, b"ic12"),
            (256, b"ic13"),
            (512, b"ic14"),
        ]
    )
    (dest / "cat.icns").write_bytes(struct.pack(">4sI", b"icns", len(body) + 8) + body)
