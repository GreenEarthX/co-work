"""record_scenes.py — Playwright recordings of the India demo, one video per scene (Phase 4).

Records the PRODUCTION build (launch.json "frontend-film", http://localhost:4173), which carries no dev-only
panels: the dev login page lists demo accounts, which the film must never show.

    cd backend && ./venv/bin/python ../demo/india_h2_meoh/record/record_scenes.py --test
    cd backend && ./venv/bin/python ../demo/india_h2_meoh/record/record_scenes.py --scene S1

--test       the 10-second readability clip, at the brief's setting (1920x1080, scale 1) and at a larger
             text setting (1536x864 CSS px at scale 1.25 = the same 1920x1080 pixels), each with a still
             frame for checking. Nothing else is recorded until the readability is approved.
--scene SX   one scene from its seeded checkpoint: run seed_demo.py --reset, then --until SX, first.

The only addition to the page is the visible cursor: a 10 px dot that follows the Playwright mouse, added by
an init script and documented here as a recording aid. Nothing else is injected, overlaid or restyled.
Each recording writes shotlog.json: the time (s) of every action and pause, the element, and the narration
line it supports. Credentials come from ../.env.demo and are never printed.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path[:0] = [str(DEMO), str(DEMO.parents[1] / "backend")]

import demo_world as W  # noqa: E402

BASE = "http://localhost:4173"
OUT = HERE / "out"
SLOW_MO = 200                    # ms between Playwright actions (brief: 150-250)
TYPE_DELAY = 90                  # ms per key: no accelerated typing

CURSOR = """
(() => {
  // Recording aid (documented): a visible cursor dot that follows the mouse. Nothing else is changed.
  const add = () => {
    if (document.getElementById('__rec_cursor')) return;
    const d = document.createElement('div');
    d.id = '__rec_cursor';
    Object.assign(d.style, {position: 'fixed', width: '10px', height: '10px', borderRadius: '50%',
      background: 'rgba(220,38,38,0.85)', boxShadow: '0 0 0 2px rgba(255,255,255,0.9)', zIndex: 2147483647,
      pointerEvents: 'none', left: '-20px', top: '-20px', transform: 'translate(-50%,-50%)'});
    document.documentElement.appendChild(d);
    addEventListener('mousemove', e => { d.style.left = e.clientX + 'px'; d.style.top = e.clientY + 'px'; }, true);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})();
"""

# Playwright records the CSS viewport and ignores the device scale factor (a 1536x864 viewport at 1.25 came out
# as a 1536x864 picture padded with grey). Larger text is therefore a smaller viewport recorded natively and
# scaled x1.25 to 1920x1080 at assembly (Phase 5): optically the same as 125 % browser zoom.
SETTINGS = {
    "brief": {"viewport": {"width": 1920, "height": 1080}, "device_scale_factor": 1, "video": (1920, 1080)},
    "zoom125": {"viewport": {"width": 1536, "height": 864}, "device_scale_factor": 1, "video": (1536, 864)},
    # v4 brief §5: the app area is 1600 x 1080 at 1:1; the edit adds a 320 px note column (1920 x 1080 frame).
    "v4": {"viewport": {"width": 1600, "height": 1080}, "device_scale_factor": 1, "video": (1600, 1080)},
}


def password(key: str) -> str:
    for line in (DEMO / ".env.demo").read_text().splitlines():
        if line.startswith(f"DEMO_{key.upper()}_PASSWORD="):
            return line.split("=", 1)[1].strip()
    sys.exit(f"no password for {key} in .env.demo: run seed_demo.py first")


class Shotlog:
    def __init__(self, scene: str):
        self.scene, self.t0, self.rows = scene, time.monotonic(), []
        self.videos: dict[int, tuple[str, float]] = {}     # page -> (its video file, its time zero)

    def mark(self, action: str, element: str, narration: str = "") -> None:
        self.rows.append({"t": round(time.monotonic() - self.t0, 2), "action": action, "element": element,
                          "narration": narration})

    def pause(self, page, seconds: float, element: str, narration: str = "") -> None:
        self.mark(f"pause {seconds}s", element, narration)
        if id(page) in self.videos:          # which file the hold is in, and when in that file
            name, t0 = self.videos[id(page)]
            self.rows[-1].update({"video": name, "t_video": round(self.rows[-1]["t"] - t0, 2)})
        page.wait_for_timeout(int(seconds * 1000))

    def write(self, path: Path) -> None:
        path.write_text(json.dumps({"scene": self.scene, "events": self.rows}, indent=1))


def park(page, x: int = 1100, y: int = 760) -> None:
    """Put the cursor in the content area in one step (it starts at 0,0, and a glide from there crosses the top
    bar, whose menus open on hover). Called once a page has loaded, before the first hold."""
    page.mouse.move(x, y)


def point_beside(page, locator, steps: int = 15) -> None:
    """For a HOLD: move the cursor next to the element, never onto its text (the dot would cover a word). Right of
    it when there is room, else left of it, at its vertical middle."""
    box = locator.bounding_box()
    if not box:
        return
    width = (page.viewport_size or {"width": 1600})["width"]
    right = box["x"] + box["width"] + 16
    x = right if right < width - 24 else max(12, box["x"] - 16)
    page.mouse.move(x, box["y"] + box["height"] / 2, steps=steps)


def glide(page, locator, steps: int = 25) -> None:
    """Move the mouse to the element visibly (the cursor dot follows), then stop on it."""
    box = locator.bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=steps)


def sign_in(page, log: Shotlog, key: str) -> None:
    page.goto(f"{BASE}/login")
    log.pause(page, 1.5, "login page", "")
    email = page.locator('input[type="email"]')
    glide(page, email)
    email.click()
    email.press_sequentially(W.email(key), delay=TYPE_DELAY)
    log.mark("type", "email", "")
    pw = page.locator('input[type="password"]')
    glide(page, pw)
    pw.click()
    pw.press_sequentially(password(key), delay=TYPE_DELAY)   # the field shows dots; the value is never logged
    log.mark("type", "password (masked)", "")
    button = page.locator('button[type="submit"]')
    glide(page, button)
    button.click()
    log.mark("click", "Sign in", "")
    page.wait_for_url(lambda url: "/login" not in url, timeout=30000)
    settle(page, 1500)


def test_clip_v4() -> None:
    """v4 brief §5: a 10-second test at 1600 x 1080 on the densest screen of the film (the TEA results, S03c),
    signed in off camera, for the readability check before anything else is recorded."""
    from playwright.sync_api import sync_playwright
    import seed_demo as S
    s = SETTINGS["v4"]
    folder = OUT / "test_v4"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.webm"):
        old.unlink()
    S._PW.update(S.credentials())
    parent = S.project_ids()[W.PARENT_NAME]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(slow_mo=SLOW_MO)
        pre = browser.new_context(viewport=s["viewport"], device_scale_factor=1)
        warm = pre.new_page()
        quick_sign_in(warm, "producer_cfo")                       # off camera: the clip starts signed in
        state = pre.storage_state()
        pre.close()
        w, h = s["video"]
        ctx = browser.new_context(viewport=s["viewport"], device_scale_factor=1, storage_state=state,
                                  record_video_dir=str(folder), record_video_size={"width": w, "height": h})
        ctx.add_init_script(CURSOR)
        page = ctx.new_page()
        log = Shotlog("test_v4")
        log.mark("video start", "test_v4.webm")
        page.goto(f"{BASE}/finance/tea-results?project={parent}")
        page.get_by_test_id("tea-results").wait_for(timeout=30000)
        park(page)
        settle(page, 800)
        log.pause(page, 3.0, "TEA results, parent: statement and decision strip (USD, 10 %)")
        page.screenshot(path=str(folder / "frame_summary.png"))
        tab = page.get_by_role("tab", name="Operating cost and revenue")
        glide(page, tab)
        tab.click()
        log.mark("click", "Operating cost and revenue tab")
        log.pause(page, 3.0, "operating tab: dense tables at 1:1")
        page.screenshot(path=str(folder / "frame_operating.png"))
        seg = page.get_by_role("button", name="Consolidated").first
        glide(page, seg)
        seg.click()
        log.mark("click", "Consolidated segment")
        log.pause(page, 2.5, "consolidated: NPV at 10 %, internal transfer eliminated")
        page.screenshot(path=str(folder / "frame_consolidated.png"))
        video = page.video
        ctx.close()
        Path(video.path()).rename(folder / "test_v4.webm")
        log.write(folder / "shotlog.json")
        print(f"v4: {folder / 'test_v4.webm'} ({log.rows[-1]['t']:.1f} s of actions)")
        browser.close()


def test_clip() -> None:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(slow_mo=SLOW_MO)
        for name, s in SETTINGS.items():
            folder = OUT / f"test_{name}"
            folder.mkdir(exist_ok=True)
            w, h = s["video"]
            ctx = browser.new_context(viewport=s["viewport"], device_scale_factor=s["device_scale_factor"],
                                      record_video_dir=str(folder), record_video_size={"width": w, "height": h})
            ctx.add_init_script(CURSOR)
            page = ctx.new_page()
            log = Shotlog(f"test_{name}")
            sign_in(page, log, "producer_ceo")
            log.pause(page, 1.5, "landing page, active organisation in the top bar")
            page.screenshot(path=str(folder / "frame_landing.png"))
            page.goto(f"{BASE}/finance/calculation-chain")       # the project the app selects for this user
            page.wait_for_load_state("networkidle")
            page.get_by_text("Cost Basis — saved versions").wait_for()
            log.pause(page, 3.0, "calculation chain: dense body text for the readability check")
            page.screenshot(path=str(folder / "frame_dense.png"))
            video = page.video
            ctx.close()
            src = Path(video.path())
            src.rename(folder / f"test_{name}.webm")
            log.write(folder / "shotlog.json")
            print(f"{name}: {folder / f'test_{name}.webm'} ({log.rows[-1]['t']:.1f} s of actions)")
        browser.close()


# ── scene machinery ────────────────────────────────────────────────────────────

SCENE_SETTING = SETTINGS["v4"]               # v4 brief §5 (28 Nov): 1600 x 1080 at 1:1, never shrunk or cropped


class Scene:
    """One browser context per account, all recording into the scene's folder; the shotlog spans them all."""

    def __init__(self, pw, browser, name: str):
        self.pw, self.browser, self.name = pw, browser, name
        self.folder = OUT / name
        self.folder.mkdir(parents=True, exist_ok=True)
        for old in self.folder.glob("*.webm"):
            old.unlink()
        self.log = Shotlog(name)
        self.contexts = []

    def as_(self, key: str, *, login_shown: bool, start: str = "/projects"):
        w, h = SCENE_SETTING["video"]
        state = None
        if not login_shown:                     # v4 brief §5: signed in OFF camera, in a context that records nothing
            pre = self.browser.new_context(viewport=SCENE_SETTING["viewport"], device_scale_factor=1)
            quick_sign_in(pre.new_page(), key)
            state = pre.storage_state()
            pre.close()
        ctx = self.browser.new_context(viewport=SCENE_SETTING["viewport"], device_scale_factor=1, storage_state=state,
                                       record_video_dir=str(self.folder), record_video_size={"width": w, "height": h})
        ctx.add_init_script(CURSOR)
        page = ctx.new_page()
        # the video of this context starts now: the edit subtracts this t from every later event in this file
        self.log.mark("video start", f"{self.name}_{len(self.contexts) + 1}_{key}.webm")
        self.log.videos[id(page)] = (f"{self.name}_{len(self.contexts) + 1}_{key}.webm", self.log.rows[-1]["t"])
        self.contexts.append((key, ctx, page))
        if login_shown:
            sign_in(page, self.log, key)
        else:                                   # the clip starts on the app, already signed in
            page.goto(f"{BASE}{start}")
            settle(page, 1500)
        park(page)
        self.log.mark("account", f"{key} ({W.USERS[key][1]}, {W.ORGS.get(W.USERS[key][0], ('GEX',))[0]})")
        return page

    def close(self) -> list[str]:
        out = []
        for i, (key, ctx, page) in enumerate(self.contexts, 1):
            video = page.video
            ctx.close()
            target = self.folder / f"{self.name}_{i}_{key}.webm"
            Path(video.path()).rename(target)
            out.append(str(target))
        self.log.write(self.folder / "shotlog.json")
        return out


def settle(page, ms: int = 1200) -> None:
    """Wait for the page to load, without 'network idle': some screens poll and never go idle."""
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(ms)


def quick_sign_in(page, key: str) -> None:
    page.goto(f"{BASE}/login")
    page.locator('input[type="email"]').wait_for()
    page.fill('input[type="email"]', W.email(key))
    page.fill('input[type="password"]', password(key))
    page.click('button[type="submit"]')
    page.wait_for_url(lambda url: "/login" not in url, timeout=30000)     # signed in, not merely submitted
    settle(page, 1500)


def menu(page, log: Shotlog, top: str, item: str, narration: str = "", section: str | None = None) -> None:
    """Top menu > (collapsible section) > item, as a user clicks it."""
    t = page.get_by_role("button", name=top).first
    glide(page, t)
    page.wait_for_timeout(500)
    probe = section or item
    if not page.get_by_text(probe, exact=section is None).first.is_visible():   # hover did not open it
        t.click()
        page.wait_for_timeout(400)
    if section and not page.get_by_text(item, exact=True).first.is_visible():
        sec = page.get_by_text(section, exact=False).first
        sec.wait_for()
        glide(page, sec)
        sec.click()
        page.wait_for_timeout(400)
    link = page.get_by_text(item, exact=True).first
    link.wait_for()
    glide(page, link)
    link.click()
    settle(page)
    log.mark("menu", f"{top} > {section + ' > ' if section else ''}{item}", narration)


def _field(page, label: str):
    """A control by its exact aria-label when it has one, else by its visible label."""
    exact = page.locator(f'[aria-label="{label}"]')
    return exact.first if exact.count() else page.get_by_label(label, exact=False).first


def slow_fill(page, log: Shotlog, label: str, value: str, narration: str = "") -> None:
    f = _field(page, label)
    glide(page, f)
    f.click()
    f.fill("")
    f.press_sequentially(str(value), delay=TYPE_DELAY)
    log.mark("type", f"{label}: {value}", narration)


def pick(page, log: Shotlog, label: str, option: str, narration: str = "") -> None:
    f = _field(page, label)
    glide(page, f)
    f.select_option(label=option)
    log.mark("select", f"{label}: {option}", narration)


def press(page, log: Shotlog, name: str, narration: str = "", exact: bool = False) -> None:
    b = page.get_by_role("button", name=name, exact=exact).first
    b.scroll_into_view_if_needed()
    glide(page, b)
    b.click()
    log.mark("click", name, narration)


def show(page, log: Shotlog, text: str, seconds: float, narration: str = "", lift: int = 0) -> None:
    """Scroll an element with this text into view (its text, or a form field's value), point at it, hold."""
    el = page.get_by_text(text, exact=False).first
    field = page.locator(f'input[value*="{text}"], textarea:has-text("{text}")').first
    for _ in range(60):                       # up to 30 s: whichever appears first
        if el.count() and el.is_visible():
            break
        if field.count() and field.is_visible():
            el = field
            break
        page.wait_for_timeout(500)
    el.wait_for()
    el.scroll_into_view_if_needed()
    if lift:                                  # bring the element up the frame, so what sits above it leaves view
        page.mouse.wheel(0, lift)
        page.wait_for_timeout(500)
    point_beside(page, el)
    log.pause(page, seconds, text, narration)


def open_project(page, log: Shotlog, name: str) -> None:
    """Projects > the project's row > its arrow: the app's own way of choosing the project in scope."""
    page.goto(f"{BASE}/projects")
    page.get_by_text(name).first.wait_for()
    row = page.get_by_role("button", name=name).first
    glide(page, row)
    row.click()
    log.mark("click", f"project {name}")
    page.wait_for_timeout(800)
    press(page, log, "Economics (TEA)")          # the app's jump: it puts this project in scope
    settle(page)


# ── S1: the producer gives the project its shape ─────────────────────────────

NARR = {
    # 0:00-0:25, the opening (film brief); the picture is the end of the story (S7's overview) unless licensed
    # harbour and solar footage is supplied
    "O1": "On India's west coast, a producer is developing a solar-powered hydrogen plant near a commercial harbour.",
    "O2": "Half its hydrogen production has an intended buyer under a fifteen-year take-or-pay agreement. The "
          "remaining half will supply an e-methanol plant.",
    "O3": "That creates the next question: what will it take to produce the methanol, finance the project and "
          "secure its buyer?",
    "S1a": "The producer begins with the site, the power supply and the intended production.",
    "S1b": "A five-megawatt electrolyser defines the hydrogen plant's capacity.",
    "S1c": "The producer allocates half the available hydrogen to external sales and half to methanol production.",
    "S1d": "Both activities now belong to a connected project, with their assumptions visible.",
}


def _new_project(page, log, *, name, molecule, capacity, narr="") -> None:
    page.goto(f"{BASE}/projects")
    settle(page)
    press(page, log, "+ New Project")
    settle(page)
    slow_fill(page, log, "Project name", name, narr)
    pick(page, log, "Molecule", molecule)
    slow_fill(page, log, "Country", "IN")
    slow_fill(page, log, "Location", "Kandla / Deendayal Port area, Kutch, Gujarat")
    slow_fill(page, log, "Latitude", "23.03")
    slow_fill(page, log, "Longitude", "70.22")
    slow_fill(page, log, "Capacity", capacity)
    # CapEx left blank: the record field is EUR and the project is USD (D1); the TEA run gives the figure.
    pick(page, log, "Power model", "Off-grid · behind-the-meter")
    log.pause(page, 2.0, "power model: off-grid, behind-the-meter", NARR["S1a"])
    press(page, log, "Create & open project")
    page.wait_for_url("**/projects/*/edit", timeout=20000)
    settle(page, 1500)
    log.pause(page, 2.0, f"{name} created")


def scene_s1(scene: Scene) -> None:
    import seed_demo as S
    log = scene.log
    page = scene.as_("producer_ceo", login_shown=True)
    log.pause(page, 2.0, "top bar: TEST — Kutch Coastal Renewables Demo, Demo CEO, Executive")
    _new_project(page, log, name=W.PARENT_NAME, molecule="H2", capacity="0.7343")
    _new_project(page, log, name=W.SUB_NAME, molecule="e-Methanol", capacity="1.8358")
    ids = S.project_ids()
    open_project(page, log, W.PARENT_NAME)
    menu(page, log, "Finance", "Calculation Chain", section="Deal structuring")
    show(page, log, "Management subprojects", 1.5)
    slow_fill(page, log, "Subproject id", ids[W.SUB_NAME], NARR["S1d"])
    press(page, log, "Link subproject")
    page.get_by_text(W.SUB_NAME).first.wait_for()
    log.pause(page, 1.5, "subproject linked")
    slow_fill(page, log, "Hydrogen t/yr", str(W.H2_INT_T), NARR["S1c"])
    slow_fill(page, log, "Basis", "50% of usable hydrogen by mass; management allocation, not a sale")
    press(page, log, "Record transfer")
    show(page, log, "no transfer price", 3.0, NARR["S1c"])
    show(page, log, "Technical delegates", 1.0)
    slow_fill(page, log, "Engineer's user id", W.user_id("epc_engineer"))
    slow_fill(page, log, "Reason", "EPC: equipment scope, cost sources and TEA")
    press(page, log, "Grant technical edit")
    log.pause(page, 2.5, "technical edit granted to the EPC engineer")


def select_project(page, log: Shotlog, name: str) -> None:
    """Projects > the row's "open" arrow: the app's own way of putting a project in scope, for every role."""
    page.goto(f"{BASE}/projects")
    arrow = page.locator(f'[aria-label="Open gate evidence for {name}"]').first
    arrow.wait_for(timeout=120000)          # rows wait for the gate engine: slower while videos encode
    glide(page, arrow)
    arrow.click()
    log.mark("click", f"open project {name}")
    settle(page, 1000)


def chain(page, log: Shotlog, narration: str = "") -> None:
    try:
        menu(page, log, "Finance", "Calculation Chain", narration, section="Deal structuring")
    except Exception:                        # a role whose menu has no such entry: the page by its address
        page.goto(f"{BASE}/finance/calculation-chain")
        settle(page)
        log.mark("goto", "Calculation Chain", narration)
    page.get_by_text("Cost Basis — saved versions").first.wait_for()


def upload_workbook(page, log: Shotlog, path: Path, narration: str = "") -> None:
    btn = page.get_by_text("Upload a filled workbook", exact=False).first
    btn.scroll_into_view_if_needed()
    glide(page, btn)
    with page.expect_file_chooser() as fc:
        btn.click()
    fc.value.set_files(str(path))
    log.mark("upload", path.name, narration)
    page.get_by_role("button", name="Save Cost Basis").first.wait_for(timeout=30000)


NARR.update({
    "S2a": "The EPC develops the technical configuration.",
    "S2b": "Equipment sizes, performance assumptions and cost sources establish what the plant is expected to "
           "consume, produce and cost.",
    "S2c": "The hydrogen supplied to methanol remains an internal transfer.",
    "S2d": "Each result remains connected to the assumptions behind it.",
})


def _epc_cost_basis(page, log, project_name: str, filler, file: Path, show_line: str, balance_text: str) -> None:
    import seed_demo as S
    S._PW.update(S.credentials())
    file.write_bytes(S.epc_workbook(S.as_("epc_engineer"), S.project_ids()[project_name], filler))
    select_project(page, log, project_name)
    chain(page, log)
    upload_workbook(page, log, file, NARR["S2b"])
    # v4 storyboard: no raw input dumps on screen (the ACCEPTED... entry list stays closed). The line-by-line cost
    # source and its status are held on the results screen's Capital tab (S03c).
    show(page, log, "Computed: CAPEX", 3.0, NARR4["S03a"])
    press(page, log, "Save Cost Basis")
    run = page.get_by_role("button", name="Run TEA with the workbook's inputs").first
    run.wait_for(timeout=30000)
    log.pause(page, 1.5, "cost basis v1 saved by the EPC")
    press(page, log, "Close the preview")
    run.scroll_into_view_if_needed()
    glide(page, run)
    run.click()
    log.mark("click", "Run TEA with the workbook's inputs")
    page.get_by_text("CLM-MBC-").first.wait_for(timeout=90000)
    show(page, log, "CLM-MBC-", 2.0, NARR["S2d"])
    open_results(page, log, NARR4["S03b"])
    show(page, log, "Inputs unchanged since this run", 3.0, NARR4["S03b"])


def open_results(page, log: Shotlog, narration: str = "") -> None:
    """The run's "Results" link on the calculation chain: the TEA results screen (Phase 2)."""
    link = page.get_by_role("link", name="Results", exact=True).last
    link.scroll_into_view_if_needed()
    glide(page, link)
    link.click()
    log.mark("click", "Results", narration)
    page.get_by_test_id("tea-results").wait_for(timeout=30000)
    settle(page, 1500)
    park(page)


def scene_s2(scene: Scene) -> None:
    import seed_demo as S
    log = scene.log
    page = scene.as_("epc_engineer", login_shown=False)
    log.pause(page, 2.0, "top bar: TEST — Coastal EPC Demo, Demo EPC Engineer", NARR["S2a"])
    _epc_cost_basis(page, log, W.PARENT_NAME, S.fill_h2, scene.folder / "EPC_cost_basis_H2.xlsx",
                    "H2-03", "Feedstock balance")
    _epc_cost_basis(page, log, W.SUB_NAME, S.fill_meoh, scene.folder / "EPC_cost_basis_MeOH.xlsx",
                    "M-03", "internal transfer")


def gates(page, log: Shotlog) -> None:
    page.goto(f"{BASE}/stage-gates")
    settle(page, 2000)
    # the gate engine takes 3-7 s idle and longer while several videos encode: wait it out (the edit cuts it)
    page.get_by_text("Evaluating the gates", exact=False).first.wait_for(state="hidden", timeout=120000)
    log.mark("goto", "Gates & Evidence")


def open_gate(page, log: Shotlog, title: str) -> None:
    h = page.locator("h3", has_text=title).first
    h.wait_for()
    h.scroll_into_view_if_needed()
    glide(page, h)
    h.click()
    log.mark("click", f"gate {title}")
    settle(page, 800)


def item_row(page, label: str):
    return page.locator("div", has_text=label).filter(has=page.locator("button")).last


def row_press(page, log: Shotlog, label: str, button: str, narration: str = "") -> None:
    row = item_row(page, label)
    b = row.get_by_role("button", name=button, exact=True).first
    b.wait_for()
    b.scroll_into_view_if_needed()
    glide(page, b)
    b.click()
    log.mark("click", f"{label}: {button}", narration)
    settle(page, 1200)


NARR.update({
    "S3a": "The engineering review brings an independent challenge to the design and its assumptions.",
    "S3b": "The certification assessment examines the evidence required for the intended RFNBO pathway.",
    "S3c": "For this development-stage project, the screen records findings and certification readiness. "
           "Formal certification follows the applicable audit process.",
    "S3d": "The producer can see what supports the proposition and what still needs resolving.",
})


def dialog_press(page, log: Shotlog, name: str, narration: str = "") -> None:
    """A button in the open document dialog (the last one of that name on the page)."""
    b = page.get_by_role("button", name=name, exact=True).last
    b.wait_for()
    glide(page, b)
    b.click()
    log.mark("click", f"dialog: {name}", narration)
    settle(page, 1200)


def scene_s3(scene: Scene) -> None:
    import seed_demo as S
    S._PW.update(S.credentials())
    log = scene.log
    ie = scene.as_("ie_engineer", login_shown=False)
    log.pause(ie, 2.0, "top bar: TEST — Independent Engineer Demo, Demo Independent Engineer", NARR["S3a"])
    select_project(ie, log, W.PARENT_NAME)
    chain(ie, log)
    show(ie, log, "Your review will be recorded as", 2.0, NARR["S3a"])
    slow_fill(ie, log, "Review conditions",
              "CAPEX is a class-5 screening allowance: EPC and OEM quotations before FID.")
    press(ie, log, "approve with conditions", exact=True)
    show(ie, log, "Review conditions:", 2.5)
    gates(ie, log)
    open_gate(ie, log, "Power, Utilities")
    row_press(ie, log, "Generation Yield Study", "Review", NARR["S3a"])
    log.pause(ie, 3.0, "document dialog: yield study v1, its hash and submitter")
    dialog_press(ie, log, "Reject")
    slow_fill(ie, log, "Finding", "Five weather years only: state the range and a P90; apply the PVGIS loss once.")
    press(ie, log, "Record finding")
    show(ie, log, "Finding:", 3.0, NARR["S3d"])
    ids = S.project_ids()                       # off camera: the producer answers with a revised study
    S._file(S.as_("producer_ceo"), ids[W.PARENT_NAME], "generation_yield_study", "yield_study_v2_DEMO.txt", S.YIELD_V2)
    log.mark("off-camera", "the producer uploads the revised yield study v2 (resolution of the finding)")
    gates(ie, log)
    open_gate(ie, log, "Power, Utilities")
    row_press(ie, log, "Generation Yield Study", "Review")
    log.pause(ie, 3.0, "document dialog: revised study v2 is the newest document", NARR["S3d"])
    dialog_press(ie, log, "Verify")
    log.pause(ie, 2.5, "finding resolved: verified against document v2")

    cert = scene.as_("cert_reviewer", login_shown=False)
    log.pause(cert, 2.0, "top bar: TEST — Certification Reviewer Demo, Demo Certification Reviewer", NARR["S3b"])
    select_project(cert, log, W.SUB_NAME)
    gates(cert, log)
    open_gate(cert, log, "Green Certification")
    for label, hold in (("Temporal & Geographic Correlation", "electricity provenance"),
                        ("Certification Scheme Selected", "scheme: EU RFNBO target, India claimed / pending")):
        row_press(cert, log, label, "Review", NARR["S3b"])
        log.pause(cert, 2.0, f"document dialog: {hold}")
        dialog_press(cert, log, "Close")
    row_press(cert, log, "GHG Methodology", "Review")
    log.pause(cert, 2.0, "document dialog: emissions method, CO2 supplier pending")
    dialog_press(cert, log, "Reject")
    slow_fill(cert, log, "Finding", "CO2 supplier and capture route not identified: CO2 origin cannot be assessed.")
    press(cert, log, "Record finding")
    show(cert, log, "Finding:", 3.0, NARR["S3c"])
    cert.goto(f"{BASE}/cert-readiness")
    settle(cert, 2500)
    log.pause(cert, 3.5, "certification readiness: target pathway, no certificate", NARR["S3c"])


def goto(page, log: Shotlog, path: str, label: str, narration: str = "", wait_text: str | None = None) -> None:
    page.goto(f"{BASE}{path}")
    if wait_text:
        page.get_by_text(wait_text, exact=False).first.wait_for(timeout=30000)
    settle(page, 1500)
    log.mark("goto", label, narration)


NARR.update({
    "S4a": "In Sydney, the bank opens the case the producer has chosen to share.",
    "S4b": "Its team reviews the published financial model, the hydrogen agreement and the supporting evidence. "
           "Its access follows the producer's permissions.",
    "S4c": "The bank can question an assumption and record a condition for further consideration.",
    "S4d": "The review now has an identifiable basis: a particular project version, with stated assumptions and "
           "outstanding requirements.",
})


def scene_s4(scene: Scene) -> None:
    log = scene.log
    bank = scene.as_("bank_analyst", login_shown=True)
    log.pause(bank, 2.0, "top bar: Macquarie (illustrative demo account) — Sydney, Demo Credit Analyst", NARR["S4a"])
    bank.goto(f"{BASE}/projects")
    bank.get_by_text(W.SUB_NAME).first.wait_for()
    log.pause(bank, 2.5, "projects shared with the bank: Published returns case", NARR["S4a"])
    select_project(bank, log, W.SUB_NAME)
    goto(bank, log, "/finance/returns", "Returns & Hurdle Rate", NARR["S4b"], wait_text="PUBLISHED RETURNS CASES")
    show(bank, log, "Base case v1", 3.0, NARR["S4b"])
    open_case = bank.get_by_role("button", name="Base case v1").first
    if open_case.count():
        glide(bank, open_case)
        open_case.click()
        log.mark("click", "open published case v1")
        settle(bank, 1500)
        log.pause(bank, 3.5, "published case: version, figures, assumptions with sources", NARR["S4d"])
    committee = bank.get_by_test_id("open-cited-results").first
    if committee.count():
        committee.scroll_into_view_if_needed()
        glide(bank, committee)
        committee.click()
        log.mark("click", "TEA results and committee report", NARR4["S06"])
        bank.get_by_text("Draft for committee review", exact=False).first.wait_for(timeout=30000)
        settle(bank, 1500)
        park(bank)
        log.pause(bank, 3.0, "committee report of the version the producer shared: draft for committee review, not approved", NARR4["S06"])
        bank.mouse.wheel(0, 900)
        log.pause(bank, 2.5, "committee report: results at the owner's stated 10 % rate")
    goto(bank, log, "/finance/devex-brief", "DEVEX Brief (not shared)", NARR["S4b"])
    log.pause(bank, 3.0, "restricted: the DEVEX brief has not been shared with the bank", NARR["S4b"])
    goto(bank, log, "/finance/returns", "Returns & Hurdle Rate", wait_text="Record your review")
    show(bank, log, "Record your review", 1.5, NARR["S4c"])
    pick(bank, log, "Decision", "Conditions")
    box = bank.locator('[data-testid="returns-reviews"] textarea').first
    box.scroll_into_view_if_needed()
    glide(bank, box)
    box.click()
    text = ("Methanol revenue is an uncontracted target: a binding offtake with price, quantity and "
            "delivery schedule is required.")
    box.press_sequentially(text, delay=TYPE_DELAY)
    log.mark("type", f"Conditions: {text}", NARR["S4c"])
    press(bank, log, "Record review")
    show(bank, log, "on v1", 3.5, NARR["S4d"])


NARR.update({
    "S5a": "The methanol still needs an offtaker.",
    "S5b": "GEX brings the proposed supply into the commercial workflow. Potential counterparties are assessed "
           "against the product, delivery and sustainability requirements.",
    "S5c": "A location on the map becomes a possible trading relationship when those requirements align.",
    "S5d": "The producer can examine the match and begin a commercial discussion with the relevant information "
           "already attached.",
})


def find_supply(page, log: Shotlog, narration: str = "") -> None:
    page.goto(f"{BASE}/rfqs")
    b = page.get_by_role("button", name="Find supply").first
    b.wait_for()
    glide(page, b)
    b.click()
    log.mark("click", "Find supply", narration)
    page.get_by_text("Supply for this RFQ").first.wait_for()
    settle(page, 1500)


def scene_s5(scene: Scene) -> None:
    log = scene.log
    buyer = scene.as_("buyer_commercial", login_shown=False)
    log.pause(buyer, 2.0, "top bar: TEST — Arabian Sea Methanol Buyer Demo, Demo Methanol Buyer", NARR["S5a"])
    goto(buyer, log, "/market-discovery", "Market Discovery", NARR["S5b"], wait_text="SUPPLY")
    show(buyer, log, "FCA seller's plant loading point", 3.0, NARR["S5b"])
    buyer.goto(f"{BASE}/rfqs")
    press(buyer, log, "Create RFQ")
    pick(buyer, log, "Molecule", "e-Methanol")
    slow_fill(buyer, log, "Volume (MTPD)", "1.6521", NARR["S5b"])
    pick(buyer, log, "Currency", "USD")
    slow_fill(buyer, log, "Max Price", "1.21")
    for label, value in (("Delivery Start", "2029-01-01"), ("Delivery End", "2038-12-31")):
        f = _field(buyer, label)
        glide(buyer, f)
        f.fill(value)
        log.mark("date", f"{label}: {value}")
    slow_fill(buyer, log, "Regimes", "EU RFNBO")
    slow_fill(buyer, log, "Incoterms", "FCA")
    req = buyer.get_by_label("required").nth(3)            # the Incoterms requirement is a must
    glide(buyer, req)
    req.check()
    log.mark("check", "Incoterms required")
    slow_fill(buyer, log, "Named place", "seller's plant loading point, Kandla area")
    slow_fill(buyer, log, "Delivery country", "IN")
    pick(buyer, log, "Physical form", "Liquid")
    press(buyer, log, "Publish RFQ")
    settle(buyer, 2000)
    find_supply(buyer, log, NARR["S5b"])
    show(buyer, log, "need evidence", 2.5, NARR["S5c"])
    box = buyer.locator('[aria-label^="Compare listing"]').first
    glide(buyer, box)
    box.check()
    log.mark("check", "the listing")
    press(buyer, log, "Show each requirement")
    show(buyer, log, "Delivery basis", 4.0, NARR["S5d"])
    show(buyer, log, "No EU RFNBO claim on this listing", 3.0, "RFNBO is a target, never a false claim: needs evidence")

    other = scene.as_("x1_commercial", login_shown=False)
    log.pause(other, 1.5, "top bar: TEST — Konkan Specialty Chemicals Demo")
    find_supply(other, log)
    show(other, log, "Excluded:", 3.5, "a non-match, with its reason")

    goto(buyer, log, "/market-discovery", "Market Discovery", wait_text="SUPPLY")
    ask = buyer.get_by_role("button", name="Ask (non-binding)").first
    glide(buyer, ask)
    ask.click()
    log.mark("click", "Ask (non-binding)", NARR["S5d"])
    msg = buyer.locator('[aria-label="Send enquiry"] textarea').first
    msg.wait_for()
    glide(buyer, msg)
    msg.click()
    text = "We can take 603 t/yr FCA Kandla from 2029 on a ramped schedule, in 25 t ISO tanks."
    msg.press_sequentially(text, delay=TYPE_DELAY)
    log.mark("type", f"enquiry: {text}", NARR["S5d"])
    about = buyer.locator('[aria-label="Send enquiry"] select').first
    if about.count():
        about.select_option(index=1)
        log.mark("select", "for my RFQ")
    press(buyer, log, "Send enquiry")
    log.pause(buyer, 3.0, "non-binding enquiry sent; identities stay anonymous until the seller shares contact")


NARR.update({
    "S6a": "The commercial discussion develops through its documents.",
    "S6b": "The letter of intent records the initial position. The memorandum sets out the agreed scope of "
           "cooperation.",
    "S6c": "The master offtake agreement establishes the contractual framework, supported by the necessary "
           "delivery commitments.",
    "S6d": "Throughout, the parties can see the status of the terms and which obligations bind.",
    "S6e": "The documents retain their connection to the project and the proposed supply.",
})


def confirm(page, log: Shotlog, button: str, narration: str = "") -> None:
    page.goto(f"{BASE}/trader-dashboard")
    b = page.get_by_role("button", name=button).first
    b.wait_for(timeout=30000)
    b.scroll_into_view_if_needed()
    show(page, log, "A contract is a draft until each party confirms it", 1.5, narration)
    glide(page, b)
    b.click()
    log.mark("click", button, narration)
    settle(page, 2000)


def scene_s6(scene: Scene) -> None:
    log = scene.log
    buyer = scene.as_("buyer_commercial", login_shown=False)
    log.pause(buyer, 1.5, "top bar: TEST — Arabian Sea Methanol Buyer Demo", NARR["S6a"])
    find_supply(buyer, log, NARR["S6b"])
    press(buyer, log, "Propose (binding)", NARR["S6c"])
    show(buyer, log, "It binds when the seller accepts", 2.5, NARR["S6d"])
    press(buyer, log, "Confirm proposal")
    show(buyer, log, "Proposed", 2.0)

    seller = scene.as_("producer_commercial", login_shown=False)
    log.pause(seller, 1.5, "top bar: TEST — Kutch Coastal Renewables Demo, Demo Commercial Lead")
    goto(seller, log, "/matching", "Your Matches", NARR["S6c"])
    press(seller, log, "Selling", exact=True)
    show(seller, log, "Arabian Sea Methanol Buyer Demo", 2.0)
    press(seller, log, "Accept", NARR["S6c"], exact=True)
    show(seller, log, "Agreed", 2.5, NARR["S6c"])
    confirm(seller, log, "Confirm for my company", NARR["S6d"])

    seller_ceo = scene.as_("producer_ceo", login_shown=False)
    confirm(seller_ceo, log, "Approve colleague's confirmation", NARR["S6d"])
    log.pause(seller_ceo, 2.0, "the producer's four-eyes confirmation complete")

    confirm(buyer, log, "Confirm for my company", NARR["S6d"])
    buyer_ceo = scene.as_("buyer_ceo", login_shown=False)
    confirm(buyer_ceo, log, "Approve colleague's confirmation", NARR["S6d"])
    log.pause(buyer_ceo, 2.0, "both parties have confirmed: the trade binds")

    goto(seller_ceo, log, "/contracts", "Contracts", NARR["S6e"], wait_text="Contracts")
    log.pause(seller_ceo, 3.0, "the contract on the producer's book", NARR["S6e"])
    select_project(seller_ceo, log, W.SUB_NAME)
    gates(seller_ceo, log)
    press(seller_ceo, log, "Commitment terms")
    show(seller_ceo, log, "EU RFNBO target pathway (not verified)", 4.0, NARR["S6e"])


NARR.update({
    "S7a": "The project has developed through engineering review, financial assessment and a buyer discussion.",
    "S7b": "Its commercial terms now inform the next financial case, while earlier reviews remain traceable.",
    "S7c": "GEX keeps that work connected as the project moves towards its next decision.",
})


def scene_s7(scene: Scene) -> None:
    import seed_demo as S
    S._PW.update(S.credentials())
    log = scene.log
    ceo = scene.as_("producer_ceo", login_shown=False)
    log.pause(ceo, 1.5, "top bar: TEST — Kutch Coastal Renewables Demo, Demo CEO", NARR["S7a"])
    ceo.goto(f"{BASE}/projects")
    ceo.get_by_text(W.PARENT_NAME).first.wait_for()
    log.pause(ceo, 2.5, "the two projects of one SPV", NARR["S7a"])
    # the hydrogen agreement, as declared on the parent's offtake card
    select_project(ceo, log, W.PARENT_NAME)
    gates(ceo, log)
    press(ceo, log, "Commitment terms")
    field = ceo.locator("input").filter(has_text="") .and_(ceo.locator('[value*="Western India"]')).first
    field.wait_for()
    field.scroll_into_view_if_needed()
    point_beside(ceo, field)
    log.pause(ceo, 3.5, "the hydrogen agreement on the offtake card: take-or-pay 90 %, 15 years")
    # off camera, the CFO publishes methanol v2 citing the confirmed contract (the step-4 form on screen takes
    # four fields only; v2 must keep every other assumption of v1, so it goes through the same route by API)
    S.stage_end()
    log.mark("off-camera", "the CFO publishes methanol Base case v2 from the confirmed contract (same route)")
    select_project(ceo, log, W.SUB_NAME)
    chain(ceo, log)
    show(ceo, log, "Base case v2", 3.5, NARR["S7b"], lift=380)   # v1's raw assumption keys leave the frame
    select_project(ceo, log, W.PARENT_NAME)
    chain(ceo, log)
    show(ceo, log, "Consolidated view", 2.0, NARR["S7b"])
    show(ceo, log, "Internal transfer eliminated", 4.0, "the internal hydrogen transfer, shown and eliminated")
    bank = scene.as_("bank_analyst", login_shown=False)
    select_project(bank, log, W.SUB_NAME)
    goto(bank, log, "/finance/returns", "Returns & Hurdle Rate", wait_text="Reviews of published versions")
    show(bank, log, "superseded", 4.0, "the bank's review of v1 kept, flagged: v2 exists, not carried over")
    log.pause(bank, 2.0, "end", NARR["S7c"])

# ── v4 (28 Nov brief): ten scenes, 1600 x 1080, one file per scene from its own seed checkpoint ─────────────

NARR4 = {
    "S01": "On India's west coast, near the port of Kandla, a producer is developing a solar-powered hydrogen plant. "
           "Half its hydrogen has an intended buyer under a fifteen-year take-or-pay agreement. The other half will "
           "feed an e-methanol plant. Can the combined project support its investment?",
    "S03a": "The EPC turns that intention into a plant. Each piece of equipment carries a size, a performance "
            "assumption and a cost source, so the estimate can be traced and challenged.",
    "S03b": "The techno-economic assessment reads the same plant boundary.",
    "S03c": "It sets the cost of production against the contract price, builds up capital and funding, and follows "
            "the cash flow over twenty years, at one rate throughout.",
    "S03d": "The hydrogen sent to methanol is an internal transfer. Shared assets are counted once, and the internal "
            "sale drops out of the consolidated result.",
    "S05": "Once production starts, GreenMesh follows the renewable attributes through the chain, from solar "
           "electricity to hydrogen to methanol, on a mass-balance basis. Today it shows the planned chain and what "
           "each link still lacks. Any certification premium stays at zero until the evidence is verified.",
    "S06": "In Sydney, an illustrative bank account opens only what the producer has published.",
}


def tab_hold(page, log: Shotlog, name: str, text: str, seconds: float, narration: str = "") -> None:
    t = page.get_by_role("tab", name=name).first
    t.scroll_into_view_if_needed()
    glide(page, t)
    t.click()
    log.mark("click", f"tab {name}", narration)
    settle(page, 900)
    show(page, log, text, seconds, narration)


def scene_s01(scene: Scene) -> None:
    """S01: the investment question on the records: two projects, the hydrogen agreement, methanol uncontracted."""
    import seed_demo as S
    S._PW.update(S.credentials())
    log = scene.log
    ceo = scene.as_("producer_ceo", login_shown=False)
    ceo.get_by_text(W.PARENT_NAME).first.wait_for()
    log.pause(ceo, 3.0, "projects: the hydrogen plant and its methanol subproject, Kandla, pre-FID", NARR4["S01"])
    select_project(ceo, log, W.PARENT_NAME)
    gates(ceo, log)
    press(ceo, log, "Commitment terms")
    field = ceo.locator('[value*="Western India"]').first
    field.wait_for()
    field.scroll_into_view_if_needed()
    point_beside(ceo, field)
    log.pause(ceo, 3.5, "hydrogen offtake card: illustrative 15-year take-or-pay, declared", NARR4["S01"])
    sub = S.project_ids()[W.SUB_NAME]
    ceo.goto(f"{BASE}/finance/tea-results?project={sub}")
    ceo.get_by_test_id("tea-results").wait_for(timeout=30000)
    settle(ceo, 1200)
    park(ceo)
    show(ceo, log, "Uncontracted", 3.5, "methanol offtake open: uncontracted, no buyer recorded")


def scene_s03c(scene: Scene) -> None:
    """S03c: the TEA results screen, read by the producer's CFO (the EPC delegate reads no returns)."""
    log = scene.log
    cfo = scene.as_("producer_cfo", login_shown=False)
    select_project(cfo, log, W.PARENT_NAME)
    chain(cfo, log)
    open_results(cfo, log, NARR4["S03c"])
    log.pause(cfo, 3.5, "decision strip and the statement at the owner's 10 % rate", NARR4["S03c"])
    show(cfo, log, "Levelised cost build-up", 2.5, NARR4["S03c"])
    tab_hold(cfo, log, "Capital and funding", "Screening allowance, not a quotation", 3.0, NARR4["S03a"])
    tab_hold(cfo, log, "Operating cost and revenue", "System boundary", 3.5, NARR4["S03d"])
    tab_hold(cfo, log, "Cash flow and returns", "Net cash flow over the project life", 3.5, NARR4["S03c"])
    seg = cfo.get_by_role("button", name="Consolidated").first
    seg.scroll_into_view_if_needed()
    glide(cfo, seg)
    seg.click()
    log.mark("click", "segment Consolidated", NARR4["S03d"])
    settle(cfo, 1500)
    show(cfo, log, "no transfer price stated", 4.0, "consolidated: internal transfer eliminated; NPV at 10 %")


def scene_s05(scene: Scene) -> None:
    """S05: GreenMesh, read-only attribute chain (D4)."""
    log = scene.log
    ceo = scene.as_("producer_ceo", login_shown=False)
    select_project(ceo, log, W.PARENT_NAME)
    menu(ceo, log, "Commercial", "GreenMesh attribute chain", NARR4["S05"], section="Market data")
    ceo.get_by_test_id("attribute-chain").wait_for(timeout=30000)
    settle(ceo, 1200)
    park(ceo)
    log.pause(ceo, 3.0, "statement: before production nothing is recorded, certified or earned", NARR4["S05"])
    for test_id, hold, what in (("link-INPUT-electricity", 3.0, "solar electricity, on site, not recorded"),
                                ("link-PRODUCT-H2", 2.0, "hydrogen: no custody period or lot"),
                                ("link-INPUT-co2", 3.0, "CO2: not identified"),
                                ("link-PRODUCT-E_METHANOL", 3.0, "e-methanol: a token is not an attribute record")):
        el = ceo.get_by_test_id(test_id).first
        el.scroll_into_view_if_needed()
        point_beside(ceo, el)
        log.pause(ceo, hold, what, NARR4["S05"])
    show(ceo, log, "None earned", 3.5, "premium: 0 USD applied, pending")
    show(ceo, log, "FINDING CR-01", 3.0, "the certifier's CO2 finding, as recorded")


# name -> (scene function, seed checkpoint it is recorded from)
SCENES_V4 = {
    "S01_open": (scene_s01, "S4"),
    "S02_project": (scene_s1, "S1"),
    "S03ab_engineering": (scene_s2, "S2"),
    "S03c_economics": (scene_s03c, "S4"),
    "S04_review": (scene_s3, "S3"),
    "S05_greenmesh": (scene_s05, "S4"),
    "S06_bank": (scene_s4, "S4"),
    "S07_market": (scene_s5, "S5"),
    "S08_contracts": (scene_s6, "S6"),
    "S10_close": (scene_s7, "S7"),
}



SCENES = {"S1": scene_s1, "S2": scene_s2, "S3": scene_s3, "S4": scene_s4, "S5": scene_s5, "S6": scene_s6, "S7": scene_s7}


def record_scene(name: str) -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(slow_mo=SLOW_MO)
        scene = Scene(pw, browser, name)
        try:
            (SCENES_V4[name][0] if name in SCENES_V4 else SCENES[name])(scene)
        except Exception:
            for i, (key, _ctx, page) in enumerate(scene.contexts, 1):   # what each page showed when it stopped
                page.screenshot(path=str(scene.folder / f"FAILED_{i}_{key}.png"), full_page=True)
            raise
        finally:
            files = scene.close()
            browser.close()
        for f in files:
            print(f"{name}: {f}")
        print(f"{name}: {scene.log.rows[-1]['t']:.1f} s, {len(scene.log.rows)} shotlog events")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", nargs="?", const="v4", help="v4 (default): the 1600x1080 test; old: the 27 Nov pair")
    ap.add_argument("--scene")
    a = ap.parse_args()
    if a.test:
        test_clip_v4() if a.test == "v4" else test_clip()
        return 0
    if a.scene == "checkpoint":                # for record_all_v4.sh
        print(" ".join(f"{k}:{v[1]}" for k, v in SCENES_V4.items()))
        return 0
    if a.scene not in SCENES and a.scene not in SCENES_V4:
        sys.exit(f"scene {a.scene} is not scripted; v4: {', '.join(SCENES_V4)}")
    record_scene(a.scene)
    return 0


if __name__ == "__main__":
    sys.exit(main())
