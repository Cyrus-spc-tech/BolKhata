import os
import re
import sqlite3
import time
import urllib.parse
from contextlib import closing

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .parser import normalize_name, parse

DB_PATH = os.environ.get("DB_PATH", "bolkhata.db")
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
DEVANAGARI = re.compile(r"[\u0900-\u097F]")

app = FastAPI(title="BolKhata")


def db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


with closing(db()) as c:
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS customers(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, norm TEXT UNIQUE NOT NULL, phone TEXT);
        CREATE TABLE IF NOT EXISTS entries(
          id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, kind TEXT NOT NULL,
          amount REAL NOT NULL, ts INTEGER NOT NULL);
        """
    )
    c.commit()


def balance(conn, cid):
    r = conn.execute(
        "SELECT COALESCE(SUM(CASE kind WHEN 'credit' THEN amount ELSE -amount END),0) b "
        "FROM entries WHERE customer_id=?", (cid,)).fetchone()
    return r["b"]


def fmt(n):
    n = float(n)
    return str(int(n)) if n == int(n) else f"{n:.2f}"


def get_or_create(conn, name):
    norm = normalize_name(name) or name.lower()
    row = conn.execute("SELECT * FROM customers WHERE norm=?", (norm,)).fetchone()
    if row:
        return row
    conn.execute("INSERT INTO customers(name,norm) VALUES(?,?)", (name.title(), norm))
    return conn.execute("SELECT * FROM customers WHERE norm=?", (norm,)).fetchone()


async def llm_parse(text):
    """Optional fallback: ask Claude to turn a messy sentence into structured JSON."""
    if not API_KEY:
        return None
    prompt = (
        "Parse this shopkeeper's spoken ledger command (Hindi/Hinglish/English/Marathi/Tamil). "
        'Reply with ONLY JSON: {"intent":"credit|payment|query|summary|unknown","name":string|null,"amount":number|null}. '
        "credit = customer took goods on credit (udhaar). payment = customer paid money back.\n\n" + text
    )
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": API_KEY, "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": MODEL, "max_tokens": 200,
                      "messages": [{"role": "user", "content": prompt}]},
            )
        import json
        raw = r.json()["content"][0]["text"]
        return json.loads(re.sub(r"```json|```", "", raw).strip())
    except Exception:
        return None


class Command(BaseModel):
    text: str


class Phone(BaseModel):
    phone: str


def reply_text(hi, en, dev):
    return hi if dev else en


@app.post("/api/command")
async def command(cmd: Command):
    text = cmd.text.strip()
    if not text:
        raise HTTPException(400, "empty command")
    dev = bool(DEVANAGARI.search(text))
    parsed = parse(text)
    if parsed["intent"] == "unknown":
        alt = await llm_parse(text)
        if alt and alt.get("intent") not in (None, "unknown"):
            parsed = alt
    intent = parsed["intent"]

    with closing(db()) as conn:
        if intent in ("credit", "payment") and parsed.get("name") and parsed.get("amount"):
            cust = get_or_create(conn, parsed["name"])
            amt = float(parsed["amount"])
            conn.execute("INSERT INTO entries(customer_id,kind,amount,ts) VALUES(?,?,?,?)",
                         (cust["id"], intent, amt, int(time.time())))
            conn.commit()
            bal = balance(conn, cust["id"])
            if intent == "credit":
                msg = reply_text(f"{cust['name']} का {fmt(amt)} रुपये उधार लिख लिया। कुल बाकी {fmt(bal)} रुपये।",
                                 f"{cust['name']} ka {fmt(amt)} rupaye udhaar likh liya. Kul baaki {fmt(bal)} rupaye.", dev)
            else:
                msg = reply_text(f"{cust['name']} से {fmt(amt)} रुपये मिले। अब बाकी {fmt(bal)} रुपये।",
                                 f"{cust['name']} se {fmt(amt)} rupaye mile. Ab baaki {fmt(bal)} rupaye.", dev)
            return {"ok": True, "intent": intent, "reply": msg, "parsed": parsed}

        if intent == "query" and parsed.get("name"):
            row = conn.execute("SELECT * FROM customers WHERE norm=?",
                               (normalize_name(parsed["name"]),)).fetchone()
            if not row:
                msg = reply_text("यह नाम खाते में नहीं मिला।", "Yeh naam khate mein nahi mila.", dev)
                return {"ok": False, "intent": intent, "reply": msg, "parsed": parsed}
            bal = balance(conn, row["id"])
            msg = reply_text(f"{row['name']} का {fmt(bal)} रुपये बाकी है।",
                             f"{row['name']} ka {fmt(bal)} rupaye baaki hai.", dev)
            return {"ok": True, "intent": intent, "reply": msg, "parsed": parsed}

        if intent == "summary":
            rows = conn.execute("SELECT id FROM customers").fetchall()
            total = sum(max(balance(conn, r["id"]), 0) for r in rows)
            msg = reply_text(f"कुल बाकी {fmt(total)} रुपये है।", f"Kul baaki {fmt(total)} rupaye hai.", dev)
            return {"ok": True, "intent": intent, "reply": msg, "parsed": parsed}

    msg = reply_text("समझ नहीं आया। जैसे बोलें: शर्मा जी का 450 उधार लिख दो।",
                     "Samajh nahi aaya. Aise bolein: Sharma ji ka 450 udhaar likh do.", dev)
    return {"ok": False, "intent": "unknown", "reply": msg, "parsed": parsed}


@app.get("/api/ledger")
def ledger():
    with closing(db()) as conn:
        out = []
        for r in conn.execute("SELECT * FROM customers ORDER BY name").fetchall():
            out.append({"id": r["id"], "name": r["name"], "phone": r["phone"],
                        "balance": balance(conn, r["id"])})
        out.sort(key=lambda x: -x["balance"])
        history = [dict(h) for h in conn.execute(
            "SELECT c.name, e.kind, e.amount, e.ts FROM entries e JOIN customers c ON c.id=e.customer_id "
            "ORDER BY e.id DESC LIMIT 15").fetchall()]
        return {"customers": out, "history": history,
                "total_outstanding": sum(max(x["balance"], 0) for x in out)}


@app.post("/api/customers/{cid}/phone")
def set_phone(cid: int, body: Phone):
    digits = re.sub(r"\D", "", body.phone)
    if len(digits) == 10:
        digits = "91" + digits
    with closing(db()) as conn:
        conn.execute("UPDATE customers SET phone=? WHERE id=?", (digits, cid))
        conn.commit()
    return {"ok": True}


@app.get("/api/customers/{cid}/reminder")
def reminder(cid: int):
    """Builds a polite WhatsApp click-to-chat link. No WhatsApp Business API needed."""
    with closing(db()) as conn:
        row = conn.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
        if not row:
            raise HTTPException(404, "customer not found")
        bal = balance(conn, cid)
    text = (f"Namaste {row['name']}, aapka {fmt(bal)} rupaye ka udhaar baaki hai. "
            f"Jab suvidha ho tab de dijiye. Dhanyavaad!")
    base = "https://wa.me/" + (row["phone"] or "")
    return {"text": text, "url": f"{base}?text={urllib.parse.quote(text)}", "has_phone": bool(row["phone"])}


app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")


@app.get("/")
def index():
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"))
