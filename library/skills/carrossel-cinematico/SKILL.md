---
name: carrossel-cinematico
description: Instagram carousels in the "cinematic photo + editorial type" style (refs @autoupscale, @imogrow) but stronger — AI photo from Higgsfield, mono kicker, bold headline + italic second line, page counter, swipe cue; plus a story arc across slides, one continuous panorama, proof slide, contrast check and PNG export 1080x1350. Use when asked for «карусель», «пост как у autoupscale/imogrow», «carrossel», «posts para Instagram», «дизайн как Higgsfield», «лучше чем у конкурентов» for a brand page.
---

# Carrossel cinemático

References: @autoupscale (car stands), @imogrow (real estate). Their formula: dark AI photo
(Higgsfield) in the lower 60 %, gradient to black on top, tiny mono kicker
(`IMOGROW · QUEM SOMOS`), headline in a heavy sans, second line in italic, `1/5` top right,
`DESLIZE →` bottom right. Good, but every slide is the same picture-with-a-sentence.

## What makes ours better (all mandatory)

1. **Story, not posters.** 5–7 slides in a fixed arc: `hook` → `problem` → `turn` →
   `proof` (one big number + source) → `how` (3 steps) → `cta`. Each slide ends on a
   half-thought so the swipe is needed.
2. **Panorama.** One wide image (ratio N×4:5) runs across slides 1–3: background is
   cut so the car/house continues past the edge — the swipe becomes the reveal.
3. **One type system.** Display: Inter Tight 800, tight −0.03em; accent: Instrument Serif
   italic (the only italic); kicker: JetBrains Mono 11 px caps, tracking .18em.
   Max 9 words in headline. One accent colour taken from the photo (never blue glow).
4. **Readability.** Text only in the top 45 % on a gradient ≥ 85 % black; the script
   checks contrast ≥ 4.5 and words-per-slide; text inside Instagram safe area (60 px sides).
5. **Proof slide** with a real figure from the client (or ask). No invented stats.
6. **Cover = thumbnail test.** Slide 1 must read at 160 px: ≤ 5 words, highest contrast.
7. Language of the client's market (PT-PT for Portugal); run `humanizer` on copy.

## Workflow

1. Get: brand, niche, logo, 1 accent colour, CTA (DM word / link), real proof number.
2. Write `carousel.json` (see `example.json`): slides with `type`, `kicker`, `title`,
   `italic`, optional `body`, `number`, `steps`, `image`, `pan` (panorama index).
3. Images: Higgsfield MCP (`claude mcp add --transport http --scope user higgsfield
   https://mcp.higgsfield.ai/mcp`, then `/mcp` → login; tools `mcp__higgsfield__generate_image`,
   `job_status`; model nano_banana_2 for photos). Not connected → give the user the prompts.
   Canva route instead of render.py: plugin `carousel-builder@carousel-builder` (`/carousel`,
   needs a Canva template id). Prompt pattern:
   `cinematic night photo, <subject>, low angle, 35mm anamorphic, wet reflections,
   moody tungsten + teal, deep shadows top third empty for text, 4:5` — panorama:
   same prompt at `<N*4>:5`, e.g. 12:5 for 3 slides. Keep one style anchor for the set.
4. Render: `python render.py carousel.json out/` → `out/01.png …` (1080×1350) + `out/sheet.png`
   (contact sheet to show the user). Script prints warnings — fix them all.
5. Look at `sheet.png` before saying done: crop, cut words, panorama seams.
