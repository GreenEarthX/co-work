"""assemble.py — the India demo film from the recorded scenes (Phase 5).

    record/.venv/bin/python record/assemble.py --draft-edl [--report]     # cut list from the storyboard
    record/.venv/bin/python record/assemble.py --render [--uk-voice | --narration path.wav]

The cut is built from the NARRATION (JML, 28 Nov 2026: picture and narration did not correspond, and the film had
no time logic). story.py names, for each sentence of the film brief, the recorded shots that show what it says.
`--draft-edl` turns that into out/edl.json:

  - each sentence is spoken over its beat (from its first frame, moved in by up to 2.5 s where the picture runs
    longer, so the voice meets the result), and the beat lasts at least as long as the sentence;
  - shots are taken in story order and never overlap within a clip, so nothing is shown twice or out of time;
  - footage longer than its sentence is trimmed from the START of each shot, so the result is always kept;
    a sentence longer than its footage lets the clip run on past the action (never a frozen or slowed frame);
  - an account that signed in off camera is never shown on its login page;
  - every beat's allowance (`extra`) is scaled by one factor until the film fits 300 s.

`--report` prints, for every sentence, its time in the film, what it says and what is on screen meanwhile.

`--render` cuts each segment, scales 1536x864 x1.25 to 1920x1080 (lanczos), 30 fps, H.264 (-preset veryfast
-crf 18), joins them with the concat demuxer, burns in captions (one per sentence, timed to the voice) and lays the
narration under the picture: the macOS en_GB voice with --uk-voice, a recorded file with --narration (its
sentences must then follow the same timing), none for a silent ROUGH CUT.

ffmpeg: $FFMPEG, else ffmpeg on PATH, else the imageio-ffmpeg binary (record/.venv: Homebrew cannot build ffmpeg on
this Intel Mac with Xcode 15.3). Reads and writes record/out/ only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from story import ORDER, STORY  # noqa: E402

OUT = HERE / "out"
EDL = OUT / "edl.json"
BRIEF = HERE.parent / "inputs" / "film_brief.md"
LIMIT_S, TARGET_S = 300.0, 296.0
VOICE = "Daniel"                     # macOS British English voice (en_GB)
RATES = (172, 185, 198)              # words per minute: the slowest at which the film fits
LEAD_S = 0.3                         # the cut lands, then the sentence starts
GAP_S = 0.45                         # silence after each sentence before the next beat
TAIL_S = 1.0                         # a click or a typed field is followed by this much of its result
PAUSE_LEAD_S = 1.5                   # a held result is approached from at most this far before it
MIN_SHOT_S = 2.0                     # trimming never leaves a shot shorter than this
CENTRE_MAX_S = 2.5                   # a sentence moves at most this far into its beat (see _place)


# ── the brief, the shotlogs, the clips ──────────────────────────────────────────

def brief_narration() -> dict[str, list[str]]:
    """The film brief's narration, section by section (in story order), split into sentences."""
    sections = []
    for block in re.split(r"\n## ", BRIEF.read_text())[1:]:
        if "**Narration**" not in block:
            continue
        m = re.search(r"“(.*?)”", block.split("**Narration**", 1)[1], re.S)
        if m:
            paragraph = " ".join(m.group(1).split())
            sections.append([x.strip() for x in re.split(r"(?<=[.?!])\s+", paragraph) if x.strip()])
    if len(sections) != len(ORDER):
        sys.exit(f"the brief has {len(sections)} narrated sections, the storyboard {len(ORDER)}")
    return dict(zip(ORDER, sections))


def _events(scene: str) -> list[dict]:
    return json.loads((OUT / scene / "shotlog.json").read_text())["events"]


def _secs(e: dict) -> float:
    return float(e["action"].split()[1].rstrip("s")) if e["action"].startswith("pause ") else 0.0


def _end(e: dict) -> float:
    return e["t"] + _secs(e)


def _find(events: list[dict], spec: tuple) -> int:
    action, sub, n = spec
    hits = [i for i, e in enumerate(events) if e["action"].startswith(action) and sub in e["element"]]
    if len(hits) < n:
        sys.exit(f"no event {spec}: {len(hits)} found")
    return hits[n - 1]


def _clips(scene: str, events: list[dict]) -> dict[str, dict]:
    """Each account's clip in a scene: its file, when its video started (shotlog time) and the earliest point the
    cut may use (0 when its sign-in is filmed; otherwise once it is signed in, never its login page)."""
    out = {}
    starts = [i for i, e in enumerate(events) if e["action"] == "video start"]
    for k, i in enumerate(starts):
        file = events[i]["element"]
        key = re.sub(r"^S\d_\d+_|\.webm$", "", file)
        nxt = starts[k + 1] if k + 1 < len(starts) else len(events)
        mine = events[i:nxt]
        shown = any(e["action"] == "type" and e["element"] == "email" for e in mine)
        account = next((e["t"] for e in mine if e["action"] == "account"), events[i]["t"])
        start = events[i]["t"]
        out[key] = {"file": f"{scene}/{file}", "start": start, "floor": 0.0 if shown else round(account - start, 2),
                    "dur": _clip_duration(OUT / scene / file)}
    return out


def _clip_duration(path: Path) -> float:
    cache = OUT / "clip_durations.json"
    known = json.loads(cache.read_text()) if cache.exists() else {}
    stamp = f"{path.name}|{path.stat().st_size}|{int(path.stat().st_mtime)}"
    if stamp not in known:
        import imageio_ffmpeg
        known[stamp] = round(imageio_ffmpeg.count_frames_and_secs(str(path))[1], 2)
        cache.write_text(json.dumps(known, indent=1))
    return known[stamp]


def _shot(events: list[dict], clips: dict, shot: tuple) -> dict:
    account, frm, to, *rest = shot
    lead = rest[0] if rest else PAUSE_LEAD_S
    clip = clips[account]
    i, j = _find(events, frm), _find(events, to)
    prev = next((events[k] for k in range(i - 1, -1, -1) if events[k]["action"] != "off-camera"), None)
    prev_end = _end(prev) if prev else events[i]["t"]
    t_in = max(prev_end, events[i]["t"] - lead) if events[i]["action"].startswith("pause ") else prev_end
    t_out = _end(events[j]) if events[j]["action"].startswith("pause ") else events[j]["t"] + TAIL_S
    return {"clip": clip["file"], "account": account, "in": round(max(t_in - clip["start"], clip["floor"]), 2),
            "out": round(min(t_out - clip["start"], clip["dur"] - 0.05), 2),
            "floor": clip["floor"], "dur": clip["dur"], "shows": events[j]["element"]}


# ── the voice ───────────────────────────────────────────────────────────────────

def _ffmpeg() -> str:
    import os
    found = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("No ffmpeg: set FFMPEG, put ffmpeg on PATH, or run with record/.venv/bin/python (imageio-ffmpeg).")


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{cmd[0]} failed: {r.stderr[-1500:]}")


def speak(text: str, rate: int) -> tuple[Path, float]:
    """The sentence spoken by the UK voice, cached by its text and rate; returns the file and its length."""
    folder = OUT / "voice"
    folder.mkdir(exist_ok=True)
    wav = folder / f"{hashlib.sha256(f'{VOICE}|{rate}|{text}'.encode()).hexdigest()[:16]}.wav"
    if not wav.exists():
        aiff = wav.with_suffix(".aiff")
        for _ in range(3):                         # macOS `say` can hang on its speech server: time out, retry
            try:
                subprocess.run(["say", "-v", VOICE, "-r", str(rate), "-o", str(aiff), text], check=True, timeout=60)
                break
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
                subprocess.run(["killall", "-q", "say"])
        else:
            sys.exit(f"`say` failed three times on: {text[:60]}")
        _run([_ffmpeg(), "-y", "-loglevel", "error", "-i", str(aiff), "-ar", "48000", "-ac", "1", str(wav)])
        aiff.unlink()
    info = subprocess.run(["afinfo", str(wav)], capture_output=True, text=True).stdout
    return wav, float(next(l for l in info.splitlines() if "estimated duration" in l).split(":")[1].split()[0])


# ── the storyboard laid out in time ─────────────────────────────────────────────

def _beats(narration: dict[str, list[str]], rate: int) -> list[dict]:
    """The storyboard's beats in film order, each with its sentences (spoken lengths) and its shots."""
    beats = []
    for section in ORDER:
        scene, rows = STORY[section]
        events = _events(scene)
        clips = _clips(scene, events)
        lines = narration[section]
        used = sorted(r[0] for r in rows if r[0] is not None)
        if used != list(range(len(lines))):
            sys.exit(f"{section}: the storyboard covers sentences {used}, the brief has {len(lines)}")
        for idx, shots, extra in rows:
            said = []
            if idx is not None:
                wav, d = speak(lines[idx], rate)
                said = [{"text": lines[idx], "wav": str(wav), "d": d, "n": idx}]
            if not shots:                                  # spoken over the previous beat's picture
                beats[-1]["said"] += said
                beats[-1]["extra"] += extra
                continue
            beats.append({"section": section, "said": said, "extra": extra, "silent": idx is None,
                          "shots": [_shot(events, clips, s) for s in shots]})
    return beats


def _need(beat: dict) -> float:
    return sum(LEAD_S + s["d"] + GAP_S for s in beat["said"])


def layout(beats: list[dict], scale: float) -> tuple[list[dict], list[str]]:
    """Segments in film order. A spoken beat runs need..need+extra*scale; a silent beat its footage, at most its
    `extra`. Shots never overlap within a clip; a short beat runs its last clip on, then starts its first earlier."""
    segs, warnings, last_out = [], [], {}
    for b in beats:
        shots = [dict(s) for s in b["shots"]]
        for s in shots:                                    # story order: never before what is already shown
            s["in"] = max(s["in"], last_out.get(s["clip"], 0.0))
            if s["out"] - s["in"] < 1.0:
                warnings.append(f"{b['section']}: shot ending '{s['shows'][:40]}' is overlapped by the one before")
                s["out"] = min(s["in"] + 1.0, s["dur"] - 0.05)
        length = sum(s["out"] - s["in"] for s in shots)
        need = _need(b)
        top = min(length, b["extra"]) if b["silent"] else need + b["extra"] * scale
        if length > top:                                   # trim from the start of each shot, keep its result
            room = [max(0.0, (s["out"] - s["in"]) - min(MIN_SHOT_S, s["out"] - s["in"])) for s in shots]
            cut = length - top
            for s, r in zip(shots, room):
                if sum(room):
                    s["in"] = round(s["in"] + cut * r / sum(room), 2)
        short = need - sum(s["out"] - s["in"] for s in shots)
        if short > 0:                                      # run the last clip on past the action
            s = shots[-1]
            more = min(short, s["dur"] - 0.05 - s["out"])
            s["out"] = round(s["out"] + more, 2)
            short -= more
        if short > 0:                                      # then start the first shot earlier
            s = shots[0]
            more = min(short, s["in"] - max(s["floor"], last_out.get(s["clip"], 0.0)))
            s["in"] = round(s["in"] - max(0.0, more), 2)
            short -= max(0.0, more)
        if short > 0.05:
            warnings.append(f"{b['section']}: '{b['said'][0]['text'][:50]}' needs {short:.1f} s more picture")
        for s in shots:
            last_out[s["clip"]] = max(last_out.get(s["clip"], 0.0), s["out"])
            segs.append({"section": b["section"], "clip": s["clip"], "account": s["account"], "in": s["in"],
                         "out": s["out"], "shows": s["shows"]})
        segs[-len(shots)]["said"] = b["said"]              # the beat's sentences start on its first shot
    return segs, warnings


def _place(segs: list[dict]) -> tuple[list[dict], float]:
    """Each sentence's time in the film. A beat's sentences start LEAD_S after its first frame; where the beat's
    picture is longer than its sentences, they move later by half the difference (at most CENTRE_MAX_S), so the
    voice meets the result instead of falling silent before it. Never before the previous sentence ends."""
    starts = [i for i, s in enumerate(segs) if "said" in s] + [len(segs)]
    length = {i: sum(x["out"] - x["in"] for x in segs[i:j]) for i, j in zip(starts, starts[1:])}
    voice, t, free = [], 0.0, 0.0
    for i, s in enumerate(segs):
        at = t
        if s.get("said"):
            slack = length[i] - sum(LEAD_S + x["d"] + GAP_S for x in s["said"])
            at += min(max(0.0, slack) / 2, CENTRE_MAX_S)
        for said in s.get("said", []):
            start = max(at + LEAD_S, free)
            voice.append({"at": round(start, 2), "end": round(start + said["d"], 2), "text": said["text"],
                          "wav": said["wav"], "section": s["section"]})
            free = start + said["d"] + GAP_S
            at = start + said["d"] + GAP_S - LEAD_S
        t += s["out"] - s["in"]
    return voice, t


def draft_edl() -> dict:
    narration = brief_narration()
    for rate in RATES:
        beats = _beats(narration, rate)
        lo, hi, scale = 0.0, 1.0, 1.0
        segs, warnings = layout(beats, hi)
        total = sum(s["out"] - s["in"] for s in segs)
        if total > TARGET_S:                               # one factor on every beat's allowance
            for _ in range(30):
                mid = (lo + hi) / 2
                segs, warnings = layout(beats, mid)
                if sum(s["out"] - s["in"] for s in segs) > TARGET_S:
                    hi = mid
                else:
                    lo = mid
            segs, warnings, scale = *layout(beats, lo), lo
            total = sum(s["out"] - s["in"] for s in segs)
        if total <= TARGET_S:
            break
    voice, total = _place(segs)
    edl = {"note": "Built from story.py: each sentence of the brief on the shots that show it, in story order.",
           "rate_wpm": rate, "extra_scale": round(scale, 3), "total_s": round(total, 2),
           "warnings": warnings, "segments": segs, "voice": voice}
    EDL.write_text(json.dumps(edl, indent=1))
    return edl


def _mmss(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


def report(edl: dict) -> None:
    """Every sentence against the picture on screen while it is spoken."""
    spans, t = [], 0.0
    for s in edl["segments"]:
        spans.append((t, t + s["out"] - s["in"], s))
        t += s["out"] - s["in"]
    section = None
    for v in edl["voice"]:
        if v["section"] != section:
            section = v["section"]
            print(f"\n── {section}")
        print(f"{_mmss(v['at'])}–{_mmss(v['end'])}  SAYS  {v['text']}")
        for a, b, s in spans:
            if a < v["end"] and b > v["at"]:
                print(f"{'':16}SHOWS {s['account']}: … {s['shows'][:70]}  [{s['clip']} {s['in']:.1f}–{s['out']:.1f}]")
    silent = [(a, s) for a, b, s in spans if not any(v["at"] < b and v["end"] > a for v in edl["voice"])]
    for a, s in silent:
        print(f"\n{_mmss(a)}  (silent)  SHOWS {s['account']}: … {s['shows'][:70]}")
    print(f"\n{len(edl['voice'])} sentences, {len(edl['segments'])} shots, {edl['total_s']} s at {edl['rate_wpm']} wpm,"
          f" allowance x{edl['extra_scale']}")
    for w in edl["warnings"]:
        print("WARNING", w)


# ── render ──────────────────────────────────────────────────────────────────────

def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _duration(path: Path) -> float:
    import imageio_ffmpeg
    return imageio_ffmpeg.count_frames_and_secs(str(path))[1]


def render(narration: Path | None, uk_voice: bool = False) -> Path:
    ff = _ffmpeg()
    edl = json.loads(EDL.read_text())
    work = OUT / "render"
    work.mkdir(exist_ok=True)
    parts, t = [], 0.0
    for i, s in enumerate(edl["segments"], 1):
        part = work / f"{i:03d}.mp4"
        key = f"{s['clip']}|{s['in']}|{s['out']}"
        marker = part.with_suffix(".key")
        if not (part.exists() and marker.exists() and marker.read_text() == key):
            _run([ff, "-y", "-loglevel", "error", "-ss", str(s["in"]), "-to", str(s["out"]), "-i", str(OUT / s["clip"]),
                  "-vf", "scale=1920:1080:flags=lanczos,fps=30,format=yuv420p", "-an",
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(part)])
            marker.write_text(key)
        parts.append(part)
        t += s["out"] - s["in"]
    for stale in work.glob("[0-9][0-9][0-9].*"):          # segments of an earlier, longer cut
        if int(stale.stem) > len(parts):
            stale.unlink()
    (work / "concat.txt").write_text("".join(f"file '{p.name}'\n" for p in parts))
    joined = work / "joined.mp4"
    _run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(work / "concat.txt"),
          "-c", "copy", str(joined)])
    voice = edl["voice"]
    if uk_voice:                                   # a synthetic UK narrator, each sentence at its beat
        cmd = [ff, "-y", "-loglevel", "error"]
        for v in voice:
            cmd += ["-i", v["wav"]]
        delays = "".join(f"[{i}:a]adelay={int(v['at'] * 1000)}|{int(v['at'] * 1000)}[a{i}];"
                         for i, v in enumerate(voice))
        mix = "".join(f"[a{i}]" for i in range(len(voice)))
        narration = work / "narration_uk.wav"
        _run(cmd + ["-filter_complex", f"{delays}{mix}amix=inputs={len(voice)}:normalize=0,apad=whole_dur={t:.2f}[out]",
                    "-map", "[out]", "-ar", "48000", str(narration)])
    name = ("GEX_India_Demo_v2_UK_voice" if uk_voice else "GEX_India_Demo_v2") if narration \
        else "GEX_India_Demo_v2_ROUGH_CUT_no_narration"
    srt_path = OUT / f"{name}.srt"
    srt_path.write_text("".join(f"{n}\n{_srt_time(v['at'])} --> {_srt_time(v['end'] + 0.3)}\n{v['text']}\n\n"
                                for n, v in enumerate(voice, 1)))
    ass_path = work / "captions.ass"               # this ffmpeg burns captions with libass's `ass` filter
    _run([ff, "-y", "-loglevel", "error", "-i", str(srt_path), str(ass_path)])
    # White Helvetica on a semi-transparent dark box (BorderStyle 3): an outline thick enough to read over the
    # light screens filled the spaces between words.
    lines = []
    for line in ass_path.read_text().splitlines():
        if line.startswith("Style: Default,"):
            line = ("Style: Default,Helvetica,10,&H00FFFFFF,&H00FFFFFF,&H70000000,&H70000000,0,0,0,0,100,100,0,0,"
                    "3,1.5,0,2,24,24,14,1")
        lines.append(line)
    ass_path.write_text("\n".join(lines) + "\n")
    final = OUT / f"{name}.mp4"
    cmd = [ff, "-y", "-loglevel", "error", "-i", str(joined)]
    if narration:
        cmd += ["-i", str(narration)]
    cmd += ["-vf", f"ass={ass_path}:fontsdir=/System/Library/Fonts", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    cmd += (["-c:a", "aac", "-b:a", "192k", "-map", "0:v", "-map", "1:a", "-shortest"] if narration else ["-an"])
    _run(cmd + [str(final)])
    dur = _duration(final)
    print(f"{final.name}: {dur:.1f} s (limit {LIMIT_S:.0f} s){'' if dur <= LIMIT_S else ' — TOO LONG'}")
    if dur > LIMIT_S:
        sys.exit(3)
    return final


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft-edl", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--narration", type=Path)
    ap.add_argument("--uk-voice", action="store_true", help=f"narrate the brief with the macOS voice {VOICE}")
    a = ap.parse_args()
    if a.draft_edl:
        edl = draft_edl()
        print(f"{len(edl['segments'])} shots, {edl['total_s']} s -> {EDL}")
    if a.report:
        report(json.loads(EDL.read_text()))
    if a.render:
        render(a.narration, uk_voice=a.uk_voice)
    return 0


if __name__ == "__main__":
    sys.exit(main())
