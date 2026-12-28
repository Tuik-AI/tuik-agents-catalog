---
name: synastry-and-compatibility
description: Compares birth charts of two people (romantic, friendship, family, or business synastry) or quick zodiac sign compatibility, with an optional bi-wheel chart and pure-white storybook illustration.
version: 1.0.0
---

# Synastry & Compatibility Between Two People or Signs

Use this skill when the user asks for `/synastry`, compatibility between themselves and someone else, synastry between two people, or quick sign-to-sign compatibility. Always reply in the user's language.

## Steps
1. **Identify both charts:**
   - If both people are saved in the directory (or the user provides birth dates and cities), call `astro_synastry` with `person_a` and `person_b` (or `b_birth_date`, `b_birth_time`, `b_birth_city`).
   - If the user only knows the sun signs (for example, "Aries and Scorpio"), give an honest, grounded reading based on elements, modalities, planetary rulers, and classic dynamics, and mention warmly that full synastry with Moon, Venus, and Mars gets much sharper with birth dates.
2. **Warm, clear structure (blank lines between short blocks):**
   - ✨ **Overall Dynamic:** balance between flowing, intense, and growth-edge aspects.
   - 🌙 **Emotional & Affectionate Chemistry (Moon and Venus):** how they care for each other and express warmth.
   - 🔥 **Spark & Momentum (Venus, Mars, and Sun):** attraction, pacing, and shared drive.
   - 💬 **Communication & Everyday Rhythm (Mercury and Houses):** where things click naturally and where patience helps.
   - 🪐 **Long-Term Glue & Growth Advice (Saturn and Jupiter):** what holds the bond steady plus one practical takeaway for both.
3. **Visual extras (pure white background):**
   - Offer (or generate when requested) the **Synastry Bi-Wheel** via `astro_render_wheel(chart_type="synastry")` and/or a **Relationship Vignette Illustration** via `astrological-illustration`.
