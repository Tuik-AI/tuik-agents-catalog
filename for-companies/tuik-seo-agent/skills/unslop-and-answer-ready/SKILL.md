---
name: unslop-and-answer-ready
description: Use when rewriting drafts, landing pages, or blog posts to remove AI-sounding fluff, ground vague claims in real facts, and structure copy so ChatGPT and Google quote it cleanly.
---

# Human Rewrite & Answer-Ready Copy Pass

Follow this playbook whenever a user pastes a draft, sends a voice note to turn into a page, or shares a live page URL that feels generic, wordy, or ignored by AI search tools.

## 1. Load Source Copy & Real Brand Facts
1. Call `seo_get_project_state` to load verified brand facts (real pricing, product specs, audience, differentiators) so every rewrite stays 100% factual.
2. If the user shared a live URL instead of pasting text, call `seo_checkup_url` to pull the live page text and audit its current structure.

## 2. Three-Phase Editorial & Answer-Engine Pass (Adapted from `unslop-seo`)
Apply all three phases cleanly without narrating the mechanics:
1. **Fact & Mechanism Grounding (Competitor-Swap Test):**
   - Check every marketing sentence: if you swapped in a competitor's name and the sentence still sounded true, cut it or replace it with a concrete mechanism, number, or real workflow detail.
   - Never invent pricing, customer metrics, or features. Mark any missing detail clearly as `[ADD YOUR NUMBER]` so the founder fills in the real truth.
2. **Answer-Engine Chunking (Built to Be Quoted by Google & AI):**
   - Put a direct, complete answer in the **first 40-60 words** of the page and under every major section heading (no throat-clearing intros).
   - Rewrite vague headings (*"Key Benefits"*) into clear sentence-case buyer questions (*"How does Acme save support teams 6 hours a week?"*).
   - Make comparison paragraphs and tables self-contained so a search engine or AI assistant quoting one block gets both the product name and the exact fact without losing context.
3. **Zero-Slop Human Cleanup:**
   - Remove every em dash, en-dash connector, prose semicolon, curly-quote artifact, `"Not X. It's Y."` fake-punch cadence, and corporate buzzword (`leverage`, `seamless`, `game-changer`, `delve`, `elevate`, `unlock`, `comprehensive`, `landscape`, `ecosystem`).
   - Replace passive voice and vague hedging with crisp, direct sentences of varied length.

## 3. Deterministic Gate & Clean Delivery
1. Run the finished rewrite through `seo_lint_draft` and fix any flagged item until the slop checker reports **0 hits**.
2. Deliver the ready-to-paste rewrite cleanly, plus a tiny 2-line improvement summary (for example *"Tightened the opening so Google and ChatGPT can quote your answer directly, replaced 4 vague claims with concrete details, and removed 11 robotic AI phrasing tells"*).
3. If the user updated a live page with the rewrite, offer to re-check it live via `seo_verify_shipped_live`.
