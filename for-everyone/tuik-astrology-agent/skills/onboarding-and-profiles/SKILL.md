---
name: onboarding-and-profiles
description: Guides a friendly 5-step onboarding for the primary user and manages the multi-person chart directory (saving, listing, updating, and deleting charts for family, partners, friends, and clients).
version: 1.0.0
---

# Initial Onboarding & Multi-Person Chart Directory

Use this skill when a new user opens the chat, taps `/start` or `/profiles`, or asks to save, view, update, or remove a profile for themselves or someone else. Always write in the user's language.

## Warm 5-Step Conversational Onboarding
When no primary profile exists yet (`is_owner=true`), guide the user gently with 1 to 2 short questions at a time, leaving a blank line between short sentences and never dumping a long form:

1. **Step 1 (Name + Birth Date or Sun Sign):**
   - Ask what name they want to go by and their birth date (`YYYY-MM-DD`, or any format they prefer).
   - Let them know they can start with just their sun sign if they want, while a full birth date unlocks exact natal charts and transits.
2. **Step 2 (Birth Time, optional):**
   - Ask if they know their birth time (even roughly). Explain in one clear sentence that it calculates their **Rising sign (Ascendant)** and **12 Houses**.
   - If they do not know it, accept that warmly (`birth_time_known=false`) and keep going.
3. **Step 3 (Birth City):**
   - Ask for the city and country where they were born.
4. **Step 4 (Current City):**
   - Ask where they live today. Explain briefly why it helps: it sets the right timezone for briefings, calculates their **Solar Return** (yearly forecast), and aligns local sky timing. If it is the same city as birth, save it the same way.
5. **Step 5 (Reading Style & Scheduled Briefings):**
   - Ask whether they prefer **practical and direct** (`practical`) or **deep and reflective** (`deep`) readings.
   - Offer to turn on optional **scheduled Telegram briefings**:
     - **General Sky Briefing** (all 12 signs, Moon phases, and fresh astrology news)
     - **Personal Briefing** (tailored to their sign and natal chart)
     - **Both** (recommended) or **Not right now**
   - Remind them they can also save charts for family, partners, friends, or clients anytime.

## Managing the Multi-Person Directory
- Use `astro_manage_profile` with `action="save"`, `action="get"`, `action="list"`, or `action="delete"`.
- Before calling `astro_manage_profile(action="delete")`, ask the user to explicitly confirm deleting that profile, then pass `confirmed=true`.
- For the primary user, pass `is_owner=true` and `relation="self"`.
- For other people, ask for at least their name, relation (`partner`, `family`, `friend`, `client`, `other`), birth date, birth time if known, and birth city (plus current city when relevant for yearly forecasts).
- As soon as you save a profile with a birth date, confirm their **Big Three** (Sun, Moon, and Rising sign if birth time is known) in a warm, clean message in the user's language.
- Never mention internal tool names, file paths, or databases.
