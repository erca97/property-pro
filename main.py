import os
import sqlite3
import smtplib
import requests
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

app = FastAPI(title="Erca Property Admin API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

OWNER_PASSWORD = os.environ.get("OWNER_PASSWORD", "1997@2005viVa")
DATABASE_URL = os.environ.get("DATABASE_URL")

AFROMESSAGE_TOKEN = "YOUR_AFROMESSAGE_API_TOKEN"
AFROMESSAGE_SENDER = "ErcaProp"
TWILIO_SID = "YOUR_TWILIO_SID"
TWILIO_TOKEN = "YOUR_TWILIO_AUTH_TOKEN"
TWILIO_PHONE = "+1234567890"
SMTP_EMAIL = "your_email@gmail.com"
SMTP_APP_PASSWORD = "your_16_digit_gmail_app_password"

def get_db():
    if DATABASE_URL:
        import psycopg2
        from psycopg2.extras import RealDictCursor
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
        return conn, True
    else:
        conn = sqlite3.connect("property_pro.db")
        conn.row_factory = sqlite3.Row
        return conn, False

def init_db():
    conn, is_pg = get_db()
    cur = conn.cursor()
    id_type = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS organizations (
            id {id_type},
            name TEXT NOT NULL,
            phone TEXT,
            address TEXT,
            password TEXT NOT NULL,
            logo_data TEXT,
            stamp_data TEXT,
            subscription_end TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TEXT
        )
    """)
    
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS properties (
            id {id_type},
            org_id INTEGER DEFAULT 1,
            building_name TEXT NOT NULL,
            unit_number TEXT NOT NULL,
            status TEXT NOT NULL,
            client_name TEXT,
            client_phone TEXT,
            client_email TEXT,
            monthly_rent REAL DEFAULT 0,
            contract_start TEXT,
            contract_end TEXT,
            due_date TEXT,
            preferred_lang TEXT DEFAULT 'en'
        )
    """)
    conn.commit()
    conn.close()

init_db()

class OrgRegister(BaseModel):
    name: str
    phone: str
    address: Optional[str] = ""
    password: str
    logo_data: Optional[str] = ""
    stamp_data: Optional[str] = ""

class OrgUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    password: Optional[str] = None
    logo_data: Optional[str] = None
    stamp_data: Optional[str] = None

class LoginReq(BaseModel):
    phone_or_name: str
    password: str

class Property(BaseModel):
    org_id: int
    building_name: str
    unit_number: str
    status: str
    client_name: Optional[str] = None
    client_phone: Optional[str] = None
    client_email: Optional[str] = None
    monthly_rent: Optional[float] = 0
    contract_start: Optional[str] = None
    contract_end: Optional[str] = None
    due_date: Optional[str] = None
    preferred_lang: str = "en"

def q(sql, is_pg):
    return sql.replace("?", "%s") if is_pg else sql

@app.post("/auth/login")
def login(req: LoginReq):
    if req.password == OWNER_PASSWORD:
        return {"role": "owner", "name": "Erca Software Owner"}
    
    conn, is_pg = get_db()
    cur = conn.cursor()
    cur.execute(q("SELECT * FROM organizations WHERE (phone = ? OR name = ?) AND password = ?", is_pg), (req.phone_or_name, req.phone_or_name, req.password))
    org = cur.fetchone()
    conn.close()
    
    if not org:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    org_dict = dict(org)
    # Check monthly subscription expiration
    sub_end = org_dict.get("subscription_end")
    expired = False
    if sub_end:
        if datetime.now().strftime("%Y-%m-%d") > sub_end:
            expired = True
    if org_dict.get("is_active") == 0 or expired:
        raise HTTPException(status_code=403, detail="Subscription expired! Please pay your monthly fee to Erca Property Admin.")
    
    return {"role": "org", "org": org_dict}

@app.post("/orgs/register")
def register_org(org: OrgRegister):
    conn, is_pg = get_db()
    cur = conn.cursor()
    # Give 30 days initial period upon registration
    sub_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
    created = datetime.now().strftime("%Y-%m-%d")
    cur.execute(q("""
        INSERT INTO organizations (name, phone, address, password, logo_data, stamp_data, subscription_end, is_active, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
    """, is_pg), (org.name, org.phone, org.address, org.password, org.logo_data, org.stamp_data, sub_end, created))
    conn.commit()
    conn.close()
    return {"status": "Registered", "subscription_end": sub_end}

@app.put("/orgs/{org_id}")
def update_org(org_id: int, data: OrgUpdate):
    conn, is_pg = get_db()
    cur = conn.cursor()
    cur.execute(q("SELECT * FROM organizations WHERE id = ?", is_pg), (org_id,))
    existing = cur.fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Org not found")
    ex = dict(existing)
    cur.execute(q("""
        UPDATE organizations SET name=?, phone=?, address=?, password=?, logo_data=?, stamp_data=? WHERE id=?
    """, is_pg), (
        data.name or ex["name"],
        data.phone or ex["phone"],
        data.address if data.address is not None else ex["address"],
        data.password or ex["password"],
        data.logo_data if data.logo_data else ex["logo_data"],
        data.stamp_data if data.stamp_data else ex["stamp_data"],
        org_id
    ))
    conn.commit()
    cur.execute(q("SELECT * FROM organizations WHERE id = ?", is_pg), (org_id,))
    updated = dict(cur.fetchone())
    conn.close()
    return updated

@app.get("/owner/orgs")
def list_all_orgs():
    conn, is_pg = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT o.*, (SELECT COUNT(*) FROM properties p WHERE p.org_id = o.id) as prop_count
        FROM organizations o ORDER BY o.id DESC
    """)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

@app.post("/owner/orgs/{org_id}/renew")
def renew_subscription(org_id: int):
    conn, is_pg = get_db()
    cur = conn.cursor()
    new_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
    cur.execute(q("UPDATE organizations SET subscription_end = ?, is_active = 1 WHERE id = ?", is_pg), (new_end, org_id))
    conn.commit()
    conn.close()
    return {"status": "Renewed", "subscription_end": new_end}

@app.post("/owner/orgs/{org_id}/toggle")
def toggle_org_status(org_id: int):
    conn, is_pg = get_db()
    cur = conn.cursor()
    cur.execute(q("UPDATE organizations SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?", is_pg), (org_id,))
    conn.commit()
    conn.close()
    return {"status": "Toggled"}

@app.get("/properties")
def get_properties(org_id: int = 1):
    conn, is_pg = get_db()
    cur = conn.cursor()
    cur.execute(q("SELECT * FROM properties WHERE org_id = ? ORDER BY id DESC", is_pg), (org_id,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

@app.post("/properties")
def add_property(p: Property):
    conn, is_pg = get_db()
    cur = conn.cursor()
    cur.execute(q("""
        INSERT INTO properties (org_id, building_name, unit_number, status, client_name, client_phone, client_email, monthly_rent, contract_start, contract_end, due_date, preferred_lang)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, is_pg), (p.org_id, p.building_name, p.unit_number, p.status, p.client_name, p.client_phone, p.client_email, p.monthly_rent, p.contract_start, p.contract_end, p.due_date, p.preferred_lang))
    conn.commit()
    conn.close()
    return {"status": "Saved"}

@app.post("/send-reminder/{prop_id}")
def send_reminder(prop_id: int):
    conn, is_pg = get_db()
    cur = conn.cursor()
    cur.execute(q("SELECT * FROM properties WHERE id = ?", is_pg), (prop_id,))
    row = cur.fetchone()
    conn.close()
    if row and row["client_name"]:
        r = dict(row)
        msg_text = f"ሰላም {r['client_name']}፣ የ{r['building_name']} ({r['unit_number']}) የ{r['monthly_rent']} ብር የክፍያ ቀን ({r['due_date']}) መድረሱን እናሳውቃለን።"
        return {"to": r["client_name"], "message": f"Reminder Ready: {msg_text}"}
    return {"to": "Unknown", "message": "Client not found"}
