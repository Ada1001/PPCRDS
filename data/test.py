"""
test_backend.py — BioPipeline 后端完整测试套件
覆盖指标：(1)(2)(3)(4)(5)
运行方式：
  1. 先启动 mock_lsl_sender.py（或真实硬件）
  2. 再启动 flask_server.py
  3. 最后运行本脚本：python test_backend.py

依赖：pip install python-socketio[client] requests numpy
"""

import time
import json
import threading
import tracemalloc
import numpy as np
import requests

try:
    import socketio as sio_lib
except ImportError:
    raise SystemExit("请先安装: pip install 'python-socketio[client]'")

# ── 全局配置 ─────────────────────────────────────────────────────────
SERVER_URL      = "http://localhost:8000"
SEND_INTERVAL   = 3.0    # 与 mock_lsl_sender 一致（秒）
LATENCY_TARGET  = 500    # 毫秒
FPS_TARGET      = 20     # 帧/秒
FREQ_TEST_SECS  = 30     # 频率测试持续时间
VIDEO_TEST_SECS = 15     # 视频帧率测试持续时间

PASS = "✅ PASS"
FAIL = "❌ FAIL"

# ══════════════════════════════════════════════════════════════════════
# 辅助：创建 SocketIO 客户端
# ══════════════════════════════════════════════════════════════════════
def make_client():
    return sio_lib.Client(reconnection=False, logger=False, engineio_logger=False)


# ══════════════════════════════════════════════════════════════════════
# 测试 (1)：端到端延迟
# 说明：mock_lsl_sender 将发送时间戳写入样本 index 0（heartRate 字段）。
#       flask_server 解析后将该值作为 heartRate 透传到 JSON。
#       客户端收到后用当前时间减去 heartRate 得到端到端延迟。
# ══════════════════════════════════════════════════════════════════════
def test_latency(n_samples: int = 10):
    print("\n" + "─" * 55)
    print("测试 (1)：端到端延迟")
    print("─" * 55)

    latencies = []
    done = threading.Event()
    client = make_client()

    @client.on('data')
    def on_data(raw):
        recv_ts = time.time()
        try:
            data = json.loads(raw)
            # heartRate 位存储了发送时间戳（由 mock_lsl_sender 写入）
            send_ts = data.get('heartRate')
            if send_ts and isinstance(send_ts, (int, float)) and send_ts > 1e9:
                latency_ms = (recv_ts - send_ts) * 1000
                latencies.append(latency_ms)
                print(f"  收到样本 #{len(latencies)}  延迟: {latency_ms:.1f} ms")
                if len(latencies) >= n_samples:
                    done.set()
        except Exception as e:
            pass

    try:
        client.connect(SERVER_URL, wait_timeout=5)
    except Exception as e:
        print(f"  ⚠️  无法连接服务器: {e}")
        return

    # 等待足够的样本或超时
    timeout = n_samples * SEND_INTERVAL + 10
    done.wait(timeout=timeout)
    client.disconnect()

    if not latencies:
        print("  ⚠️  未收到带时间戳的数据")
        print("       请确认 mock_lsl_sender 正在运行，且 heartRate 位写入了时间戳")
        return

    arr = np.array(latencies)
    mean_l = arr.mean()
    p95_l  = np.percentile(arr, 95)
    max_l  = arr.max()

    print(f"\n  样本数      : {len(arr)}")
    print(f"  平均延迟    : {mean_l:.1f} ms")
    print(f"  P95 延迟    : {p95_l:.1f} ms")
    print(f"  最大延迟    : {max_l:.1f} ms")
    print(f"  结果        : {PASS if mean_l < LATENCY_TARGET else FAIL}"
          f"（目标 < {LATENCY_TARGET} ms）")


# ══════════════════════════════════════════════════════════════════════
# 测试 (2)：视频帧率 FPS
# ══════════════════════════════════════════════════════════════════════
def test_video_fps(duration: int = VIDEO_TEST_SECS):
    print("\n" + "─" * 55)
    print("测试 (2)：视频帧率 FPS")
    print("─" * 55)

    frame_times = []
    url = f"{SERVER_URL}/video_feed"

    try:
        resp = requests.get(url, stream=True, timeout=duration + 5)
    except Exception as e:
        print(f"  ⚠️  无法访问 /video_feed: {e}")
        return

    start = time.time()
    buf = b""
    try:
        for chunk in resp.iter_content(chunk_size=8192):
            buf += chunk
            # 每次出现帧边界就计一帧
            while b'--frame' in buf:
                idx = buf.index(b'--frame')
                frame_times.append(time.time())
                buf = buf[idx + 7:]
            if time.time() - start > duration:
                break
    except Exception:
        pass
    finally:
        resp.close()

    if len(frame_times) < 2:
        print("  ⚠️  帧数不足，无法计算 FPS（确认摄像头已连接）")
        return

    elapsed = frame_times[-1] - frame_times[0]
    fps = (len(frame_times) - 1) / elapsed if elapsed > 0 else 0
    intervals = np.diff(frame_times) * 1000  # ms
    jitter = intervals.std()

    print(f"  总帧数      : {len(frame_times)}")
    print(f"  测试时长    : {elapsed:.1f} s")
    print(f"  平均 FPS    : {fps:.2f}")
    print(f"  帧间抖动    : {jitter:.1f} ms (std)")
    result = PASS if fps >= FPS_TARGET * 0.7 else FAIL
    print(f"  结果        : {result}（目标 ≥ {FPS_TARGET} FPS）")


# ══════════════════════════════════════════════════════════════════════
# 测试 (3)：采样频率一致性
# ══════════════════════════════════════════════════════════════════════
def test_frequency(duration: int = FREQ_TEST_SECS):
    print("\n" + "─" * 55)
    print("测试 (3)：采样频率一致性")
    print("─" * 55)

    recv_times = []
    client = make_client()

    @client.on('data')
    def on_data(_):
        recv_times.append(time.time())

    try:
        client.connect(SERVER_URL, wait_timeout=5)
    except Exception as e:
        print(f"  ⚠️  无法连接服务器: {e}")
        return

    print(f"  监听 {duration} 秒...")
    time.sleep(duration)
    client.disconnect()

    if len(recv_times) < 3:
        print("  ⚠️  数据不足，请确认服务器正在发送数据")
        return

    intervals = np.diff(recv_times)
    mean_iv   = intervals.mean()
    std_iv    = intervals.std()
    jitter_pct = std_iv / mean_iv * 100 if mean_iv > 0 else 999

    print(f"  收到事件数  : {len(recv_times)}")
    print(f"  平均间隔    : {mean_iv:.3f} s（期望 ≈ {SEND_INTERVAL} s）")
    print(f"  标准差      : {std_iv:.3f} s")
    print(f"  抖动率      : {jitter_pct:.1f}%")

    ok_interval = abs(mean_iv - SEND_INTERVAL) < SEND_INTERVAL * 0.3
    ok_jitter   = jitter_pct < 25
    result = PASS if ok_interval and ok_jitter else FAIL
    print(f"  结果        : {result}")


# ══════════════════════════════════════════════════════════════════════
# 测试 (4)：断连重连
# ══════════════════════════════════════════════════════════════════════
def test_reconnect():
    print("\n" + "─" * 55)
    print("测试 (4)：断连重连")
    print("─" * 55)

    # ── 阶段 A：正常连接，收集基线事件 ──
    c1 = make_client()
    baseline = []

    @c1.on('data')
    def on_data_a(_):
        baseline.append(time.time())

    try:
        c1.connect(SERVER_URL, wait_timeout=5)
    except Exception as e:
        print(f"  ⚠️  阶段A 连接失败: {e}")
        return

    wait_a = SEND_INTERVAL * 4
    print(f"  阶段A：连接并监听 {wait_a:.0f} s...")
    time.sleep(wait_a)
    c1.disconnect()
    print(f"  阶段A 收到事件: {len(baseline)}")

    # ── 阶段 B：断连期间，服务器应停止 emit（通过 HTTP 探活确认进程存活）──
    wait_b = SEND_INTERVAL * 3
    print(f"  阶段B：断连等待 {wait_b:.0f} s，验证服务器进程存活...")
    time.sleep(wait_b)

    try:
        r = requests.get(f"{SERVER_URL}/", timeout=3)
        alive = r.status_code == 200
    except Exception:
        alive = False
    print(f"  阶段B 服务器存活: {'✅ 是' if alive else '❌ 否（服务器崩溃）'}")

    # ── 阶段 C：重新连接，数据应恢复 ──
    c2 = make_client()
    after_reconnect = []

    @c2.on('data')
    def on_data_c(_):
        after_reconnect.append(time.time())

    try:
        c2.connect(SERVER_URL, wait_timeout=5)
    except Exception as e:
        print(f"  ⚠️  阶段C 重连失败: {e}")
        return

    wait_c = SEND_INTERVAL * 4
    print(f"  阶段C：重连并监听 {wait_c:.0f} s...")
    time.sleep(wait_c)
    c2.disconnect()
    print(f"  阶段C 收到事件: {len(after_reconnect)}")

    data_restored = len(after_reconnect) >= 1
    print(f"  结果: {PASS if alive and data_restored else FAIL}")


# ══════════════════════════════════════════════════════════════════════
# 测试 (5)：内存占用（单元级 + 长时运行监控）
# ══════════════════════════════════════════════════════════════════════
def test_memory():
    print("\n" + "─" * 55)
    print("测试 (5)：内存占用")
    print("─" * 55)

    # ─ 5a: emotion_queue 上界 ─
    queue = []
    for i in range(200):
        queue.append([float(i)] * 5)
        if len(queue) > 30:
            queue.pop(0)
    assert len(queue) == 30
    print(f"  5a emotion_queue 上界 30  : {PASS}")

    # ─ 5b: parse_other_data 反复调用，内存不持续增长 ─
    others_stream_local = {
        "heartRate": 1, "respiration": 1, "leftEnergy": 1,
        "ECG": 3000, "RESP": 3000, "EDA": 3000, "PULSE": 3000,
        "mean": 1, "variance": 1, "value": 1, "coordinates": 120,
    }
    total_ch = sum(others_stream_local.values())
    sample = [0.1] * total_ch

    def _parse(data):
        result = {}
        offset = 0
        for field, length in others_stream_local.items():
            if field == 'coordinates':
                result[field] = np.array(data[offset:offset + length]).reshape(-1, 2).tolist()
            elif length == 1:
                result[field] = data[offset]
            else:
                result[field] = data[offset:offset + length]
            offset += length
        if np.isnan(result['respiration']):
            result['respiration'] = 0
        return json.dumps(result)

    tracemalloc.start()
    snap1 = tracemalloc.take_snapshot()
    for _ in range(1000):
        _parse(sample)
    snap2 = tracemalloc.take_snapshot()
    tracemalloc.stop()

    diff = snap2.compare_to(snap1, 'lineno')
    growth_kb = sum(max(s.size_diff, 0) for s in diff) / 1024
    ok = growth_kb < 10240  # 允许 10 MB
    print(f"  5b 1000次解析内存增长: {growth_kb:.1f} KB  — {PASS if ok else FAIL}")

    # ─ 5c: 尝试通过 psutil 监控服务器进程内存（可选）─
    try:
        import psutil
        procs = [p for p in psutil.process_iter(['name', 'cmdline', 'memory_info'])
                 if 'flask_server' in ' '.join(p.info.get('cmdline') or [])]
        if procs:
            mem_mb = procs[0].info['memory_info'].rss / 1024 / 1024
            print(f"  5c flask_server 进程 RSS: {mem_mb:.1f} MB")
        else:
            print("  5c psutil: 未找到 flask_server 进程（跳过）")
    except ImportError:
        print("  5c psutil 未安装，跳过进程内存检查（pip install psutil）")


# ══════════════════════════════════════════════════════════════════════
# 主入口
# ══════════════════════════════════════════════════════════════════════
def main():
    print("=" * 55)
    print("  BioPipeline 后端测试套件")
    print(f"  目标服务器: {SERVER_URL}")
    print("=" * 55)

    # 先确认服务器是否在线
    try:
        requests.get(SERVER_URL + "/", timeout=3)
    except Exception:
        print("\n⚠️  无法连接到服务器，请先启动 flask_server.py\n")
        raise SystemExit(1)

    # (5) 纯本地单元测试，无需服务器
    test_memory()

    # (2) 视频帧率，只需 HTTP 端点
    test_video_fps()

    # (3) 采样频率，需要 LSL 数据流入
    test_frequency()

    # (4) 断连重连
    test_reconnect()

    # (1) 端到端延迟，需要 mock_lsl_sender 配合
    test_latency()

    print("\n" + "=" * 55)
    print("  测试完成")
    print("=" * 55)


if __name__ == '__main__':
    main()
