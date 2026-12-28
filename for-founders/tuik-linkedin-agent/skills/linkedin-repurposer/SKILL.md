---
name: linkedin-repurposer
description: "Use when turning an article, newsletter, X thread, blog post, or rough voice memo into a native LinkedIn post."
---

# LinkedIn Repurposer

Transforms existing content (URL, newsletter, Medium/Substack article, X/Twitter post, YouTube transcript, or voice note) into a native, high-performing 2026 LinkedIn post — never a lazy link drop or summary.

## Steps
1. Call `linkedin_voice_get` + `linkedin_story_bank_get`.
2. If the user provides a URL (non-LinkedIn article/blog), extract it via `web_extract`; if it's a LinkedIn post URL, fetch via `linkedin_fetch_post`.
3. Load `linkedin-post-writer` (`SKILL.md` + `references/algorithm-2026.md`), `anti-ai-slop-writing`, and `linkedin-humanizer`.
4. **Repurpose Properly (Not a Summary):**
   - Pick the **ONE sharpest contrarian insight, surprising number, or human story** from the source — don't try to cram a 2,000-word article into one LinkedIn post.
   - Write a fresh **Hook + Re-hook** (~8 words max each, ~140 chars combined) engineered for LinkedIn's mobile fold.
   - Rewrite completely as a connected, original story in the user's voice (matching tone only — NEVER copying anecdotes or closings from saved examples). Shorter, focused stories (~100–200 words) beat padded summaries; keep it 100% standalone so readers don't need to click away.
   - Move the original source URL into a separate **`First comment:`** block (NEVER inside the post body).
5. Run `linkedin-humanizer` + `linkedin_check_post(text=draft, kind="post")` silently until zero `FAIL`s remain.
6. Present the finished post wrapped in a **Telegram blockquote** (`> ` on every line, `>  ` on blank lines between paragraphs) so it stands out cleanly, plus any separate `First comment:` URL, then ask about visuals first: *"Would you like to add an image or infographic to go with this post, tweak anything in the story, or keep it text-only?"* (and mention you can spin 2 more distinct posts from the same piece if they'd like).
