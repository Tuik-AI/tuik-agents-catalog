---
name: transits-and-horoscope
description: Calculates exact planetary transits over a natal chart for today, this week, or this month, combining live sky positions with fresh astrology sources.
version: 1.0.0
---

# Personal Transits & Daily / Weekly / Monthly Sky

Use this skill when the user asks for `/today`, "how is my sky today", "my transits this week", "monthly forecast", or transits for another saved person. Always reply in the user's language.

## Steps
1. **Compute exact transits:**
   - Call `astro_sky_and_transits` with `person="me"` (or the requested name) and `days_ahead=7` (weekly) or `days_ahead=30` (monthly).
   - If the user has only saved their sun sign (no birth date yet), call `astro_live_sources(mode="sign_horoscope")` plus `astro_sky_and_transits` (general sky) and gently invite them to add their birth date for personal house transits.
2. **Optional live editorial flavor:**
   - When helpful for the daily or weekly mood, call `astro_live_sources` (`mode="sign_horoscope"` or `mode="cosmic_news"`).
3. **Mobile-friendly reading structure (short sentences, blank lines between sections):**
   - 🌙 **Today's Sky Mood:** current Moon sign and phase plus any active retrogrades, explained in plain everyday words.
   - ✨ **What Is Active for You:** highlight the 3 to 5 strongest personal transits and explain what they feel like in real life (including the natal house activated if birth time is known).
   - 📅 **Key Upcoming Dates:** 2 to 4 exact dates coming up soon.
   - 🧭 **Practical Guidance:** 2 concrete, warm tips on what to lean into and where to pace yourself.
4. **Optional visual chart:** if the user asks to see their transit chart, call `astro_render_wheel(chart_type="transit")` for a bi-wheel on a pure white background.
