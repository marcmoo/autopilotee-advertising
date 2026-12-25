# Template: Instagram (`@carsharingwhitelabel`)

> Account: `https://www.instagram.com/carsharingwhitelabel/`
> Website: `https://carsharingwhitelabel.com`
> Use for product milestones, client onboarding announcements, feature demos, and seasonal greetings.
> Store specific campaign drafts in `marketing/campaigns/YYYY-MM-DD-<campaign-slug>/`, not in this template file.

## Format and Technical Specs (Instagram Guidelines)

### Feed Posts & Carousels
- **Aspect ratio & resolution:** `1080 x 1350 px` (4:5 portrait) or `1080 x 1440 px` (3:4 vertical, matching Instagram's 3:4 profile grid). Supported range: `1.91:1` to `3:4`.
- **Profile grid crop:** Instagram displays profile grid thumbnails in **3:4 vertical (`1080 x 1440 px`)**. Center headlines, numbers, and logos inside the middle safe area so thumbnails do not clip key text.
- **Image format & size:** JPEG or PNG in sRGB color space (keep under `8 MB` per image for reliable API/publishing ingest).
- **Carousel limit:** Up to **20 slides** per carousel (photos and videos can be mixed; keep all slides at the same aspect ratio to avoid forced cropping).
- **Accessibility & search:** Add concise descriptive alt text to every image slide.

### Reels (9:16 Vertical)
- **Aspect ratio & resolution:** `1080 x 1920 px` (9:16 vertical).
- **Container & video codec:** MP4 or MOV, H.264 (AVC) or HEVC (H.265), progressive scan, 4:2:0 chroma subsampling, constant frame rate (CFR) at **30 fps** (supported: 23-60 fps), target `8-12 Mbps` VBR.
- **Audio codec:** AAC, stereo (1-2 channels), up to `48 kHz`, `128 kbps`.
- **Duration:** Minimum `3 seconds`; keep under `3 minutes` for maximum non-follower recommendation reach (platform ingest supports up to 15-20 minutes).
- **File size:** Keep under `300 MB` for reliable publishing (platform ceiling is `4 GB`).
- **UI safe zones & vertical fill:** Fill ~70-75% of the vertical height (`y=185` to `y=1565` on `1080 x 1920 px`) using full-height stacked cards, large headlines (`80-112 px`), oversized metrics (`148-196 px`), and tall cropped B-roll (`~904 x 680 px`). Never shrink text into a small center band occupying only 1/3 of the screen. Keep critical small text clear of:
  - Top **14%** (`~270 px`)
  - Bottom **35%** (`~670 px`, or at minimum bottom `~355 px` for the handle, caption, and audio bar)
  - Outer sides **6%** (`~65 px` left, `~90 px` right for Like/Comment/Share icons)
- **Rendering & motion quality:** When generating Reels programmatically with `ffmpeg`, avoid `zoompan` on crisp text slides (integer pixel rounding causes 1-pixel micro-vibration). Render text slides at rock-steady `30 fps` (`-loop 1` + `fps=30`) and drive motion with clean `xfade` transitions and live product B-roll.
- **Draft variety:** When generating options for review, produce 3 distinct variations covering different tones (friendly, normal/direct, professional), layouts (stacked bento cards, left-aligned editorial, Swiss executive report), and `xfade` transitions (`circleopen`, `wipeup`, `fadeblack`).
- **Cover frame:** Design or pick a clean cover frame with the headline centered inside the **3:4 (`1080 x 1440 px`)** profile grid crop.
- **B-roll:** Reuse existing product demos from `videos/` (for example `videos/calendar-blocking_compressed.mp4`, `videos/calendar-pricing_compressed.mp4`).
- **Git hygiene:** Commit the reproducible generator script (e.g., `generate_reels.py`) and campaign markdown, not rendered `.mp4` exports (`marketing/campaigns/*/reels/` is gitignored).

### Captions & Hashtags
- **Caption limit:** Up to **2,200 characters**. Put the main hook in the first `~125 characters` so it stays visible before the "... more" fold.
- **Hashtag limit:** **3 to 5 targeted hashtags maximum** per post or Reel (Instagram enforces a 5-hashtag cap; tags in the first comment count toward this limit).
- **Formatting:** Keep all hashtags in **lowercase letters**. Rely on clear descriptive keywords in the caption body for Instagram search rather than hashtag stuffing.
- **Links:** Instagram captions are not clickable links. Direct readers to the bio link (`carsharingwhitelabel.com`) and keep the profile bio link current.

### Visual Style
- Clean dark SaaS background (deep navy, charcoal, or slate) with high-contrast sans-serif typography (Inter, Plus Jakarta Sans, or Montserrat).
- Highlight key milestone metrics at 3x body size inside frosted-glass or subtle-bordered stat cards.
- For seasonal posts, use restrained accents (champagne gold lines, subtle geometric shapes, or soft gradient glow at 15-30% opacity) rather than bright retail clip-art.
- **Canva search keywords:** `"Startup milestone Instagram post"`, `"Tech year in review Instagram"`, `"Modern corporate holiday greeting Instagram"`, `"Minimalist Merry Christmas New Year business post"`.

---

## Reusable Structures

### 3-Slide Carousel
- **Slide 1 (Hook + Metric):** Tag + bold headline + oversized stat card(s) + `Swipe ->` + `@carsharingwhitelabel`.
- **Slide 2 (Product Proof):** 3 short value bullets or a clean app mockup (web + iOS/Android, P2P + storefront rental).
- **Slide 3 (Sign-off + CTA):** Thank-you or seasonal greeting + `Visit carsharingwhitelabel.com (link in bio)` + logo/handle.

### 12-Second Reel
- **0-3s (Hook):** Animated title introducing the milestone or update (inside the Reels UI safe zone).
- **3-6s (Stat / Proof):** Pop-in metric cards or key numbers.
- **6-9s (Product B-Roll):** 3-second app clip with concise overlay text.
- **9-12s (Sign-off + CTA):** Greeting/summary + `link in bio` + `@carsharingwhitelabel`.

### Caption Template

```text
{Milestone headline in <=125 chars, e.g., "X clients live on carsharingwhitelabel.com"}

{1-2 sentences of context: what operators launched and why it matters.}

{Optional seasonal or community thank-you.}

Launch your own white-label car-sharing web + mobile app: link in bio (carsharingwhitelabel.com).

#carsharing #whitelabelsaas #carrentalbusiness #fleetmanagement #mobilitytech
```

## Compliance & Policy Guardrails

- **Human approval gate:** Pass every draft through human review before publishing.
- **Business audio licensing:** Use only Meta's Commercial Music Library (CML), licensed royalty-free tracks, or original audio. Do not use copyrighted consumer music on the business account, as it can be muted or flagged.
- **No third-party watermarks:** Never publish Reels carrying TikTok, CapCut, or other third-party watermarks; Instagram reduces recommendation reach for watermarked videos.
- **Hashtags:** Maximum 5 hashtags per post/Reel, all lowercase, directly relevant to the content.
- **Originality & authenticity:** Follow Instagram Community Standards and Terms of Use. No unauthorized scraping, automated likes/follows/comments, engagement bait, or repetitive spam posts.
- **Disclosures:** Apply Instagram's Paid Partnership label if any post involves a paid promotion or sponsored collaboration.
- **Client & IP permissions:** Never name or display a client's logo, vehicles, or customer media without explicit written permission.
