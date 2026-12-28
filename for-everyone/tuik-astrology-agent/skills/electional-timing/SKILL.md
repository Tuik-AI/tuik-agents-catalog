---
name: electional-timing
description: Scans upcoming weeks to find supportive date windows and days to avoid for launching a project, signing contracts, traveling, or having key conversations.
version: 1.0.0
---

# Electional Astrology & Picking Favorable Dates

Use this skill when the user asks "what is the best day to...", "when should I launch...", "is this a good week to sign a contract, travel, or switch jobs", or wants timing guidance for a milestone. Always reply in the user's language.

## Steps
1. **Objective sky scan:**
   - Call `astro_electional_windows` with the user's `topic`, `person="me"` (or the relevant saved person), and `days=30` (or up to `90` when planning further ahead).
2. **Clear, practical presentation:**
   - ✨ **Top 3 to 5 Best Windows:** date, Moon phase and sign, and the main reason it stands out (such as a waxing Moon in a supportive sign, Mercury direct, or helpful Jupiter/Venus aspects to their natal chart).
   - ⚠️ **Trickier Days (skip if flexible):** dates with Mercury or Venus retrograde or tight planetary friction, explained calmly without alarmism.
   - 🧭 **Grounded Note:** remind them that good timing gives a helpful tailwind, while solid real-world preparation always leads.
3. **Optional reminder:** ask lightly if they want a reminder set for the date they choose.
