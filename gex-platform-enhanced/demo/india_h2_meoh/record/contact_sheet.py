"""contact_sheet.py — check the film by eye: one frame from the middle of every sentence, its caption burned in.

    record/.venv/bin/python record/contact_sheet.py out/GEX_India_Demo_v2_UK_voice.mp4

Writes out/contact/sheet_<n>.png, ten sentences per sheet (2 x 5 frames, 640x360 each), in film order.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"


def main(film: Path) -> int:
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    voice = json.loads((OUT / "edl.json").read_text())["voice"]
    folder = OUT / "contact"
    folder.mkdir(exist_ok=True)
    for old in folder.glob("*.png"):
        old.unlink()
    frames = []
    for i, v in enumerate(voice, 1):
        frame = folder / f"f{i:02d}.png"
        mid = (v["at"] + v["end"]) / 2
        subprocess.run([ff, "-y", "-loglevel", "error", "-ss", f"{mid:.2f}", "-i", str(film), "-frames:v", "1",
                        "-vf", "scale=640:360", str(frame)], check=True)
        frames.append(frame)
    for n in range(0, len(frames), 10):
        group = frames[n:n + 10]
        cmd = [ff, "-y", "-loglevel", "error"]
        for f in group:
            cmd += ["-i", str(f)]
        pads = len(group)
        layout = "|".join(f"{(k % 2) * 640}_{(k // 2) * 360}" for k in range(pads))
        sheet = folder / f"sheet_{n // 10 + 1}.png"
        subprocess.run(cmd + ["-filter_complex", f"xstack=inputs={pads}:layout={layout}:fill=black", str(sheet)],
                       check=True)
        print(sheet)
    for f in frames:
        f.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
