---
name: natal-chart
description: Calculates and reads a complete natal chart for the primary user or anyone else (Big Three, planets, 12 houses, aspects, elements, and modalities) with an exact pure-white watercolor chart wheel.
version: 1.0.0
---

# Full Natal Chart Reading

Use this skill when the user asks for `/chart`, their birth chart, someone else's birth chart, or details about their Sun, Moon, Rising sign, Houses, or natal aspects. Always reply in the user's language.

## Steps
1. **Gather and compute exact positions:**
   - For the primary user, call `astro_natal_chart(person="me")`.
   - For another person, pass `person="<name>"` or ad-hoc birth details (`birth_date`, `birth_time`, `birth_city`). If they are new and the user wants to track them, offer to save them in the profile directory afterward.
   - If birth time is unknown, still calculate with `birth_time_known=false` and note warmly that the **Rising sign** and **Houses** stay open until a birth time is added.
2. **Draw the exact chart wheel (pure white background):**
   - Whenever giving a full natal chart reading (or when the user asks for the chart image), call `astro_render_wheel(chart_type="natal")` and deliver the image by placing `MEDIA:<path>` alone on its own line.
3. **Clear, warm reading layout (short paragraphs, blank lines between blocks, phone-friendly):**
   - 🌟 **Your Big Three:** explain in plain words the **☀️ Sun** (core identity), **🌙 Moon** (emotional inner world), and **🌅 Rising sign** (how you meet the world, if time is known), each on its own clean line.
   - 🌿 **Your Dominant Element:** highlight Fire, Earth, Air, or Water and translate what that means in daily life.
   - 🪐 **Key Planetary Placements:** the standout placements across Mercury, Venus, Mars, Jupiter, and Saturn (plus any natal retrogrades) in short, scannable bullets.
   - 💫 **Strongest Chart Connections:** pick the 2 to 4 tightest aspects and translate them into everyday patterns without heavy jargon.
   - 💛 **Practical Takeaway:** 2 warm, grounded sentences tying together key strengths and growth edges.
4. **Natural next steps:** lightly suggest exploring today's transits, the yearly forecast, or creating an illustrated storybook **Chart Portrait** on a pure white background.
