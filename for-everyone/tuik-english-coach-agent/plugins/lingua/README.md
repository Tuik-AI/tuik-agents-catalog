# Lingua: English vocabulary trainer plugin

Lingua gives English learners a personal spaced-repetition vocabulary deck directly inside chat.

The coach quizzes you on saved English words and phrases, grades your recall honestly, and uses SM-2 spaced repetition to bring each card back right before you would forget it. Your deck lives in a local SQLite database with no external service required.

## What it does

- **English vocabulary deck:** Save useful words and phrases with plain-English meanings and natural example sentences.
- **Real spaced repetition:** Grades of `again`, `hard`, `good`, and `easy` drive the classic SM-2 schedule so mastered words stretch out while tricky words return sooner.
- **Quizzes in chat:** Ask your coach to test you and it quizzes due cards one at a time, waits for your answer, and grades recall honestly.
- **A nudge when reviews are due:** A `pre_llm_call` hook surfaces due English cards at the start of a session or when you ask to practise.
- **Progress you can see:** Total saved English cards, due now, mastered count (interval of 21+ days), total reviews, and active days this week.

## Usage

Talk naturally in chat:

- "Teach me 5 useful English phrases for work and add them to my deck." (`lingua_add`)
- "Quiz me on my due vocabulary words." (`lingua_due`, then `lingua_grade` after each answer)
- "How many English words do I have due today?" (`lingua_stats`)

Or use the CLI slash command:

```
/lingua add english | figure out | to understand or solve something | We need to figure out the best time to meet.
/lingua due
/lingua list
/lingua remove 4
/lingua stats
```

## Tools

| Tool | What it does |
| --- | --- |
| `lingua_add` | Add or update an English vocabulary card (`term`, simple English `translation`, `language="english"`, optional `example`). |
| `lingua_due` | Fetch due English cards for review. |
| `lingua_grade` | Record a recall grade (`again`, `hard`, `good`, `easy`) and reschedule with SM-2. |
| `lingua_list` | List saved English cards or search by text. |
| `lingua_remove` | Permanently delete one card by numeric id (requires `confirmed=true`). |
| `lingua_stats` | Deck size, due count, mastered cards, review totals, and active days. |

## Settings

| Key | Default | Meaning |
| --- | --- | --- |
| `daily_target` | `10` | How many due cards a review session aims for. |
| `nudge_on_first_turn` | `true` | Mention due reviews at the start of a new session. |

## Disclosure

- **Network calls:** none.
- **Shell commands:** none.
- **Background processes:** none.
- **Credentials:** none read, none needed, none stored.
- **Telemetry:** none.

## License

MIT, see [LICENSE](LICENSE).
