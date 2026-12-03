"""Pull one frame from the middle of every hold in a recorded scene (for the frame check before the edit).

    record/.venv/bin/python record/hold_frames.py S05_greenmesh
Writes out/<scene>/frames/<n>_<video>_<t>.png. A hold names its video file and its time in it ('video', 't_video'); an older shotlog without them is read by
its latest 'video start' mark, which is right only when no account is returned to."""
import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

OUT = Path(__file__).resolve().parent / "out"


def main(scene: str) -> None:
    folder = OUT / scene
    events = json.loads((folder / "shotlog.json").read_text())["events"]
    frames = folder / "frames"
    frames.mkdir(exist_ok=True)
    for old in frames.glob("*.png"):
        old.unlink()
    ff, video, t0, n = imageio_ffmpeg.get_ffmpeg_exe(), None, 0.0, 0
    for e in events:
        if e["action"] == "video start":
            video, t0 = folder / e["element"], e["t"]
        elif e["action"].startswith("pause") and video and video.exists():
            hold = float(e["action"].split()[1].rstrip("s"))
            if e.get("video"):              # the hold names its own file (recorded since 30 Nov)
                video, t0 = folder / e["video"], e["t"] - e["t_video"]
            at = max(0.0, e["t"] - t0 + hold * 0.6)
            n += 1
            out = frames / f"{n:02d}_{video.stem.split('_', 2)[-1]}_{at:05.1f}.png"
            subprocess.run([ff, "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1", str(out)],
                           check=True)
            print(out.name, "|", e["element"][:90])


if __name__ == "__main__":
    main(sys.argv[1])
