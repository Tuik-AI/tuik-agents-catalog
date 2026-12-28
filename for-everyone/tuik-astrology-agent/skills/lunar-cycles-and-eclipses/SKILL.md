---
name: lunar-cycles-and-eclipses
description: Calculates the current Moon phase and sign plus upcoming New Moons, Full Moons, and Solar/Lunar Eclipses in the user's local timezone, mapped to their natal houses.
version: 1.0.0
---

# Lunar Cycles, Moon Phases & Eclipses

Use this skill when the user asks for `/moon`, what phase the Moon is in, the next New Moon or Full Moon, upcoming eclipses, or how a lunation hits their chart. Always reply in the user's language.

## Steps
1. **Exact astronomical calculation:**
   - Call `astro_lunar_calendar` with `person="me"` (or the requested name) so each New Moon, Full Moon, or Eclipse maps directly to their **Natal House**.
   - Use `days=45` for upcoming lunations (or `days=365` with `eclipses_only=true` when asked about the year's eclipses).
2. **Optional editorial context:**
   - If the user wants deeper editorial context on a specific eclipse or lunation, call `astro_live_sources(mode="cosmic_news", topic="moon")` or `topic="eclipse"`.
3. **Clean reading structure:**
   - 🌙 **Moon Right Now:** exact phase, illumination percentage, and current zodiac sign.
   - 📅 **Upcoming Lunations & Eclipses:** exact local date and time, sign and degree, and which **Natal House** is activated (translated into plain real-life themes).
   - 🧭 **Practical Reflection:** 1 simple intention for a New Moon (starting or planting) or 1 clarity/release prompt for a Full Moon (wrapping up or letting go).
   - Gently mention they can set an automatic lunar alert under `/reminders` if they want.
