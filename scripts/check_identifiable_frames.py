"""Render coded sources and recover camera and native ordinal from decoded pixels."""

import argparse
import csv
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import wave

import cv2
import numpy as np

from pipeline.preview import render_preview
from pipeline.timeline import conform_timeline


RATE = 30
CUTS = (0, 17, 46, 71, 103, 124, 169, 204, 240)
PAIRS = ((25, 30), (30, 25), (24, 30))
OFFSETS = (-9, 0, 11)


def stamps(path):
    d=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0",
        "-show_entries","stream=time_base,avg_frame_rate:frame=best_effort_timestamp",
        "-of","json",str(path)]))
    tb=Fraction(d["streams"][0]["time_base"])
    return [int(f["best_effort_timestamp"])*tb for f in d["frames"]]


def decode(path):
    stream=cv2.VideoCapture(str(path))
    if not stream.isOpened():
        raise RuntimeError(path)
    try:
        while True:
            ok,im=stream.read()
            if not ok:
                break
            bits=[int(im[len(im)//2,int((i+.5)*im.shape[1]/10),0]>128) for i in range(10)]
            yield int("".join(map(str,bits)),2)
    finally:
        stream.release()


def make_source(path, camera, fps, count):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (320, 180))
    if not writer.isOpened():
        raise IOError(path)
    for index in range(count):
        bits = f"{camera - 1:01b}{index:09b}"
        row = np.repeat([235 if bit == "1" else 16 for bit in bits], 32)
        writer.write(np.broadcast_to(row[None, :, None], (180, 320, 3)).astype(np.uint8))
    writer.release()


def measure(path, rates, offset, lengths, writer, variant):
    metadata = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=time_base:frame=best_effort_timestamp", "-of", "json", str(path)]))
    tick = Fraction(metadata["streams"][0]["time_base"])
    stream = cv2.VideoCapture(str(path))
    seen = set()
    extras = wrong = outside = strict = duplicates = max_error = 0
    for timestamp in metadata["frames"]:
        ok, pixels = stream.read()
        assert ok
        n = round(int(timestamp["best_effort_timestamp"]) * tick * RATE)
        duplicates += n in seen
        seen.add(n)
        row = pixels[pixels.shape[0] // 2]
        bits = [int(row[int((i + .5) * len(row) / 10), 0] > 128) for i in range(10)]
        cam = bits[0] + 1
        ordinal = int("".join(map(str, bits[1:])), 2)
        if n < 0 or n >= CUTS[-1]:
            extras += 1
            continue
        shot = next(i for i, end in enumerate(CUTS[1:]) if n < end)
        preferred = 2 if shot % 2 == 0 else 1
        available = 0 <= Fraction(n - offset, RATE) < Fraction(lengths[1], rates[1])
        desired = 1 if preferred == 2 and not available else preferred
        source_time = Fraction(n - (offset if desired == 2 else 0), RATE)
        expected_index = min(lengths[desired - 1] - 1, round(source_time * rates[desired - 1]))
        error = abs(ordinal - expected_index)
        wrong += cam != desired
        strict += cam == desired and error == 0
        outside += cam == desired and error > 1
        if cam == desired:
            max_error = max(max_error, error)
        writer.writerow([*rates, offset, variant, n, desired, cam, expected_index, ordinal])
    stream.release()
    return dict(rates=rates, offset=offset, variant=variant, expected=CUTS[-1],
                missing=len(set(range(CUTS[-1])) - seen), extra=extras, duplicates=duplicates,
                wrong_camera=wrong, exact_source=strict, over_one_native_frame=outside, max_error=max_error)


def main(output, baseline):
    output.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location("original_preview", baseline)
    previous = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous)
    rows = []
    with tempfile.TemporaryDirectory(dir=output) as scratch, (output / "frames.csv").open("w", newline="") as f:
        root = Path(scratch)
        writer = csv.writer(f)
        writer.writerow(["fps_a", "fps_b", "offset_frames", "renderer", "position", "expected_camera",
                         "decoded_camera", "expected_ordinal", "decoded_ordinal"])
        audio = root / "master.wav"
        with wave.open(str(audio), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(bytes(8 * 16000 * 2))
        for rates in PAIRS:
            lengths = (rates[0] * 8, int(Fraction(36, 5) * rates[1]))
            sources = [root / f"cam{i}.mp4" for i in (1, 2)]
            for i, source in enumerate(sources):
                make_source(source, i + 1, rates[i], lengths[i])
            for offset in OFFSETS:
                shots = [dict(start=a / RATE, duration=(b - a) / RATE, camera=2 if i % 2 == 0 else 1)
                         for i, (a, b) in enumerate(zip(CUTS, CUTS[1:]))]
                shots = conform_timeline(shots, RATE, offset / RATE, 8, lengths[1] / rates[1])
                for label, render in (("previous", previous.render_preview), ("revised", render_preview)):
                    path = root / f"{label}.mp4"
                    result = render(shots, *map(str, sources), str(audio), offset / RATE, str(path),
                                    window_start=0, window_seconds=8)
                    if result is None:
                        raise RuntimeError(f"{rates} {offset} {label} failed")
                    rows.append(measure(path, rates, offset, lengths, writer, label))
    (output / "cases.json").write_text(json.dumps(rows, indent=2))
    print(json.dumps(rows[-2:], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--renderer", type=Path, help="Optional archived comparison renderer")
    parser.add_argument("--baseline", type=Path, default=Path("pipeline/preview.py"))
    args = parser.parse_args()
    if args.renderer:
        spec = importlib.util.spec_from_file_location("comparison", args.renderer)
        comparison = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(comparison)
        render_preview = comparison.render_preview
    main(args.output, args.baseline)
