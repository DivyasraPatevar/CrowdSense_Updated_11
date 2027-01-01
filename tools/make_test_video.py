"""Build a short SYNTHETIC test clip (a panning still photo that ships with the
installed ultralytics package) to check the detection pipeline without footage.

    python tools/make_test_video.py        ->  test_crowd.mp4
"""
from pathlib import Path

import cv2
import numpy as np
import ultralytics

photo = cv2.imread(str(Path(ultralytics.__file__).parent / "assets" / "bus.jpg"))
photo = cv2.resize(photo, (540, 720))
output = Path(__file__).resolve().parent.parent / "test_crowd.mp4"
writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"), 15, (1280, 720))
for index in range(150):
    canvas = np.full((720, 1280, 3), 40, np.uint8)
    x = 40 + int(330 * (1 - np.cos(index / 150 * 2 * np.pi)))
    canvas[:, x:x + 540] = photo
    writer.write(canvas)
writer.release()
print(f"Created {output}")
