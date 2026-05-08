from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional
import random
from datetime import datetime, timedelta

app = FastAPI(title="Mock Banking API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Dynamic User Profiles Generator ──────────────────────────────────────────

USERS = {
    "U001": {
        "name": "Priya Sharma",
        "email": "priya@nexabank.com",
        "accounts": {
            "savings":  {"account_number": "XXXX-4521", "balance": 142530.75, "currency": "INR"},
            "current":  {"account_number": "XXXX-7834", "balance": 58900.00,  "currency": "INR"},
            "fd":       {"account_number": "XXXX-2210", "balance": 500000.00, "currency": "INR"},
        },
    },
    "U002": {
        "name": "Arjun Mehta",
        "email": "arjun@nexabank.com",
        "accounts": {
            "savings":  {"account_number": "XXXX-9901", "balance": 23400.50,  "currency": "INR"},
            "current":  {"account_number": "XXXX-3312", "balance": 187000.00, "currency": "INR"},
        },
    },
    "U003": {
        "name": "Sakshi Mishra",
        "email": "sakshi@nexabank.com",
        "accounts": {
            "savings":  {"account_number": "XXXX-1122", "balance": 350000.00, "currency": "INR"},
            "current":  {"account_number": "XXXX-3344", "balance": 120000.00, "currency": "INR"},
        },
    }
}

# Generate 97 additional matching user profiles
for i in range(4, 101):
    user_id = f"U{i:03d}"
    USERS[user_id] = {
        "name": f"Test User {i}",
        "email": f"user{i}@nexabank.com",
        "accounts": {
            "savings": {
                "account_number": f"XXXX-{random.randint(1000, 9999)}", 
                "balance": round(random.uniform(10000.00, 800000.00), 2), 
                "currency": "INR"
            }
        }
    }

# ─── Transaction Generator ───────────────────────────────────────────────────

TRANSACTION_TEMPLATES = [
    ("SWIGGY ONLINE ORDER",       "debit",  lambda: round(random.uniform(150, 800), 2),    "Food & Dining"),
    ("AMAZON PAY",                "debit",  lambda: round(random.uniform(299, 4999), 2),   "Shopping"),
    ("SALARY CREDIT",             "credit", lambda: round(random.uniform(45000, 85000), 2),"Income"),
    ("UBER INDIA",                "debit",  lambda: round(random.uniform(80, 600), 2),     "Transport"),
    ("NETFLIX SUBSCRIPTION",      "debit",  lambda: 649.0,                                 "Entertainment"),
    ("NEFT TRANSFER",             "credit", lambda: round(random.uniform(1000, 20000), 2), "Transfer"),
    ("ATM WITHDRAWAL",            "debit",  lambda: round(random.choice([500,1000,2000,5000]), 2), "Cash"),
    ("ELECTRICITY BILL - BESCOM", "debit",  lambda: round(random.uniform(800, 3500), 2),   "Utilities"),
    ("GOOGLE PAY UPI",            "debit",  lambda: round(random.uniform(100, 5000), 2),   "UPI"),
    ("MUTUAL FUND SIP",           "debit",  lambda: round(random.choice([2500,5000,10000]), 2), "Investment"),
    ("INTEREST CREDITED",         "credit", lambda: round(random.uniform(200, 1200), 2),   "Interest"),
    ("ZOMATO ORDER",              "debit",  lambda: round(random.uniform(200, 900), 2),    "Food & Dining"),
]


def generate_transactions(account_type: str, count: int = 10) -> list:
    txns = []
    base_date = datetime.now()
    for i in range(count):
        template = random.choice(TRANSACTION_TEMPLATES)
        desc, txn_type, amount_fn, category = template
        txn_date = base_date - timedelta(days=random.randint(0, 30), hours=random.randint(0, 23))
        txns.append({
            "transaction_id": f"TXN{random.randint(100000, 999999)}",
            "date": txn_date.strftime("%Y-%m-%d %H:%M:%S"),
            "description": desc,
            "type": txn_type,
            "amount": amount_fn(),
            "currency": "INR",
            "category": category,
            "account_type": account_type,
            "status": "SUCCESS",
        })
    txns.sort(key=lambda x: x["date"], reverse=True)
    return txns


# ─── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/api/balance")
def get_balance(
    user_id: str = Query(...),
    account_type: Optional[str] = Query(default=None),
):
    user = USERS.get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    accounts = user["accounts"]
    if account_type:
        account_type = account_type.lower()
        if account_type not in accounts:
            raise HTTPException(status_code=404, detail=f"Account type '{account_type}' not found")
        return {
            "user_id": user_id,
            "name": user["name"],
            "account_type": account_type,
            **accounts[account_type],
            "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    return {
        "user_id": user_id,
        "name": user["name"],
        "accounts": accounts,
        "total_balance": sum(a["balance"] for a in accounts.values()),
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


@app.get("/api/transactions")
def get_transactions(
    user_id: str = Query(...),
    account_type: str = Query(default="savings"),
    limit: int = Query(default=5, ge=1, le=20),
    txn_type: Optional[str] = Query(default=None),
):
    user = USERS.get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    account_type = account_type.lower()
    if account_type not in user["accounts"]:
        account_type = "savings"

    txns = generate_transactions(account_type, count=15)
    if txn_type in ("debit", "credit"):
        txns = [t for t in txns if t["type"] == txn_type]

    return {
        "user_id": user_id,
        "name": user["name"],
        "account_type": account_type,
        "account_number": user["accounts"][account_type]["account_number"],
        "transactions": txns[:limit],
        "total_returned": min(limit, len(txns)),
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


@app.get("/api/loan-status")
def get_loan_status(user_id: str = Query(...)):
    # Standard static response for loans to prevent errors across all 100 users
    return {
        "user_id": user_id,
        "loans": [
            {
                "loan_id": "HL-2021-00834",
                "type": "Home Loan",
                "principal": 3500000,
                "outstanding": 2843200,
                "emi": 32500,
                "next_due": (datetime.now() + timedelta(days=12)).strftime("%Y-%m-%d"),
                "status": "ACTIVE",
            }
        ],
    }


@app.get("/health")
def health():
    return {"status": "ok", "service": "Mock Banking API"}