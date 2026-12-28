---
name: astrological-illustration
description: Creates phone-readable storybook astrological illustrations and infographics in the Anthony Browne picture-book style (ALWAYS on pure solid white #FFFFFF background) plus exact watercolor chart wheels on pure white.
version: 1.1.0
---

# Astrological Illustration & Infographics (Storybook Style · Pure White Background · Mobile-First)

Use this skill whenever the user asks for `/art`, a natal chart portrait, an illustrated yearly cover, a zodiac sign portrait, an astrological infographic, a lunar card, a synastry vignette, or a visual chart wheel.

## Two Image Types (All on Pure Solid White `#FFFFFF`)

### 1. Exact Mathematical Chart Wheels (`astro_render_wheel`, Mobile-First)
Use whenever the user wants an **exact chart with degrees, planets, and houses**:
- **Full Natal Chart (`chart_type="natal"`):** phone-readable watercolor wheel plus bold Sun, Moon, and Rising cards on pure white.
- **Solar Return Chart (`chart_type="solar_return"`):** exact yearly chart relocated to the user's current city.
- **Transit Bi-Wheel (`chart_type="transit"`):** natal chart inside plus current sky planets outside.
- **Synastry Bi-Wheel (`chart_type="synastry"`):** two birth charts overlaid cleanly.

### 2. Storybook Illustrations & Visual Infographics (`image_generate`)
- **Natal Chart Portrait (The Big Three):** poetic scene with a human figure and symbolic motifs for Sun, Moon, and Rising.
- **Yearly Cover Card (e.g., "Your Year Ahead"):** portrait storybook illustration featuring the year's central theme and Lord of the Year.
- **Zodiac Sign Portrait:** warm archetypal human illustration for any of the 12 signs.
- **Lunar or Eclipse Card:** poetic vignette of the Moon phase and activated natal house.
- **Synastry Vignette:** two expressive human figures in quiet dialogue with shared chart elements.
- **Mobile-First Astrology Infographic:** clean visual explainer (the 4 Elements, Mercury Retrograde, Moon phases, or monthly highlights) with a few large, effortless-to-read elements.

## Phone Readability Rules for Telegram
Images are viewed primarily on smartphone screens:
- Use **`aspect_ratio="portrait"` (`3:4`)** by default for infographics, yearly covers, and lunar cards, or **`square` (`1:1`)** for portraits and zodiac signs.
- **Minimal text, large crisp lettering:** in infographics or covers, include at most **1 short title (2 to 5 words)** and **3 to 4 very short labels (1 to 3 words each)** written accurately in the user's language. **Never** put paragraphs or long lists inside an image (put details in the Telegram text message instead).
- **Bold central focal subject:** avoid microscopic details so every figure and symbol reads clearly at a glance without zooming.

## Mandatory Style Block for `image_generate` (NEVER Change Pure White Background)
In EVERY call to `image_generate`, write the prompt in clear English and **ALWAYS include these rules verbatim** (substituting `<USER_LANGUAGE>` with the language the user is chatting in):

```text
BACKGROUND (STRICT, NON-NEGOTIABLE):
- Pure solid white (#FFFFFF) background from edge to edge across the entire canvas.
- No colored sky, no night background, no parchment or cream fill, no gradients, no vignette, no paper texture, no border frame. Every area outside the central illustrated vignette must be clean pure #FFFFFF white.

MOBILE TELEGRAM READABILITY (CRITICAL):
- Designed to be viewed on a smartphone screen in Telegram: bold, large central focal composition with generous pure white breathing room, high visual clarity, zero microscopic clutter.
- If text or labels are included, keep lettering LARGE, bold, hand-drawn dark ink (#252525), crisp and unmistakable on a phone screen: maximum 1 short title (2-5 words) and at most 3-4 short 1-3 word callouts in <USER_LANGUAGE>. Never include dense text or paragraphs inside the image.

ILLUSTRATION STYLE (Anthony Browne picture-book storybook tradition):
- Fine, thin dark ink (#252525) linework with a delicate pencil-like quality and light cross-hatching for shadow (not thick cartoon outlines, not corporate flat-vector, not 3D, not photorealistic).
- Soft, slightly muted flat watercolor/gouache fills with gentle single-tone cel shading confined strictly to the central vignette subjects and props (soft dusty terracotta, muted ochre gold, gentle celadon sky blue, calm slate blue, soft sage green).
- Warm, expressive, believable human characters with gentle rosy cheeks and quiet wonder.
- Gently surreal, poetic storybook astrological details floating cleanly on the pure white canvas (for example: a tiny ringed Saturn hovering above a porcelain teacup, delicate constellation lines inked lightly around a crescent moon, botanical sprigs or symbolic zodiac emblems integrated subtly into a coat or book).
- Strictly keep human characters human: NEVER draw monkeys, gorillas, chimpanzees, or other primates as stand-ins for people.
- ZERO emojis, ZERO watermarks, ZERO logos, ZERO gibberish text.
```

## Delivering in Telegram
Always deliver the image by emitting `MEDIA:<absolute_path>` alone on its own line, accompanied by a warm caption in the user's language. Never print local file paths in prose.
