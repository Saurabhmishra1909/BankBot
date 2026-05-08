import sqlite3
import os
from passlib.context import CryptContext
from datetime import datetime

# Password Hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

DB_FILE = "nexabank.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    # Create Users Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT,
            email TEXT UNIQUE,
            password_hash TEXT,
            role TEXT
        )
    ''')
    
    # Create Chat Logs Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chat_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            query TEXT,
            response TEXT,
            intent TEXT,
            escalated BOOLEAN,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Check if the database is empty before seeding
    cursor.execute("SELECT count(*) FROM users")
    if cursor.fetchone()[0] == 0:
        
        # Base sample customers
        sample_customers = [
            ("U001", "Priya Sharma", "priya@nexabank.com", "SecurePass123", "USER"),
            ("U002", "Arjun Mehta", "arjun@nexabank.com", "Banking2026", "USER"),
            ("U003", "Sakshi Mishra", "sakshi@nexabank.com", "Welcome123", "USER")
        ]
        
        # Generate 97 additional mock users
        for i in range(4, 101):
            sample_customers.append((
                f"U{i:03d}", 
                f"Test User {i}", 
                f"user{i}@nexabank.com", 
                "Password123", 
                "USER"
            ))

        for u_id, name, email, plain_password, role in sample_customers:
            hashed_pw = pwd_context.hash(plain_password)
            cursor.execute(
                "INSERT INTO users (id, name, email, password_hash, role) VALUES (?, ?, ?, ?, ?)",
                (u_id, name, email, hashed_pw, role)
            )
        print("✅ 100 customers successfully added to the database.")
        
    conn.commit()
    conn.close()

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_user_by_email(email: str):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, password_hash FROM users WHERE email=?", (email,))
    user = cursor.fetchone()
    conn.close()
    return user

def log_chat(user_id, query, response, intent, escalated):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO chat_logs (user_id, query, response, intent, escalated) VALUES (?, ?, ?, ?, ?)",
        (user_id, query, response, intent, escalated)
    )
    conn.commit()
    conn.close()

# Initialize on startup
if not os.path.exists(DB_FILE):
    init_db()