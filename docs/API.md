# API

A small HTTP API for scripts and assistants. It can add words, search them, log study sessions, list them and read your study totals. It can't delete or edit anything, take quizzes or change settings.

## Get a key

In the app, open **Settings > API keys**, say what the key is for and copy it. It is shown once, and only a hash of it is stored.

Send it with every request:

```
Authorization: Bearer sr_...
```

A key works until you revoke it in Settings. Changing your password leaves keys working; the `reset-owner-password` command revokes them all.

## Where it is

At the address you open the app at, by default `http://127.0.0.1:8000`, so only programs on the same machine can call it. From another device, use the HTTPS address from `tailscale serve` (see the [README](../README.md#speaking-practice-optional)). An assistant that runs in the cloud can't reach it. Don't put the app on the public internet to change that: [DAILY_CHECK.md](DAILY_CHECK.md) shows how to save a ChatGPT conversation from your phone or computer instead.

## Endpoints

`GET /api/v1/openapi.json` describes all of this for a program to read, and needs no key.

### Add words

`POST /api/v1/words` takes 1 to 50 words or phrases. No XP.

```bash
curl http://127.0.0.1:8000/api/v1/words \
  -H "Authorization: Bearer $SPANISHRANKED_KEY" -H "Content-Type: application/json" \
  -d '{"words": [{"spanish": "quieres", "meaning": "you want"}, {"spanish": "te extraño"}]}'
```

| Field | |
| --- | --- |
| `spanish` | Up to 100 characters, in any form. *quieres* is filed under *querer*. |
| `meaning` | Optional, up to 200 characters. With it, `spanish` is taken exactly as written. Without it, the app looks the meaning up. |

The answer lists what was `added` (with `already_known` for words you had) and what was `skipped`, with a reason. Adding a word twice is harmless and never replaces a meaning you set.

### Find words

`GET /api/v1/words?q=quieren&limit=50&offset=0` searches Spanish and English, with or without accents. Any form of a verb finds it.

### Log a study session

`POST /api/v1/study-sessions` does the same as **+ Log**: it pays XP, counts for the streak and adds the words.

```bash
curl http://127.0.0.1:8000/api/v1/study-sessions \
  -H "Authorization: Bearer $SPANISHRANKED_KEY" -H "Content-Type: application/json" \
  -d '{
    "activity_type": "READING",
    "duration_minutes": 20,
    "terms": ["la maleta", "quisiera"],
    "meanings": {"quisiera": "I would like"},
    "sentences": ["Quisiera una maleta nueva."],
    "context_text": "A short story"
  }'
```

| Field | |
| --- | --- |
| `activity_type` | `READING`, `LISTENING`, `WATCHING`, `WRITING`, `SPEAKING`, `FLASHCARDS`, `CLASS` or `OTHER` |
| `duration_minutes` | 1 to 1440 |
| `terms` | 1 to 5, all different |
| `sentences` | 1 to 3, in Spanish. They come back as quiz questions. |
| `meanings` | Optional: the English for a term, by term |
| `context_text` | Optional: where you came across it |
| `words_only` | Optional: phrases from `terms` to save as separate words only |

Every call logs a new session. If a request fails without an answer, look at the newest sessions before you send it again.

### List study sessions

`GET /api/v1/study-sessions?limit=20&offset=0`, newest first.

### Read your totals

`GET /api/v1/analytics?period=30d` gives the XP, minutes and sessions of the last 7 days (`7d`), 30 days (`30d`, the default) or `all`, day by day (month by month for `all`), with your total XP, rank and streak.

## Errors

| Status | Meaning |
| --- | --- |
| 401 | The key is missing, wrong or revoked. |
| 422 | A field is missing or out of range. `detail` says which. |

## Instructions for an assistant

Give the assistant the key as a secret or an environment variable, not in the chat, and paste this:

> You can add to my Spanish study app over HTTP. Read http://127.0.0.1:8000/api/v1/openapi.json first. Send the key in the SPANISHRANKED_KEY environment variable as a Bearer token.
>
> - When I ask you to save a word, use POST /api/v1/words with what it means in the form I met.
> - Log a study session only when I tell you I studied. Ask how long if I didn't say. Use sentences I wrote or read, and never make one up.
> - Before you log a session, check the newest ones so that nothing is logged twice.
> - Tell me what was added and what was skipped.
