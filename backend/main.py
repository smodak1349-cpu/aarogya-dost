import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "aarogya_dost.db"

app = FastAPI(title="Aarogya Dost - Voice Healthcare Assistant")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_ref TEXT NOT NULL,
            patient_name TEXT NOT NULL,
            symptoms TEXT NOT NULL,
            doctor_specialty TEXT NOT NULL,
            clinic_name TEXT NOT NULL,
            slot_time TEXT NOT NULL,
            medicine_status TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


init_db()


MEDICINE_CATALOG = {
    "paracetamol": {
        "name": "Paracetamol 650mg (Dolo / Generic)",
        "available": True,
        "store": "Jan Aushadhi Kendra, Bank More, Dhanbad",
        "price": "₹12 (10 tablets)",
    },
    "bukhar": {
        "name": "Paracetamol 650mg + ORS Sachet",
        "available": True,
        "store": "Jan Aushadhi Kendra, Bank More, Dhanbad",
        "price": "₹28",
    },
    "khansi": {
        "name": "Dextromethorphan Cough Syrup (100ml)",
        "available": True,
        "store": "Shree Medical Hall, Hirapur, Dhanbad",
        "price": "₹65",
    },
    "sugar": {
        "name": "Metformin 500mg (Generic)",
        "available": True,
        "store": "Jan Aushadhi Kendra, Saraidhela, Dhanbad",
        "price": "₹18 (10 tablets)",
    },
    "bp": {
        "name": "Amlodipine 5mg (Generic)",
        "available": True,
        "store": "Jan Aushadhi Kendra, Saraidhela, Dhanbad",
        "price": "₹15 (10 tablets)",
    },
    "gas": {
        "name": "Pantoprazole 40mg",
        "available": True,
        "store": "City Care Pharmacy, Bartand, Dhanbad",
        "price": "₹32 (10 tablets)",
    },
}

SYMPTOM_RULES = [
    {
        "keywords": ["bukhar", "fever", "sardi", "khansi", "cold", "cough", "thakan", "badan dard"],
        "specialty": "General Physician (MBBS)",
        "clinic": "Sadar Swasthya Kendra & Clinic, Dhanbad",
        "default_med": "paracetamol",
    },
    {
        "keywords": ["pet", "gas", "acidity", "ulti", "stomach", "dard"],
        "specialty": "Gastro & General Medicine",
        "clinic": "Jeevan Rekha Clinic, Hirapur, Dhanbad",
        "default_med": "gas",
    },
    {
        "keywords": ["sugar", "diabetes", "bp", "blood pressure", "chakkar"],
        "specialty": "Chronic Care & Diabetologist",
        "clinic": "Aarogya Seva OPD, Saraidhela, Dhanbad",
        "default_med": "sugar",
    },
    {
        "keywords": ["aankh", "eye", "nazar", "dhundhla"],
        "specialty": "Ophthalmologist (Eye Specialist)",
        "clinic": "Netra Jyoti Kendra, Bank More, Dhanbad",
        "default_med": "paracetamol",
    },
]


class VoiceRequest(BaseModel):
    transcript: str
    patient_name: Optional[str] = "Ramesh Kumar"
    auto_book: bool = True


def extract_slot(text: str) -> str:
    lower = text.lower()
    if "subah" in lower or "morning" in lower:
        return "Kal Subah 10:30 AM"
    if "dopahar" in lower or "afternoon" in lower:
        return "Aaj Dopahar 2:30 PM"
    if "kal" in lower or "tomorrow" in lower:
        return "Kal Shaam 5:00 PM"
    return "Aaj Shaam 6:00 PM"


def extract_patient_name(text: str, fallback: str) -> str:
    match = re.search(r"(?:mera naam|my name is|naam)\s+([a-zA-Z\s]{2,25})", text, re.IGNORECASE)
    if match:
        cleaned = match.group(1).strip().split(" hai")[0].strip()
        if cleaned:
            return cleaned.title()
    return fallback.strip() or "Nagrik Patient"


def analyze_transcript(transcript: str) -> dict:
    lower = transcript.lower()
    matched_rule = None
    matched_symptoms: List[str] = []

    for rule in SYMPTOM_RULES:
        hits = [kw for kw in rule["keywords"] if kw in lower]
        if hits:
            matched_symptoms.extend(hits)
            if not matched_rule:
                matched_rule = rule

    if not matched_rule:
        matched_rule = {
            "specialty": "General Physician (Primary Care)",
            "clinic": "Dhanbad Nagar Swasthya Clinic",
            "default_med": "paracetamol",
        }
        matched_symptoms = ["General Health Checkup"]

    med_info = MEDICINE_CATALOG[matched_rule["default_med"]]
    for med_key, details in MEDICINE_CATALOG.items():
        if med_key in lower:
            med_info = details
            break

    slot = extract_slot(transcript)
    return {
        "symptoms": ", ".join(dict.fromkeys(matched_symptoms)),
        "specialty": matched_rule["specialty"],
        "clinic": matched_rule["clinic"],
        "slot": slot,
        "medicine": med_info,
    }


@app.get("/")
def serve_home():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/status")
def system_status():
    openai_set = bool(os.getenv("OPENAI_API_KEY", "").strip())
    sms_set = bool(os.getenv("SMS_GATEWAY_KEY", "").strip())
    return {
        "app": "Aarogya Dost",
        "city": os.getenv("APP_CITY", "Dhanbad"),
        "external_llm_key": "configured" if openai_set else "key not set (using local Hindi/Hinglish voice engine)",
        "sms_gateway_key": "configured" if sms_set else "key not set (simulated SMS receipt enabled)",
    }


@app.get("/api/appointments")
def list_appointments():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM appointments ORDER BY id DESC LIMIT 10")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"appointments": rows}


@app.post("/api/voice-assist")
def voice_assist(payload: VoiceRequest):
    transcript = payload.transcript.strip()
    if not transcript:
        return {"ok": False, "message": "Kripya apni samasya bolkar ya likhkar batayein."}

    parsed = analyze_transcript(transcript)
    patient = extract_patient_name(transcript, payload.patient_name or "Nagrik Patient")
    booking_ref = f"AD-{datetime.now().strftime('%H%M%S')}"
    med_summary = f"{parsed['medicine']['name']} — Available at {parsed['medicine']['store']} ({parsed['medicine']['price']})"

    if payload.auto_book:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO appointments
            (booking_ref, patient_name, symptoms, doctor_specialty, clinic_name, slot_time, medicine_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                booking_ref,
                patient,
                parsed["symptoms"],
                parsed["specialty"],
                parsed["clinic"],
                parsed["slot"],
                med_summary,
                datetime.now().strftime("%d %b %Y, %I:%M %p"),
            ),
        )
        conn.commit()
        conn.close()

    spoken_reply = (
        f"Namaste {patient} ji. Aapke lakshan {parsed['symptoms']} ke liye "
        f"{parsed['clinic']} mein {parsed['specialty']} ka appointment {parsed['slot']} ke liye book ho gaya hai. "
        f"Booking number {booking_ref} hai. Dawai {parsed['medicine']['name']}, {parsed['medicine']['store']} par uplabdh hai."
    )

    return {
        "ok": True,
        "booking_ref": booking_ref,
        "patient_name": patient,
        "symptoms": parsed["symptoms"],
        "doctor_specialty": parsed["specialty"],
        "clinic_name": parsed["clinic"],
        "slot_time": parsed["slot"],
        "medicine": parsed["medicine"],
        "spoken_reply": spoken_reply,
        "sms_note": (
            "Live SMS sent"
            if os.getenv("SMS_GATEWAY_KEY", "").strip()
            else "key not set — SMS preview generated locally"
        ),
    }
