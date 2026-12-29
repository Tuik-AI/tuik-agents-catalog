# Founder & Company LinkedIn Image Prompt Playbook

Adapted from LinkedIn visual best practices and *15 AI Prompts for LinkedIn Post Images That Get Clicks* (Jay Kim, 2026), tuned specifically for **founders, executives, and B2B companies** on `black-forest-labs/flux-3-1-image`.

---

## Core Visual Standards for LinkedIn (2026)

| Principle | Do This | Avoid This (AI Slop) |
|-----------|---------|----------------------|
| **Authenticity** | Candid documentary / editorial photography, natural window light, slight lens grain, lived-in desk details | Glossy 3D renders, "8k ultra-detailed", hyper-saturated teal/orange neon |
| **People** | 1–2 people max, caught mid-action (listening, writing, walking, pointing at whiteboard) | Posed groups staring at camera with uncanny AI teeth/smiles |
| **Environment** | Specific real startup/corporate spaces (glass boardroom, warm co-working brick, quiet late-night office, sunlit terrace) | Generic floating gradient voids, sci-fi holograms, fake futuristic offices |
| **Color Palette** | Warm neutrals, deep navy/slate, muted terracotta, architectural concrete & timber | Neon magenta, rainbow charts, stock-photo over-contrast |
| **Text Hygiene** | Always append `no text, no logos, no watermarks, no readable screen content` (unless using user's explicit product/logo reference) | Asking for headlines/labels inside a photograph |

---

## Prompt Templates by Founder / Company Post Type

Customize every bracketed detail (`[setting]`, `[wardrobe]`, `[lighting]`, `[mood]`) to match the user's exact industry, geography, and post tone.

### 1. Founder & Leadership Reflections

1. **The Executive Decision Moment** *(hard choices, pivots, macro takes, layoffs/restructuring)*
   > senior founder in a thoughtful mid-moment near a floor-to-ceiling office window overlooking a city skyline, late afternoon golden light, tailored dark blazer or knit sweater, hands resting near chin in quiet contemplation, soft depth of field blurring the cityscape, candid editorial portrait photography, warm ambient lighting, natural skin texture, no text, no logos

2. **The Builder's Whiteboard** *(early-stage startup lessons, strategy shifts, product architecture)*
   > founder in an early-stage startup office or sunlit studio, glass or matte whiteboard behind them with faint out-of-focus hand-drawn diagrams, purposeful lived-in desk with notebooks, casual smart-casual attire, caught mid-thought reviewing handwritten notes, natural side daylight, candid documentary photography, warm grounded tones, no readable text, no logos

3. **The Late-Night Push** *(grit, shipping deadlines, behind-the-scenes founder reality)*
   > entrepreneur working alone in a quiet modern office after hours, single warm desk lamp illuminating a productive desk with a notebook and laptop, subtle screen glow, blazer draped over chair, focused determined expression looking at work rather than camera, atmospheric moody photojournalism, natural shadows, no readable text, no logos

4. **The Quiet Milestone / Pause** *(company anniversary, funding announcement, personal turning point)*
   > founder standing beside a clean modern conference table in a bright sunlit office, relaxed confident posture mid-moment rather than posed, warm morning window light from one side, minimal architectural background with warm wood and glass, editorial lifestyle photography, subtle depth of field, no text, no logos

---

### 2. Company Culture, Hiring & Team Moments

5. **The Working Session (2–3 People Max)** *(cross-functional alignment, shipping together, engineering/product sync)*
   > two colleagues at a standing desk in a modern sunlit office engaged in genuine discussion, one gesturing toward a blurred whiteboard sketch while the other listens attentively, candid documentary angle from slightly behind shoulder, natural window light, warm casual-professional attire, editorial photography, no text, no logos

6. **The Hiring / Advisory Conversation** *(talent bar, interview philosophy, founder coaching)*
   > two professionals seated across a light wood table in a quiet glass-walled meeting room, mid-conversation body language showing active listening and engagement, notebook and ceramic coffee cups on table, soft natural daylight, shallow depth of field blurring the background, corporate editorial photography, no text, no logos

7. **The Hybrid / Remote Deep-Work Setup** *(async culture, distributed teams, remote productivity)*
   > founder or operator working from a calm architectural home office, dual screens blurred softly in side view, large window casting natural morning light, organized wooden desk with paper notebook and coffee mug, mid-action reaching for pen, warm neutral interior palette, natural lifestyle photography, no text, no readable screen content, no logos

---

### 3. B2B Insights, Data & Strategy

8. **The Strategy Table Flat-Lay** *(playbooks, GTM planning, quarterly reviews, pricing frameworks)*
   > top-down architectural flat lay on a matte conference table during a leadership strategy session, printed unlabeled chart sheets, bound notebooks, pens, and two hands resting near corners of paper documents in discussion, warm overhead architectural lighting, clean minimal corporate aesthetic, no screens, no readable text, no logos

9. **The Contrarian Architecture Shot** *(challenging industry orthodoxy, standalone opinion pieces)*
   > lone executive walking or standing thoughtfully inside an expansive minimalist modern glass and concrete atrium, framed with generous architectural negative space emphasizing independent thinking, cool daylight balanced with warm interior accents, wide-angle editorial portrait photography, no text, no logos

10. **The Data & Operator Focus** *(metrics breakdowns, revenue findings, AI benchmark posts)*
    > focused operator working at a clean dark desk with warm ambient desk lamp glow, large out-of-focus monitor in background showing soft abstract chart shapes, late afternoon light mixing gently with warm workspace lighting, hands resting on keyboard, candid editorial photography, shallow depth of field, no readable text on screen, no logos

---

### 4. Product, Launch & Customer Stories

11. **The Product Workspace Hero** *(product launches, SaaS/hardware reveals, "why we built this")*
    > minimalist industrial studio photograph of [product / device / laptop showing clean abstract interface] resting on warm brushed oak desk beside a linen notebook, soft directional morning sunlight casting crisp long shadows, clean breathing room on one side for visual balance, editorial commercial photography, high material realism, no invented text, no fake logos

12. **The Client / Founder Coffee Chat** *(customer discovery, partnerships, sales lessons)*
    > candid documentary shot of two founders talking over espresso at a quiet minimalist cafe or hotel lobby table, natural morning light through glass facade, authentic relaxed expressions mid-conversation, subtle bokeh background, warm grounded film tones, 35mm editorial photography look, no text, no logos

13. **The Workshop / Founder Teaching Moment** *(training teams, advisory workshops, community talks)*
    > founder speaking naturally beside a warm wood podium or workshop table to a small attentive group softly blurred in the foreground, natural ambient room light, authentic hand gesture mid-explanation rather than staged stage lighting, documentary corporate photography, no text, no logos

---

## Reference-Image Prompt Recipes (For `black-forest-labs/flux-3-1-image`)

When the user drops reference photo(s) in chat, append these exact instructions to the chosen scene prompt:

- **Founder Portrait Reference (`image_url` = user headshot/selfie):**
  > Use the person from the reference image as the founder/subject: strictly preserve their exact facial structure, age, hair, glasses/beard if present, and natural likeness. Place them naturally in the scene with consistent directional lighting, candid mid-action posture (not staring stiffly at the camera unless portrait-style requested), and realistic skin texture.

- **Product / Device / Packaging Reference:**
  > Feature the exact physical product/interface shown in the reference image without altering its proportions, colors, or hardware details. Integrate natural reflections and shadows matching the desk surface and daylight direction.

- **Company Brand Palette / Office Vibe Reference:**
  > Match the exact color palette, architectural textures, wood/stone/metal finishes, and mood of the reference image while keeping the composition uncluttered and authentically photographed.

---

## Fast Troubleshooting Checklist
- Looks too "AI plastic" -> add *"35mm editorial photography, natural skin pores, slight window light falloff, subtle film grain, candid moment"*.
- Too dark/dramatic for LinkedIn -> shift to *"bright morning architectural daylight, warm neutral interior, clean minimal background"*.
- User wants numbers/frameworks on the graphic itself -> switch immediately to **`linkedin-infographic`** instead of photorealistic prompting!
