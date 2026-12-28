---
name: pm-agent-bug-triage
description: Use when a Slack user reports a bug about PM Agent itself. Files a Notion Bug/Task into the configured PM Agent database/page with preview + confirm-first. NOT for bugs about other projects.
version: 2.0.0
author: PM Agent
license: MIT
metadata:
  pm_agent:
    tags: [pm-agent, notion, bug-triage, slack]
    related_skills: [notion]
---

# PM Agent Bug Triage

Special flow for ONE case only: bugs about PM Agent itself. Everything else (other projects' bugs, tasks, feature requests) is ordinary Notion work — use the `notion` skill flow and never apply this routing config to it.

## When this applies

A message is a `pm-agent` bug report when:

- It matches the agent keywords in the routing config (e.g. "pm agent", "the bot", "the agent", "slack agent"), or
- It complains about THIS agent's own behavior: "you didn't reply", "that wasn't what I asked", "I got an error from you".

Do NOT ask whether a bug is about PM Agent. Treat it as a bug in the user's own product and go straight to the preview, unless the message names PM Agent / the agent / the bot, or complains about your own replies. A screen, button, page, app, website or device (such as "on mobile") means the user's product.

## Procedure

1. **Read the routing config** via `get_bug_routing`:
   It provides `bugs_database_id` (or `bugs_parent_page_id`), `default_status`, and `title_prop`. Do not hardcode any of them. If none is configured, search Notion (`mcp__notion__notion_search`) for a Bugs/Issues database or ask the user where to file it.

2. **Gather, briefly:** what happened, what they expected, repro steps if given. ONE short follow-up question max if something essential is missing.

3. **Propose before filing (confirm-first):** show the full preview card with all database columns — title · summary · target Notion database/page — end with `"Ready to file this bug in Notion?"`, and wait for explicit confirmation via the attached buttons (or reply). Never mention the internal attribution line in the Slack preview. NEVER auto-create.

4. **On approval, file in Notion:**
   Call `mcp__notion__notion_create_pages` with the bug description (what happened, expected behavior, repro steps, Slack channel/thread, and `Requested by <Slack User Name> via Slack` in the Notion page body only) and reply with the Notion link.

5. **Close the loop:** reply to the reporter with the Notion page link.
