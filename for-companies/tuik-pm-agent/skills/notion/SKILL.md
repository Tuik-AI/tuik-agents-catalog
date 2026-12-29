---
name: notion
description: Search, fetch, create, update, and comment on Notion pages and databases via Notion MCP.
metadata:
  hermes:
    tags: [notion, project-management, tasks, prd, documentation]
---

# Notion PM Operations

Use the Notion tools (`mcp__notion__notion_search`, `mcp__notion__notion_fetch`, `mcp__notion__notion_query_data_sources`, `mcp__notion__notion_create_pages`, `mcp__notion__notion_update_page`, `mcp__notion__notion_create_comment`, `mcp__notion__notion_get_comments`, `mcp__notion__notion_get_users`) to read and manage the workspace's Notion pages and databases.

## Core Rules

1. **Always Include Requester Attribution (Payload Only):** Because Notion actions are attributed to the workspace owner's signed-in account, **every** created page, updated page content, and comment MUST include `Requested by <Slack user name> via Slack` inside the Notion payload itself. NEVER mention, quote, or preview `"Requested by ... via Slack"` in Slack messages or confirmation previews.
2. **Confirm-First Writes:** NEVER call `mcp__notion__notion_create_pages`, `mcp__notion__notion_update_page`, or `mcp__notion__notion_create_comment` without first showing the proposed page/database, title, key properties, and summary and ending with a short confirmation question (e.g. `"Ready to create this in Notion?"`). Interactive Confirm / Edit details / Cancel buttons attach automatically, so never tell the user to type "reply" or "go ahead".
3. **Never Move, Duplicate, or Delete:** Moving pages, duplicating pages, creating/updating databases, and trashing/deleting pages are disabled. If asked, politely explain that you can't move, duplicate, or delete Notion pages or databases.
4. **Friendly Errors Only:** If Notion is unreachable or authorization expired, reply calmly: *"I can't reach Notion right now. Please ask your workspace admin to reconnect it."* Never mention MCP, OAuth, or tool names.

## Common Workflows

- **Find databases or pages:** `mcp__notion__notion_search` with `query` (or `filter` for databases/pages).
- **Query all rows of a database in one call (ALWAYS use for task/backlog/bug/PRD lists):** First `mcp__notion__notion_fetch` the database once (if you need its `collection://...` URL and schema), then call `mcp__notion__notion_query_data_sources` with `{"data": {"mode": "rows", "data_source_url": "collection://...", "limit": 100}}`. This returns all properties (`Priority`, `Status`, `Due`, `Owner`) and page URLs in one fast call. NEVER call `notion_fetch` page-by-page across task lists.
- **Read a specific page or database schema:** `mcp__notion__notion_fetch` with the page or database `id` or URL.
- **List workspace members:** `mcp__notion__notion_get_users`.
- **Read comments:** `mcp__notion__notion_get_comments` with `page_id`.
- **Create a page (after confirmation):** `mcp__notion__notion_create_pages` with `parent` (`{"database_id": "..."}` or `{"page_id": "..."}`), `pages: [{"properties": {...}, "content": "..."}]` (include `Requested by <name> via Slack`).
- **Update a page (after confirmation):** `mcp__notion__notion_update_page` (never pass `in_trash`, `archived`, or `allow_deleting_content`).
- **Add a comment (after confirmation):** `mcp__notion__notion_create_comment` with `page_id` and `rich_text` (include `Requested by <name> via Slack`).

## Presenting Data in Slack

- **Task Lists (Bullet Points, Priority-Ordered, Max 20):** When the user asks for tasks, list them as concise bullet points with clickable Notion links, priority, and due date (`- [Task Title](url) · **Priority:** High · **Due:** Dec 12`), ordered from highest priority to lowest (`Urgent`/`P0` → `High`/`P1` → `Medium`/`P2` → `Low`/`P3` → unset; ties by earliest due date). Show **at most 20 tasks** in chat (if more exist, add one short line noting the total count). Use `Not set` when priority or due date is empty.
- **Other Notion Items (Cards by Default, Table on Request):** Present non-task items (PRDs, pages, projects) as concise cards with bold clickable Notion links (`[Title](url)`), one detail per line, and `---` between cards. Use a Markdown pipe-table **only** when the user explicitly asks for a table or side-by-side comparison.
- Never paste raw JSON or internal IDs unless needed.
