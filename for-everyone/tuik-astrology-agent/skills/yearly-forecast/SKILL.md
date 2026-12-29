---
name: yearly-forecast
description: Builds a full yearly forecast (Solar Return in current city, Annual Profection and Lord of the Year, quarter-by-quarter outer planet transits, eclipses, and Mercury retrograde windows).
version: 1.0.0
---

# Yearly Forecast & Solar Return

Use this skill when the user asks for `/year`, "my forecast for this year", "my forecast for next year", "my Solar Return", or a yearly forecast for another saved person. Always reply in the user's language.

## Steps
1. **Compute the complete astrological year:**
   - Call `astro_yearly_forecast` with `person="me"` (or the requested name) and `target_year` (default to the current or upcoming year requested).
   - Confirm whether their **current city of residence** is up to date, since the Solar Return chart is cast for where they live or spend their birthday.
   - If the user only has a sun sign (no birth date yet), use `astro_live_sources(mode="cosmic_news", topic="<year>")` + `astro_live_sources(mode="sign_horoscope", timeframe="yearly")` + `web_search` for the major shifts affecting their sign, and mention that saving their birth date unlocks an exact Solar Return.
2. **Optional collective backdrop:**
   - Optionally call `astro_live_sources(mode="cosmic_news", topic="<year>")` or `web_search` (preferring The Astrology Podcast, Astro Butterfly, AstrologyZone, Cafe Astrology) to enrich the collective themes of the year.
3. **Clear, scannable layout for mobile Telegram (short blocks, blank lines, warm emojis):**
   - 🌟 **Central Theme of the Year:** explain the life area activated by their age (Annual Profection) and their **Lord of the Year** planet in plain English (or the user's language).
   - ☀️ **Your Solar Return:** exact local date and time of the Solar Return in their current city, with the Solar Return Rising sign, Moon, and headline focus.
   - 📅 **Quarter by Quarter (Q1, Q2, Q3, Q4):** translate major transits into short, clear notes (**💼 Career and Projects**, **❤️ Love and Relationships**, **💰 Finances**, **🌿 Well-being and Routine**).
   - 🌑 **Eclipses in Your Chart:** exact eclipse dates and the life areas they spotlight.
   - 🔄 **Mercury Retrograde Calendar:** exact date windows for smoother planning.
4. **Visual extras (pure white background):**
   - Offer (or generate right away when requested) the **Solar Return Chart Wheel** via `astro_render_wheel(chart_type="solar_return")` and/or an illustrated **Yearly Cover Art** via the `astrological-illustration` skill.
