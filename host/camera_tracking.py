"""摄像头取帧与四指关键点计算，由两版上位机共用。"""

import math
import time
from pathlib import Path

import cv2
import mediapipe as mp
from PIL import Image


MODEL_PATH = Path(__file__).resolve().with_name("hand_landmarker.task")
FINGERS = (
    ("拇指", (1, 2, 3, 4), (2, 3, 4)),
    ("食指", (5, 6, 7, 8), (5, 6, 7)),
    ("中指", (9, 10, 11, 12), (9, 10, 11)),
    ("无名指", (13, 14, 15, 16), (13, 14, 15)),
)


def bend_percent(points, joints):
    a = points[joints[0]]
    b = points[joints[1]]
    c = points[joints[2]]
    ux, uy, uz = a.x - b.x, a.y - b.y, a.z - b.z
    vx, vy, vz = c.x - b.x, c.y - b.y, c.z - b.z
    length = math.hypot(ux, uy, uz) * math.hypot(vx, vy, vz)
    if length < 1e-8 or not math.isfinite(length):
        return None

    dot = ux * vx + uy * vy + uz * vz
    cosine = max(-1.0, min(1.0, dot / length))
    angle = math.degrees(math.acos(cosine))
    percent = (175 - angle) / (175 - 90) * 100
    return round(max(0, min(100, percent)))


def measure_fingers(result, frame):
    if not result.hand_landmarks or not result.hand_world_landmarks:
        return ()

    height, width = frame.shape[:2]
    pixels = [(int(p.x * width), int(p.y * height)) for p in result.hand_landmarks[0]]
    points = result.hand_world_landmarks[0]
    readings = []
    for _, finger, joints in FINGERS:
        for a, b in zip(finger, finger[1:]):
            cv2.line(frame, pixels[a], pixels[b], (170, 237, 95), 2, cv2.LINE_AA)
        for point in finger:
            cv2.circle(frame, pixels[point], 4, (170, 237, 95), -1, cv2.LINE_AA)
        readings.append(bend_percent(points, joints))
    return tuple(readings)


def capture_camera(stop, latest_frame, errors, camera_index=0):
    # 摄像头和模型在后台线程，窗口只处理最新一帧。
    camera = None
    try:
        camera = cv2.VideoCapture(camera_index)
        if not camera.isOpened():
            raise RuntimeError(f"无法打开摄像头 {camera_index}。请检查摄像头编号或占用情况。")

        vision = mp.tasks.vision
        options = vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
        )
        with vision.HandLandmarker.create_from_options(options) as tracker:
            timestamp = -1
            while not stop.is_set():
                ok, frame = camera.read()
                if not ok:
                    raise RuntimeError("摄像头读取失败，可以重新打开摄像头。")
                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                timestamp = max(timestamp + 1, time.monotonic_ns() // 1_000_000)
                result = tracker.detect_for_video(image, timestamp)
                readings = measure_fingers(result, frame)
                preview = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                latest_frame.append((preview, readings, time.monotonic()))
    except Exception as error:
        if not stop.is_set():
            errors.append(str(error))
    finally:
        if camera is not None:
            camera.release()
