import math
import os
import random
import sys
import time
import tkinter as tk
import wave
from array import array
from queue import Empty, SimpleQueue
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
is_wsl = sys.platform.startswith("linux") and (
    os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP")
)
if is_wsl:
    if not os.environ.get("PULSE_SERVER") and os.path.exists(
        "/mnt/wslg/PulseServer"
    ):
        os.environ["PULSE_SERVER"] = "unix:/mnt/wslg/PulseServer"
    os.environ.setdefault("SDL_AUDIODRIVER", "pulse")

from pygame import error as pygame_error, mixer

from .piano import PianoPressDebouncer

RATE = 22050
# Pads run left -> right on keys A S D F G; the kick lives on Space.
PADS = ("Hi-Hat", "Snare", "Tom", "Floor Tom", "Crash")
KICK = "Kick"
DRUMS = PADS + (KICK,)
SCALES = {
    "C Major": (0, 2, 4, 5, 7, 9, 11, 12),
    "C Minor": (0, 2, 3, 5, 7, 8, 10, 12),
}
NOTE_NAMES = ("C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A", "B♭", "B")

# Keyboard shortcuts (play without the mouse)
DRUM_KEYS = {"Hi-Hat": "a", "Snare": "s", "Tom": "d", "Floor Tom": "f", "Crash": "g", "Kick": "space"}
PIANO_KEYS = "awsedftgyhujk"  # C … C, one octave (13 semitones)
WHITE_SEMIS = (0, 2, 4, 5, 7, 9, 11, 12)
BLACK_AFTER = {1: 0, 3: 1, 6: 3, 8: 4, 10: 5}  # semitone -> white key it follows

# Virtual canvas size used to lay out the drum kit
V_W, V_H = 1000, 470

# ── Palette ────────────────────────────────────────────────────────────────
BG = "#0F1626"
STAGE = "#141D31"
PANEL = "#1A2540"
PAD = "#2B3A58"
TEXT = "#F3F6FB"
MUTED = "#8C9BB5"
DIM = "#5E6D88"
ACCENT = "#67E8BC"   # mint
PINK = "#FF9EC4"
LAV = "#B8A6FF"
PEACH = "#FFCF9E"
RED = "#FF6B8B"
INK = "#10221C"

WHITE_KEY = "#FBF8F2"
BLACK_KEY = "#1A2133"

# CAMERA: tuning for hand-tracked drumsticks
CAM_MARGIN_X, CAM_MARGIN_Y = 0.08, 0.10  # middle of the camera view maps to the stage,
                                         # so you don't have to reach the frame edges
STRIKE_SPEED = 1.0       # min downward speed (camera heights/sec) to count as a hit for drums
REARM_SPEED = -0.2       # moving up faster than this re-arms a drum after a hit
STRIKE_COOLDOWN = 0.10   # seconds before the same drum can be hit again by camera
STICK_COLORS = (PEACH, LAV, ACCENT, PINK)


def note_name(midi_note):
    return f"{NOTE_NAMES[midi_note % 12]}{midi_note // 12 - 1}"


def fmt_time(seconds):
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"


# ── Audio (unchanged) ──────────────────────────────────────────────────────
def make_sound(sound_id):
    """Create a drum sample or keyboard note from its sound ID."""
    duration = {
        "Kick": 0.24,
        "Snare": 0.19,
        "Hi-Hat": 0.09,
        "Tom": 0.32,
        "Floor Tom": 0.42,
        "Crash": 0.90,
    }.get(sound_id, 0.40)
    count = round(duration * RATE)
    samples = array("h")
    last_noise = 0.0

    for i in range(count):
        t = i / RATE

        if isinstance(sound_id, int):
            frequency = 440 * 2 ** ((sound_id - 69) / 12)
            phase = math.tau * frequency * t
            signal = (math.sin(phase) + 0.22 * math.sin(2 * phase))
            signal *= 0.65 * math.exp(-8 * t)
        elif sound_id == "Kick":
            phase = math.tau * (68 * t + 2.2 * (1 - math.exp(-50 * t)))
            body = math.sin(phase) * math.exp(-15 * t)
            attack = math.sin(math.tau * 370 * t) * math.exp(-60 * t)
            signal = 0.70 * body + 0.26 * attack
        elif sound_id in ("Tom", "Floor Tom"):
            pitch, decay = (170, 9) if sound_id == "Tom" else (108, 7)
            phase = math.tau * (pitch * t + 0.02 * pitch * (1 - math.exp(-25 * t)))
            body = math.sin(phase) * math.exp(-decay * t)
            click = random.uniform(-1, 1) * math.exp(-140 * t)
            signal = 0.78 * body + 0.16 * click
        else:
            noise = random.uniform(-1, 1)
            bright_noise = (noise - last_noise) / 2
            last_noise = noise

            if sound_id == "Snare":
                body = math.sin(math.tau * 185 * t) * math.exp(-40 * t)
                signal = 0.60 * noise * math.exp(-22 * t) + 0.26 * body
            elif sound_id == "Hi-Hat":
                signal = 0.55 * bright_noise * math.exp(-60 * t)
            else:  # Crash: bright splash that rings out
                signal = 0.50 * bright_noise * (1 + 1.4 * math.exp(-25 * t)) * math.exp(-3.6 * t)

        fade = min(i / 30, (count - 1 - i) / 70, 1)
        samples.append(round(26000 * max(-1.0, min(1.0, signal)) * fade))

    return mixer.Sound(buffer=samples.tobytes())


def make_sustain_sound(midi_note):
    """Create a seamless loop tone used while a camera finger holds a key."""
    frequency = 440 * 2 ** ((midi_note - 69) / 12)
    cycle_samples = max(8, round(RATE / frequency))
    samples = array("h")
    harmonics = (1.0, 0.42, 0.22, 0.12, 0.07, 0.04)

    for index in range(cycle_samples * 16):
        phase = math.tau * (index % cycle_samples) / cycle_samples
        signal = sum(
            amplitude * math.sin(phase * harmonic)
            for harmonic, amplitude in enumerate(harmonics, start=1)
        )
        samples.append(round(7000 * signal))

    return mixer.Sound(buffer=samples.tobytes())


def render_take(take, sounds):
    """Mix timed events into mono 16-bit audio for replay and WAV export."""
    clips = [
        (round(offset * RATE), array("h", sounds[sound_id].get_raw()))
        for offset, sound_id in take
    ]
    length = max(start + len(clip) for start, clip in clips)
    mixed = array("i", [0]) * length

    for start, clip in clips:
        for index, sample in enumerate(clip, start):
            mixed[index] += sample

    peak = max(abs(sample) for sample in mixed)
    scale = 32767 / max(32767, peak)
    return array("h", (round(sample * scale) for sample in mixed)).tobytes()


# ── Drawing helpers ────────────────────────────────────────────────────────
def mix(a, b, t):
    """Blend hex colour a towards b by t (0..1)."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))


def round_rect(c, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return c.create_polygon(pts, smooth=True, **kw)


def keycap(c, cx, cy, size, letter, fill, fg, fsize, width=None):
    """A little 3-D keyboard keycap. Returns (edge, face, letter) item ids."""
    hw, hh = (width or size) / 2, size / 2
    edge = round_rect(c, cx - hw, cy - hh + 2, cx + hw, cy + hh + 2,
                      size * 0.28, fill=mix(fill, "#000000", .30), outline="")
    face = round_rect(c, cx - hw, cy - hh, cx + hw, cy + hh,
                      size * 0.28, fill=fill, outline="")
    text = c.create_text(cx, cy, text=letter, fill=fg, font=("Segoe UI", fsize, "bold"))
    return edge, face, text


def draw_logo(c, cx, cy, size):
    """VisioBeat mark: an eye (vision) whose pupil is a sound-wave (beat)."""
    r = size / 2
    round_rect(c, cx - r, cy - r, cx + r, cy + r, size * 0.32, fill=ACCENT, outline="")
    ew, eh = size * 0.40, size * 0.25
    c.create_oval(cx - ew, cy - eh, cx + ew, cy + eh, fill=INK, outline="")

    step = size * 0.11
    heights = (0.35, 0.75, 1.0, 0.6, 0.4)
    colors = (PINK, ACCENT, LAV, ACCENT, PINK)
    for k, (hgt, col) in enumerate(zip(heights, colors)):
        x = cx + (k - 2) * step
        hh = eh * 0.78 * hgt
        c.create_line(
            x, cy - hh, x, cy + hh, fill=col,
            width=max(2, size * 0.06), capstyle="round",
        )

    sx, sy, a = cx + r * 0.58, cy - r * 0.58, size * 0.10
    c.create_polygon(
        sx, sy - a, sx + a * .25, sy - a * .25, sx + a, sy, sx + a * .25, sy + a * .25,
        sx, sy + a, sx - a * .25, sy + a * .25, sx - a, sy, sx - a * .25, sy - a * .25,
        fill="#FFFFFF", outline="",
    )


# ── Icons: fn(canvas, cx, cy, size, color, bg) ─────────────────────────────
def icon_drum(c, cx, cy, s, color, bg):
    r = s * 0.5
    c.create_oval(cx - r, cy + s * 0.2, cx + r, cy + s * 0.52, fill=color, outline="")
    c.create_rectangle(cx - r, cy - s * 0.02, cx + r, cy + s * 0.36, fill=color, outline="")
    c.create_oval(cx - r, cy - s * 0.22, cx + r, cy + s * 0.16, fill=color, outline=bg, width=2)


def icon_piano(c, cx, cy, s, color, bg):
    r, t, b = s * 0.52, cy - s * 0.42, cy + s * 0.42
    round_rect(c, cx - r, t, cx + r, b, 3, fill=color, outline="")
    c.create_line(cx, t, cx, b, fill=bg, width=1.5)
    for dx in (-r / 2, r / 2):
        c.create_rectangle(cx + dx - s * 0.1, t, cx + dx + s * 0.1, t + s * 0.5, fill=bg, outline="")


def icon_record(c, cx, cy, s, color, bg):
    r = s * 0.36
    c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="")


def icon_stop(c, cx, cy, s, color, bg):
    r = s * 0.32
    round_rect(c, cx - r, cy - r, cx + r, cy + r, 3, fill=color, outline="")


def icon_play(c, cx, cy, s, color, bg):
    c.create_polygon(
        cx - s * 0.28, cy - s * 0.4, cx - s * 0.28, cy + s * 0.4, cx + s * 0.42, cy,
        fill=color, outline=color, width=2, joinstyle="round",
    )


def icon_save(c, cx, cy, s, color, bg):
    c.create_line(cx, cy - s * 0.42, cx, cy + s * 0.12, fill=color, width=2, capstyle="round")
    c.create_polygon(
        cx - s * 0.24, cy - s * 0.1, cx + s * 0.24, cy - s * 0.1, cx, cy + s * 0.2,
        fill=color, outline=color, width=1,
    )
    c.create_line(
        cx - s * 0.4, cy + s * 0.12, cx - s * 0.4, cy + s * 0.42,
        cx + s * 0.4, cy + s * 0.42, cx + s * 0.4, cy + s * 0.12,
        fill=color, width=2, joinstyle="round", capstyle="round",
    )


def icon_mouse(c, cx, cy, s, color, bg):
    round_rect(c, cx - s * 0.3, cy - s * 0.44, cx + s * 0.3, cy + s * 0.44, s * 0.3,
               fill="", outline=color, width=1.8)
    c.create_line(cx, cy - s * 0.44, cx, cy - s * 0.04, fill=color, width=1.6)
    c.create_line(cx - s * 0.3, cy - s * 0.04, cx + s * 0.3, cy - s * 0.04, fill=color, width=1.6)


def icon_keyboard(c, cx, cy, s, color, bg):
    round_rect(c, cx - s * 0.52, cy - s * 0.32, cx + s * 0.52, cy + s * 0.32, 3,
               fill="", outline=color, width=1.8)
    for dx in (-0.3, -0.1, 0.1, 0.3):
        c.create_rectangle(cx + dx * s - 1, cy - s * 0.14 - 1, cx + dx * s + 1, cy - s * 0.14 + 1,
                           fill=color, outline="")
    c.create_line(cx - s * 0.26, cy + s * 0.14, cx + s * 0.26, cy + s * 0.14,
                  fill=color, width=2, capstyle="round")


def icon_camera(c, cx, cy, s, color, bg):
    c.create_rectangle(cx - s * 0.2, cy - s * 0.4, cx + s * 0.2, cy - s * 0.2, fill=color, outline="")
    round_rect(c, cx - s * 0.52, cy - s * 0.28, cx + s * 0.52, cy + s * 0.38, 4, fill=color, outline="")
    c.create_oval(cx - s * 0.22, cy - s * 0.12, cx + s * 0.22, cy + s * 0.32, fill=bg, outline="")
    c.create_oval(cx - s * 0.1, cy, cx + s * 0.1, cy + s * 0.2, fill=color, outline="")


# ── Widgets ────────────────────────────────────────────────────────────────
class PillButton(tk.Canvas):
    """Rounded button with an icon, hover glow and a disabled state."""

    def __init__(self, parent, text, icon, command, fill=PAD, fg=TEXT,
                 icon_color=None, min_width=0, height=42):
        self.pill_font = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.bw = max(min_width, self.pill_font.measure(text) + 64)
        self.bh = height
        self.parent_bg = parent.cget("bg")
        super().__init__(
            parent, width=self.bw, height=self.bh, bg=self.parent_bg,
            highlightthickness=0, bd=0,
        )
        self.label_text, self.icon_fn, self.on_click = text, icon, command
        self.base_fill, self.text_fg, self.icon_color = fill, fg, icon_color
        self.enabled, self.hovering = True, False
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<Button-1>", self._click)
        self.render()

    def _hover(self, state):
        self.hovering = state
        self.render()

    def _click(self, event):
        if self.enabled:
            self.on_click()

    def set(self, text=None, icon=None, fill=None, fg=None,
            icon_color=None, enabled=None):
        if text is not None:
            self.label_text = text
        if icon is not None:
            self.icon_fn = icon
        if fill is not None:
            self.base_fill = fill
        if fg is not None:
            self.text_fg = fg
        if icon_color is not None:
            self.icon_color = icon_color
        if enabled is not None:
            self.enabled = enabled
        self.render()

    def render(self):
        self.delete("all")
        fill, fg = self.base_fill, self.text_fg
        if not self.enabled:
            fill, fg = mix(fill, self.parent_bg, .6), mix(fg, self.parent_bg, .6)
        elif self.hovering:
            fill = mix(fill, "#FFFFFF", .10)
        self.configure(cursor="hand2" if self.enabled else "arrow")

        round_rect(self, 1, 1, self.bw - 1, self.bh - 1, self.bh / 2, fill=fill, outline="")
        icon_w, gap = 16, 8
        tw = self.pill_font.measure(self.label_text)
        x = (self.bw - (icon_w + gap + tw)) / 2
        color = self.icon_color if (self.icon_color and self.enabled) else fg
        self.icon_fn(self, x + icon_w / 2, self.bh / 2, 15, color, fill)
        self.create_text(
            x + icon_w + gap, self.bh / 2, text=self.label_text,
            anchor="w", fill=fg, font=self.pill_font,
        )


class StatusChip(tk.Canvas):
    """'Last played · Kick [A]' pill that doubles as the replay read-out."""

    def __init__(self, parent, width=360, height=36):
        super().__init__(parent, width=width, height=height, bg=parent.cget("bg"),
                         highlightthickness=0, bd=0)
        self.cw, self.chh = width, height
        self.f_small = tkfont.Font(family="Segoe UI", size=10)
        self.f_bold = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.f_cap = tkfont.Font(family="Segoe UI", size=9, weight="bold")

    def show(self, prefix, name=None, key=None, color=MUTED):
        self.delete("all")
        mid = self.chh / 2
        round_rect(self, 1, 1, self.cw - 1, self.chh - 1, mid, fill=PANEL, outline="")
        x = 16
        self.create_oval(x, mid - 4, x + 8, mid + 4, fill=color, outline="")
        x += 20
        self.create_text(x, mid, text=prefix, anchor="w", fill=MUTED, font=self.f_small)
        x += self.f_small.measure(prefix) + 10
        if name:
            self.create_text(x, mid, text=name, anchor="w", fill=TEXT, font=self.f_bold)
            x += self.f_bold.measure(name) + 12
        if key:
            kw = max(22, self.f_cap.measure(key) + 14)
            keycap(self, x + kw / 2, mid - 1, 22, key, PAD, TEXT, 9, width=kw)


class ProgressBar(tk.Canvas):
    def __init__(self, parent, width=170, height=8):
        super().__init__(parent, width=width, height=height, bg=parent.cget("bg"),
                         highlightthickness=0, bd=0)
        self.pw, self.ph = width, height
        self.set(0)

    def set(self, fraction):
        self.delete("all")
        round_rect(self, 0, 0, self.pw, self.ph, self.ph / 2, fill=PANEL, outline="")
        filled = self.pw * max(0.0, min(1.0, fraction))
        if filled >= self.ph:
            round_rect(self, 0, 0, filled, self.ph, self.ph / 2, fill=ACCENT, outline="")


def make_input_badge(parent, camera_on=False):
    """Header read-out of the ways to play: mouse, keys, and (soon) camera."""
    f = tkfont.Font(family="Segoe UI", size=10, weight="bold")
    f_soon = tkfont.Font(family="Segoe UI", size=7, weight="bold")
    items = (("Mouse", icon_mouse, True), ("Keys", icon_keyboard, True), ("Camera", icon_camera, camera_on))
    pad, gap, h = 16, 20, 38
    soon_w = f_soon.measure("SOON") + 12

    widths = [24 + f.measure(t) + (soon_w + 8 if not on else 0) for t, _, on in items]
    total = pad * 2 + sum(widths) + gap * (len(items) - 1)

    c = tk.Canvas(parent, width=total, height=h, bg=parent.cget("bg"), highlightthickness=0)
    round_rect(c, 1, 1, total - 1, h - 1, h / 2, fill=PANEL, outline="")
    x = pad
    for index, ((text, icon, on), width) in enumerate(zip(items, widths)):
        icon(c, x + 8, h / 2, 15, ACCENT if on else DIM, PANEL)
        c.create_text(x + 24, h / 2, text=text, anchor="w", fill=TEXT if on else DIM, font=f)
        if not on:
            px = x + 24 + f.measure(text) + 8
            round_rect(c, px, h / 2 - 8, px + soon_w, h / 2 + 8, 8, fill=LAV, outline="")
            c.create_text(px + soon_w / 2, h / 2, text="SOON", fill=INK, font=f_soon)
        x += width
        if index < len(items) - 1:
            c.create_line(x + gap / 2, h / 2 - 8, x + gap / 2, h / 2 + 8, fill=PAD)
            x += gap
    return c


# ── Stage drawing ──────────────────────────────────────────────────────────
def draw_stage_bg(c, w, h):
    round_rect(c, 2, 2, w - 2, h - 2, 26, fill=STAGE, outline=PANEL, width=2)
    for x in range(34, w - 24, 26):
        for y in range(34, h - 24, 26):
            c.create_oval(x - 1, y - 1, x + 1, y + 1, fill="#1F2B45", outline="")


def draw_piano(c, w, h, base, steps, add_target, add_hit):
    """One octave, C to C. Each key shows its note, its computer-keyboard key,
    and a dot when the note belongs to the chosen scale."""
    m = 30
    ww = (w - 2 * m) / 8
    bar_h = 40
    kh = min(h - 2 * m - bar_h, ww * 4.6)
    top = m + max(0, ((h - 2 * m) - (bar_h + kh)) / 2)
    keys_top = top + bar_h
    yb = keys_top + kh
    in_scale = {base + s for s in steps}
    fs = max(9, min(13, round(ww * 0.11)))
    cap = max(20, min(28, ww * 0.22))
    cap_fs = max(8, round(cap * 0.42))

    # piano body
    round_rect(c, m - 10, top - 8, w - m + 10, yb + 12, 20, fill="#0A101C", outline="")

    white_tests = []
    for i, semi in enumerate(WHITE_SEMIS):
        note = base + semi
        x1, x2 = m + i * ww, m + (i + 1) * ww
        cx = (x1 + x2) / 2
        key = round_rect(
            c, x1 + 1.5, keys_top - 14, x2 - 1.5, yb, 10,
            fill=WHITE_KEY, outline="#CBC4B8",
        )
        add_target(note, key, WHITE_KEY, ACCENT)
        for k, (col, hit) in enumerate((("#CFC8BC", "#3FC9A0"), ("#E2DCD1", "#52D9B0"), ("#F0EBE2", "#60E2B8"))):
            ln = c.create_line(x1 + 4, keys_top + 2 + k * 2, x2 - 4, keys_top + 2 + k * 2, fill=col)
            add_target(note, ln, col, hit)

        cap_cy = yb - 20 - cap / 2
        name_cy = cap_cy - cap / 2 - 16
        dot_cy = name_cy - 20
        if note in in_scale:
            c.create_oval(cx - 4, dot_cy - 4, cx + 4, dot_cy + 4, fill="#2BBF95", outline="")
        c.create_text(cx, name_cy, text=note_name(note), fill="#6B7488", font=("Segoe UI", fs, "bold"))
        edge, face, letter = keycap(c, cx, cap_cy, cap, PIANO_KEYS[semi].upper(), "#EFE9DE", "#6B7488", cap_fs)
        add_target(note, edge, mix("#EFE9DE", "#000000", .30), "#2FB58E")
        add_target(note, face, "#EFE9DE", "#FFFFFF")
        add_target(note, letter, "#6B7488", INK)
        white_tests.append((note, lambda x, y, a=x1, b=x2: a <= x <= b and keys_top <= y <= yb))

    # fallboard: felt strip, brand, scale legend
    cy = top + bar_h / 2 - 4
    round_rect(c, m - 6, top - 2, w - m + 6, keys_top - 6, 12, fill="#0D1424", outline="")
    c.create_rectangle(m - 6, keys_top - 14, w - m + 6, keys_top - 4, fill="#0D1424", outline="")
    c.create_rectangle(m - 6, keys_top - 4, w - m + 6, keys_top - 1, fill="#E5557A", outline="")
    draw_logo(c, m + 22, cy, 24)
    c.create_text(m + 42, cy, text="V I S I O B E A T", anchor="w",
                  fill=MUTED, font=("Segoe UI", 9, "bold"))
    legend_font = tkfont.Font(family="Segoe UI", size=9)
    lx = w - m - 14
    c.create_text(lx, cy, text="in scale", anchor="e", fill=MUTED, font=legend_font)
    dx = lx - legend_font.measure("in scale") - 12
    c.create_oval(dx - 4, cy - 4, dx + 4, cy + 4, fill=ACCENT, outline="")

    # black keys (hit-tested before the whites)
    bw, bh = ww * 0.58, kh * 0.62
    bcap = cap * 0.85
    for semi, after in BLACK_AFTER.items():
        note = base + semi
        cx = m + (after + 1) * ww
        x1, x2 = cx - bw / 2, cx + bw / 2
        body = round_rect(c, x1, keys_top - 8, x2, keys_top + bh, 7, fill=BLACK_KEY, outline="#05080F")
        gloss = round_rect(c, x1 + 4, keys_top + 2, x2 - 4, keys_top + bh - 18, 4, fill="#27314A", outline="")
        add_target(note, body, BLACK_KEY, "#1FA882")
        add_target(note, gloss, "#27314A", "#3FD0A3")

        yb_b = keys_top + bh
        cap_cy = yb_b - 14 - bcap / 2
        name_cy = cap_cy - bcap / 2 - 14
        dot_cy = name_cy - 16
        if note in in_scale:
            c.create_oval(cx - 3.5, dot_cy - 3.5, cx + 3.5, dot_cy + 3.5, fill=ACCENT, outline="")
        name = c.create_text(cx, name_cy, text=note_name(note), fill="#9AA8C2",
                             font=("Segoe UI", max(8, fs - 1), "bold"))
        add_target(note, name, "#9AA8C2", INK)
        edge, face, letter = keycap(c, cx, cap_cy, bcap, PIANO_KEYS[semi].upper(), "#2A3552", "#C9D3E6", cap_fs)
        add_target(note, edge, mix("#2A3552", "#000000", .30), "#168F6E")
        add_target(note, face, "#2A3552", "#7CF0CC")
        add_target(note, letter, "#C9D3E6", INK)
        add_hit(note, lambda x, y, a=x1, b=x2, yy=keys_top + bh: a <= x <= b and keys_top <= y <= yy)

    for note, test in white_tests:
        add_hit(note, test)


def draw_drums(c, w, h, add_target, add_hit):
    """The kit, left to right: hi-hat, snare, tom, floor tom, crash (keys A S D F G),
    with the kick in the middle (Space). Mirrors the camera version's layout."""
    s = min(w / V_W, h / V_H)
    ox, oy = (w - V_W * s) / 2, (h - V_H * s) / 2
    lw = max(2, round(4 * s))
    stand_col = "#3A4A68"
    ground = 404

    def X(x): return ox + x * s
    def Y(y): return oy + y * s

    def oval(cx, cy, rx, ry, **kw):
        return c.create_oval(X(cx - rx), Y(cy - ry), X(cx + rx), Y(cy + ry), **kw)

    def line(x1, y1, x2, y2, **kw):
        return c.create_line(X(x1), Y(y1), X(x2), Y(y2), capstyle="round", **kw)

    def rrect(x1, y1, x2, y2, r, **kw):
        return round_rect(c, X(x1), Y(y1), X(x2), Y(y2), r * s, **kw)

    def in_ellipse(x, y, cx, cy, rx, ry):
        return ((x - X(cx)) / (rx * s)) ** 2 + ((y - Y(cy)) / (ry * s)) ** 2 <= 1

    def sparkle(cx, cy, r, color):
        a, b = r, r * 0.25
        pts = [(0, -a), (b, -b), (a, 0), (b, b), (0, a), (-b, b), (-a, 0), (-b, -b)]
        c.create_polygon([v for px, py in pts for v in (X(cx + px), Y(cy + py))],
                         fill=color, outline="")

    chip_font = tkfont.Font(family="Segoe UI", size=max(9, round(10.5 * s)), weight="bold")
    cap_size = max(8, round(9 * s))
    cap_font = tkfont.Font(family="Segoe UI", size=cap_size, weight="bold")

    def chip(cx, cy, sound_id):
        """Name tag next to each drum: [A] Hi-Hat."""
        key = DRUM_KEYS[sound_id].upper()
        hgt, cap_h = 34 * s, 22 * s
        cap_w = max(cap_h, cap_font.measure(key) + 14 * s)
        pad_l = (hgt - cap_h) / 2
        wd = pad_l + cap_w + 9 * s + chip_font.measure(sound_id) + 18 * s
        x1, mid = X(cx) - wd / 2, Y(cy)
        round_rect(c, x1, mid - hgt / 2, x1 + wd, mid + hgt / 2, hgt / 2,
                   fill="#1B2744", outline="#2B3A58")
        edge, face, letter = keycap(c, x1 + pad_l + cap_w / 2, mid - 1, cap_h, key,
                                    PAD, TEXT, cap_size, width=cap_w)
        add_target(sound_id, face, PAD, ACCENT)
        add_target(sound_id, letter, TEXT, INK)
        c.create_text(x1 + pad_l + cap_w + 9 * s, mid, text=sound_id, anchor="w",
                      fill=TEXT, font=chip_font)

    def cymbal(cx, cy, rx, ry, gap, sound_id):
        line(cx, cy, cx, ground - 14, fill=stand_col, width=lw)
        line(cx, ground - 14, cx - 46, ground, fill=stand_col, width=lw)
        line(cx, ground - 14, cx + 46, ground, fill=stand_col, width=lw)
        lower = oval(cx, cy + gap / 2, rx, ry, fill="#D9A05A", outline="#A9763A", width=2)
        upper = oval(cx, cy - gap / 2, rx, ry, fill=PEACH, outline="#D9A05A", width=2)
        oval(cx, cy - gap / 2, rx * 0.62, ry * 0.62, fill="", outline="#F0B573")
        bell = oval(cx, cy - gap / 2, rx * 0.2, ry * 0.4, fill="#FFE4C2", outline="#D9A05A")
        add_target(sound_id, lower, "#D9A05A", "#F2B96D")
        add_target(sound_id, upper, PEACH, "#FFF4D6")
        add_target(sound_id, bell, "#FFE4C2", "#FFFFFF")
        reach = ry + gap / 2 + 8
        add_hit(sound_id, lambda x, y, cx=cx, cy=cy, rx=rx, reach=reach: in_ellipse(x, y, cx, cy, rx, reach))

    def shell_drum(cx, cy, rx, ry, drop, hoop, hoop_edge, hoop_hit, sound_id):
        """Snare / tom / floor tom: silver shell, coloured hoop, cream head."""
        oval(cx, cy + drop, rx, ry, fill="#8D9AB3", outline="#5D6B86", width=2)
        c.create_rectangle(X(cx - rx), Y(cy), X(cx + rx), Y(cy + drop), fill="#B7C3D8", outline="")
        line(cx - rx, cy, cx - rx, cy + drop, fill="#5D6B86", width=2)
        line(cx + rx, cy, cx + rx, cy + drop, fill="#5D6B86", width=2)
        c.create_rectangle(X(cx - rx * 0.72), Y(cy + 10), X(cx - rx * 0.6), Y(cy + drop - 6),
                           fill="#D5DEED", outline="")
        for k in range(5):
            lx = (-0.68 + 1.36 * k / 4) * rx
            rrect(cx + lx - 4, cy + drop * 0.3, cx + lx + 4, cy + drop - 12, 3, fill="#7C89A3", outline="")
        rim = oval(cx, cy, rx, ry, fill=hoop, outline=hoop_edge, width=2)
        head = oval(cx, cy, rx - 9, ry - 6, fill="#F6F1EA", outline="#D8D0C4", width=2)
        oval(cx, cy, rx * 0.55, ry * 0.5, fill="", outline="#E4DCCF")
        add_target(sound_id, rim, hoop, hoop_hit)
        add_target(sound_id, head, "#F6F1EA", ACCENT)
        add_hit(sound_id, lambda x, y, cx=cx, cy=cy, rx=rx, ry=ry, drop=drop:
                in_ellipse(x, y, cx, cy, rx, ry)
                or in_ellipse(x, y, cx, cy + drop, rx, ry)
                or (X(cx - rx) <= x <= X(cx + rx) and Y(cy) <= y <= Y(cy + drop)))

    # floor shadow
    oval(500, 410, 460, 13, fill="#101829", outline="")

    # ── kick (drawn first so the tom can sit on top of it) ──
    kx, ky, R = 500, 310, 94
    line(kx - 62, ky + 70, kx - R - 10, ground, fill=stand_col, width=lw)
    line(kx + 62, ky + 70, kx + R + 10, ground, fill=stand_col, width=lw)
    rim = oval(kx, ky, R, R, fill=LAV, outline="#8D78E6", width=3)
    for k in range(8):
        a = k * math.pi / 4 + math.pi / 8
        oval(kx + (R - 8) * math.cos(a), ky + (R - 8) * math.sin(a), 4.5, 4.5, fill="#EFEAFF", outline="")
    kick_head = oval(kx, ky, R - 17, R - 17, fill="#1E2842", outline="#33426A", width=2)
    oval(kx, ky, R * 0.6, R * 0.6, fill="", outline="#2E3C61", width=2)
    draw_logo(c, X(kx), Y(ky), 66 * s)
    add_target("Kick", rim, LAV, "#D9CFFF")
    add_target("Kick", kick_head, "#1E2842", "#5B4BD1")

    # ── hi-hat (far left) and crash (far right) ──
    cymbal(105, 165, 84, 21, 12, "Hi-Hat")
    cymbal(895, 120, 90, 22, 8, "Crash")
    for dx, dy, r, col in ((98, -26, 9, PEACH), (118, -6, 6, "#FFE4C2"), (-4, -34, 5, "#FFE4C2")):
        sparkle(895 + dx, 120 + dy, r, mix(col, STAGE, .15))

    # ── snare (front left) ──
    snx, sny = 300, 285
    line(snx, sny + 54, snx - 58, ground, fill=stand_col, width=lw)
    line(snx, sny + 54, snx + 58, ground, fill=stand_col, width=lw)
    shell_drum(snx, sny, 96, 28, 54, PINK, "#D9739F", "#FFC2DA", "Snare")

    # ── floor tom (front right, on legs) ──
    fx, fy = 700, 270
    for dx in (-74, 0, 74):
        line(fx + dx, fy + 70, fx + dx * 1.2, ground, fill=stand_col, width=lw + 1)
    shell_drum(fx, fy, 100, 29, 76, "#FF9F8A", "#E27560", "#FFC9BB", "Floor Tom")

    # ── rack tom (centre, mounted above the kick) ──
    tx, ty = 500, 150
    line(tx, ty + 52, tx, ky - R + 10, fill=stand_col, width=lw + 2)
    shell_drum(tx, ty, 74, 22, 52, "#8EC5FF", "#5FA2E6", "#C4E0FF", "Tom")

    # the kick is tested last: the tom sits on top of it
    add_hit("Kick", lambda x, y, kx=kx, ky=ky, R=R: in_ellipse(x, y, kx, ky, R, R))

    # name tags: under each drum, the tom's sits above it (the kick is below)
    chip(105, 446, "Hi-Hat")
    chip(300, 446, "Snare")
    chip(500, 446, "Kick")
    chip(700, 446, "Floor Tom")
    chip(895, 446, "Crash")
    chip(500, 98, "Tom")


def main(start_detector=None):
    root = tk.Tk()
    root.title("VisioBeat")
    root.geometry("980x680")
    root.minsize(820, 600)
    root.configure(bg=BG)

    try:
        mixer.init(
            frequency=RATE, size=-16, channels=1, buffer=512, allowedchanges=0
        )
    except pygame_error as error:
        messagebox.showerror("Audio unavailable", str(error), parent=root)
        root.destroy()
        return

    mixer.set_num_channels(32)
    mixer.set_reserved(10)

    # themed dropdowns
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        "Beat.TCombobox", fieldbackground=PAD, background=PAD, foreground=TEXT,
        arrowcolor=ACCENT, bordercolor=PAD, lightcolor=PAD, darkcolor=PAD,
        selectbackground=PAD, selectforeground=TEXT, padding=4,
    )
    style.map(
        "Beat.TCombobox",
        fieldbackground=[("readonly", PAD)], foreground=[("readonly", TEXT)],
        selectbackground=[("readonly", PAD)], selectforeground=[("readonly", TEXT)],
    )
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", INK)

    sounds = {label: make_sound(label) for label in DRUMS}
    sounds.update({note: make_sound(note) for note in range(48, 85)})
    sustain_sounds = {note: make_sustain_sound(note) for note in range(48, 85)}

    instrument = tk.StringVar(value="Drums")
    scale = tk.StringVar(value="C Major")
    octave = tk.StringVar(value="4")
    take_status = tk.StringVar(value="Ready to record")
    take = []
    recording_started = None
    replay_sound = None
    replay_t0 = 0.0
    replay_len = 1.0
    record_job = None
    tick_job = None
    replay_jobs = []
    targets_by_sound = {}
    hit_tests = []
    flash_jobs = {}
    keys_down = set()
    tabs = {}
    active_piano_fingers = {}
    held_piano_notes = set()
    piano_press_debouncer = PianoPressDebouncer()
    piano_off_key_since = {}

    def label(parent, text="", size=11, color=TEXT, bold=False):
        return tk.Label(
            parent, text=text, bg=parent.cget("bg"), fg=color,
            font=("Segoe UI", size, "bold" if bold else "normal"),
        )

    # ── header ──
    header = tk.Frame(root, bg=BG)
    header.pack(fill="x", padx=28, pady=(22, 14))
    logo = tk.Canvas(header, width=48, height=48, bg=BG, highlightthickness=0)
    draw_logo(logo, 24, 24, 44)
    logo.pack(side="left")

    wordmark_font = tkfont.Font(family="Segoe UI", size=24, weight="bold")
    wordmark = tk.Canvas(header, width=wordmark_font.measure("VisioBeat") + 8, height=54,
                         bg=BG, highlightthickness=0)
    wordmark.create_text(2, 20, text="Visio", anchor="w", fill=TEXT, font=wordmark_font)
    wordmark.create_text(2 + wordmark_font.measure("Visio"), 20, text="Beat", anchor="w",
                         fill=ACCENT, font=wordmark_font)
    wordmark.create_text(4, 45, text="tap · play · record", anchor="w", fill=MUTED,
                         font=("Segoe UI", 9))
    wordmark.pack(side="left", padx=(12, 0))
    make_input_badge(header, start_detector is not None).pack(side="right")

    # ── bottom rows first so they never get squeezed out ──
    transport = tk.Frame(root, bg=BG)
    transport.pack(side="bottom", fill="x", padx=28, pady=(0, 22))
    status_row = tk.Frame(root, bg=BG)
    status_row.pack(side="bottom", fill="x", padx=28, pady=(0, 12))

    # ── tab row ──
    tab_row = tk.Frame(root, bg=BG)
    tab_row.pack(fill="x", padx=28)

    settings = tk.Frame(tab_row, bg=BG)
    label(settings, "Scale", color=MUTED).pack(side="left", padx=(0, 6))
    scale_menu = ttk.Combobox(
        settings, textvariable=scale, values=tuple(SCALES), state="readonly",
        width=9, style="Beat.TCombobox",
    )
    scale_menu.pack(side="left")
    label(settings, "Octave", color=MUTED).pack(side="left", padx=(14, 6))
    octave_menu = ttk.Combobox(
        settings, textvariable=octave, values=("3", "4", "5"), state="readonly",
        width=3, style="Beat.TCombobox",
    )
    octave_menu.pack(side="left")

    # ── stage ──
    stage = tk.Canvas(root, bg=BG, highlightthickness=0)
    stage.pack(fill="both", expand=True, padx=28, pady=(14, 8))

    status_chip = StatusChip(status_row)
    status_chip.pack(side="left")

    def add_target(sound_id, item, normal, hit):
        targets_by_sound.setdefault(sound_id, []).append((item, normal, hit))

    def add_hit(sound_id, test):
        hit_tests.append((sound_id, test))

    def apply_held_key_colors():
        for sound_id in held_piano_notes:
            for item, _, hit in targets_by_sound.get(sound_id, ()):
                stage.itemconfigure(item, fill=hit)

    def key_label(sound_id):
        """The computer-keyboard key that plays this sound right now."""
        if isinstance(sound_id, str):
            return DRUM_KEYS[sound_id].upper()
        index = sound_id - 12 * (int(octave.get()) + 1)
        return PIANO_KEYS[index].upper() if 0 <= index < len(PIANO_KEYS) else None

    def restore_color(sound_id):
        flash_jobs.pop(sound_id, None)
        for item, normal, hit in targets_by_sound.get(sound_id, ()):
            stage.itemconfigure(
                item,
                fill=hit if sound_id in held_piano_notes else normal,
            )

    def show_hit(sound_id, duration=150, replaying=False):
        name = note_name(sound_id) if isinstance(sound_id, int) else sound_id
        key = key_label(sound_id)
        if replaying:
            status_chip.show("Replaying", name, key, PEACH)
        elif recording_started is not None:
            status_chip.show("Recording", name, key, RED)
        else:
            status_chip.show("Last played", name, key, ACCENT)

        targets = targets_by_sound.get(sound_id)
        if not targets:
            return
        if sound_id in flash_jobs:
            root.after_cancel(flash_jobs[sound_id])

        for item, _, hit in targets:
            stage.itemconfigure(item, fill=hit)
        flash_jobs[sound_id] = root.after(duration, restore_color, sound_id)

    def play_sound(sound_id):
        # Future gesture detections can call this on the Tkinter thread.
        if replay_sound is not None:
            return
        if sounds[sound_id].play() is None:
            return
        if recording_started is not None:
            take.append((time.perf_counter() - recording_started, sound_id))
        show_hit(sound_id)

    def release_piano_finger(finger_id):
        piano_press_debouncer.release(finger_id)
        piano_off_key_since.pop(finger_id, None)
        held = active_piano_fingers.pop(finger_id, None)
        if held is None:
            return

        sound_id, channel_index = held
        mixer.Channel(channel_index).fadeout(100)
        if not any(note == sound_id for note, _ in active_piano_fingers.values()):
            held_piano_notes.discard(sound_id)
            for item, normal, _ in targets_by_sound.get(sound_id, ()):
                stage.itemconfigure(item, fill=normal)

    def release_all_piano_fingers():
        for finger_id in tuple(active_piano_fingers):
            release_piano_finger(finger_id)

    def handle_piano_finger(finger_id, x, y, curled, channel_index):
        if instrument.get() != "Keyboard":
            finger_points.pop(finger_id, None)
            release_piano_finger(finger_id)
            return

        px, py = camera_to_stage(x, y)
        finger_points[finger_id] = {
            "px": px,
            "py": py,
            "seen": time.perf_counter(),
            "color": STICK_COLORS[channel_index % len(STICK_COLORS)],
            "curled": curled,
        }

        if not curled:
            release_piano_finger(finger_id)
            return

        sound_id = sound_under(px, py)
        if not isinstance(sound_id, int) or sound_id not in sustain_sounds:
            piano_press_debouncer.release(finger_id)
            piano_off_key_since.setdefault(finger_id, time.perf_counter())
            if (
                finger_id in active_piano_fingers
                and time.perf_counter() - piano_off_key_since[finger_id] >= 0.12
            ):
                release_piano_finger(finger_id)
            return

        piano_off_key_since.pop(finger_id, None)
        if active_piano_fingers.get(finger_id) == (sound_id, channel_index):
            return

        now = time.perf_counter()
        if not piano_press_debouncer.update(finger_id, sound_id, now):
            return

        release_piano_finger(finger_id)
        mixer.Channel(channel_index).play(sustain_sounds[sound_id], loops=-1)
        active_piano_fingers[finger_id] = (sound_id, channel_index)
        held_piano_notes.add(sound_id)
        play_sound(sound_id)

    def redraw_stage(event=None):
        for job in flash_jobs.values():
            root.after_cancel(job)
        flash_jobs.clear()
        targets_by_sound.clear()
        hit_tests.clear()
        stage.delete("all")

        w, h = stage.winfo_width(), stage.winfo_height()
        if w < 80 or h < 80:
            return
        draw_stage_bg(stage, w, h)
        if instrument.get() == "Drums":
            draw_drums(stage, w, h, add_target, add_hit)
        else:
            base = 12 * (int(octave.get()) + 1)
            draw_piano(stage, w, h, base, SCALES[scale.get()], add_target, add_hit)
            apply_held_key_colors()

    def on_stage_click(event):
        root.focus_set()
        for sound_id, test in hit_tests:
            if test(event.x, event.y):
                play_sound(sound_id)
                return

    def on_stage_motion(event):
        over = any(test(event.x, event.y) for _, test in hit_tests)
        stage.configure(cursor="hand2" if over else "arrow")

    def refresh_ui(reset_status=True):
        is_drums = instrument.get() == "Drums"
        if is_drums:
            settings.pack_forget()
        else:
            settings.pack(side="right")
        if reset_status:
            status_chip.show(
                "Tap a drum or press its key" if is_drums else "Tap a key or press its letter",
                color=MUTED,
            )
        for name, tab in tabs.items():
            selected = name == instrument.get()
            tab.set(fill=ACCENT if selected else PANEL, fg=INK if selected else TEXT)
        redraw_stage()

    def select_instrument(name):
        if name != "Keyboard":
            release_all_piano_fingers()
            finger_points.clear()
        instrument.set(name)
        refresh_ui()

    # ── keyboard shortcuts ──
    def key_to_sound():
        if instrument.get() == "Drums":
            return {key: name for name, key in DRUM_KEYS.items()}
        base = 12 * (int(octave.get()) + 1)
        return {k: base + i for i, k in enumerate(PIANO_KEYS)}

    def on_key_press(event):
        key = event.keysym.lower()
        if (len(key) != 1 and key != "space") or key in keys_down:
            return
        keys_down.add(key)
        sound_id = key_to_sound().get(key)
        if sound_id is not None:
            play_sound(sound_id)

    def on_key_release(event):
        keys_down.discard(event.keysym.lower())

    # ── transport ──
    def update_transport():
        recording = recording_started is not None
        replaying = replay_sound is not None
        can_use_take = bool(take) and not recording and not replaying

        if recording:
            record_button.set(text="Stop", icon=icon_stop, fill=RED, fg="#2A0A14",
                              icon_color="#2A0A14", enabled=True)
        else:
            record_button.set(text="Record", icon=icon_record, fill=PAD, fg=TEXT,
                              icon_color=RED, enabled=not replaying)

        if replaying:
            replay_button.set(text="Stop", icon=icon_stop, fill=RED, fg="#2A0A14",
                              icon_color="#2A0A14", enabled=True)
        else:
            replay_button.set(text="Replay", icon=icon_play, fill=PAD, fg=TEXT,
                              icon_color=ACCENT, enabled=can_use_take)
        save_button.set(enabled=can_use_take)

    def tick_record():
        nonlocal record_job
        if recording_started is None:
            record_job = None
            return
        take_status.set(f"Recording · {fmt_time(time.perf_counter() - recording_started)}")
        record_job = root.after(200, tick_record)

    def toggle_recording():
        nonlocal recording_started, record_job

        if recording_started is None:
            take.clear()
            recording_started = time.perf_counter()
            tick_record()
        else:
            recording_started = None
            if record_job is not None:
                root.after_cancel(record_job)
                record_job = None
            take_status.set(f"Take ready · {len(take)} hits" if take else "No sounds recorded")
        update_transport()

    # ── replay: plays the audio AND retraces the keys / pads on screen ──
    def ensure_visible(sound_id):
        """Switch tab / octave so the key or pad being replayed is on screen."""
        wanted = "Drums" if isinstance(sound_id, str) else "Keyboard"
        changed = instrument.get() != wanted
        if changed:
            instrument.set(wanted)
        if wanted == "Keyboard":
            base = 12 * (int(octave.get()) + 1)
            if not base <= sound_id <= base + 12:
                octave.set(str(min(5, max(3, sound_id // 12 - 1))))
                changed = True
        if changed:
            refresh_ui(reset_status=False)

    def replay_hit(sound_id):
        if replay_sound is None:
            return
        ensure_visible(sound_id)
        show_hit(sound_id, duration=260, replaying=True)

    def tick_replay():
        nonlocal tick_job
        if replay_sound is None:
            tick_job = None
            return
        elapsed = min(time.perf_counter() - replay_t0, replay_len)
        progress.set(elapsed / replay_len)
        take_status.set(f"{fmt_time(elapsed)} / {fmt_time(replay_len)}")
        tick_job = root.after(50, tick_replay)

    def end_replay(message):
        nonlocal replay_sound, tick_job
        for job in replay_jobs:
            root.after_cancel(job)
        replay_jobs.clear()
        if tick_job is not None:
            root.after_cancel(tick_job)
            tick_job = None
        if replay_sound is not None:
            replay_sound.stop()
        replay_sound = None
        progress.set(0)
        take_status.set(message)
        update_transport()

    def replay_take():
        nonlocal replay_sound, replay_t0, replay_len
        clip = mixer.Sound(buffer=render_take(take, sounds))
        if clip.play() is None:
            take_status.set("Audio is busy. Try again.")
            return

        replay_sound = clip
        replay_t0 = time.perf_counter()
        replay_len = max(clip.get_length(), 0.1)
        update_transport()

        for offset, sound_id in take:
            replay_jobs.append(root.after(round(offset * 1000), replay_hit, sound_id))
        replay_jobs.append(root.after(math.ceil(replay_len * 1000) + 30,
                                      lambda: end_replay("Replay finished")))
        tick_replay()

    def toggle_replay():
        if replay_sound is None:
            replay_take()
        else:
            end_replay("Replay stopped")

    def save_take():
        path = filedialog.asksaveasfilename(
            parent=root, title="Save VisioBeat recording",
            initialfile="visiobeat-take.wav", defaultextension=".wav",
            filetypes=[("WAV audio", "*.wav")],
        )
        if not path:
            return

        try:
            pcm = render_take(take, sounds)
            with wave.open(path, "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(RATE)
                output.writeframes(pcm)
        except OSError as error:
            messagebox.showerror("Could not save recording", str(error), parent=root)
            return

        take_status.set("WAV saved")

    for name, text, icon in (("Drums", "Drums", icon_drum), ("Keyboard", "Piano", icon_piano)):
        tab = PillButton(tab_row, text, icon, lambda value=name: select_instrument(value),
                         fill=PANEL, min_width=112)
        tab.pack(side="left", padx=(0, 8))
        tabs[name] = tab

    def on_setting_change(event):
        refresh_ui()
        root.focus_set()  # keep shortcut keys going to the instrument

    for menu in (scale_menu, octave_menu):
        menu.bind("<<ComboboxSelected>>", on_setting_change)

    record_button = PillButton(transport, "Record", icon_record, toggle_recording,
                               icon_color=RED, min_width=124)
    replay_button = PillButton(transport, "Replay", icon_play, toggle_replay,
                               icon_color=ACCENT, min_width=124)
    save_button = PillButton(transport, "Save WAV", icon_save, save_take,
                             icon_color=ACCENT, min_width=124)

    for control in (record_button, replay_button, save_button):
        control.pack(side="left", padx=(0, 8))

    take_label = label(transport, color=MUTED, size=10)
    take_label.configure(textvariable=take_status)
    take_label.pack(side="right")
    progress = ProgressBar(transport)
    progress.pack(side="right", padx=(0, 14))

    stage.bind("<Configure>", redraw_stage)
    stage.bind("<ButtonPress-1>", on_stage_click)
    stage.bind("<Motion>", on_stage_motion)
    root.bind("<KeyPress>", on_key_press)
    root.bind("<KeyRelease>", on_key_release)

    refresh_ui()
    update_transport()

    gesture_events = SimpleQueue()

    # CAMERA: drumsticks tracked by the detector are drawn on the stage, and a
    # downward flick over a drum/key plays it (uses the same hit_tests as the mouse).
    sticks = {}        # stick id -> position, colour, armed state
    finger_points = {}
    last_strike = {}   # sound id -> time of the last camera hit

    def camera_to_stage(x, y):
        w, h = stage.winfo_width(), stage.winfo_height()                 # convert camera coordinates (0..1) to stage coordinates (pixels)

        # Disregard outer edges of camera frame; not part of the stage 
        nx = (x - CAM_MARGIN_X) / (1 - 2 * CAM_MARGIN_X)
        ny = (y - CAM_MARGIN_Y) / (1 - 2 * CAM_MARGIN_Y)

        return max(0.0, min(1.0, nx)) * w, max(0.0, min(1.0, ny)) * h    # Middle of the camera frame is the centre of the stage


    # Checks if a stick is over a drum or piano key, and returns the sound id if so.
    def sound_under(px, py):
        for sound_id, test in hit_tests:
            if test(px, py):
                return sound_id
        return None

    def handle_stick(stick_id, x, y, vy, color_index):
        px, py = camera_to_stage(x, y)                                                                          # camera coordinates (0..1) to stage coordinates (pixels)
        now = time.perf_counter()                                                                               # current time in seconds (float)
        stick = sticks.setdefault(stick_id, {"disarmed": set(), "flash": 0.0})                                  # saves the stick's last position, colour, and which drums it has already hit
        stick.update(px=px, py=py, seen=now, color=STICK_COLORS[color_index % len(STICK_COLORS)])

        target = sound_under(px, py)

        # remembers which drums have been hit and only allows a new hit if the stick is moving down fast enough
        stick["disarmed"] = {s for s in stick["disarmed"] if s == target and vy >= REARM_SPEED}
        if (target is not None and target not in stick["disarmed"]
                and vy > STRIKE_SPEED
                and now - last_strike.get(target, 0.0) > STRIKE_COOLDOWN):
            last_strike[target] = now
            stick["disarmed"].add(target)
            stick["flash"] = now
            play_sound(target)

    def draw_sticks():
        stage.delete("stick")
        now = time.perf_counter()
        w = stage.winfo_width()
        for stick_id in [k for k, s in sticks.items() if now - s["seen"] > 0.5]:
            del sticks[stick_id]  # detector stopped reporting it
        for stick in sticks.values():
            x, y, col = stick["px"], stick["py"], stick["color"]
            lean = 52 if x > w / 2 else -52  # stick leans away from the centre
            stage.create_line(x + lean, y - 104, x, y, fill=INK, width=11,
                              capstyle="round", tags="stick")
            stage.create_line(x + lean, y - 104, x, y, fill=col, width=6,
                              capstyle="round", tags="stick")
            stage.create_oval(x - 11, y - 11, x + 11, y + 11, fill="#FFFFFF",
                              outline=col, width=3, tags="stick")
            if now - stick["flash"] < 0.15:  # ring pops out on a hit
                stage.create_oval(x - 24, y - 24, x + 24, y + 24, outline=col,
                                  width=3, tags="stick")

    def draw_finger_points():
        stage.delete("finger_point")
        if instrument.get() != "Keyboard":
            return

        now = time.perf_counter()
        for finger_id in tuple(finger_points):
            point = finger_points[finger_id]
            if now - point["seen"] > 0.5:
                del finger_points[finger_id]
                continue

            x, y, color = point["px"], point["py"], point["color"]
            stage.create_oval(
                x - 9,
                y - 9,
                x + 9,
                y + 9,
                fill="#FFFFFF",
                outline=color,
                width=3,
                tags="finger_point",
            )
            if point["curled"]:
                stage.create_oval(
                    x - 16,
                    y - 16,
                    x + 16,
                    y + 16,
                    outline=ACCENT,
                    width=2,
                    tags="finger_point",
                )

    def process_gestures():
        # Limit each poll so a burst of detections cannot stall the UI.
        for _ in range(32):
            try:
                event = gesture_events.get_nowait()
            except Empty:
                break

            if isinstance(event, tuple):
                if event[0] == "stick":                             # stick_id, x, y, vy, color_index; received from the detector that tracks drumsticks
                    if instrument.get() == "Drums":
                        handle_stick(*event[1:])
                elif event[0] == "finger":
                    handle_piano_finger(*event[1:])
                elif event[0] == "gone":
                    sticks.pop(event[1], None)
                    finger_points.pop(event[1], None)
                    release_piano_finger(event[1])
            elif isinstance(event, (str, int)) and event in sounds:
                play_sound(event)

        draw_sticks()
        draw_finger_points()
        root.after(16, process_gestures)

    def simulate_snare(event):
        if instrument.get() == "Drums":
            gesture_events.put("Snare")
        return "break"

    root.bind("<F6>", simulate_snare)
    root.after(16, process_gestures)

    try:
        # A detector starter should launch its worker and return promptly.
        if start_detector is not None:
            start_detector(gesture_events.put)
        root.mainloop()
    finally:
        mixer.quit()


if __name__ == "__main__":
    main()