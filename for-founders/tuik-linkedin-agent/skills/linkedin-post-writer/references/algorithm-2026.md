# LinkedIn 2026 Algorithm Guide (Evidence-Backed, March–Nov 2026)

Synthesized from LinkedIn Engineering's March 12, 2026 architecture post (*"Engineering the next generation of LinkedIn's Feed"*), Tim Jurka's March 2026 feed quality announcement, LinkedIn's dwell-time / `P(skip)` engineering documentation, and AuthoredUp's 3M-post 2025–2026 format benchmark dataset.

## 1. How the Live 2026 Feed Actually Works
- **Stage 1 — Unified LLM-Embedding Retrieval:** Replaced separate network/hashtag/trending pipelines with one LLM system that embeds both members and posts by semantic meaning. It discovers relevant posts *outside your network* even when exact keywords differ.
  - *Note on "360Brew":* The Jan 2025 360Brew paper (arXiv 2501.16450) was a pre-production research paper (later withdrawn). LinkedIn's live 2026 production stack is **LLM Retrieval + Generative Recommender (GR)**.
- **Stage 2 — Generative Recommender (GR) Sequential Ranking:** A causal transformer reads a member's last **1,000+ feed interactions as a sequence** (not independent impressions). Each candidate post enters the model as text: post copy, format, engagement counts, **and the author's name, headline, company, and industry**.
- **Predicted Outcomes:**
  - *Passive:* `click` ("…see more"), `skip` (`P(skip)` = scrolled past fast or clicked then bounced), `long-dwell`.
  - *Active:* `like`, `comment`, `share` (plus `saves` and `sends` tracked in analytics since Sep 2025).
- **Fast Recency Refresh:** Early positive engagement updates ranking within minutes, so hitting a relevant window matters.

## 2. What LinkedIn Explicitly Downranks in 2026
- **Engagement bait:** *"Comment YES if you agree"*, *"Like if you agree"*, *"Tag someone who…"*, generic *"Thoughts?"*.
- **Recycled / hollow thought leadership:** Generic advice that adds no lived case, real number, or fresh stance.
- **Unrelated video/media attached purely for reach.**
- **Automated comments & engagement pods:** Actively detected and suppressed.
- **Click-bounce (`P(skip)`):** Clickbait hooks that earn a "see more" tap but fail to pay off in lines 3–4 cause instant abandonment and hurt future distribution even among followers.

## 3. Format Performance by Follower Tier (AuthoredUp 3M-Post 2025–2026 Data)

| Followers | Image | Document (Carousel) | Text-Only | Poll | Video |
|---|---|---|---|---|---|
| Under 1,000 | **1.10x** | 0.86x | 0.84x | 0.78x | 0.91x |
| 1,000–5,000 | **1.06x** | 0.94x | 0.85x | 0.99x | 0.87x |
| 5,000–20,000 | **1.05x** | **1.05x** | 0.95x | 1.20x | 0.76x |
| 20,000–50,000 | 1.03x | **1.30x** | 1.15x | 0.88x | 0.65x |
| Over 50,000 | 1.03x | **1.49x** | 0.96x | 1.11x | 0.74x |

Key takeaways:
- **Under 5,000 followers:** Image + strong caption beats PDF carousels (small accounts don't generate enough early swipes).
- **Over 5,000 followers:** PDF document carousels pull ahead sharply (up to 1.49x at 50k+) because each swipe adds dwell time.
- **Video reality in 2026:** Overall video reach fell ~36% YoY (0.86x). Short TikTok-style clips (<30s: 0.96x) perform worst; **substantive 3+ minute videos (1.21x)** outperform short clips. Only use video when the video *is* the substance.
- **Reshares are the worst format (0.29x reach, 0.22x engagement):** Write a native post or quote-take instead.
- **Polls (1.78x reach, 0.37x engagement):** Reach trap with low comment depth unless tied to a genuinely polarizing industry debate.

## 4. Practical Writing Rules That Compound in 2026
1. **Beat the Mobile Fold (~140 chars):** Hook (line 1) + Re-hook (line 2) should aim for **~8 words max each** (flexible guideline). Make readers want to tap `"… see more"` — then pay off the tension immediately on line 3.
2. **Real Stakes, Numbers & Human Drama:** Unrounded numbers (`14%`, `€11.20/mo`, `47 days`) + grounded human moments or gossip-adjacent cold opens (*"my mom"*, *"my girlfriend"*, *"I'm done"*, *"the email that ended it"*) beat sterile frameworks every time.
3. **Topic Coherence Over Weeks:** Because LinkedIn's GR model learns what topics you own, stay anchored to 2–4 clear content pillars instead of bouncing wildly between unrelated subjects.
4. **Hashtags:** 0–2 max, placed at the end (or 0 if the user's style skips them). LinkedIn's LLM reads your plain text to classify the topic.
5. **External Links:** Keep the post 100% standalone with ZERO URLs in the body; put any reference link in Zernio's `first_comment` so the post never takes a link-preview hit.
6. **Posting Windows & Rhythm:** Tue / Wed / Thu 7:30–9:30 AM in the target audience's timezone. Sustainable cadence (2–4 posts/week) beats burnout bursts; avoid posting 2+ times/day (cannibalization).
7. **Post-Publish Window:** Reply thoughtfully to every real comment during the first 60–90 minutes.
