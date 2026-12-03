"""
mock_lsl_sender.py
替代真实硬件，生成带时间戳水印的 LSL 流，供 test_backend.py 使用。
类型字段与 receive.py 中 resolve_stream 保持一致。
"""
import time
import numpy as np
from pylsl import StreamInfo, StreamOutlet

# ── ECG_process mock ──────────────────────────────────────────────────
# flask_server others_stream 各字段长度之和
# heartRate(1) + respiration(1) + leftEnergy(1)
# + ECG(3000) + RESP(3000) + EDA(3000) + PULSE(3000)
# + mean(1) + variance(1) + value(1) + coordinates(120)
ECG_CHANNELS = 1 + 1 + 1 + 3000 + 3000 + 3000 + 3000 + 1 + 1 + 1 + 120  # = 9127

# ── EEG_process mock ──────────────────────────────────────────────────
# emotion(5) + topography(500*250*3) + cognitiveLoad(1) + vigilance(1)
TOPO_W, TOPO_H = 500, 250
EEG_CHANNELS = 5 + TOPO_W * TOPO_H * 3 + 1 + 1  # = 375007


def create_outlets():
    ecg_info = StreamInfo(
        'mock_ecg', 'ECG_process',
        ECG_CHANNELS, 0, 'float32', 'mock_ecg_uid'
    )
    eeg_info = StreamInfo(
        'mock_eeg', 'EEG_process',
        EEG_CHANNELS, 0, 'float32', 'mock_eeg_uid'
    )
    return StreamOutlet(ecg_info), StreamOutlet(eeg_info)


def make_ecg_sample(ts: float) -> list:
    sample = np.random.randn(ECG_CHANNELS).astype('float32').tolist()
    # ✅ 将发送时间戳写入 heartRate 位（index 0），供延迟测试读取
    sample[0] = ts
    # 确保 respiration 不是 NaN
    sample[1] = float(np.random.uniform(12, 20))
    return sample


def make_eeg_sample() -> list:
    return np.random.randn(EEG_CHANNELS).astype('float32').tolist()


def run(interval: float = 3.0):
    print(f"[MockLSL] 创建 ECG_process ({ECG_CHANNELS}ch) 和 EEG_process ({EEG_CHANNELS}ch) 流")
    ecg_outlet, eeg_outlet = create_outlets()
    print(f"[MockLSL] 开始发送，间隔 {interval}s，Ctrl+C 停止")

    seq = 0
    while True:
        ts = time.time()
        ecg_outlet.push_sample(make_ecg_sample(ts))
        eeg_outlet.push_sample(make_eeg_sample())
        seq += 1
        print(f"[MockLSL] #{seq} sent at {ts:.3f}")
        time.sleep(interval)


if __name__ == '__main__':
    run(interval=3.0)
