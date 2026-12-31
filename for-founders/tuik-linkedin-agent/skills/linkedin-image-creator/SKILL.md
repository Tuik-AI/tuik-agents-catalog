---
name: linkedin-image-creator
description: "Use when creating corporate/founder LinkedIn post images with optional reference photos."
---

# LinkedIn Corporate & Founder Image Creator

*(Internal note: uses `image_generate` with `black-forest-labs/flux-3-1-image` default. Never expose model IDs or technical parameter names to the user — keep everything plain and easy to pick.)*

Generate credible, scroll-stopping LinkedIn post visuals for **founders, operators, and B2B companies** — authentic, candid, context-specific corporate & founder photography rather than glossy stock-photo clichés or over-processed AI art.

## Load Prompt Library When Needed
Read `references/founder-company-prompts.md` via `skill_view(name="linkedin-image-creator", file_path="references/founder-company-prompts.md")` before constructing prompts so you match the exact lighting, camera texture, and anti-AI-slop rules for the user's topic.

## Two Modes (Choose Automatically)

### Mode 1 — Guide & Get Approval First (MANDATORY default — protects image credits!)
Image generation costs real credits. Whenever the user taps `🖼 Add Image` OR asks *"can you create an image for this?"* without already specifying an exact scene/reference, ALWAYS pitch concepts first and **STOP for approval BEFORE calling `image_generate`**!
Keep it crisp and fast in ONE message (no tedious surveys):
1. Look at the active LinkedIn draft or topic and recommend **2 tailored visual concepts** suited to a founder or company brand:
   - **Option 1 (Recommended):** e.g., candid founder/leadership moment, behind-the-scenes builder shot, or strategy session matched to the post's emotional register.
   - **Option 2 (Alternative):** e.g., clean product/workspace hero, customer/team discussion, or clean conceptual architectural framing.
   - *(Also remind them they can pick an infographic instead if the post has frameworks/stats that fit a structured diagram.)*
2. Invite **Reference Images** in plain language:
   - *"Want to include reference photos? Drop 1–3 images right here — like a **headshot**, **product/UI shot**, or **brand style** — or tap **Option 1** or **Option 2** below and I'll generate it."*
3. **STOP and wait** for their explicit approval (`Option 1`, `Option 2`, `go`, or uploaded reference image(s)) before spending credits on `image_generate`. Never generate an image retroactively for an older turn while the user is asking for something else!

### Mode 2 — Generate Immediately (ONLY after explicit user approval)
Trigger Mode 2 ONLY when ANY of these is true in the current turn:
- User explicitly approves an option (`Option 1`, `Option 2`, `1`, `2`, *"go"*)
- User describes the exact visual scene they want AND asks to generate it now
- User uploads/drops **reference image(s)** in Telegram alongside a request to generate an image now

## Visual Quality Rules (Always Enforce)
1. **Credibility over perfection:** Prompt for candid editorial photography, documentary lighting, realistic workplace details, slight natural imperfections, and shallow depth of field. Never ask for "8k hyperrealistic", "masterpiece", "cyberpunk glow", or slick fantasy CGI.
2. **Candid mid-action over posed smiles:** Never ask for people "smiling directly at the camera". Show them mid-discussion, reviewing notes, pointing at a whiteboard, or pausing thoughtfully by a window.
3. **1–2 people max (or zero-person environment/product hero):** Large group AI prompts create uncanny faces. Keep focus tight on 1 founder/operator or 2 people in natural conversation.
4. **Grounded corporate palette:** Warm neutrals, deep slate blues, earth tones, natural daylight or warm desk lamp contrast — never neon or oversaturated YouTube-thumbnail contrast.
5. **Strict anti-text rule (unless explicit product/logo reference given):** Include `"no text, no watermarks, no logos, no readable text on screens"` in photographic prompts so the generator never invents garbled AI letters.

## Using Reference Images (`black-forest-labs/flux-3-1-image` supports up to 10 references)
When the user sends photo(s) in chat (Telegram caches them to a local image path in the conversation context):
1. Only call `vision_analyze` on a reference image if you need to accurately capture subtle product details, attire, or brand colors before writing the prompt.
2. Pass the local path(s) directly to `image_generate` using its exact schema parameters:
   - First / main reference image: `image_url="<local_path_or_url>"`
   - Additional reference images (2nd–10th): `reference_image_urls=["<path_2>", "<path_3>", ...]`
3. Tailor the prompt to the reference type:
   - **Founder headshot / selfie:** Explicitly state *"preserve the exact facial features, hair, and likeness of the person in the reference image"* while placing them in a credible candid founder/office setting with matching natural lighting.
   - **Product / hardware / app screen:** Explicitly state *"feature the exact product/interface shown in the reference image cleanly framed on a modern desk or studio surface, soft directional natural light, authentic materials, no invented text overlays."*
   - **Brand palette / office / mood board:** Explicitly state *"match the exact architectural mood, materials, and color palette of the reference image."*

## Calling `image_generate` & Saving to the Draft
1. Choose the best LinkedIn feed framing:
   - `landscape` (recommended default for editorial founder/office photography & link-free horizontal feed cards)
   - `square` (great for centered product heroes, bold founder quotes/portraits, or single-subject framing)
   - `portrait` (only when explicitly asked for tall mobile fill)
2. Call `image_generate(prompt=..., aspect_ratio=..., image_url=..., reference_image_urls=[...] if >1 reference)`.
3. After generation succeeds:
   - Re-save the current draft via `linkedin_draft_save(..., image_path=result["image"])` if working on an active draft so publishing/scheduling can attach the same image automatically!
   - Include `MEDIA:<result["image"]>` cleanly (or verify it returns) and reply briefly:
     - 1-line description of the generated scene + framing
     - Mention that tapping **🚀 Publish Now** or **🗓 Schedule Best Slot** will attach this image straight to LinkedIn
     - End with the standard approval prompt: *"Ready to publish now or schedule this for the next best slot, or want me to tweak the prompt or try another angle?"*
