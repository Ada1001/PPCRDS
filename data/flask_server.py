from flask import Flask, request, Response
from flask_socketio import SocketIO
from flask_cors import CORS
from receive import create_inlet_diting, create_inlets_ECG, create_inlets_EEG
import json
import os
import numpy as np
from numpy import nan
import time
from datetime import datetime
import cv2
import mediapipe as mp
import threading
from imutils.video import VideoStream
import imutils
from PIL import Image
from io import BytesIO
import base64

outputFrame = None
lock = threading.Lock()

# ✅ FIX Bug3: emotion_queue 加专用锁，防止多线程 race condition
emotion_queue = []
emotion_queue_lock = threading.Lock()

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
socketio = SocketIO(app, cors_allowed_origins='*', async_mode='threading')
CORS(app, supports_credentials=True)
disconnected = True

mp_face_detection = mp.solutions.face_detection
mp_drawing = mp.solutions.drawing_utils
mp_face_mesh = mp.solutions.face_mesh

vs = VideoStream(src=0).start()
time.sleep(2.0)

topography_width = 500
topography_height = 250

others_stream = {
    "heartRate": 1,
    "respiration": 1,
    "leftEnergy": 1,
    "ECG": 3000,
    "RESP": 3000,
    "EDA": 3000,
    "PULSE": 3000,
    "mean": 1,
    "variance": 1,
    "value": 1,
    # ✅ FIX Bug2: 统一拼写为 coordinates
    "coordinates": 120,
}

EEG_stream = {
    "emotion": 5,
    "topography": topography_height * topography_width * 3,
    "cognitiveLoad": 1,
    "vigilance": 1,
}
EEG_BASE_LENGTH = sum(EEG_stream.values())
EEG_STABILITY_FIELDS = ("mean", "variance", "value", "coordinates")
EEG_WITH_STABILITY_LENGTH = EEG_BASE_LENGTH + sum(others_stream[key] for key in EEG_STABILITY_FIELDS)


@app.route("/")
def index():
    return 'hello'


@socketio.on("connect")
def connect():
    global disconnected
    disconnected = False
    print("Client connected")


@socketio.on("disconnect")
def disconnect():
    global disconnected
    disconnected = True
    print("Client disconnected")


@app.route("/video_feed")
def video_feed():
    return Response(
        generate(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


def send_EEG_data():
    global disconnected
    inlet = create_inlets_EEG()
    while True:
        # ✅ FIX Bug4: 使用 timeout 避免无限阻塞，配合 sleep 防止 CPU 满载
        sample, _ = inlet.pull_sample(timeout=1.0)
        if sample is None:
            time.sleep(0.01)
            continue
        print(f"EEG data received at: {datetime.now().isoformat(sep=' ', timespec='milliseconds')}", flush=True)
        if not disconnected:
            json_data = parse_EEG_data(sample)
            socketio.emit("data", json_data)
            print(f"EEG data sent at: {datetime.now().isoformat(sep=' ', timespec='milliseconds')}", flush=True)


def send_diting_EEG_data():
    inlet = create_inlet_diting()
    print("[Diting Brain 8ch] Connected to EEG_process_Diting8", flush=True)
    while True:
        sample, _ = inlet.pull_sample(timeout=1.0)
        if sample is None:
            continue
        if len(sample) != EEG_WITH_STABILITY_LENGTH:
            app.logger.warning("Ignoring Diting EEG sample with %d values", len(sample))
            continue
        if not disconnected:
            socketio.emit("data", parse_diting_EEG_data(sample))
            print(f"[Diting Brain 8ch] EEG data sent at: {datetime.now().isoformat(sep=' ', timespec='milliseconds')}", flush=True)


def send_other_data():
    global disconnected
    inlet = create_inlets_ECG()
    while True:
        # ✅ FIX Bug4: 同上
        sample, _ = inlet.pull_sample(timeout=1.0)
        if sample is None:
            time.sleep(0.01)
            continue
        print(f"Other data received at: {datetime.now().isoformat(sep=' ', timespec='milliseconds')}", flush=True)
        if not disconnected:
            json_data = parse_other_data(sample)
            socketio.emit("data", json_data)
            print(f"Other data sent at: {datetime.now().isoformat(sep=' ', timespec='milliseconds')}", flush=True)


def parse_other_data(data):
    json_data = {}
    offset = 0

    for field in others_stream:
        length = others_stream[field]
        # ✅ FIX Bug2: 字段名已统一为 coordinates
        if field == 'coordinates':
            field_data = data[offset:offset + length]
            json_data[field] = np.array(field_data).reshape(-1, 2).tolist()
        elif length == 1:
            json_data[field] = data[offset]
        else:
            json_data[field] = data[offset:offset + length]

        offset += length

    if np.isnan(json_data['respiration']):
        json_data['respiration'] = 0

    return json.dumps(json_data)


def parse_EEG_data(data):
    json_data = {}
    offset = 0

    for field in EEG_stream:
        length = EEG_stream[field]

        if field == 'topography':
            field_data = data[offset:offset + length]
            image_data = np.array(field_data).reshape(topography_height, topography_width, 3)
            json_data['topographyJpeg'] = decode_pixel_array(image_data)
        elif field == 'emotion':
            emotion = data[offset:offset + length]
            # ✅ FIX Bug3: 加锁保护 emotion_queue
            with emotion_queue_lock:
                emotion_queue.append(list(emotion))
                if len(emotion_queue) > 30:
                    emotion_queue.pop(0)
                history_snapshot = list(emotion_queue)
            json_data[field] = list(emotion)
            json_data['emotionHistory'] = history_snapshot
        elif length == 1:
            json_data[field] = data[offset]
        else:
            json_data[field] = data[offset:offset + length]

        offset += length

    return json.dumps(json_data)


def parse_diting_EEG_data(data):
    json_data = json.loads(parse_EEG_data(data[:EEG_BASE_LENGTH]))
    json_data["device"] = "diting8"
    offset = EEG_BASE_LENGTH
    for field in EEG_STABILITY_FIELDS:
        length = others_stream[field]
        if field == "coordinates":
            json_data[field] = np.asarray(data[offset:offset + length]).reshape(-1, 2).tolist()
        else:
            json_data[field] = data[offset]
        offset += length

    return json.dumps(json_data)


def decode_pixel_array(pixels):
    image = Image.fromarray(pixels.astype('uint8'))
    buffered = BytesIO()
    image.save(buffered, format="JPEG")
    encoded_string = base64.b64encode(buffered.getvalue()).decode('utf-8')
    return encoded_string


def detect():
    global vs, outputFrame, lock
    with mp_face_detection.FaceDetection(min_detection_confidence=0.5) as face_detection, \
         mp_face_mesh.FaceMesh(
             min_detection_confidence=0.1,
             min_tracking_confidence=0.1
         ) as face_mesh:

        while True:
            frame = vs.read()
            if frame is None:
                time.sleep(0.01)
                continue

            frame = imutils.resize(frame, width=400)
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            results_mesh = face_mesh.process(rgb_frame)

            if results_mesh and results_mesh.multi_face_landmarks:
                mouth_landmarks = [
                    61, 146, 91, 181, 84, 17, 314, 405, 321, 375,
                    291, 308, 324, 318, 402, 317, 14, 87, 178, 88,
                    95, 185, 40, 39, 37, 0, 267, 269, 270, 409, 415,
                    310, 311, 312, 13, 82, 81, 42, 183, 78
                ]
                for face_landmarks in results_mesh.multi_face_landmarks:
                    for idx in mouth_landmarks:
                        x = int(face_landmarks.landmark[idx].x * frame.shape[1])
                        y = int(face_landmarks.landmark[idx].y * frame.shape[0])
                        cv2.circle(frame, (x, y), 1, (0, 255, 0), -1)

            with lock:
                outputFrame = frame.copy()


def generate():
    global outputFrame, lock
    while True:
        # ✅ FIX Bug5: 先获取锁取帧，释放锁后再做编码和 sleep，避免锁内空转
        with lock:
            if outputFrame is None:
                frame = None
            else:
                frame = outputFrame.copy()

        if frame is None:
            time.sleep(0.01)
            continue

        (flag, encodedImage) = cv2.imencode(".jpg", frame)
        if not flag:
            time.sleep(0.01)
            continue

        yield (
            b'--frame\r\n'
            b'Content-Type: image/jpeg\r\n\r\n' +
            bytearray(encodedImage) +
            b'\r\n'
        )
        # ✅ 控制帧率上限约 30 FPS
        time.sleep(1 / 30)


if __name__ == '__main__':
    t = threading.Thread(target=detect)
    t.daemon = True
    t.start()
    if os.environ.get("PPCRDS_EEG_DEVICE") == "diting8":
        socketio.start_background_task(send_diting_EEG_data)
    else:
        socketio.start_background_task(send_EEG_data)
        socketio.start_background_task(send_other_data)
    # Electron starts the receiver with pipes, so the bundled server has no TTY.
    socketio.run(app, host='0.0.0.0', port=8000, allow_unsafe_werkzeug=True)
    vs.stop()
