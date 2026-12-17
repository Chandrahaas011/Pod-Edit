"""Place editorial shots on the export frame grid and inside available media."""

from decimal import Decimal
from math import floor


def frame_number(seconds, fps):
    """Quantize a decimal-second boundary to the nearest frame."""
    return round(Decimal(str(seconds)) * Decimal(str(fps)))


def media_end_frame(duration, fps):
    """Return the exclusive end of footage in timeline-rate frames."""
    # Frame counts divided by native FPS can round just below an integer.
    return floor(Decimal(str(duration)) * Decimal(str(fps)) + Decimal("0.00000001"))


def conform_timeline(segments, fps, offset_seconds, camera1_duration, camera2_duration):
    """Use the other synchronized angle when a requested source is unavailable."""
    if not segments:
        raise ValueError("The edit has no shots.")
    offset = frame_number(offset_seconds, fps)
    available = {
        1: (0, media_end_frame(camera1_duration, fps)),
        2: (offset, offset + media_end_frame(camera2_duration, fps)),
    }
    last = segments[-1]
    end_seconds = Decimal(str(last["start"])) + Decimal(str(last["duration"]))
    boundaries = [frame_number(shot["start"], fps) for shot in segments]
    boundaries.append(frame_number(end_seconds, fps))
    conformed = []
    for shot, start, end in zip(segments, boundaries, boundaries[1:]):
        preferred = shot["camera"]
        alternate = 3 - preferred
        first, limit = available[preferred]
        # Add at most two switch points where the preferred source begins or ends.
        points = [start, *(point for point in (first, limit) if start < point < end), end]
        for left, right in zip(points, points[1:]):
            if left == right:
                continue
            camera = preferred if first <= left and right <= limit else alternate
            source_start, source_end = available[camera]
            if left < source_start or right > source_end:
                raise ValueError(f"No synchronized video covers all of frames {left}–{right - 1}. "
                                 "Check the camera recordings and sync offset.")
            if conformed and conformed[-1]["camera"] == camera:
                conformed[-1]["end_frame"] = right
            else:
                conformed.append({"camera": camera, "start_frame": left, "end_frame": right})
    if not conformed:
        raise ValueError("The edit is shorter than one frame at the selected timeline rate.")
    return [
        {"camera": shot["camera"], "start": shot["start_frame"] / fps,
         "duration": (shot["end_frame"] - shot["start_frame"]) / fps}
        for shot in conformed
    ]
