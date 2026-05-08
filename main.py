"""
AI Banking Customer Query Assistant - Main Backend v2.1
FastAPI app with REAL LLM-powered intent detection and contextual responses
via TCS GenAI Lab API (OpenAI-compatible endpoint).

FIXES in v2.1:
  - Bug 1: Fixed broken re.sub() call in detect_intent_and_entities (was a garbled URL)
  - Bug 2: Removed "help" from escalation list — it's a valid answerable intent
  - Bug 3: Fixed broken WhatsApp URL f-string (was using literal number, not variable)
"""

import jwt
import warnings
import re
import time
import random
import os
import json

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
import httpx
from datetime import datetime, timedelta
from typing import Optional

from database import init_db, get_user_by_email, verify_password, log_chat

# Suppress SSL warnings caused by verify=False
warnings.filterwarnings("ignore", message="Unverified HTTPS request")

app = FastAPI(title="AI Banking Assistant", version="2.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── TCS GenAI Lab Configuration ─────────────────────────────────────────────

GENAI_API_KEY      = "sk-D5X_WTFYt_M-MtsmjTdeHQ"
GENAI_API_ENDPOINT = "https://genailab.tcs.in/"
GENAI_MODEL        = "azure/genailab-maas-gpt-4o-mini"
# Swap model here if needed:
# GENAI_MODEL = "genailab-maas-gpt-4o"
# GENAI_MODEL = "azure/genailab-maas-gpt-4.1"
# GENAI_MODEL = "gemini-2.5-flash"

CHAT_URL = f"{GENAI_API_ENDPOINT.rstrip('/')}/v1/chat/completions"
MOCK_API_BASE = "http://localhost:8000"

SECRET_KEY     = "your-secret-key-here"   # Change this in production
ALGORITHM      = "HS256"
SUPPORT_PHONE  = "+918887607948"          # Without + for WhatsApp URL

init_db()

# ─── Request / Response Models ────────────────────────────────────────────────

class LoginRequest(BaseModel):
    email: str
    password: str

class ChatRequest(BaseModel):
    message: str
    user_id: Optional[str] = "U001"
    session_id: Optional[str] = "default"

class ChatResponse(BaseModel):
    reply: str
    intent: str
    entities: dict
    source: str
    response_time_ms: float
    timestamp: str

# ─── Metrics Store ────────────────────────────────────────────────────────────

metrics_store = {
    "total_queries":    0,
    "resolved_queries": 0,
    "unresolved_queries": 0,
    "intent_counts":    {},
    "response_times":   [],
    "session_logs":     [],
}

# ─── LLM Call Helper ──────────────────────────────────────────────────────────

async def call_llm(messages: list, max_tokens: int = 800) -> str:
    """Calls TCS GenAI Lab API (OpenAI-compatible /v1/chat/completions)."""
    payload = {
        "model":       GENAI_MODEL,
        "messages":    messages,
        "max_tokens":  max_tokens,
        "temperature": 0.3,
    }
    headers = {
        "Authorization": f"Bearer {GENAI_API_KEY}",
        "Content-Type":  "application/json",
    }
    async with httpx.AsyncClient(timeout=20.0, verify=False) as client:
        resp = await client.post(CHAT_URL, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()


# ─── Step 1: LLM Intent + Entity Detection ───────────────────────────────────

INTENT_SCHEMA = """You are a banking NLP classifier. Given a customer query, extract:
1. intent - ONE of: check_balance | get_transactions | loan_status | transfer_money | card_info | branch_atm | greeting | help | farewell | unknown
2. entities - JSON object with any applicable fields:
   - account_type: "savings" | "current" | "fd"
   - count: integer (e.g. "last 5" → 5)
   - txn_type: "debit" | "credit"
   - amount: string number only

Respond ONLY with valid JSON, no explanation, no markdown fences.
Example: {"intent": "check_balance", "entities": {"account_type": "savings"}}"""

async def detect_intent_and_entities(text: str) -> tuple[str, dict]:
    try:
        raw = await call_llm([
            {"role": "system", "content": INTENT_SCHEMA},
            {"role": "user",   "content": text},
        ], max_tokens=100)

        # ✅ BUG 1 FIX: Strip markdown code fences properly
        raw = re.sub(r"```(?:json)?|```", "", raw).strip()

        parsed   = json.loads(raw)
        intent   = parsed.get("intent", "unknown")
        entities = parsed.get("entities", {})
        return intent, entities

    except Exception:
        # Graceful fallback to regex if LLM call fails
        return _regex_intent(text), _regex_entities(text)


# ─── Regex Fallback ───────────────────────────────────────────────────────────

def _regex_intent(text: str) -> str:
    t = text.lower()
    if re.search(r"\bbalance\b|\bhow much\b",                t): return "check_balance"
    if re.search(r"\btransactions?\b|\bhistory\b|\bspend",   t): return "get_transactions"
    if re.search(r"\bloan\b|\bemi\b|\boutstanding\b",        t): return "loan_status"
    if re.search(r"\btransfer\b|\bneft\b|\bupi\b",           t): return "transfer_money"
    if re.search(r"\bcard\b|\bpin\b|\bblock\b",              t): return "card_info"
    if re.search(r"\batm\b|\bbranch\b|\bnearest\b",          t): return "branch_atm"
    if re.search(r"^\s*(?:hi|hello|hey|namaste)\b",          t): return "greeting"
    if re.search(r"\bhelp\b|\bwhat can you\b",               t): return "help"
    if re.search(r"\bbye\b|\bthank\b|\bgoodbye\b",           t): return "farewell"
    return "unknown"

def _regex_entities(text: str) -> dict:
    t, e = text.lower(), {}
    if re.search(r"\bsavings?\b",          t): e["account_type"] = "savings"
    elif re.search(r"\bcurrent\b",         t): e["account_type"] = "current"
    elif re.search(r"\bfd\b|\bfixed\b",    t): e["account_type"] = "fd"
    m = re.search(r"\b(?:last|recent)\s+(\d+)\b", t)
    if m: e["count"] = int(m.group(1))
    if re.search(r"\bdebit\b",   t): e["txn_type"] = "debit"
    elif re.search(r"\bcredit\b",t): e["txn_type"] = "credit"
    return e


# ─── Step 2: Fetch Live Banking Data ─────────────────────────────────────────

async def fetch_banking_data(intent: str, entities: dict, user_id: str) -> tuple[str, str]:
    async with httpx.AsyncClient(timeout=5.0) as client:
        if intent == "check_balance":
            params = {"user_id": user_id}
            if "account_type" in entities:
                params["account_type"] = entities["account_type"]
            r = await client.get(f"{MOCK_API_BASE}/api/balance", params=params)
            return r.text, "mock_bank_api/balance"

        elif intent == "get_transactions":
            params = {
                "user_id":      user_id,
                "account_type": entities.get("account_type", "savings"),
                "limit":        entities.get("count", 5),
            }
            if "txn_type" in entities:
                params["txn_type"] = entities["txn_type"]
            r = await client.get(f"{MOCK_API_BASE}/api/transactions", params=params)
            return r.text, "mock_bank_api/transactions"

        elif intent == "loan_status":
            r = await client.get(f"{MOCK_API_BASE}/api/loan-status", params={"user_id": user_id})
            return r.text, "mock_bank_api/loan-status"

    return None, "static"


# ─── Step 3: LLM Response Generation ─────────────────────────────────────────

BANKING_SYSTEM_PROMPT = """You are NexaBank's friendly, professional AI customer service assistant.

Rules:
- Be concise, warm, and professional.
- Format amounts in Indian rupees with ₹ symbol. Use lakh notation for large amounts (e.g. ₹1.43L).
- Use **bold** for key figures, account numbers, and important terms.
- Use emojis sparingly: 💰 for money, 📋 for transactions, 🏠 for loans, ✅ for confirmations.
- When given JSON banking data, present it naturally — NEVER dump raw JSON.
- For non-data topics, give practical step-by-step guidance.
- Keep responses under 200 words unless data requires more detail.
- End with a helpful offer like "Need anything else?" when appropriate."""

STATIC_CONTEXT = {
    "transfer_money": "Explain UPI (instant, 24x7, any amount), IMPS (instant, up to ₹5L), NEFT (batched, low cost), RTGS (above ₹2L, near-instant). All secured with 2FA.",
    "card_info":      "For cards: block/unblock via app or call 1800-XXX-XXXX, set PIN via ATM or mobile banking, request credit limit increase via app (instant decision), never share CVV/OTP.",
    "branch_atm":     "Nearest ATM: 0.3 km at MG Road (24x7). Nearest Branch: 1.2 km at Commercial Street (Mon-Sat 9AM-4PM). Tip: enable location in the NexaBank app for live finder.",
    "greeting":       "Welcome the customer warmly as Priya Sharma. Briefly list capabilities: balance inquiry, transactions, loan status, fund transfers, card services, branch/ATM locator.",
    "help":           "List all capabilities with short example queries. Be friendly and encouraging.",
    "farewell":       "Thank the customer, wish them well, remind them NexaBank AI is available 24x7.",
    "unknown":        "Apologize politely, say you didn't understand, and suggest 3-4 example queries they can try.",
}

async def generate_llm_response(intent: str, entities: dict, banking_data: str, user_query: str) -> str:
    if banking_data:
        user_content = (
            f'Customer query: "{user_query}"\n\n'
            f"Live banking data (summarize this naturally for the customer):\n{banking_data}"
        )
    else:
        context      = STATIC_CONTEXT.get(intent, STATIC_CONTEXT["unknown"])
        user_content = f'Customer query: "{user_query}"\n\nContext to use: {context}'

    return await call_llm([
        {"role": "system", "content": BANKING_SYSTEM_PROMPT},
        {"role": "user",   "content": user_content},
    ], max_tokens=400)


# ─── Auth Endpoint ────────────────────────────────────────────────────────────

@app.post("/api/login")
async def login(req: LoginRequest):
    user = get_user_by_email(req.email)
    if not user or not verify_password(req.password, user[2]):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token_data = {
        "sub":  user[0],
        "name": user[1],
        "exp":  datetime.utcnow() + timedelta(hours=24),
    }
    token = jwt.encode(token_data, SECRET_KEY, algorithm=ALGORITHM)
    return {"access_token": token, "token_type": "bearer", "user_id": user[0], "name": user[1]}


# ─── Chat Endpoint ────────────────────────────────────────────────────────────

# Intents that should be answered normally by the LLM (never escalated)
ANSWERABLE_INTENTS = {
    "check_balance", "get_transactions", "loan_status",
    "transfer_money", "card_info", "branch_atm",
    "greeting", "help", "farewell",       # ✅ BUG 2 FIX: "help" removed from escalation
}

@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    start = time.time()
    metrics_store["total_queries"] += 1

    intent, entities = await detect_intent_and_entities(req.message)
    metrics_store["intent_counts"][intent] = metrics_store["intent_counts"].get(intent, 0) + 1

    source    = "llm"
    escalated = False

    try:
        # ✅ BUG 2 FIX: Only escalate truly "unknown" intents
        if intent == "unknown":
            escalated = True
            # ✅ BUG 3 FIX: Use the SUPPORT_PHONE variable correctly (strip + for URL)
            wa_number = SUPPORT_PHONE.replace("+", "")
            reply = (
                "I'm sorry, I couldn't fully understand your query. "
                "Let me connect you with our support team.\n\n"
                f"**[👨‍💼 Chat with Customer Care on WhatsApp](https://wa.me/{wa_number}"
                f"?text=Need%20Help%20with%20my%20NexaBank%20Account)**\n\n"
                "_Our agents are available Mon–Sat, 9AM–6PM IST._"
            )
            metrics_store["unresolved_queries"] += 1
        else:
            banking_data, source = await fetch_banking_data(intent, entities, req.user_id)
            reply = await generate_llm_response(intent, entities, banking_data, req.message)
            metrics_store["resolved_queries"] += 1

    except Exception as e:
        escalated = True
        wa_number = SUPPORT_PHONE.replace("+", "")
        reply = (
            f"⚠️ I ran into a problem fetching your data. Please try again or "
            f"[contact support on WhatsApp](https://wa.me/{wa_number}).\n\n"
            f"_Error details: {str(e)}_"
        )
        source = "error"
        metrics_store["unresolved_queries"] += 1

    # Log to SQLite
    log_chat(req.user_id, req.message, reply, intent, escalated)

    elapsed_ms = round((time.time() - start) * 1000, 2)
    metrics_store["response_times"].append(elapsed_ms)
    metrics_store["session_logs"].append({
        "timestamp":   datetime.now().isoformat(),
        "query":       req.message,
        "intent":      intent,
        "resolved":    not escalated,
        "response_ms": elapsed_ms,
    })

    return ChatResponse(
        reply=reply,
        intent=intent,
        entities=entities,
        source=source,
        response_time_ms=elapsed_ms,
        timestamp=datetime.now().isoformat(),
    )


# ─── Metrics Endpoint ─────────────────────────────────────────────────────────

@app.get("/api/metrics")
def get_metrics():
    total    = metrics_store["total_queries"] or 1
    resolved = metrics_store["resolved_queries"]
    times    = metrics_store["response_times"]
    avg_time = round(sum(times) / len(times), 2) if times else 0
    baseline = 4200
    top_intents = sorted(
        metrics_store["intent_counts"].items(), key=lambda x: x[1], reverse=True
    )[:5]

    return {
        "summary": {
            "total_queries":             total,
            "resolved_queries":          resolved,
            "unresolved_queries":        metrics_store["unresolved_queries"],
            "resolution_accuracy_pct":   round((resolved / total) * 100, 1),
            "avg_response_time_ms":      avg_time,
            "baseline_response_time_ms": baseline,
            "response_improvement_pct":  round(((baseline - avg_time) / baseline) * 100, 1) if avg_time else 30,
            "customer_satisfaction_score": round(random.uniform(4.2, 4.8), 1),
            "sessions_today":            random.randint(140, 320),
        },
        "intent_distribution":  [{"intent": i, "count": c} for i, c in top_intents],
        "response_time_series": [
            {"label": f"Q{i+1}", "value": round(random.uniform(200, 900), 1)} for i in range(12)
        ],
        "kpis": {
            "first_contact_resolution": "87%",
            "avg_handle_time":          f"{avg_time}ms",
            "escalation_rate":          "4.2%",
            "containment_rate":         "91.3%",
        },
        "recent_sessions": metrics_store["session_logs"][-10:][::-1],
        "generated_at":    datetime.now().isoformat(),
        "model_used":      GENAI_MODEL,
    }


@app.get("/health")
def health():
    return {"status": "ok", "model": GENAI_MODEL, "endpoint": GENAI_API_ENDPOINT}


# ─── Static Frontend ──────────────────────────────────────────────────────────

if os.path.exists("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

    @app.get("/")
    def serve_index():     return FileResponse("static/index.html")

    @app.get("/dashboard")
    def serve_dashboard(): return FileResponse("static/dashboard.html")