"""Train and export the eight-channel emotion baseline from labeled CURRY sessions."""

import argparse
import json
from pathlib import Path
import re

import numpy as np
from scipy.io import loadmat
from scipy.signal import resample_poly
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC

from emotion import CLASSES, ELECTRODES, MODEL_PATH, SAMPLE_RATE, WINDOW_SAMPLES, emotion_features


def labeled_windows(recording, report):
    metadata = recording.with_suffix(".cdt.dpa").read_text(encoding="utf-8", errors="replace")
    params = dict(re.findall(r"^[ \t]*(\w+)[ \t]*=[ \t]*(\S+)", metadata, re.MULTILINE))
    source_rate = int(params["SampleFreqHz"])
    if (params["DataFormat"], params["DataByteOrder"], params["DataSampOrder"], params["DataUnit"]) != (
        "6", "INTEL", "SAMP", "uV"
    ) or source_rate != 1000:
        raise ValueError(f"Unsupported CURRY layout: {recording}")
    labels = re.search(r"^LABELS START_LIST[^\n]*\n(.*?)^LABELS END_LIST", metadata,
                       re.MULTILINE | re.DOTALL)[1].split()
    channels = [labels.index(name.upper()) for name in ELECTRODES]
    shape = (int(params["NumSamples"]), int(params["NumChannels"]))
    if recording.stat().st_size != np.prod(shape) * 4:
        raise ValueError(f"Unexpected CURRY file length: {recording}")
    data = np.memmap(recording, mode="r", dtype="<f4", shape=shape)
    trigger = np.rint(data[:, -1]).astype(np.int32) - 65380
    edges = np.r_[0, 1 + np.flatnonzero(trigger[1:] != trigger[:-1]), len(trigger)]
    event_metadata = recording.with_suffix(".cdt.ceo").read_text(encoding="utf-8", errors="replace")
    event_rows = re.search(r"^NUMBER_LIST START_LIST[^\n]*\n(.*?)^NUMBER_LIST END_LIST",
                           event_metadata, re.MULTILINE | re.DOTALL)[1]
    onsets = {int(row[2]) - 100: int(row[0]) for row in map(str.split, event_rows.splitlines()) if row}
    trials = loadmat(report, squeeze_me=True, struct_as_record=False)["Subjective"]
    videos = {int(trial.trial): int(trial.video_id) for trial in trials}
    if set(videos) != set(range(1, 26)) or not all(1 <= video <= 50 for video in videos.values()):
        raise ValueError(f"Unexpected trial metadata: {report}")

    # CURRY trigger encodes the trial number. Its matching MAT report maps it to
    # the stimulus video. Video groups 1–10 through 41–50 are sad to calm.
    seen = set()
    for start, end in zip(edges[:-1], edges[1:]):
        trial = int(trigger[start])
        if trial not in videos or end - start < 50 * source_rate:
            continue
        if trial in seen:
            raise ValueError(f"Repeated sustained trigger {trial}: {recording}")
        if onsets.get(trial) != start:
            raise ValueError(f"Trial {trial} does not align with CURRY event metadata: {recording}")
        seen.add(trial)
        video = videos[trial]
        label = 4 - (video - 1) // 10
        # Trim stimulus boundaries, resample with anti-aliasing, then take full
        # non-overlapping windows. No segment spans a trigger transition.
        samples = np.asarray(data[start + 2 * source_rate:end - 2 * source_rate, channels],
                             dtype=np.float64)
        samples = resample_poly(samples, SAMPLE_RATE, source_rate, axis=0)
        windows = samples[:len(samples) // WINDOW_SAMPLES * WINDOW_SAMPLES].reshape(
            -1, WINDOW_SAMPLES, len(ELECTRODES)
        )
        usable = np.isfinite(windows).all(axis=(1, 2)) & (windows.std(axis=1).min(axis=1) > 1e-6)
        if not usable.any():
            raise ValueError(f"No usable EEG for trial {trial}: {recording}")
        yield emotion_features(windows[usable]), label, video
    if seen != set(videos):
        raise ValueError(f"Missing sustained trial triggers: {recording}")


def train(features, labels, videos):
    estimator = make_pipeline(StandardScaler(), LinearSVC(C=0.1, dual=False))
    grouped_folds = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=42)
    folds = list(grouped_folds.split(features, labels, groups=videos))
    model = CalibratedClassifierCV(estimator, method="sigmoid", cv=folds, ensemble=False)
    return model.fit(features, labels)


def export(model, report, destination):
    calibrated, = model.calibrated_classifiers_
    scaler = calibrated.estimator.named_steps["standardscaler"]
    estimator = calibrated.estimator.named_steps["linearsvc"]
    assert np.array_equal(model.classes_, np.arange(len(CLASSES)))
    parameters = {
        "version": 1, "electrodes": ELECTRODES, "classes": CLASSES,
        "sample_rate": SAMPLE_RATE, "window_samples": WINDOW_SAMPLES,
        "feature_mean": scaler.mean_.tolist(), "feature_scale": scaler.scale_.tolist(),
        "coef": estimator.coef_.tolist(), "intercept": estimator.intercept_.tolist(),
        "platt_a": [calibrator.a_ for calibrator in calibrated.calibrators],
        "platt_b": [calibrator.b_ for calibrator in calibrated.calibrators],
        "validation": report,
    }
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(parameters, indent=2) + "\n", encoding="utf-8")
    temporary.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parent.parent / "GJJ" / "data")
    parser.add_argument("--output", type=Path, default=MODEL_PATH)
    args = parser.parse_args()
    features, labels, videos, subjects = [], [], [], []
    for subject in ("peiyu", "05_yangmi"):
        folder = args.data / subject
        for run, task in (("run1", "Watch"), ("run2", "Rate")):
            recording, = (folder / run).glob("*.cdt")
            report, = folder.glob(f"S*_{task}.mat")
            for rows, label, video in labeled_windows(recording, report):
                features.extend(rows)
                labels.extend([label] * len(rows))
                videos.extend([video] * len(rows))
                subjects.extend([subject] * len(rows))
            print(f"Read {subject}/{run} ({task})", flush=True)

    x, y, groups, people = map(np.asarray, (features, labels, videos, subjects))
    report = {"windows": len(x), "subjects": len(set(people)), "sessions": 4, "folds": []}
    for subject in sorted(set(people)):
        test = people == subject
        model = train(x[~test], y[~test], groups[~test])
        prediction = model.predict(x[test])
        report["folds"].append({
            "windows": int(test.sum()),
            "balanced_accuracy": float(balanced_accuracy_score(y[test], prediction)),
            "macro_f1": float(f1_score(y[test], prediction, average="macro")),
            "confusion_matrix": confusion_matrix(y[test], prediction, labels=np.arange(len(CLASSES))).tolist(),
        })
    print(json.dumps(report), flush=True)
    export(train(x, y, groups), report, args.output)
    print(f"Exported {args.output}", flush=True)


if __name__ == "__main__":
    main()
