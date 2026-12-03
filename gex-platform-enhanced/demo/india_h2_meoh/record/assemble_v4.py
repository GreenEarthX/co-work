"""assemble_v4.py — the v4 ROUGH CUT of the India demo film (storyboard v4, narration v4).

    cd backend && ./venv/bin/python ../demo/india_h2_meoh/record/assemble_v4.py [--report]

Frame (film_storyboard_v4.md): 1920 x 1080, 30 fps. The app area is the recorded 1600 x 1080 picture at 1:1 (never
scaled or cropped); the right 320 px is the note column (GEX logo, chapter, the account on screen, two or three
"What this means" notes, progress through the chapters), drawn from brand/gex_tokens.json. Captions sit at the
bottom of the app area. The opening card (S01), the FlowFusion note card (S09) and the closing card (S10) are full
frame.

Picture: each scene is its holds, in shotlog order. Each hold is taken with a short lead-in, so the click or the
glide that led to it is seen. A scene is fitted to its narration: footage around the holds is lengthened (into what
the recording shows next, or earlier) or the lead-ins and holds are trimmed, keeping each hold's end (the result).
No frame is frozen or slowed.

Voice: a SCRATCH voice (macOS "Karen", en_AU) times the cut. It is for this rough cut only: the narration is to be
generated in the voice narration_v4.md names, and Apple's voice licence must be checked before any outside use of
this audio. The narration is narration_v4.md as written (S05 and S09 as confirmed on 30 Nov 2026).

Writes record/out/v4/ (cards, columns, segments, voice) and record/out/GEX_India_Demo_v4_ROUGH_CUT_scratch_voice.mp4
with its .srt and edl_v4.json. ffmpeg: $FFMPEG, else the imageio-ffmpeg binary of record/.venv.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
OUT = HERE / "out"
WORK = OUT / "v4"
TOKENS = json.loads((DEMO / "brand" / "gex_tokens.json").read_text())
LOGO = DEMO / "brand" / "gex_logo.png"
NARRATION = DEMO / "inputs" / "narration_v4.md"
NAME = "GEX_India_Demo_v4_ROUGH_CUT_scratch_voice"

W, H, APP_W = 1920, 1080, 1600
FPS = 30
LIMIT_S = 300.0
VOICE, RATE = "Karen", 168          # scratch voice: en_AU female, words per minute
LEAD = 1.4                          # a hold is approached from this far before it
MIN_LEAD, MIN_HOLD = 0.4, 2.0       # trimming never goes below these
INTRO, GAP, OUTRO = 0.5, 0.45, 0.9  # silence before the first sentence, between sentences, after the last

CHAPTERS = ["The investment question", "01 Project", "02 Engineering", "02 Economics", "03 Evidence", "04 GreenMesh",
            "05 Finance", "06 Market", "07 Contracts", "08 FlowFusion", "09 Version and decision"]

# The film in order: (part id, recorded scene or card, chapter index, narration key, notes from the storyboard)
PARTS = [
    ("S01", "card:open", 0, "S01:1", [("Question", "can the combined case support its investment?"),
                                      ("Status", "illustrative case, pre-FID")]),
    ("S01", "S01_open", 0, "S01:2-", [("Question", "can the combined case support its investment?"),
                                       ("Status", "illustrative case, pre-FID")]),
    ("S02", "S02_project", 1, "S02", [("Power", "dedicated solar, no grid"),
                                      ("Allocation", "50 % sold, 50 % to methanol"),
                                      ("Link", "one connected project: parent and subproject")]),
    ("S03a", "S03ab_engineering", 2, "S03:1", [("Traceable", "size, performance and cost source per item"),
                                               ("Status", "estimates, not quotations"),
                                               ("Same boundary", "Cost Basis and TEA agree")]),
    ("S03c", "S03c_economics", 3, "S03:2-", [("Result", "the cost is above the price at the 10\u00a0% rate"),
                                             ("Internal transfer", "removed in consolidated"),
                                             ("Use", "weakness visible before commitment")]),
    ("S04", "S04_review", 4, "S04", [("Finding", "recorded against evidence"),
                                     ("CO₂ origin", "supplier not identified"),
                                     ("Stage", "readiness, not certification")]),
    ("S05", "S05_greenmesh", 5, "S05", [("Mass balance", "attributes follow the product, from production on"),
                                        ("Premium", "zero until verified")]),
    ("S06", "S06_bank", 6, "S06", [("Published version", "the bank reviews one stated version"),
                                   ("Permission", "only what the producer shared"),
                                   ("Conditions", "methanol terms, CO₂ supply, cost")]),
    ("S07", "S07_market", 7, "S07", [("Matches on", "spec, volume, window, location, price basis"),
                                     ("Open", "carbon intensity, certification")]),
    ("S08", "S08_contracts", 8, "S08", [("Binding", "a proposal binds when the seller accepts"),
                                        ("Four eyes", "each party confirms with a second person")]),
    ("S09", "card:flowfusion", 9, "S09", [("Netting", "delivery obligations across several parties"),
                                          ("This project", "not used: each obligation has one counterparty")]),
    ("S10", "S10_close", 10, "S10:1", [("New version", "terms change the case"),
                                         ("History", "the earlier review is kept")]),
    ("S10e", "card:close", 10, "S10:2-", [("Next", "three decisions")]),
]
CARD_S = {"card:open": 6.0, "card:flowfusion": 9.0, "card:close": 9.0}   # least time on a card


# ── narration ─────────────────────────────────────────────────────────────────

def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+", " ".join(text.split())) if s.strip()]


def narration() -> dict[str, list[list[str]]]:
    """narration_v4.md by scene, as paragraphs of sentences."""
    out = {}
    for block in re.split(r"\n## ", NARRATION.read_text())[1:]:
        key = block.split()[0]
        paras = [p for p in block.split("\n\n")[1:] if p.strip() and not p.startswith("##")]
        out[key] = [_sentences(p) for p in paras]
    return out


def lines_for(spec: str, text: dict[str, list[list[str]]]) -> list[str]:
    """'S03:2-' = paragraphs 2 to the end of S03; 'S10:1-2'; 'S02' = all of it."""
    key, _, rng = spec.partition(":")
    paras = text[key]
    if rng:
        a, _, b = rng.partition("-")
        paras = paras[int(a) - 1:(int(b) if b else len(paras))] if "-" in rng else [paras[int(a) - 1]]
    return [s for p in paras for s in p]


# ── tools ─────────────────────────────────────────────────────────────────────

def ffmpeg() -> str:
    if os.environ.get("FFMPEG"):
        return os.environ["FFMPEG"]
    return subprocess.run([str(HERE / ".venv/bin/python"), "-c", "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())"],
                          capture_output=True, text=True, check=True).stdout.strip()


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"failed: {' '.join(cmd[:8])} …\n{r.stderr[-1500:]}")


def duration(ff: str, path: Path) -> float:
    r = subprocess.run([ff, "-i", str(path)], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def speak(ff: str, text: str) -> tuple[Path, float]:
    """One sentence in the scratch voice, cached by its text."""
    WORK.joinpath("voice").mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256(f"{VOICE}|{RATE}|{text}".encode()).hexdigest()[:16]
    wav = WORK / "voice" / f"{h}.wav"
    if not wav.exists():
        aiff = wav.with_suffix(".aiff")
        for _ in range(4):                             # `say` can hang on its speech server: time out, reset, retry
            try:
                subprocess.run(["say", "-v", VOICE, "-r", str(RATE), "-o", str(aiff), text], check=True, timeout=45)
                break
            except subprocess.TimeoutExpired:
                subprocess.run(["killall", "-q", "say"])
                subprocess.run(["killall", "-q", "com.apple.speech.speechsynthesisd"])
        else:
            sys.exit(f"`say` failed four times on: {text[:60]}")
        run([ff, "-y", "-loglevel", "error", "-i", str(aiff), "-ar", "48000", "-ac", "1", str(wav)])
        aiff.unlink()
    return wav, duration(ff, wav)


# ── the recorded scenes ───────────────────────────────────────────────────────

def holds(scene: str) -> tuple[list[dict], dict[str, str]]:
    """The scene's holds as segments of their own clip, and each clip's account ("Demo CEO", organisation)."""
    events = json.loads((OUT / scene / "shotlog.json").read_text())["events"]
    segs, who, clip, t0 = [], {}, None, 0.0
    for e in events:
        if e["action"] == "video start":
            clip, t0 = e["element"], e["t"]
        elif e["action"] == "account" and clip:
            m = re.match(r"(\S+) \((.*?), (.*)\)$", e["element"])
            if m:
                who[clip] = (m.group(2), m.group(3))
        elif e["action"].startswith("pause "):
            c = e.get("video") or clip
            at = e["t_video"] if "t_video" in e else e["t"] - t0
            hold = float(e["action"].split()[1].rstrip("s"))
            segs.append({"clip": c, "hold_at": at, "hold": hold, "what": e["element"]})
    return segs, who


def clip_len(ff: str, scene: str, clip: str, cache: dict) -> float:
    k = f"{scene}/{clip}"
    if k not in cache:
        cache[k] = duration(ff, OUT / scene / clip)
    return cache[k]


def fit(segs: list[dict], target: float, lens: dict[str, float]) -> list[dict]:
    """In/out points for each hold so that the scene lasts `target` (as near as the footage allows)."""
    for s in segs:
        s["in"], s["out"] = max(0.0, s["hold_at"] - LEAD), s["hold_at"] + s["hold"]
    by_clip: dict[str, list[dict]] = {}
    for s in segs:
        by_clip.setdefault(s["clip"], []).append(s)
    for group in by_clip.values():                     # within a clip, never show the same moment twice
        group.sort(key=lambda s: s["hold_at"])
        for a, b in zip(group, group[1:]):
            if b["in"] < a["out"]:
                b["in"] = min(a["out"], b["hold_at"])
    total = lambda: sum(s["out"] - s["in"] for s in segs)  # noqa: E731
    for _ in range(60):                                # longer: run on after each hold, then start earlier
        short = target - total()
        if short <= 0.05:
            break
        room = []
        for s in segs:
            group = by_clip[s["clip"]]
            nxt = next((b["in"] for b in group if b["hold_at"] > s["hold_at"]), lens[s["clip"]])
            prv = max((b["out"] for b in group if b["hold_at"] < s["hold_at"]), default=0.0)
            room.append((s, nxt - s["out"], s["in"] - prv))
        free = [r for r in room if r[1] > 0.05 or r[2] > 0.05]
        if not free:
            break
        share = short / len(free)
        for s, after, before in free:
            add = min(share, after)
            s["out"] += add
            s["in"] -= min(share - add, before)
    over = total() - target
    if over > 0.05:                                    # shorter: trim the lead-ins, then the holds' starts
        for s in segs:
            cut = min(over, max(0.0, (s["hold_at"] - s["in"]) - MIN_LEAD))
            s["in"] += cut
            over -= cut
        if over > 0.05:
            spare = [s for s in segs if (s["out"] - s["in"]) > MIN_HOLD + MIN_LEAD]
            for s in spare:
                cut = min(over / max(1, len(spare)), (s["out"] - s["in"]) - MIN_HOLD - MIN_LEAD)
                s["in"] += max(0.0, cut)
            over = total() - target
    for s in segs:
        s["in"], s["out"] = round(s["in"], 2), round(s["out"], 2)
    return segs


# ── cards and the note column (HTML in the app's fonts and colours, rendered by headless Chromium) ──────────

def _logo_uri() -> str:
    return "data:image/png;base64," + base64.b64encode(LOGO.read_bytes()).decode()


def _page(body: str, width: int) -> str:
    n, b = TOKENS["neutral"], TOKENS["brand"]
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Inria+Sans:ital,wght@0,300;0,400;0,700;1,400&display=swap" rel="stylesheet">
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{width:{width}px;height:{H}px;font-family:'Inria Sans',system-ui,sans-serif;color:{n['text_primary']};background:{n['canvas']};overflow:hidden}}
.label{{font-size:12px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:{n['text_muted']}}}
.teal{{color:{b['primary']}}}
</style></head><body>{body}</body></html>"""


def column_html(chapter: int, person: str, org: str, notes: list[tuple[str, str]], bank: bool) -> str:
    n, b = TOKENS["neutral"], TOKENS["brand"]
    prog = "".join(
        f"<div style='display:flex;gap:10px;align-items:center;padding:5px 0;font-size:15px;"
        f"color:{b['primary'] if i == chapter else (n['text_secondary'] if i < chapter else n['border_strong'])};"
        f"font-weight:{700 if i == chapter else 400}'><span style='width:9px;height:9px;border-radius:50%;"
        f"background:{b['primary'] if i <= chapter else n['border']}'></span>{html.escape(c)}</div>"
        for i, c in enumerate(CHAPTERS) if not (i == 3 and chapter != 3 and False))
    notes_html = "".join(
        f"<div style='margin-top:18px'><div style='font-size:17px;font-weight:700;color:{b['dark']}'>"
        f"{html.escape(k)}</div><div style='font-size:17px;line-height:1.35;margin-top:3px;color:{n['text_secondary']}'>"
        f"{html.escape(v)}</div></div>" for k, v in notes)
    notice = ("<div style='margin-top:10px;font-size:13px;line-height:1.35;color:#92400e;background:#fffbeb;"
              "border:1px solid #fcd34d;border-radius:4px;padding:6px 8px'>Illustrative bank account, not affiliated "
              "with or endorsed by Macquarie</div>") if bank else ""
    who = (f"<div class='label' style='margin-top:26px'>On screen</div><div style='font-size:17px;font-weight:700;"
           f"margin-top:6px;line-height:1.3'>{html.escape(org)}</div><div style='font-size:16px;margin-top:2px;"
           f"color:{n['text_secondary']}'>{html.escape(person)}</div>{notice}") if org else ""
    body = f"""<div style="height:100%;padding:34px 26px 30px;background:{n['surface']};border-left:1px solid {n['border']};
display:flex;flex-direction:column">
<img src="{_logo_uri()}" style="width:120px">
<div class="label" style="margin-top:28px">Chapter</div>
<div style="font-size:26px;font-weight:700;line-height:1.2;margin-top:6px" class="teal">{html.escape(CHAPTERS[chapter])}</div>
<div style="font-size:13px;margin-top:8px;color:{n['text_muted']}">Illustrative case · pre-FID</div>
{who}
<div class="label" style="margin-top:28px">What this means</div>{notes_html}
<div style="margin-top:auto">{prog}</div></div>"""
    return _page(body, W - APP_W)


def card_html(kind: str, facts: dict) -> str:
    n, b = TOKENS["neutral"], TOKENS["brand"]
    grad = ", ".join(TOKENS["top_bar"]["menu_band_gradient"])
    if kind == "card:open":
        inner = f"""<div class="label" style="color:rgba(255,255,255,.7);font-size:16px">Illustrative case · pre-FID</div>
<div style="font-size:64px;font-weight:700;line-height:1.1;margin-top:18px">Solar hydrogen and e-methanol<br>near Kandla, Gujarat</div>
<div style="font-size:28px;margin-top:30px;color:rgba(255,255,255,.85)">Two linked projects of one producer</div>
<div style="display:flex;gap:28px;margin-top:44px">
 <div style="background:rgba(255,255,255,.10);border-radius:6px;padding:20px 26px"><div class="label" style="color:rgba(255,255,255,.7)">Hydrogen, planned</div>
  <div style="font-size:36px;font-weight:700;margin-top:8px">{facts['h2']} t/yr</div><div style="font-size:18px;color:rgba(255,255,255,.75);margin-top:4px">half sold under an illustrative 15-year take-or-pay</div></div>
 <div style="background:rgba(255,255,255,.10);border-radius:6px;padding:20px 26px"><div class="label" style="color:rgba(255,255,255,.7)">e-Methanol, planned</div>
  <div style="font-size:36px;font-weight:700;margin-top:8px">{facts['meoh']} t/yr</div><div style="font-size:18px;color:rgba(255,255,255,.75);margin-top:4px">offtake open</div></div></div>
<div style="font-size:30px;margin-top:54px;font-style:italic">Can the combined project support its investment?</div>"""
    elif kind == "card:flowfusion":
        inner = """<div class="label" style="color:rgba(255,255,255,.7);font-size:16px">08 FlowFusion</div>
<div style="font-size:56px;font-weight:700;line-height:1.15;margin-top:18px">Netting delivery obligations<br>across several parties</div>
<div style="font-size:28px;line-height:1.45;margin-top:34px;color:rgba(255,255,255,.88);max-width:1300px">Once deliveries start, FlowFusion can compress what several parties owe each other into fewer movements.</div>
<div style="font-size:28px;line-height:1.45;margin-top:26px;max-width:1300px;background:rgba(255,255,255,.10);border-radius:6px;padding:20px 26px">This project does not use it: each of its obligations runs between the producer and one counterparty, so there is nothing to net.</div>"""
    else:
        inner = f"""<div class="label" style="color:rgba(255,255,255,.7);font-size:16px">09 Version and decision</div>
<div style="font-size:56px;font-weight:700;line-height:1.15;margin-top:18px">The next decisions</div>
<ol style="font-size:36px;line-height:1.6;margin:34px 0 0 44px">
<li>Revisit the economics</li><li>Resolve the evidence</li><li>Review the revised case</li></ol>
<div style="font-size:24px;margin-top:40px;color:rgba(255,255,255,.8)">Illustrative case · pre-FID · TEST organisations and an illustrative bank account</div>"""
    body = f"""<div style="height:100%;padding:110px 150px;background:linear-gradient(120deg,{grad});color:#fff;position:relative">
{inner}<img src="{_logo_uri()}" style="position:absolute;right:120px;bottom:90px;width:200px;background:#fff;border-radius:8px;padding:14px 18px"></div>"""
    return _page(body, W)


def render_pngs(jobs: list[tuple[str, int, Path]]) -> None:
    """HTML -> PNG with Playwright (headless Chromium), only for files not made yet."""
    todo = [(h, w, p) for h, w, p in jobs if not p.exists()]
    if not todo:
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for h, w, p in todo:
            page = b.new_page(viewport={"width": w, "height": H})
            page.set_content(h, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(p))
            page.close()
        b.close()


# ── the cut ───────────────────────────────────────────────────────────────────

def build(report_only: bool = False) -> None:
    ff = ffmpeg()
    WORK.mkdir(parents=True, exist_ok=True)
    text = narration()
    facts = {"h2": "268", "meoh": "670"}               # TEA runs of the seeded case (RECONCILIATION.md)
    lens: dict[str, float] = {}
    edl, voice, t, pngs = [], [], 0.0, []
    for part, src, chapter, spec, notes in PARTS:
        lines = lines_for(spec, text)
        said = [(s, *speak(ff, s)) for s in lines]
        need = INTRO + sum(d for _, _, d in said) + GAP * (len(said) - 1) + OUTRO
        if src.startswith("card:"):
            length = max(need, CARD_S[src])
            page = card_html(src, facts)
            png = WORK / f"{src.split(':')[1]}_{hashlib.sha256(page.encode()).hexdigest()[:10]}.png"
            pngs.append((page, W, png))
            segs = [{"kind": "card", "png": str(png), "in": 0.0, "out": round(length, 2), "what": src}]
        else:
            segs, who = holds(src)
            for c in {s["clip"] for s in segs}:
                lens[c] = clip_len(ff, src, c, {})
            fit(segs, need, lens)
            for s in segs:
                person, org = who.get(s["clip"], ("", ""))
                page = column_html(chapter, person, org, notes, "Macquarie" in org)
                col = WORK / f"col_{part}_{hashlib.sha256(page.encode()).hexdigest()[:10]}.png"   # content-named
                pngs.append((page, W - APP_W, col))
                s.update({"kind": "clip", "path": str(OUT / src / s["clip"]), "column": str(col)})
            length = sum(s["out"] - s["in"] for s in segs)
        at = t + INTRO
        for s, wav, d in said:
            voice.append({"at": round(at, 2), "end": round(at + d, 2), "text": s, "wav": str(wav), "part": part})
            at += d + GAP
        edl.append({"part": part, "source": src, "chapter": CHAPTERS[chapter], "start": round(t, 2),
                    "length": round(length, 2), "narration_s": round(need, 2), "segments": segs})
        t += length
    (OUT / "edl_v4.json").write_text(json.dumps({"total_s": round(t, 2), "voice": VOICE, "parts": edl,
                                                 "sentences": voice}, indent=1))
    print(f"cut: {t:.1f} s (limit {LIMIT_S:.0f} s), {sum(len(p['segments']) for p in edl)} segments, "
          f"{len(voice)} sentences")
    for p in edl:
        print(f"  {p['start']:6.1f}  {p['part']:5s} {p['source']:20s} {p['length']:5.1f} s "
              f"(narration {p['narration_s']:.1f} s)")
    if report_only:
        return
    render_pngs(pngs)
    seg_dir = WORK / "segments"
    seg_dir.mkdir(exist_ok=True)
    parts_out = []
    for p in edl:
        for s in p["segments"]:
            key = json.dumps(s, sort_keys=True)
            out = seg_dir / f"{hashlib.sha256(key.encode()).hexdigest()[:16]}.mp4"
            if not out.exists():
                common = ["-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                          "-an", str(out)]
                if s["kind"] == "card":
                    run([ff, "-y", "-loglevel", "error", "-loop", "1", "-t", str(s["out"]), "-i", s["png"],
                         "-vf", f"scale={W}:{H},fps={FPS}"] + common)
                else:
                    run([ff, "-y", "-loglevel", "error", "-ss", str(s["in"]), "-to", str(s["out"]), "-i", s["path"],
                         "-i", s["column"], "-filter_complex",
                         f"[0:v]fps={FPS},pad={W}:{H}:0:0:color=#f8fafc[a];[a][1:v]overlay={APP_W}:0"] + common)
            parts_out.append(out)
    (WORK / "concat.txt").write_text("".join(f"file '{p}'\n" for p in parts_out))
    joined = WORK / "joined.mp4"
    run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(WORK / "concat.txt"), "-c", "copy",
         str(joined)])
    total = duration(ff, joined)
    cmd = [ff, "-y", "-loglevel", "error"]
    for v in voice:
        cmd += ["-i", v["wav"]]
    delays = "".join(f"[{i}:a]adelay={int(v['at'] * 1000)}|{int(v['at'] * 1000)}[a{i}];" for i, v in enumerate(voice))
    mix = "".join(f"[a{i}]" for i in range(len(voice)))
    audio = WORK / "scratch_voice.wav"
    run(cmd + ["-filter_complex", f"{delays}{mix}amix=inputs={len(voice)}:normalize=0,apad=whole_dur={total:.2f}[out]",
               "-map", "[out]", "-ar", "48000", str(audio)])
    srt = OUT / f"{NAME}.srt"
    stamp = lambda x: f"{int(x // 3600):02d}:{int(x % 3600 // 60):02d}:{int(x % 60):02d},{int(round(x % 1 * 1000)) % 1000:03d}"  # noqa: E731
    srt.write_text("".join(f"{i}\n{stamp(v['at'])} --> {stamp(v['end'] + 0.3)}\n{v['text']}\n\n"
                           for i, v in enumerate(voice, 1)))
    ass = WORK / "captions.ass"
    run([ff, "-y", "-loglevel", "error", "-i", str(srt), str(ass)])
    # captions in the app area only: centred over the left 1600 px (right margin = the note column)
    lines = []
    for line in ass.read_text().splitlines():
        if line.startswith("PlayResX"):
            line = f"PlayResX: {W}"
        elif line.startswith("PlayResY"):
            line = f"PlayResY: {H}"
        elif line.startswith("Style: Default,"):
            line = (f"Style: Default,Helvetica,34,&H00FFFFFF,&H00FFFFFF,&H70000000,&H70000000,0,0,0,0,100,100,0,0,"
                    f"3,6,0,2,60,{W - APP_W + 60},42,1")
        lines.append(line)
    ass.write_text("\n".join(lines) + "\n")
    final = OUT / f"{NAME}.mp4"
    run([ff, "-y", "-loglevel", "error", "-i", str(joined), "-i", str(audio), "-vf",
         f"ass={ass}:fontsdir=/System/Library/Fonts", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-c:a", "aac", "-b:a", "192k", "-map", "0:v", "-map", "1:a", "-shortest", str(final)])
    d = duration(ff, final)
    print(f"{final.name}: {d:.1f} s{'' if d <= LIMIT_S else ' — OVER THE 300 s LIMIT'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true", help="print the cut without rendering")
    build(ap.parse_args().report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
