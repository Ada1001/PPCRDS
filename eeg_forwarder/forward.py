"""Receive Diting Brain TCP data or replay a captured file, then publish LSL."""

import argparse
from collections import deque
import logging
from pathlib import Path
import sys
import threading
import time

import numpy as np
from pylsl import StreamInfo, StreamOutlet, resolve_byprop

from analysis import ELECTRODES, EegAnalysis

sys.path.insert(0, str(Path(__file__).resolve().parent / "脑电转发说明"))
from tcp_forward import DITING_SAMPLE_RATE_HZ, DitingEegPacketDecoder, follow_tcp_forward


BASE_CHANNELS = 5 + 500 * 250 * 3 + 2
STABILITY_CHANNELS = 3 + 60 * 2
SOURCE_ID = "ppcrds-diting-eeg8"
STREAM_TYPE = "EEG_process_Diting8"
ELECTRODE_NAMES = {name.upper(): name for name in ELECTRODES}
log = logging.getLogger("eeg_forwarder")


class DitingForwarder:
    def __init__(self, electrodes):
        self.analysis = EegAnalysis(DITING_SAMPLE_RATE_HZ, electrodes)
        self.samples = deque(maxlen=self.analysis.window_size)
        self.samples_to_next_window = self.analysis.window_size
        self.last_sample_at = None
        self.status = None
        self.window_error = None
        self.sent = 0
        info = StreamInfo("DitingEEG8", STREAM_TYPE, BASE_CHANNELS + STABILITY_CHANNELS,
                          0, "float32", SOURCE_ID)
        info.desc().append_child_value("device", "diting8")
        info.desc().append_child_value("electrodes", ",".join(electrodes))
        self.outlet = StreamOutlet(info)

    def reset_window(self):
        self.samples.clear()
        self.samples_to_next_window = self.analysis.window_size
        self.last_sample_at = None
        self.analysis.topography.reset_reference()

    def set_tcp_forward_status(self, *, status, detail, **metadata):
        if status == self.status:
            return
        self.status = status
        log.info("[%s] %s", status, detail)
        if status == "connected":
            self.reset_window()

    def ingest_eeg_packet(self, *, samples_uv, **metadata):
        now = time.monotonic()
        if self.last_sample_at is not None and now - self.last_sample_at > 2:
            self.reset_window()
        self.last_sample_at = now
        self.samples.extend(samples_uv)
        self.samples_to_next_window -= len(samples_uv)
        if self.samples_to_next_window > 0:
            return
        self.samples_to_next_window += DITING_SAMPLE_RATE_HZ

        try:
            emotion, pixels, fatigue, vigilance, stats, coordinates = self.analysis.calculate(
                np.asarray(self.samples, dtype=np.float64)
            )
        except ValueError as exc:
            if str(exc) != self.window_error:
                self.window_error = str(exc)
                log.warning("Skipped EEG window: %s", exc)
            return

        self.window_error = None
        sample = np.concatenate((emotion, pixels.ravel(), [fatigue, vigilance],
                                 stats, coordinates.ravel())).astype(np.float32)
        self.outlet.push_sample(sample)
        self.sent += 1
        log.info("[Diting Brain 8ch] LSL %s #%d | %d values | fatigue=%d vigilance=%.2f stability=%.1f",
                 STREAM_TYPE, self.sent, sample.size, fatigue, vigilance, stats[2])


def capture_samples(path):
    decoder = DitingEegPacketDecoder()
    found_packets = False
    with path.open("rb") as recording:
        for chunk in iter(lambda: recording.read(8192), b""):
            for packet in decoder.feed(chunk):
                found_packets = True
                yield packet.samples_uv
    if decoder.buffered_bytes or not found_packets:
        raise ValueError(f"Incomplete EEG recording: {decoder.buffered_bytes} undecoded bytes")


def test_samples():
    """Generate changing theta, alpha, and beta power for offline wiring tests."""
    elapsed = np.arange(10)[:, None] / DITING_SAMPLE_RATE_HZ
    channels = np.linspace(0.6, 1.4, len(ELECTRODES))
    phase = 0.0
    while True:
        seconds = phase + elapsed
        theta = (15 + 10 * np.sin(2 * np.pi * 0.07 * seconds)) * np.sin(2 * np.pi * 6 * seconds)
        alpha = (15 + 10 * np.cos(2 * np.pi * 0.09 * seconds)) * np.sin(2 * np.pi * 10 * seconds)
        beta = (9 + 4 * np.sin(2 * np.pi * 0.13 * seconds)) * np.sin(2 * np.pi * 19 * seconds + channels)
        yield theta * channels + alpha * channels[::-1] + beta
        phase += len(elapsed) / DITING_SAMPLE_RATE_HZ


def publish_at_sample_rate(source, forwarder, stop):
    start = time.monotonic()
    samples_sent = 0
    for samples in source:
        deadline = start + samples_sent / DITING_SAMPLE_RATE_HZ
        if stop.wait(max(0.0, deadline - time.monotonic())):
            return
        forwarder.ingest_eeg_packet(samples_uv=samples)
        samples_sent += len(samples)


def main():
    parser = argparse.ArgumentParser(description="Publish eight-channel Diting EEG to PPCRDS over LSL.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--host", default="127.0.0.1", help="Diting Brain TCP server address")
    source.add_argument("--input", type=Path, help="Replay a Diting TCP capture at its sample rate")
    source.add_argument("--test-signal", action="store_true", help="Publish generated EEG for offline tests")
    parser.add_argument("--port", type=int, default=1895, help="Diting Brain TCP server port")
    parser.add_argument("--electrodes", nargs=8, choices=ELECTRODE_NAMES, type=str.upper,
                        default=tuple(ELECTRODE_NAMES), metavar="ELECTRODE",
                        help="Electrodes in CH1-CH8 order; defaults to POz T8 T7 F8 F4 F3 F7 Fz")
    args = parser.parse_args()
    electrodes = tuple(ELECTRODE_NAMES[name] for name in args.electrodes)
    if len(set(electrodes)) != len(ELECTRODES):
        parser.error("--electrodes must contain each supported electrode exactly once")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    stop = threading.Event()
    try:
        if resolve_byprop("type", STREAM_TYPE, timeout=0.8):
            log.error("A Diting 8-channel EEG stream already exists. Stop its sender first.")
            return 1
        forwarder = DitingForwarder(electrodes)
        log.info("CH1–CH8: %s; %d Hz", " ".join(electrodes), DITING_SAMPLE_RATE_HZ)
        log.info("Emotion: using the trained eight-channel SVM")
        if args.input:
            publish_at_sample_rate(capture_samples(args.input), forwarder, stop)
            if not forwarder.sent:
                log.error("Replay ended without a valid three-second EEG window.")
                return 1
        elif args.test_signal:
            log.info("Publishing generated test EEG. Press Ctrl+C to stop.")
            publish_at_sample_rate(test_samples(), forwarder, stop)
        else:
            follow_tcp_forward(sink=forwarder, server_host=args.host, server_port=args.port,
                               stop_event=stop)
    except KeyboardInterrupt:
        stop.set()
    except (OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
