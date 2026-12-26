# Save a daily ChatGPT check

Practise Spanish with ChatGPT, then save the session here without opening the app. ChatGPT can't reach the app itself, so it writes a block of text at the end, and your phone or computer sends that block to the [API](API.md).

**You need:** the app on an HTTPS address your device can reach (`tailscale serve`, see the [README](../README.md#speaking-practice-optional)), Tailscale on that device, and an API key from **Settings > API keys**. Make one key per device, so you can revoke one without the others.

## 1. Tell ChatGPT what to write

Paste this into the instructions of a ChatGPT project, or at the start of the chat:

> When I say "wrap up", end our Spanish practice with one JSON code block and nothing after it. Use exactly these fields:
>
> ```json
> {
>   "activity_type": "SPEAKING",
>   "duration_minutes": 20,
>   "terms": ["la maleta", "quisiera"],
>   "meanings": {"la maleta": "the suitcase", "quisiera": "I would like"},
>   "sentences": ["Quisiera una maleta nueva."],
>   "context_text": "ChatGPT daily check"
> }
> ```
>
> - activity_type: SPEAKING if we talked out loud, WRITING if I typed, READING if I mostly read.
> - duration_minutes: a whole number. If I haven't told you how long we practised, ask me first. Never guess.
> - terms: the 1 to 5 words or phrases most worth reviewing, in Spanish, all different. Prefer ones I got wrong or asked about.
> - meanings: the English for each term. Each key must match its term exactly.
> - sentences: 1 to 3 Spanish sentences I wrote or said, with my mistakes corrected, using those terms if possible. Never invent one. If I didn't make any, ask me for one.
> - Use straight quotes, and add no other fields.

## 2. Send it

### iPhone

In the Shortcuts app, make a new shortcut with these actions, in order:

1. **Get Clipboard**
2. **Text**: insert the *Clipboard* variable and nothing else.
3. **Get Dictionary from Input**, with *Text* as the input. It stops here if you copied something else.
4. **Get Dictionary Value**: get the *Value* for `sentences` in *Dictionary*.
5. **Show Alert**: "Save this session?" with *Dictionary Value* as the message. Leave *Show Cancel Button* on.
6. **Get Contents of URL**: your address followed by `/api/v1/study-sessions`. Open its options and set:
   - Method: **POST**
   - Headers: `Authorization` = `Bearer ` followed by your key, and `Content-Type` = `application/json`
   - Request Body: **File**, with the *Text* from step 2 as the file
7. **Get Dictionary Value**: get the *Value* for `id` in *Contents of URL*. Only a saved session has one.
8. **If** *Dictionary Value* **has any value**:
   - **Copy to Clipboard**: the text `Saved to SpanishRanked`. A second tap then stops at step 3 and can't log the session twice.
   - **Get Dictionary Value**: get the *Value* for `award.awarded_xp` in *Contents of URL*.
   - **Show Notification**: "Saved: +*Dictionary Value* XP". It can be 0 once you reach the day's limit.
9. **Otherwise**: **Show Alert** with *Contents of URL*, which says what was wrong.

Add it to the Home Screen. Afterwards it is: "wrap up", copy the block, tap the shortcut.

Your key is inside the shortcut, so don't share the shortcut with anyone.

### Windows

Copy [`tools/log-study.ps1`](../tools/log-study.ps1) to your computer, copy the block from ChatGPT, then run:

```powershell
powershell -ExecutionPolicy Bypass -File log-study.ps1
```

The first run asks for the address and the key, and keeps the key encrypted for your Windows account. Run it with `-Setup` to change them.

### Linux

[`tools/log-study.sh`](../tools/log-study.sh) does the same. It needs `curl`, `jq` and either `wl-clipboard` or `xclip`. The key is kept in `~/.config/spanishranked`, readable only by you.

## If something goes wrong

- **No answer:** check that Tailscale is on. Look in the Notebook before you send it again, because every request that arrives logs a new session.
- **The key was refused:** it was revoked, or the owner password was reset. Make a new one.
- **Not saved, with a field name:** tell ChatGPT what the message says and ask for the block again.
- **Saved by mistake:** delete the entry in the Notebook. Its XP is taken back.
