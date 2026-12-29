# VyaparAI — Multilingual AI Business Manager for Indian MSMEs

An AI-powered small business management web application built with **Python + FastAPI + SQLAlchemy (SQLite/MySQL) + HTML/CSS/JavaScript**, featuring a **Telugu (తెలుగు), Hindi (हिन्दी), and English** chat-to-action assistant.

## Features

- **Multilingual AI Chatbot (Telugu, Hindi & English)** — Understands scripts and transliterated prompts (Tenglish/Hinglish), plus browser **voice input (`🎤`)** for `te-IN`, `hi-IN`, and `en-IN`.
- **Chat-to-Action Workflows** — Create orders, check prices & stock, restock items, update order status, view low-stock alerts, and generate GST invoices straight from chat.
- **Order Management** — Add orders, filter by status, mark paid/completed, auto-decrement inventory, and restore stock on cancellation.
- **GST Invoice Generation** — Automatic invoice creation with a clean, printable/PDF-ready tax invoice view.
- **Sales Analytics & Power BI Export** — Daily, weekly, and monthly revenue charts, top-selling products, category breakdown, and 1-click CSV export for Power BI / Excel.
- **Inventory Management** — Multilingual product catalog (English, Telugu, Hindi names & aliases), GST rates, low-stock threshold alerts, and quick restocking.
- **Hybrid AI Engine** — Works **100% offline** out of the box with a built-in multilingual NLU engine. Add `GEMINI_API_KEY` in `.env` to upgrade to Gemini LLM intent classification.
- **MSME Pricing Plans View** — Ready-to-pitch ₹299 / ₹599 / ₹999 monthly subscription showcase inside Settings.

## Quick Start (Windows)

Double-click `run.bat`, or run in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open **http://127.0.0.1:8000** in your browser. Interactive API docs are available at **http://127.0.0.1:8000/docs**.

## Example Chat Prompts

| Language | Prompt |
|---|---|
| **Telugu** | `ఈ రోజు ఎంత అమ్మకాలు జరిగాయి?` |
| **Telugu** | `తక్కువ స్టాక్ ఉన్న వస్తువులు ఏవి?` |
| **Telugu** | `రమేష్ కి 2 బియ్యం, 1 చక్కెర ఆర్డర్ యాడ్ చెయ్` |
| **Hindi** | `आज कितनी बिक्री हुई?` |
| **Hindi** | `कम स्टॉक वाले सामान दिखाओ` |
| **Hindi** | `रमेश के लिए 2 चावल, 1 चीनी का ऑर्डर बनाओ` |
| **English** | `How many sales happened today?` |
| **English** | `Add order: 2 Basmati Rice, 1 Sugar for Ramesh` |
| **English** | `Add 20 stock to Sugar` |
| **English** | `Generate invoice for ORD-1001` |

## Switching to MySQL

1. Create a MySQL database:
   ```sql
   CREATE DATABASE vyapar_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
2. Copy `.env.example` to `.env` and update `DATABASE_URL`:
   ```env
   DATABASE_URL=mysql+pymysql://root:your_password@localhost:3306/vyapar_ai?charset=utf8mb4
   ```
3. Restart the app — SQLAlchemy automatically creates all tables and seeds demo data.

## Optional: Enable Gemini API

In `.env`, set:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
```

## Connecting Power BI

- Click **Export CSV** on the Analytics dashboard for instant Excel/Power BI import, **or**
- Connect Power BI Desktop directly to your MySQL `vyapar_ai` database (`orders`, `order_items`, `products`, `invoices` tables).
