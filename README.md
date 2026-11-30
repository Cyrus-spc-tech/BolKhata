# BolKhata - a voice-first udhaar khata for kirana shops

Shopkeepers speak ("Sharma ji ka 450 udhaar likh do"), the app logs it, keeps running balances,
answers out loud ("Sharma ji ka kitna baaki hai?") and opens a polite WhatsApp reminder.

Built for the Scaler x Wispr Flow "Build for Bharat" hackathon, Theme: Livelihoods and small business.

## Run it (one command)

```bash
docker compose up --build
```

Open http://localhost:8000 in **Chrome or Edge** (voice uses the browser Web Speech API; Brave and Firefox do not support it, typing still works).

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | No | Enables an LLM fallback for sentences the rule parser cannot understand. Without it the app works fully using the built-in Hindi/Hinglish/English rule parser. |
| `ANTHROPIC_MODEL` | No | Model for the fallback. Default `claude-sonnet-5-5`. |
| `DB_PATH` | No | SQLite file path. Default `/data/bolkhata.db` (a Docker volume). |

Copy `.env.example` to `.env` to set them.

## Voice commands

| Say | Effect |
|---|---|
| "Sharma ji ka 450 udhaar likh do" | Adds Rs. 450 credit |
| "Sharma ji ne 200 diye" | Records a Rs. 200 payment |
| "Sharma ji ka kitna baaki hai?" | Speaks the balance |
| "Sabka hisaab" | Speaks total outstanding |
| Devanagari works too: "शर्मा जी का 450 उधार लिख दो" | Same, replies in Hindi |

Number words work: "do sau pachas", "paanch sau", "ek hazaar".

## Architecture

- `app/parser.py` - rule-based intent and amount extraction (Hindi, Hinglish, English, Devanagari digits and number words)
- `app/main.py` - FastAPI, SQLite ledger, optional Claude fallback, WhatsApp click-to-chat reminder links
- `app/static/index.html` - single-page UI, speech in via Web Speech API, speech out via speechSynthesis

## Dependencies and costs

- Speech-to-text: browser Web Speech API (free, Chrome/Edge, needs internet). Production plan: swap in a paid or government Indic ASR.
- WhatsApp: click-to-chat links (free, no API). Production plan: WhatsApp Business API for automated sends (per-message charges, Meta approval).
- LLM fallback: optional, called only when rules fail.
