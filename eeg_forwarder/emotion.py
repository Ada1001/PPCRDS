"""Shared eight-channel feature extraction and linear SVM inference."""

import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt
from scipy.special import expit


ELECTRODES = ("POz", "T8", "T7", "F8", "F4", "F3", "F7", "Fz")
CLASSES = ("calm", "disgust", "fear", "anger", "sadness")
BANDS = ((1, 4), (4, 8), (8, 13), (13, 30), (30, 50))
SAMPLE_RATE = 250
WINDOW_SAMPLES = 3 * SAMPLE_RATE
FEATURE_COUNT = len(BANDS) * len(ELECTRODES)
FILTERS = tuple(butter(4, band, btype="bandpass", fs=SAMPLE_RATE, output="sos") for band in BANDS)
MODEL_PATH = Path(__file__).with_name("emotion_model.json")


def emotion_features(samples):
    """Band-major log RMS relative to each electrode's five-band mean log RMS."""
    power = np.stack([
        np.mean(sosfiltfilt(sos, samples, axis=-2) ** 2, axis=-2)
        for sos in FILTERS
    ], axis=-2)
    log_rms = 0.5 * np.log(np.maximum(power, 1e-12))
    return (log_rms - log_rms.mean(axis=-2, keepdims=True)).reshape(*log_rms.shape[:-2], FEATURE_COUNT)


class EmotionModel:
    def __init__(self, electrodes):
        with MODEL_PATH.open(encoding="utf-8") as model_file:
            model = json.load(model_file)
        if (model["version"] != 1 or tuple(model["electrodes"]) != ELECTRODES
                or tuple(model["classes"]) != CLASSES or model["sample_rate"] != SAMPLE_RATE
                or model["window_samples"] != WINDOW_SAMPLES):
            raise ValueError("The emotion model does not match the Diting EEG input")
        self.order = [electrodes.index(name) for name in ELECTRODES]
        self.mean = np.asarray(model["feature_mean"])
        self.scale = np.asarray(model["feature_scale"])
        self.coef = np.asarray(model["coef"])
        self.intercept = np.asarray(model["intercept"])
        self.platt_a = np.asarray(model["platt_a"])
        self.platt_b = np.asarray(model["platt_b"])
        expected = (len(CLASSES),)
        if (self.mean.shape != (FEATURE_COUNT,) or self.scale.shape != self.mean.shape
                or self.coef.shape != (*expected, FEATURE_COUNT)
                or any(p.shape != expected for p in (self.intercept, self.platt_a, self.platt_b))
                or not all(np.isfinite(p).all() for p in (self.mean, self.scale, self.coef,
                                                          self.intercept, self.platt_a, self.platt_b))
                or (self.scale <= 0).any()):
            raise ValueError("Invalid emotion model parameters")

    def predict(self, samples):
        features = (emotion_features(samples[:, self.order]) - self.mean) / self.scale
        scores = self.coef @ features + self.intercept
        probabilities = expit(-(self.platt_a * scores + self.platt_b))
        total = probabilities.sum()
        return probabilities / total if total > 0 else np.full(len(CLASSES), 1 / len(CLASSES))
