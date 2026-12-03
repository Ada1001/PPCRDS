"""Signal features and scalp maps for the eight-channel Diting stream."""

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Circle


ELECTRODES = ("POz", "T8", "T7", "F8", "F4", "F3", "F7", "Fz")
# Approximate top-down 10–20 positions, with the nose at the top of the map.
POSITIONS = dict(zip(ELECTRODES, (
    (0.00, -0.74), (0.93, 0.00), (-0.93, 0.00), (0.77, 0.52),
    (0.49, 0.53), (-0.49, 0.53), (-0.77, 0.52), (0.00, 0.57),
)))
BANDS = ((4, 8), (8, 13), (13, 30))
EPSILON = 1e-12
MAP_BACKGROUND = "#100b2b"
MAP_LIMIT = 1.5
MAP_REFERENCE_WEIGHT = 0.15
MAP_LOG_POWER_SCALE_FLOOR = 0.20


class EegAnalysis:
    def __init__(self, sample_rate, electrodes):
        self.window_size = 3 * sample_rate
        self.segment_size = sample_rate
        self.taper = np.hanning(sample_rate)
        frequencies = np.fft.rfftfreq(sample_rate, 1 / sample_rate)
        self.bands = [(frequencies >= low) & (frequencies < high) for low, high in BANDS]
        self.left = [electrodes.index(name) for name in ("F3", "F7")]
        self.right = [electrodes.index(name) for name in ("F4", "F8")]
        self.topography = ScalpMap(electrodes)

    def calculate(self, samples):
        if samples.shape != (self.window_size, len(ELECTRODES)) or not np.isfinite(samples).all():
            raise ValueError("Expected a full window of finite eight-channel EEG samples")

        # Five tapered, 50%-overlapped one-second segments.
        segments = np.stack([
            samples[start:start + self.segment_size]
            for start in range(0, self.window_size - self.segment_size + 1, self.segment_size // 2)
        ])
        segments -= segments.mean(axis=1, keepdims=True)
        spectrum = np.fft.rfft(segments * self.taper[None, :, None], axis=1)
        power = np.mean(np.abs(spectrum) ** 2, axis=0)
        band_power = np.array([power[band].sum(axis=0) for band in self.bands])
        if band_power.sum() <= EPSILON:
            raise ValueError("EEG window contains no usable 4–30 Hz power")

        emotion, fatigue, vigilance = self.estimate_metrics(samples, band_power)
        stats, coordinates = stability_features(samples)
        pixels = self.topography.render(band_power)
        return emotion, pixels, fatigue, vigilance, stats, coordinates

    def estimate_metrics(self, samples, band_power):
        """Return five emotion weights, a fatigue level, and a vigilance index."""
        theta, alpha, beta = band_power.sum(axis=1)
        total = theta + alpha + beta
        fatigue = min(3, int(4 * theta / total))
        vigilance = alpha / max(alpha + theta, EPSILON)

        # EEG-derived demo weights in PPCRDS order: calm, disgust, fear, anger, sadness.
        alpha_asymmetry = np.log((band_power[1, self.right].mean() + EPSILON)
                                 / (band_power[1, self.left].mean() + EPSILON))
        asymmetry = np.tanh(alpha_asymmetry)
        theta_fraction, alpha_fraction, beta_fraction = (theta / total, alpha / total, beta / total)
        scores = np.array([
            2 * alpha_fraction,
            beta_fraction + 0.3 * abs(asymmetry),
            1.5 * beta_fraction - 0.4 * asymmetry,
            1.5 * beta_fraction + 0.4 * asymmetry,
            1.5 * theta_fraction,
        ])
        emotion = np.exp(scores - scores.max())
        emotion /= emotion.sum()

        return emotion, fatigue, vigilance


def stability_features(samples):
    # Each point represents a short EEG segment. Compare RMS amplitude and
    # successive-sample variation against the median and MAD within this window.
    centered = samples - np.median(samples, axis=0)
    segments = np.array_split(centered, 60)
    features = np.array([
        (np.sqrt(np.mean(segment ** 2)), np.sqrt(np.mean(np.diff(segment, axis=0) ** 2)))
        for segment in segments
    ])
    median = np.median(features, axis=0)
    mad = np.median(np.abs(features - median), axis=0)
    scale = np.maximum(1.4826 * mad, np.maximum(median * 0.05, EPSILON))
    deviations = (features - median) / scale
    distances = np.linalg.norm(deviations, axis=1)
    scores = 100 * np.exp(-distances / 3)
    # PPCRDS uses the second value as a standard deviation in the density plot.
    stats = (scores.mean(), max(1.0, scores.std()), scores[-1])
    coordinates = np.clip(50 + 10 * deviations, -18, 108)
    # PPCRDS highlights the last scatter point.
    return stats, coordinates[np.argsort(distances, kind="stable")]


class ScalpMap:
    def __init__(self, electrodes):
        self.points = np.array([POSITIONS[name] for name in electrodes])
        axis = np.linspace(-1, 1, 145)
        x, y = np.meshgrid(axis, axis)
        self.mask = x ** 2 + y ** 2 <= 1
        distances_squared = ((x[..., None] - self.points[:, 0]) ** 2
                             + (y[..., None] - self.points[:, 1]) ** 2)
        weights = 1.0 / np.maximum(distances_squared, 0.0025)
        self.weights = (weights / weights.sum(axis=2, keepdims=True)).astype(np.float32)
        self.axis = axis
        self.reset_reference()

    def reset_reference(self):
        self.reference_mean = None
        self.reference_scale = None

    def render(self, band_power):
        # A slowly adapting per-band reference retains changes in overall power.
        log_power = np.log10(np.maximum(band_power, EPSILON))
        mean = log_power.mean(axis=1, keepdims=True)
        scale = np.maximum(log_power.std(axis=1, keepdims=True), MAP_LOG_POWER_SCALE_FLOOR)
        if self.reference_mean is None:
            self.reference_mean = mean
            self.reference_scale = scale
        standardized = (log_power - self.reference_mean) / self.reference_scale
        self.reference_mean += MAP_REFERENCE_WEIGHT * (mean - self.reference_mean)
        self.reference_scale += MAP_REFERENCE_WEIGHT * (scale - self.reference_scale)
        maps = self.weights @ standardized.T.astype(np.float32)
        fig = Figure(figsize=(5, 2.5), dpi=100, facecolor=MAP_BACKGROUND)
        canvas = FigureCanvasAgg(fig)
        for index, (low, high) in enumerate(BANDS):
            left = 0.04 + 0.32 * index
            ax = fig.add_axes((left, 0.22, 0.19, 0.48))
            ax.set_facecolor(MAP_BACKGROUND)
            field = np.ma.array(maps[:, :, index], mask=~self.mask)
            image = ax.imshow(field, origin="lower", extent=(-1, 1, -1, 1),
                              cmap="RdBu_r", vmin=-MAP_LIMIT, vmax=MAP_LIMIT)
            ax.contour(self.axis, self.axis, field, levels=(-1, -0.5, 0, 0.5, 1),
                       colors="black", linewidths=0.35, alpha=0.6)
            ax.add_patch(Circle((0, 0), 1, fill=False, edgecolor="white", linewidth=0.8))
            ax.plot((-0.14, 0, 0.14), (0.99, 1.11, 0.99), color="white", linewidth=0.8)
            ax.scatter(*self.points.T, s=4, color="black", zorder=4)
            ax.set(xlim=(-1.08, 1.08), ylim=(-1.08, 1.12))
            ax.set_title(f"{low}-{high} Hz", color="white", fontsize=12, pad=6)
            ax.set_axis_off()

            color_axis = fig.add_axes((left + 0.225, 0.10, 0.018, 0.83))
            colorbar = fig.colorbar(image, cax=color_axis, ticks=np.linspace(-MAP_LIMIT, MAP_LIMIT, 7))
            colorbar.ax.tick_params(colors="white", labelsize=9, length=3, pad=2)
            colorbar.outline.set_edgecolor("white")
        canvas.draw()
        return np.asarray(canvas.buffer_rgba())[:, :, :3].copy()
