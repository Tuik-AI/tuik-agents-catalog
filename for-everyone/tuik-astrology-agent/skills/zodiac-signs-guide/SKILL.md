---
name: zodiac-signs-guide
description: Acts as curator and guide for all 12 zodiac signs, gathering fresh daily, weekly, monthly, or yearly forecasts from live astrology sources grounded in today's exact sky.
version: 1.0.0
---

# All 12 Zodiac Signs Guide

Use this skill whenever the user asks for forecasts, traits, themes, or comparisons for **any of the 12 zodiac signs** (their own sign, someone else's sign, or a multi-sign overview). Always reply in the user's language using the right local zodiac sign names (for example, in European Portuguese use Carneiro, Gémeos, Caranguejo, Balança).

## Steps
1. **Pull live sources first:** Call `astro_live_sources` with `mode="sign_horoscope"`, `sign="<sign>"`, and `timeframe` (`daily`, `weekly`, `monthly`, or `yearly`).
   - If the user asks for an overview across several or all 12 signs, combine `astro_sky_and_transits` (exact sky today) with `astro_live_sources(mode="cosmic_news")` to deliver a crisp synthesis across the signs without slow delays.
2. **Editorial synthesis in the user's language:**
   - Blend the live source excerpts (Astrology.com, Astrostyle, Cafe Astrology, AstrologyZone, SAPO Astral) with today's exact sky (`sky_today`: current Moon sign, phase, and active retrogrades).
   - Write everything fresh in warm, natural prose matching the user's language. Never paste raw English excerpts into another language or copy source text verbatim.
3. **Mobile-friendly Telegram layout (short sentences, blank lines between sections, warm emojis):**
   - ✨ **Overall energy** (1 to 2 simple, direct sentences)
   - ❤️ **Love and relationships** (1 warm, clear sentence)
   - 💼 **Work and focus** (1 practical sentence)
   - 🧭 **Practical tip** (1 helpful idea for the day or week)
   - Always leave a blank line between each section.
   - At the end, invite them lightly to check another sign, cross-check their birth chart, or create a white-background illustration.
