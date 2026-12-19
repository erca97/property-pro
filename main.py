import sqlite3
import smtplib
import requests
from email.mime.text import MIMEText
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

app = FastAPI(title="Global Property Admin API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ================= API ቁልፎች (እዚህ ጋር የራስዎን ቁልፍ ያስገቡ) =================
AFROMESSAGE_TOKEN = "YOUR_AFROMESSAGE_API_TOKEN"
AFROMESSAGE_SENDER = "PropertyPro"

TWILIO_SID = "YOUR_TWILIO_SID"
TWILIO_TOKEN = "YOUR_TWILIO_AUTH_TOKEN"
TWILIO_PHONE = "+1234567890"

SMTP_EMAIL = "your_email@gmail.com"
SMTP_APP_PASSWORD = "your_16_digit_gmail_app_password"
# =========================================================================

def init_db():
    conn = sqlite3.connect("property_pro.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS properties (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            building_name TEXT NOT NULL, unit_number TEXT NOT NULL, status TEXT NOT NULL,
            client_name TEXT, client_phone TEXT, client_email TEXT,
            monthly_rent REAL DEFAULT 0, contract_start TEXT, contract_end TEXT,
            due_date TEXT, preferred_lang TEXT DEFAULT 'en'
        )
    """)
    conn.commit()
    conn.close()

init_db()

class Property(BaseModel):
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

def build_message(row):
    lang = row["preferred_lang"]
    name, bldg, unit = row["client_name"], row["building_name"], row["unit_number"]
    rent, due = row["monthly_rent"], row["due_date"]
    msgs = {
        "am": f"ሰላም {name}፣ የ{bldg} ({unit}) የ{rent} ብር የኪራይ ክፍያ ቀን ({due}) መድረሱን እናሳውቃለን።",
        "en": f"Hello {name}, your rent payment of {rent} for {bldg} ({unit}) is due on {due}.",
        "ar": f"مرحباً {name}، نذكركم بموعد دفع الإيجار ({rent}) لـ {bldg} ({unit}) بتاريخ {due}.",
        "fr": f"Bonjour {name}, votre loyer de {rent} pour {bldg} ({unit}) est dû le {due}.",
        "es": f"Hola {name}, su pago de renta de {rent} para {bldg} ({unit}) vence el {due}."
    }
    return msgs.get(lang, msgs["en"])

def send_real_sms(phone: str, text: str):
    if not phone: return "No Phone"
    try:
        if phone.startswith("+251") or phone.startswith("09") or phone.startswith("07"):
            # ለኢትዮጵያ (AfroMessage API)
            url = "https://afromessage.com"
            headers = {"Authorization": f"Bearer {AFROMESSAGE_TOKEN}"}
            payload = {"to": phone, "message": text, "from": AFROMESSAGE_SENDER}
            r = requests.post(url, json=payload, headers=headers, timeout=10)
            return f"AfroMessage ({r.status_code})"
        else:
            # ለአለም አቀፍ (Twilio API)
            url = f"https://twilio.com{TWILIO_SID}/Messages.json"
            data = {"From": TWILIO_PHONE, "To": phone, "Body": text}
            r = requests.post(url, data=data, auth=(TWILIO_SID, TWILIO_TOKEN), timeout=10)
            return f"Twilio ({r.status_code})"
    except Exception as e:
        return f"SMS Error: {str(e)}"

def send_real_email(to_email: str, subject: str, body: str):
    if not to_email: return "No Email"
    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = SMTP_EMAIL
        msg["To"] = to_email
        with smtplib.SMTP_SSL("https://gmail.com", 465) as server:
            server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
            server.send_message(msg)
        return "Email Sent"
    except Exception as e:
        return f"Email Error: {str(e)}"

@app.get("/properties")
def get_properties():
    conn = sqlite3.connect("property_pro.db")
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM properties ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.post("/properties")
def add_property(p: Property):
    conn = sqlite3.connect("property_pro.db")
    conn.execute("""
        INSERT INTO properties (building_name, unit_number, status, client_name, client_phone, client_email, monthly_rent, contract_start, contract_end, due_date, preferred_lang)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (p.building_name, p.unit_number, p.status, p.client_name, p.client_phone, p.client_email, p.monthly_rent, p.contract_start, p.contract_end, p.due_date, p.preferred_lang))
    conn.commit()
    conn.close()
    return {"status": "Saved"}

@app.post("/send-reminder/{prop_id}")
def send_reminder(prop_id: int):
    conn = sqlite3.connect("property_pro.db")
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM properties WHERE id = ?", (prop_id,)).fetchone()
    conn.close()
    if row and row["client_name"]:
        msg_text = build_message(row)
        sms_status = send_real_sms(row["client_phone"], msg_text)
        email_status = send_real_email(row["client_email"], "Rent Payment Reminder - PropertyPro", msg_text)
        return {
            "to": row["client_name"],
            "message": f"SMS: {sms_status} | Email: {email_status}"
        }
    return {"to": "Unknown", "message": "Client not found"}
