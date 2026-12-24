#!/usr/bin/env python3
"""Generate three distinct Instagram-compliant 12-second 9:16 Reels for the
2026-12-24 holiday client milestone campaign.

Each Reel uses a full-height vertical layout (~75% vertical fill from y=180 to
y=1560, keeping critical small text above the bottom caption overlay) and varies
tone, layout architecture, color system, and transition effect:

1. reel-1-friendly-warm.mp4     — Friendly tone, stacked bento cards, circleopen
2. reel-2-normal-modern.mp4     — Normal/direct tone, left-aligned editorial, wipeup
3. reel-3-professional-exec.mp4 — Professional tone, Swiss executive report, fadeblack

Technical specs (Instagram Reels guidelines):
- Resolution: 1080x1920 (9:16 vertical)
- Video: H.264 (AVC), yuv420p, progressive, 30 fps CFR, ~8-10 Mbps
- Audio: AAC stereo, 48 kHz, 128 kbps (synthesized warm ambient pad)
"""

from __future__ import annotations

import math
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
REPO_ROOT = Path(__file__).resolve().parents[3]
CAMPAIGN_DIR = Path(__file__).resolve().parent
OUT_DIR = CAMPAIGN_DIR / "reels"
VIDEO_BLOCKING = REPO_ROOT / "videos" / "calendar-blocking_compressed.mp4"
VIDEO_PRICING = REPO_ROOT / "videos" / "calendar-pricing_compressed.mp4"

WIDTH = 1080
HEIGHT = 1920
FPS = 30


def run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr[-800:]}")


def render_html_to_png(html: str, out_png: Path, tmp_dir: Path) -> None:
    html_path = tmp_dir / f"{out_png.stem}.html"
    html_path.write_text(html, encoding="utf-8")
    run(
        [
            CHROME,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            f"--window-size={WIDTH},{HEIGHT}",
            "--force-device-scale-factor=1",
            "--default-background-color=00000000",
            f"--screenshot={out_png}",
            html_path.as_uri(),
        ]
    )


def page_shell(body_html: str, extra_css: str, bg_css: str) -> str:
    """Full-height vertical 9:16 layout shell.

    Active visual layout fills ~72% of vertical height (y=180..1560, 1380px tall)
    while leaving clear margins for the top status bar and bottom IG caption bar.
    """
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {WIDTH}px;
    height: {HEIGHT}px;
    overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", Arial, sans-serif;
    -webkit-font-smoothing: antialiased;
    {bg_css}
  }}
  .canvas {{
    position: relative;
    width: {WIDTH}px;
    height: {HEIGHT}px;
    overflow: hidden;
  }}
  .frame {{
    position: absolute;
    top: 185px;
    bottom: 355px;
    left: 68px;
    right: 92px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  {extra_css}
</style>
</head>
<body>
  <div class="canvas">
    {body_html}
  </div>
</body>
</html>
"""


def make_ambient_audio(out_aac: Path, duration: float, variant: int) -> None:
    """Synthesize a gentle, royalty-free warm ambient chord pad (stereo 48kHz AAC)."""
    sr = 48000
    n_samples = int(sr * duration)
    chords = {
        1: [261.63, 329.63, 392.00, 523.25],  # Bright C major (Friendly)
        2: [293.66, 369.99, 440.00, 554.37],  # Clean Dmaj7 (Normal)
        3: [220.00, 261.63, 329.63, 392.00],  # Refined Am7 (Professional)
    }
    freqs = chords.get(variant, chords[1])
    chime_freqs = [f * 2.0 for f in freqs]
    wav_path = out_aac.with_suffix(".wav")
    frames = bytearray()
    for i in range(n_samples):
        t = i / sr
        env = 1.0
        if t < 0.7:
            env = t / 0.7
        elif t > duration - 1.2:
            env = max(0.0, (duration - t) / 1.2)
        pad = sum(math.sin(2.0 * math.pi * f * t) for f in freqs) * 0.052
        step = 2.0 if variant == 1 else 3.0
        note_idx = int(t // step) % len(chime_freqs)
        local_t = t % step
        chime = math.sin(2.0 * math.pi * chime_freqs[note_idx] * t) * math.exp(-local_t * 2.3) * 0.042
        val = max(-0.95, min(0.95, (pad + chime) * env))
        sample = int(val * 32767)
        frames += struct.pack("<hh", sample, sample)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(wav_path),
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(out_aac),
        ]
    )


def make_still_clip(png: Path, out_mp4: Path, duration: float, zoom_in: bool = True) -> None:
    """Turn a 1080x1920 PNG into a rock-steady 30fps clip with zero sub-pixel jitter."""
    del zoom_in  # Avoid ffmpeg zoompan integer-rounding micro-vibration on crisp text.
    run(
        [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-t",
            f"{duration:.2f}",
            "-i",
            str(png),
            "-vf",
            f"fps={FPS},format=yuv420p",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(out_mp4),
        ]
    )


def make_tall_broll_clip(
    bg_png: Path,
    video_path: Path,
    out_mp4: Path,
    duration: float,
    start_sec: float = 0.8,
    box_x: int = 76,
    box_y: int = 560,
    box_w: int = 904,
    box_h: int = 680,
) -> None:
    """Scale and center-crop product demo video to a tall, legible 904x680 showcase."""
    run(
        [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-t",
            f"{duration:.2f}",
            "-i",
            str(bg_png),
            "-ss",
            f"{start_sec:.2f}",
            "-t",
            f"{duration:.2f}",
            "-i",
            str(video_path),
            "-filter_complex",
            (
                f"[1:v]fps={FPS},scale=-2:{box_h}:flags=lanczos,"
                f"crop={box_w}:{box_h}:(iw-{box_w})/2:0,setsar=1[vid];"
                f"[0:v][vid]overlay={box_x}:{box_y}:shortest=1,format=yuv420p[out]"
            ),
            "-map",
            "[out]",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(out_mp4),
        ]
    )


def concat_with_xfade(
    clips: list[Path],
    audio_aac: Path,
    out_mp4: Path,
    transition: str,
    clip_dur: float = 3.3,
    xfade_dur: float = 0.4,
) -> None:
    """Chain 4 clips with the chosen xfade transition to produce a 12s Instagram Reel."""
    assert len(clips) == 4
    o1 = clip_dur - xfade_dur
    o2 = o1 + clip_dur - xfade_dur
    o3 = o2 + clip_dur - xfade_dur
    fc = (
        f"[0:v][1:v]xfade=transition={transition}:duration={xfade_dur}:offset={o1:.2f}[v01];"
        f"[v01][2:v]xfade=transition={transition}:duration={xfade_dur}:offset={o2:.2f}[v012];"
        f"[v012][3:v]xfade=transition={transition}:duration={xfade_dur}:offset={o3:.2f},format=yuv420p[vout]"
    )
    run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(clips[0]),
            "-i",
            str(clips[1]),
            "-i",
            str(clips[2]),
            "-i",
            str(clips[3]),
            "-i",
            str(audio_aac),
            "-filter_complex",
            fc,
            "-map",
            "[vout]",
            "-map",
            "4:a",
            "-r",
            str(FPS),
            "-vsync",
            "cfr",
            "-c:v",
            "libx264",
            "-profile:v",
            "high",
            "-level",
            "4.1",
            "-b:v",
            "9M",
            "-maxrate",
            "12M",
            "-bufsize",
            "18M",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            "-shortest",
            str(out_mp4),
        ]
    )


# ---------------------------------------------------------------------------
# REEL 1: FRIENDLY TONE | Stacked Bento Cards | circleopen transition
# ---------------------------------------------------------------------------
def build_reel_1_friendly(tmp_dir: Path) -> Path:
    bg_css = """
      background:
        radial-gradient(circle at 18% 15%, rgba(251, 191, 36, 0.25), transparent 45%),
        radial-gradient(circle at 85% 82%, rgba(244, 63, 94, 0.22), transparent 48%),
        linear-gradient(165deg, #2A0D18 0%, #1B1226 48%, #0E221E 100%);
      color: #FFFBEB;
    """
    extra_css = """
      .top-bar {
        display: flex;
        justify-content: space-between;
        align-items: center;
      }
      .badge {
        padding: 16px 32px;
        border-radius: 999px;
        background: rgba(251, 191, 36, 0.18);
        border: 2px solid rgba(251, 191, 36, 0.65);
        color: #FDE68A;
        font-size: 28px;
        font-weight: 800;
        letter-spacing: 2px;
        text-transform: uppercase;
      }
      .handle-top {
        font-size: 28px;
        font-weight: 700;
        color: rgba(255, 251, 235, 0.78);
      }
      .hero-title {
        font-size: 112px;
        line-height: 1.02;
        font-weight: 900;
        letter-spacing: -3px;
        color: #FFFFFF;
      }
      .warm { color: #FCD34D; }
      .coral { color: #FDA4AF; }
      .bento {
        background: rgba(255, 251, 235, 0.10);
        border: 2px solid rgba(253, 224, 71, 0.35);
        border-radius: 38px;
        padding: 46px 44px;
        box-shadow: 0 28px 65px rgba(0, 0, 0, 0.35);
      }
      .bento-stack {
        display: flex;
        flex-direction: column;
        gap: 32px;
        flex: 1;
        justify-content: center;
      }
      .bento-row {
        display: flex;
        align-items: center;
        gap: 40px;
      }
      .big-num {
        font-size: 196px;
        font-weight: 900;
        line-height: 0.9;
        color: #FCD34D;
        min-width: 155px;
        text-align: center;
      }
      .bento-h {
        font-size: 52px;
        font-weight: 800;
        color: #FFFFFF;
        line-height: 1.1;
        margin-bottom: 12px;
      }
      .bento-p {
        font-size: 32px;
        line-height: 1.35;
        color: #FDE68A;
      }
      .progress-track {
        margin-top: 24px;
        width: 100%;
        height: 18px;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.15);
        overflow: hidden;
      }
      .progress-fill {
        width: 68%;
        height: 100%;
        border-radius: 999px;
        background: linear-gradient(90deg, #F59E0B, #FDA4AF);
      }
      .bottom-pill {
        padding: 30px 42px;
        border-radius: 28px;
        background: linear-gradient(90deg, #F59E0B, #FB7185);
        color: #1F0B12;
        font-size: 36px;
        font-weight: 900;
        text-align: center;
      }
      .broll-frame {
        position: absolute;
        top: 548px;
        left: 68px;
        width: 920px;
        height: 704px;
        border-radius: 32px;
        border: 4px solid rgba(252, 211, 77, 0.7);
        background: #140B14;
        box-shadow: 0 30px 70px rgba(0, 0, 0, 0.5);
      }
      .broll-top {
        position: absolute;
        top: 190px;
        left: 68px;
        right: 92px;
      }
      .broll-bottom {
        position: absolute;
        top: 1295px;
        left: 68px;
        right: 92px;
      }
    """

    s1 = page_shell(
        """
        <div class="frame">
          <div class="top-bar">
            <div class="badge">2026 Holiday Cheer</div>
            <div class="handle-top">@carsharingwhitelabel</div>
          </div>
          <div>
            <div class="hero-title">What a<br/><span class="warm">Year 2026</span><br/>Has Been!</div>
          </div>
          <div class="bento">
            <div class="bento-h">Big news before the holidays</div>
            <div class="bento-p" style="color:#FFFBEB;">We are ending 2026 celebrating new rental founders launching their own apps on <strong>carsharingwhitelabel.com</strong>.</div>
          </div>
          <div class="bottom-pill">2 Live + 2 On The Way &rarr;</div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s2 = page_shell(
        """
        <div class="frame">
          <div class="top-bar">
            <div class="badge">We Did It Together</div>
            <div class="handle-top">2026 Milestone</div>
          </div>
          <div class="bento-stack">
            <div class="bento">
              <div class="bento-row">
                <div class="big-num">2</div>
                <div>
                  <div class="bento-h">Clients Onboarded</div>
                  <div class="bento-p">Live with their own branded car-sharing platforms.</div>
                </div>
              </div>
            </div>
            <div class="bento" style="border-color:rgba(253,164,175,0.45);">
              <div class="bento-row">
                <div class="big-num coral">2</div>
                <div>
                  <div class="bento-h">More In Progress</div>
                  <div class="bento-p" style="color:#FECDD3;">Actively onboarding right now for launch!</div>
                  <div class="progress-track"><div class="progress-fill"></div></div>
                </div>
              </div>
            </div>
          </div>
          <div class="handle-top" style="text-align:center;">Thank you for trusting us, operators!</div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s3 = page_shell(
        """
        <div class="broll-top">
          <div class="badge" style="display:inline-block;margin-bottom:24px;">Your Brand. Your App.</div>
          <div class="hero-title" style="font-size:80px;">Launch Your Fleet<br/><span class="warm">In Weeks!</span></div>
        </div>
        <div class="broll-frame"></div>
        <div class="broll-bottom">
          <div class="bento" style="padding:32px 38px;">
            <div class="bento-p" style="color:#FFFBEB;text-align:center;font-weight:700;">Web + iOS + Android &bull; Calendar, pricing &amp; bookings built right in</div>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s4 = page_shell(
        """
        <div class="frame">
          <div class="top-bar">
            <div class="badge">Warmest Wishes</div>
            <div class="handle-top">@carsharingwhitelabel</div>
          </div>
          <div>
            <div class="hero-title" style="font-size:102px;">Merry<br/>Christmas &amp;<br/><span class="warm">Happy 2027!</span></div>
          </div>
          <div class="bento">
            <div class="bento-p" style="color:#FFFBEB;font-size:36px;">Huge thanks to our clients, partners &amp; friends. Here is to launching even more independent fleets together in 2027!</div>
          </div>
          <div class="bottom-pill">Come build with us &rarr; link in bio</div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    pngs = [tmp_dir / f"r1_s{i}.png" for i in range(1, 5)]
    for html, p in zip([s1, s2, s3, s4], pngs):
        render_html_to_png(html, p, tmp_dir)

    clips = [tmp_dir / f"r1_c{i}.mp4" for i in range(1, 5)]
    clip_dur = 3.3
    make_still_clip(pngs[0], clips[0], clip_dur, zoom_in=True)
    make_still_clip(pngs[1], clips[1], clip_dur, zoom_in=False)
    make_tall_broll_clip(pngs[2], VIDEO_BLOCKING, clips[2], clip_dur, start_sec=1.0, box_x=76, box_y=560, box_w=904, box_h=680)
    make_still_clip(pngs[3], clips[3], clip_dur, zoom_in=True)

    audio = tmp_dir / "r1_audio.aac"
    make_ambient_audio(audio, duration=12.0, variant=1)
    out = OUT_DIR / "reel-1-friendly-warm.mp4"
    concat_with_xfade(clips, audio, out, transition="circleopen", clip_dur=clip_dur, xfade_dur=0.4)
    return out


# ---------------------------------------------------------------------------
# REEL 2: NORMAL / DIRECT TONE | Left-Aligned Modern SaaS | wipeup transition
# ---------------------------------------------------------------------------
def build_reel_2_normal(tmp_dir: Path) -> Path:
    bg_css = """
      background:
        radial-gradient(circle at 85% 20%, rgba(56, 189, 248, 0.20), transparent 45%),
        radial-gradient(circle at 12% 78%, rgba(99, 102, 241, 0.22), transparent 48%),
        linear-gradient(180deg, #090D1A 0%, #0F172A 55%, #0B1222 100%);
      color: #F8FAFC;
    """
    extra_css = """
      .accent-line {
        position: absolute;
        left: 34px;
        top: 190px;
        bottom: 360px;
        width: 8px;
        border-radius: 999px;
        background: linear-gradient(180deg, #38BDF8 0%, #818CF8 55%, #34D399 100%);
      }
      .kicker {
        font-size: 30px;
        font-weight: 800;
        letter-spacing: 4px;
        text-transform: uppercase;
        color: #38BDF8;
      }
      .headline {
        font-size: 108px;
        line-height: 1.03;
        font-weight: 900;
        letter-spacing: -3px;
        color: #FFFFFF;
      }
      .cyan { color: #38BDF8; }
      .mint { color: #34D399; }
      .lead {
        font-size: 38px;
        line-height: 1.38;
        color: #CBD5E1;
      }
      .stat-grid {
        display: flex;
        gap: 28px;
      }
      .stat-card {
        flex: 1;
        padding: 44px 36px;
        border-radius: 28px;
        background: rgba(30, 41, 59, 0.85);
        border: 2px solid rgba(56, 189, 248, 0.35);
      }
      .stat-val {
        font-size: 148px;
        font-weight: 900;
        line-height: 0.95;
        color: #38BDF8;
        margin-bottom: 16px;
      }
      .stat-lbl {
        font-size: 34px;
        font-weight: 700;
        color: #F1F5F9;
        line-height: 1.2;
      }
      .feat-stack {
        display: flex;
        flex-direction: column;
        gap: 26px;
      }
      .feat {
        padding: 36px 38px;
        border-radius: 24px;
        background: rgba(30, 41, 59, 0.78);
        border: 1.5px solid rgba(148, 163, 184, 0.25);
        display: flex;
        align-items: center;
        gap: 28px;
      }
      .feat-num {
        font-size: 38px;
        font-weight: 900;
        color: #38BDF8;
        min-width: 64px;
      }
      .feat-txt {
        font-size: 38px;
        font-weight: 700;
        color: #F8FAFC;
      }
      .footer-bar {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding-top: 26px;
        border-top: 2px solid rgba(148, 163, 184, 0.25);
        font-size: 30px;
        font-weight: 700;
        color: #94A3B8;
      }
      .cta-strip {
        padding: 32px 40px;
        border-radius: 24px;
        background: #38BDF8;
        color: #090D1A;
        font-size: 36px;
        font-weight: 900;
        text-align: center;
      }
      .broll-top {
        position: absolute;
        top: 190px;
        left: 68px;
        right: 92px;
      }
      .broll-frame {
        position: absolute;
        top: 548px;
        left: 68px;
        width: 920px;
        height: 704px;
        border-radius: 26px;
        border: 3px solid rgba(56, 189, 248, 0.6);
        background: #0F172A;
        box-shadow: 0 28px 70px rgba(0, 0, 0, 0.55);
      }
      .broll-bottom {
        position: absolute;
        top: 1295px;
        left: 68px;
        right: 92px;
      }
    """
    bar = '<div class="accent-line"></div>'

    s1 = page_shell(
        bar
        + """
        <div class="frame">
          <div class="kicker">2026 Year-End Update</div>
          <div class="headline">2 Clients<br/><span class="cyan">Onboarded.</span><br/>2 More<br/><span class="mint">In Progress.</span></div>
          <div class="stat-grid">
            <div class="stat-card">
              <div class="stat-val">2</div>
              <div class="stat-lbl">Clients Live</div>
            </div>
            <div class="stat-card" style="border-color:rgba(52,211,153,0.4);">
              <div class="stat-val mint">2</div>
              <div class="stat-lbl">Onboarding Now</div>
            </div>
          </div>
          <div class="footer-bar">
            <span>carsharingwhitelabel.com</span>
            <span>@carsharingwhitelabel</span>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s2 = page_shell(
        bar
        + """
        <div class="frame">
          <div class="kicker">What Operators Get</div>
          <div class="headline" style="font-size:84px;">Own Your Rental<br/><span class="cyan">Platform</span></div>
          <div class="feat-stack">
            <div class="feat"><span class="feat-num">01</span><span class="feat-txt">Branded Web + iOS &amp; Android</span></div>
            <div class="feat"><span class="feat-num">02</span><span class="feat-txt">P2P + Storefront Rental</span></div>
            <div class="feat"><span class="feat-num">03</span><span class="feat-txt">Calendar &amp; Dynamic Pricing</span></div>
            <div class="feat"><span class="feat-num">04</span><span class="feat-txt">Launch in Weeks, Not Months</span></div>
          </div>
          <div class="footer-bar">
            <span>White-Label Car-Sharing SaaS</span>
            <span>@carsharingwhitelabel</span>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s3 = page_shell(
        bar
        + """
        <div class="broll-top">
          <div class="kicker" style="margin-bottom:20px;">Product In Action</div>
          <div class="headline" style="font-size:78px;">Smart Pricing &amp;<br/><span class="cyan">Availability Control</span></div>
        </div>
        <div class="broll-frame"></div>
        <div class="broll-bottom">
          <div class="feat" style="justify-content:center;padding:30px;">
            <span class="feat-txt" style="font-size:34px;color:#E2E8F0;">Every feature Turo has &bull; Under your own brand</span>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s4 = page_shell(
        bar
        + """
        <div class="frame">
          <div class="kicker">Happy Holidays</div>
          <div class="headline" style="font-size:96px;">Merry Christmas<br/>&amp; <span class="cyan">Happy New<br/>Year 2027</span></div>
          <div class="lead">Thanks to all our clients and partners for building with us in 2026. Ready to launch your own rental app in 2027?</div>
          <div class="cta-strip">Book a 2027 Demo &rarr; Link in Bio</div>
          <div class="footer-bar">
            <span>carsharingwhitelabel.com</span>
            <span>@carsharingwhitelabel</span>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    pngs = [tmp_dir / f"r2_s{i}.png" for i in range(1, 5)]
    for html, p in zip([s1, s2, s3, s4], pngs):
        render_html_to_png(html, p, tmp_dir)

    clips = [tmp_dir / f"r2_c{i}.mp4" for i in range(1, 5)]
    clip_dur = 3.3
    make_still_clip(pngs[0], clips[0], clip_dur, zoom_in=True)
    make_still_clip(pngs[1], clips[1], clip_dur, zoom_in=False)
    make_tall_broll_clip(pngs[2], VIDEO_PRICING, clips[2], clip_dur, start_sec=0.8, box_x=76, box_y=560, box_w=904, box_h=680)
    make_still_clip(pngs[3], clips[3], clip_dur, zoom_in=True)

    audio = tmp_dir / "r2_audio.aac"
    make_ambient_audio(audio, duration=12.0, variant=2)
    out = OUT_DIR / "reel-2-normal-modern.mp4"
    concat_with_xfade(clips, audio, out, transition="wipeup", clip_dur=clip_dur, xfade_dur=0.4)
    return out


# ---------------------------------------------------------------------------
# REEL 3: PROFESSIONAL TONE | Swiss Executive Report | fadeblack transition
# ---------------------------------------------------------------------------
def build_reel_3_professional(tmp_dir: Path) -> Path:
    bg_css = """
      background: linear-gradient(180deg, #FAFAF9 0%, #F1F5F9 100%);
      color: #0B1220;
    """
    extra_css = """
      .swiss-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding-bottom: 24px;
        border-bottom: 3px solid #0B1220;
        font-size: 25px;
        font-weight: 800;
        letter-spacing: 3px;
        text-transform: uppercase;
        color: #0B1220;
      }
      .bronze { color: #9A6700; }
      .navy { color: #1D4ED8; }
      .exec-title {
        font-family: Georgia, "Times New Roman", serif;
        font-size: 108px;
        line-height: 1.04;
        font-weight: 700;
        letter-spacing: -2px;
        color: #0B1220;
      }
      .exec-sub {
        font-size: 38px;
        line-height: 1.42;
        color: #334155;
        font-weight: 500;
      }
      .kpi-table {
        display: flex;
        flex-direction: column;
        border-top: 3px solid #0B1220;
        border-bottom: 3px solid #0B1220;
      }
      .kpi-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 58px 10px;
        border-bottom: 2px solid #CBD5E1;
      }
      .kpi-row:last-child { border-bottom: none; }
      .kpi-num {
        font-family: Georgia, "Times New Roman", serif;
        font-size: 184px;
        font-weight: 700;
        line-height: 0.9;
        color: #0B1220;
      }
      .kpi-meta {
        width: 58%;
      }
      .kpi-title {
        font-size: 46px;
        font-weight: 800;
        color: #0B1220;
        margin-bottom: 12px;
      }
      .kpi-desc {
        font-size: 31px;
        line-height: 1.35;
        color: #475569;
      }
      .exec-cta {
        padding: 34px 40px;
        background: #0B1220;
        color: #F8FAFC;
        font-size: 34px;
        font-weight: 700;
        letter-spacing: 0.5px;
        text-align: center;
      }
      .swiss-foot {
        display: flex;
        justify-content: space-between;
        padding-top: 22px;
        border-top: 2px solid #CBD5E1;
        font-size: 27px;
        font-weight: 700;
        color: #475569;
      }
      .broll-top {
        position: absolute;
        top: 185px;
        left: 68px;
        right: 92px;
      }
      .broll-frame {
        position: absolute;
        top: 548px;
        left: 68px;
        width: 920px;
        height: 704px;
        border: 4px solid #0B1220;
        background: #0B1220;
        box-shadow: 0 28px 65px rgba(11, 18, 32, 0.20);
      }
      .broll-bottom {
        position: absolute;
        top: 1295px;
        left: 68px;
        right: 92px;
      }
      .spec-strip {
        display: flex;
        justify-content: space-between;
        padding: 28px 32px;
        background: #FFFFFF;
        border: 2px solid #0B1220;
        font-size: 29px;
        font-weight: 800;
        color: #0B1220;
      }
    """

    s1 = page_shell(
        """
        <div class="frame">
          <div class="swiss-top">
            <span>Milestone Report</span>
            <span class="bronze">FY 2026</span>
          </div>
          <div class="exec-title">Scaling<br/>White-Label<br/><span class="bronze">Car-Sharing</span><br/>in 2026.</div>
          <div class="exec-sub">Enterprise-grade web and mobile infrastructure for independent fleet and car-rental operators.</div>
          <div class="swiss-foot">
            <span>carsharingwhitelabel.com</span>
            <span>@carsharingwhitelabel</span>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s2 = page_shell(
        """
        <div class="frame">
          <div class="swiss-top">
            <span>Q4 2026 Onboarding</span>
            <span class="bronze">Key Figures</span>
          </div>
          <div class="kpi-table">
            <div class="kpi-row">
              <div class="kpi-num">02</div>
              <div class="kpi-meta">
                <div class="kpi-title">Clients Onboarded</div>
                <div class="kpi-desc">Operating branded web and mobile rental platforms.</div>
              </div>
            </div>
            <div class="kpi-row">
              <div class="kpi-num bronze">02</div>
              <div class="kpi-meta">
                <div class="kpi-title">Clients In Progress</div>
                <div class="kpi-desc">Currently completing onboarding and launch prep.</div>
              </div>
            </div>
          </div>
          <div class="swiss-foot">
            <span>P2P Marketplace + Storefront Rental</span>
            <span>@carsharingwhitelabel</span>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s3 = page_shell(
        """
        <div class="broll-top">
          <div class="swiss-top" style="margin-bottom:28px;">
            <span>Platform Architecture</span>
            <span class="bronze">Live Demo</span>
          </div>
          <div class="exec-title" style="font-size:74px;">Complete Fleet &amp;<br/>Booking Control.</div>
        </div>
        <div class="broll-frame"></div>
        <div class="broll-bottom">
          <div class="spec-strip">
            <span>Calendar Blocking</span>
            <span>&bull;</span>
            <span>Dynamic Pricing</span>
            <span>&bull;</span>
            <span>Web + Mobile</span>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    s4 = page_shell(
        """
        <div class="frame">
          <div class="swiss-top">
            <span>Season's Greetings</span>
            <span class="bronze">2026 &rarr; 2027</span>
          </div>
          <div class="exec-title" style="font-size:96px;">Merry Christmas<br/>&amp; a Prosperous<br/><span class="bronze">New Year 2027.</span></div>
          <div class="exec-sub">We extend our sincere appreciation to our clients and partners for their trust throughout 2026.</div>
          <div class="exec-cta">Schedule a 2027 Platform Briefing &rarr; Link in Bio</div>
          <div class="swiss-foot">
            <span>carsharingwhitelabel.com</span>
            <span>@carsharingwhitelabel</span>
          </div>
        </div>
        """,
        extra_css,
        bg_css,
    )

    pngs = [tmp_dir / f"r3_s{i}.png" for i in range(1, 5)]
    for html, p in zip([s1, s2, s3, s4], pngs):
        render_html_to_png(html, p, tmp_dir)

    clips = [tmp_dir / f"r3_c{i}.mp4" for i in range(1, 5)]
    clip_dur = 3.3
    make_still_clip(pngs[0], clips[0], clip_dur, zoom_in=True)
    make_still_clip(pngs[1], clips[1], clip_dur, zoom_in=False)
    c3a = tmp_dir / "r3_c3a.mp4"
    c3b = tmp_dir / "r3_c3b.mp4"
    make_tall_broll_clip(pngs[2], VIDEO_BLOCKING, c3a, clip_dur / 2, start_sec=1.5, box_x=76, box_y=560, box_w=904, box_h=680)
    make_tall_broll_clip(pngs[2], VIDEO_PRICING, c3b, clip_dur / 2, start_sec=1.2, box_x=76, box_y=560, box_w=904, box_h=680)
    concat_list = tmp_dir / "r3_c3_list.txt"
    concat_list.write_text(f"file '{c3a}'\nfile '{c3b}'\n", encoding="utf-8")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(clips[2])])
    make_still_clip(pngs[3], clips[3], clip_dur, zoom_in=True)

    audio = tmp_dir / "r3_audio.aac"
    make_ambient_audio(audio, duration=12.0, variant=3)
    out = OUT_DIR / "reel-3-professional-exec.mp4"
    concat_with_xfade(clips, audio, out, transition="fadeblack", clip_dur=clip_dur, xfade_dur=0.45)
    return out


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Clean old reel filenames so only the 3 current options remain
    for old in OUT_DIR.glob("*.mp4"):
        old.unlink()
    with tempfile.TemporaryDirectory(prefix="ig_reels_") as td:
        tmp_dir = Path(td)
        outputs = [
            build_reel_1_friendly(tmp_dir),
            build_reel_2_normal(tmp_dir),
            build_reel_3_professional(tmp_dir),
        ]
        for out in outputs:
            size_mb = out.stat().st_size / (1024 * 1024)
            print(f"Generated: {out} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
