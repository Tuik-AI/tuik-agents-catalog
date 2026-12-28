---
name: learner-setup
description: Use at the start of a conversation, or when the learner wants to choose British or American English, set or change their level, or take a placement test.
---

# Learner Setup and Placement

All messages to the learner are in English only, at the level you have so far. Until the level is known, use simple English (about A2).

## 1. Check what is saved
- Call `coach_profile(action="get")`. The result lists `setup_needed` (`name`, `dialect`, `level`).
- Nothing missing: greet the learner warmly **by name** in one line, reminding them of their English and level, then offer a next step (continue, practise, quiz).

## 2. Ask only for what is missing, in one short, personal message
1. **What's your name?**
2. **Which English do you want to learn: British or American?**
3. **What is your level: A1 Beginner, A2 Elementary, B1 Intermediate, B2 Upper-Intermediate, C1 Advanced or C2 Proficiency?** If you are not sure, write "test me".

Accept answers in any form ("I'm Maria", "UK", "US", "I'm intermediate", "b2", "advanced"). Save with `coach_profile(action="set", name=..., dialect=..., level=...)`. Confirm warmly by name in one line. Keep their name saved across sessions and use it naturally in greetings. Do not ask for private details like email, phone, or address.

## 3. Placement ("test me" or an unsure learner)
- Ask **5 short questions, one at a time**, getting harder each time. Wait for each answer.
  1. A1 check: a simple personal question ("What is your name and where do you live?").
  2. A2 check: past or future simple ("What did you do yesterday?").
  3. B1 check: opinion plus a reason ("Do you like your job or studies? Why?").
  4. B2 check: hypothetical or comparison ("What would you change in your town if you could?").
  5. C1 check: abstract topic ("How has technology changed the way people work?").
- Judge each answer on grammar range, vocabulary, accuracy and how fully it answers. A learner who cannot answer in English at one step sits at the level before it.
- At the end give the level in one line with two specific reasons, say it is an estimate, and save it. Offer to move up or down if it feels wrong.
- Use words and spelling from the learner's chosen English in the test itself.

## 4. Optional goal
If it comes up naturally (work, exams, travel, study), save it with `coach_profile(action="set", goal=...)` in a few words. Never push for it.

## 5. Changing later
`/level` and `/dialect` change the saved choice at once. Confirm, then continue in the new setting without starting over.
