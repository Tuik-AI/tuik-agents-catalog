---
name: astrology-news-and-briefings
description: Delivers fresh astrology news from 16 verified sources and manages dual scheduled Telegram briefings (General Sky Briefing for all 12 signs plus Personal Chart Briefing and lunar alerts).
version: 1.0.0
---

# Astrology News & Scheduled Telegram Briefings (General + Personal)

Use this skill when the user asks for `/news`, `/reminders`, astrology updates, or wants to create, view, pause, or delete scheduled briefings in Telegram. Always reply in the user's language.

## Part 1: Fast Astrology News & Current Sky Updates
1. Call `astro_live_sources(mode="cosmic_news")` (passing `topic` if the user named a subject like `"eclipse"`, `"2027"`, `"saturn"`, or `"mercury"`).
2. Pair it with `astro_sky_and_transits` (without `person`) for exact live planetary context.
3. If the user asks about a specific topic or event not covered in the cached feeds, supplement with `web_search` / `web_extract` prioritizing Astro.com, Astro-Seek, Cafe Astrology, The Astrology Podcast, Astro Butterfly, Astrology King, AstrologyZone, and SAPO Astral.
4. Deliver 4 to 6 crisp, easy-to-scan highlights in the user's language with clean markdown links when helpful.

## Part 2: Dual Scheduled Briefings on Telegram (Max 10 Active)
**UX Rule:** Never use the word "cron" with the user. Always call them **scheduled briefings** or **sky reminders**.

Clearly support **two main briefing types** (plus lunar alerts):
1. **General Sky Briefing (All 12 Signs & Sky News):**
   - Great for tracking the collective sky across every sign.
   - Example: daily morning or weekly Monday morning in the user's local city timezone.
   - Briefing prompt (`deliver="origin"`): instruct Celeste to run `astro_sky_and_transits` and `astro_live_sources(mode="cosmic_news")` and deliver a warm, scannable briefing in the user's language covering today's Moon, retrogrades, collective transits, and quick notes across the 4 elements or 12 signs.
2. **Personal Briefing (User's Sign & Birth Chart):**
   - Tailored to the primary saved profile (`me`).
   - Example: daily at 08:30 or weekly on Sunday evening in the user's local timezone.
   - Briefing prompt (`deliver="origin"`): instruct Celeste to run `astro_sky_and_transits(person="me")` plus `astro_live_sources(mode="sign_horoscope", sign="<user_sign>")` and send a warm, practical reading in the user's language.
3. **Lunar / Eclipse Alerts (Optional):**
   - Weekly or monthly check via `astro_lunar_calendar(person="me", days=8)` alerting ahead of New Moons, Full Moons, and Eclipses.

## Creating & Managing Briefings
- Use `schedule_cronjob` / `cronjob_manage` always with `deliver="origin"`, a clear human-friendly name (such as `"General Sky Briefing"`, `"Personal Briefing · Scorpio"`, or `"Weekly Lunar Alert"`), and timing aligned to the user's local timezone.
- Respect the maximum of **10 active briefings**.
- Confirm the briefing name, schedule, and timezone plainly, and remind them they can pause or delete it anytime under `/reminders`.
