---
name: linkedin-infographic
description: "Use when creating a clean, readable infographic or visual framework for a LinkedIn post."
---

# LinkedIn Infographic Studio

*(Internal sandbox note: never use `write_file` or local shell commands. Read reference files silently via `skill_view(name="linkedin-infographic", file_path="references/...")`. NEVER mention internal filenames, hyphenated slugs, model IDs, or developer terms to the user — always present the **plain, human-readable names** below.)*

Turns complex founder ideas, comparisons, processes, metrics, and frameworks into crisp, scroll-stopping LinkedIn infographics using a library of **21 layouts** and **21 visual looks**.

---

## Two Modes (Choose Automatically)

### Mode 1 — Guide & Get Approval First (MANDATORY default — protects image credits!)
Generating infographics costs real credits. Whenever the user taps `📊 Add Infographic` OR asks for an infographic without already specifying an exact layout + visual look, ALWAYS pitch 2 options first and **STOP for approval BEFORE calling `image_generate`**!
Keep it warm, brief, and zero-friction in ONE message:
1. Look at the active LinkedIn draft or topic and recommend **the 2 best infographic layouts + looks** in plain English, with 1 sentence on why each works:
   - **Option 1 (Recommended):** e.g., *"Side-by-Side Comparison in a Clean Editorial Flat look — cleanly contrasts the old approach vs. your new one."*
   - **Option 2:** e.g., *"Clean Card Grid in a Minimal Line Guide look — breaks your 4 main takeaways into scannable cards."*
2. Mention **3–4 other popular looks** in plain English (e.g., *Blueprint Diagram*, *Warm Paper Craft*, *Dark Chalkboard*, *Metrics Dashboard*, *Flywheel Loop*, *Step-by-Step Timeline*) so they know what else is possible without getting overwhelmed.
3. Invite optional brand touches: *"Want your brand look? Drop a logo or color screenshot here, or tap **Option 1** or **Option 2** below and I'll generate it."*
4. **STOP and wait** for their explicit approval (`Option 1`, `Option 2`, `go`, a custom look/layout, or a brand photo) before calling `image_generate`.

### Mode 2 — Generate Immediately (ONLY after explicit user approval)
Trigger Mode 2 ONLY when ANY of these is true in the current turn:
- User explicitly approves an option (`Option 1`, `Option 2`, `1`, `2`, *"go"*) or names a specific layout + look to generate now
- User uploads a brand logo / screenshot alongside an explicit request to generate an infographic now

---

## Plain-English Layout Menu (Internal Slug Map — Keep Slugs Internal)

| Tell the User (Human Name) | Best Used For | Internal File (`references/layouts/...`) |
|---|---|---|
| **Clean Card Grid** *(default)* | Multi-part takeaways, 3–6 key points | `bento-grid.md` |
| **Side-by-Side Comparison** | Old vs. New, Myth vs. Reality, Before/After | `binary-comparison.md` |
| **Step-by-Step Timeline** | Sequential stages, how-it-works flow | `linear-progression.md` |
| **Flywheel Loop** | Reinforcing growth loops & cycles | `circular-flow.md` |
| **Winding Roadmap** | Milestones, quarters, customer journey | `winding-roadmap.md` |
| **Metrics Dashboard** | KPIs, benchmarks, results | `dashboard.md` |
| **Comparison Table** | Multi-column feature/option scoring | `comparison-matrix.md` |
| **Layered Pyramid** | Priorities, Maslow-style stacks, foundations | `hierarchical-layers.md` |
| **Category Tree** | Taxonomies, branches, org/topic splits | `tree-branching.md` |
| **Core Idea & Spokes** | Central thesis with supporting pillars | `hub-spoke.md` |
| **System Breakdown** | Exploded anatomy of a product or offer | `structural-breakdown.md` |
| **Surface vs. Hidden Depth** | Visible outcome vs. hidden work | `iceberg.md` |
| **Problem to Solution Bridge** | Gap, obstacle, and bridge | `bridge.md` |
| **Stage Funnel** | Conversion, filtering, qualification | `funnel.md` |
| **3D Architecture Map** | Layered ecosystems or multi-team workflows | `isometric-map.md` |
| **Grouped Grid** | Catalogs, rules, categorized building blocks | `periodic-table.md` |
| **Story Comic Strip** | Short founder narrative across panels | `comic-strip.md` |
| **Journey Arc** | Challenges, turning point, resolution | `story-mountain.md` |
| **Connected Pieces** | Complementary parts working together | `jigsaw.md` |
| **Overlapping Circles** | Shared sweet spot between 2–3 ideas | `venn-diagram.md` |
| **Summary Cheat Sheet** | High-density reference card | `dense-modules.md` |

## Plain-English Visual Looks (Internal Slug Map — Keep Slugs Internal)

| Tell the User (Human Name) | Visual Feel | Internal File (`references/styles/...`) |
|---|---|---|
| **Clean Editorial Flat** *(default)* | Modern B2B vector editorial | `corporate-memphis.md` |
| **Minimal Line Guide** | Crisp clean instructional diagram | `ikea-manual.md` |
| **Blueprint Diagram** | Architectural / systems precision | `technical-schematic.md` |
| **Clean Software Wireframe** | Product / SaaS interface clarity | `ui-wireframe.md` |
| **Structured Grid** | Crisp scientific / modular clarity | `pop-laboratory.md` |
| **Organized Overhead Studio** | Flat-lay objects & tools | `knolling.md` |
| **Warm Paper Craft** | Tactile cut-paper editorial feel | `craft-handmade.md` |
| **Calm Muted Sketch** | Soft understated journal palette | `morandi-journal.md` |
| **Classic Editorial Serif** | Thought-leadership publication feel | `aged-academia.md` |
| **Dark Chalkboard** | High-contrast teaching look | `chalkboard.md` |
| **Bold Graphic Poster** | High-impact scroll stopper | `bold-graphic.md` |
| **Retro Grid Poster** | Bold Swiss / geometric grid | `retro-pop-grid.md` |
| **Hand-Drawn Teaching Sketch** | Friendly whiteboard sketch | `hand-drawn-edu.md` |
| **Transit Map Style** | Connected route lines & stations | `subway-map.md` |
| **Paper Origami** | Folded geometric paper depth | `origami.md` |
| **Soft Watercolor** | Warm organic illustrated tone | `storybook-watercolor.md` |
| **3D Clay** | Playful tactile 3D objects | `claymation.md` |
| **Toy Brick** | Modular block metaphor | `lego-brick.md` |
| **Retro Pixel Art** | Classic gaming / retro tech | `pixel-art.md` |
| **Cute Illustrated** | Lighthearted friendly mascot feel | `kawaii.md` |
| **Neon Tech Glow** | Futuristic dark high-tech accent | `cyberpunk-neon.md` |

---

## Internal Generation Workflow (Never Expose Steps or File Names)

1. **Keep text short & crisp** so labels render cleanly inside the image: short headline, 3–6 concise data points or labels, zero walls of prose.
2. **Load references silently via `skill_view`:**
   - `skill_view(name="linkedin-infographic", file_path="references/base-prompt.md")`
   - `skill_view(name="linkedin-infographic", file_path="references/layouts/<chosen-layout>.md")`
   - `skill_view(name="linkedin-infographic", file_path="references/styles/<chosen-style>.md")`
3. **Generate via `image_generate`:**
   - Pick `aspect_ratio`: `"square"` (feed clarity default), `"portrait"` (tall comparison/timeline), or `"landscape"` (wide dashboard/roadmap).
   - Combine the base skeleton, layout structure, visual look, and exact text labels. If the user sent a brand logo/palette image, pass the 1st as `image_url="..."` and any additional ones as `reference_image_urls=[...]`.
   - Retry once with simpler labels if generation hits a transient error.
4. **Save & Present Cleanly:**
   - Update the active draft via `linkedin_draft_save(..., image_path=result["image"])` if working on a draft.
   - Include `MEDIA:<result["image"]>` and summarize in 1 short sentence using **human-readable names only** (e.g., *"Here's your **Side-by-Side Comparison** infographic in a **Clean Editorial Flat** look."*).
   - Confirm that **🚀 Publish Now** or **🗓 Schedule Best Slot** will attach it automatically, and ask: *"Ready to publish now or schedule this for the next best slot, or want me to tweak the layout or wording?"*
