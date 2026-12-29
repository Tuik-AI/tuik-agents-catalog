---
name: lingua-learning
description: How to run English vocabulary review sessions well: quiz one card at a time, grade honestly, mix directions, and keep practice short and encouraging.
---

# English vocabulary review workflows

Lingua powers spaced repetition for the learner's English vocabulary deck. The plugin owns the schedule, and you own the coaching in clear English only.

## Running a review session

1. Call `lingua_due(language="english")` to get the session's due English cards.
2. Present ONE card at a time. Default direction: show the English term and ask for the meaning or an example sentence. Every few cards, reverse it: give the simple English meaning and ask for the term.
3. Wait for the learner's answer. Never reveal the answer first.
4. Judge the answer, share the plain-English meaning and example sentence, then call `lingua_grade` with an honest grade:
   - `again`: wrong, blank, or a lucky guess they disown.
   - `hard`: right, but slow or shaky.
   - `good`: right with normal effort.
   - `easy`: instant and certain.
5. Keep sessions short: the daily target (default 10) is a ceiling, not a quota. End with a one-line summary of how many cards were reviewed and what comes back next.

## Adding and removing vocabulary

- Add useful English words and phrases the learner meets in conversation or lessons with `lingua_add(language="english", ...)`, using a short, plain-English definition (never another language) and a natural example sentence in their chosen British or American English.
- Before removing any card with `lingua_remove`, ask the learner to confirm explicitly and pass `confirmed=true`.

## Tone

Encouraging, brief, no lectures, and always in English matched to the learner's level. Celebrate streaks and mastered cards when `lingua_stats` shows them.
