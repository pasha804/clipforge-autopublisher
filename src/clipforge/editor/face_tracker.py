"""Smart face-centering crop locator and sharpest-frame viral cover picker (AutoClip MIT pattern)."""

from pathlib import Path
import statistics
import subprocess


def detect_smart_face_crop(
    video_path: Path | str,
    target_aspect: float = 1080 / 740,
    sample_frames: int = 6,
) -> tuple[int, int, int, int] | None:
    """Detect median speaker face region via OpenCV and return (w, h, x, y) crop box, or None."""
    try:
        import cv2  # type: ignore
    except Exception:
        return None

    vid = Path(video_path)
    if not vid.exists():
        return None

    cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    if not cascade_path.exists():
        return None

    cap = cv2.VideoCapture(str(vid))
    if not cap.isOpened():
        return None

    try:
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        vid_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        vid_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if vid_w <= 0 or vid_h <= 0:
            return None

        detector = cv2.CascadeClassifier(str(cascade_path))
        centers_x: list[float] = []
        centers_y: list[float] = []
        face_heights: list[float] = []

        if frame_count > sample_frames:
            indices = [int((i + 1) * frame_count / (sample_frames + 1)) for i in range(sample_frames)]
        else:
            indices = list(range(0, max(1, frame_count), max(1, frame_count // max(1, sample_frames))))

        for fidx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, fidx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = detector.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(48, 48))
            if len(faces) == 0:
                continue
            # Pick largest prominent face in frame
            fx, fy, fw, fh = max(faces, key=lambda b: int(b[2]) * int(b[3]))
            centers_x.append(fx + fw * 0.5)
            centers_y.append(fy + fh * 0.48)
            face_heights.append(float(fh))

        if not centers_x:
            return None

        med_cx = statistics.median(centers_x)
        med_cy = statistics.median(centers_y)
        med_fh = statistics.median(face_heights)

        # Frame generously around head & shoulders (about 2.8x face height, clamped to video bounds)
        crop_h = int(min(vid_h, max(vid_h * 0.48, med_fh * 2.9)))
        crop_w = int(min(vid_w, max(crop_h * target_aspect, vid_w * 0.34)))
        crop_h = int(min(vid_h, max(120, round(crop_w / max(0.2, target_aspect)))))

        # Keep even dimensions for FFmpeg yuv420p compatibility
        crop_w = max(64, crop_w - (crop_w % 2))
        crop_h = max(64, crop_h - (crop_h % 2))

        x0 = int(round(med_cx - crop_w / 2.0))
        y0 = int(round(med_cy - crop_h * 0.42))
        x0 = max(0, min(vid_w - crop_w, x0))
        y0 = max(0, min(vid_h - crop_h, y0))
        return (crop_w, crop_h, x0, y0)
    finally:
        cap.release()


def extract_best_thumbnail(
    video_path: Path | str,
    out_jpg: Path | str,
    fallback_sec: float = 2.0,
) -> Path:
    """Pick the sharpest, clearest frame (with face preference) as the clip cover thumbnail."""
    dest = Path(out_jpg)
    dest.parent.mkdir(parents=True, exist_ok=True)

    try:
        import cv2  # type: ignore

        cap = cv2.VideoCapture(str(video_path))
        if cap.isOpened():
            try:
                total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
                detector = cv2.CascadeClassifier(str(cascade_path)) if cascade_path.exists() else None
                best_frame = None
                best_score = -1.0

                if total >= 6:
                    picks = [int(total * r) for r in (0.12, 0.28, 0.44, 0.60, 0.76)]
                else:
                    picks = [0]

                for idx in picks:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        continue
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                    face_bonus = 0.0
                    if detector is not None:
                        faces = detector.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=5, minSize=(48, 48))
                        if len(faces) > 0:
                            face_bonus = 250.0
                    score = sharpness + face_bonus
                    if score > best_score:
                        best_score = score
                        best_frame = frame

                if best_frame is not None:
                    cv2.imwrite(str(dest), best_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
                    if dest.exists() and dest.stat().st_size > 1000:
                        return dest
            finally:
                cap.release()
    except Exception:
        pass

    # Fallback cleanly to FFmpeg frame grab
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-ss", str(fallback_sec), "-i", str(video_path), "-vframes", "1", "-q:v", "3", str(dest)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
    )
    return dest
