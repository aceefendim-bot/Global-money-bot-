import os, json, sqlite3, logging
from datetime import datetime
import httpx
from fpdf import FPDF
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

DB_PATH = "bot_data.db"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
SOLANA_WALLET = os.getenv("SOLANA_WALLET", "AqJS5kHpFiNMMFeh9fFYjLbAXeXhAF4hkmmugDiGqNau")
PRICE_USDC = os.getenv("PRODUCT_PRICE_USDC", "19")

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS assets (id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT UNIQUE, title TEXT, article_html TEXT, pdf_filename TEXT, created_at TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, asset_id INTEGER, tx_signature TEXT, buyer_email TEXT, status TEXT, created_at TEXT)")
    conn.commit()
    conn.close()

async def send_telegram(text: str):
    if not TELEGRAM_TOKEN or "your_" in TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = "https://api." + f"telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    async with httpx.AsyncClient(timeout=15) as client:
        try:
            await client.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"})
        except Exception as e:
            logging.error(f"Telegram error: {e}")

async def fetch_live_trends() -> list:
    results = []
    api_url = "https://hn." + "algolia.com/api/v1/search?query=AI&tags=story&hitsPerPage=10"
    async with httpx.AsyncClient(timeout=15) as client:
        try:
            r = await client.get(api_url)
            for hit in r.json().get("hits", []):
                t = hit.get("title", "").strip()
                if len(t) > 15:
                    results.append({"title": t, "snippet": f"Trending AI topic ({hit.get('points', 10)} points)."})
        except Exception as e:
            logging.warning(f"Trend fetch error: {e}")
    return results
async def call_groq(prompt: str) -> str:
    url = "https://api." + "groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    payload = {"model": "openai/gpt-oss-120b", "messages": [{"role": "user", "content": prompt}], "temperature": 0.7, "max_tokens": 2200}
    async with httpx.AsyncClient(timeout=45) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

def create_pdf_guide(filename: str, title: str, guide_text: str):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 9, title.encode("latin-1", "replace").decode("latin-1"))
    pdf.ln(5)
    pdf.set_font("Helvetica", "", 11)
    for line in guide_text.encode("latin-1", "replace").decode("latin-1").split("\n"):
        clean = line.replace("**", "").replace("###", "").replace("##", "").strip()
        if clean:
            pdf.multi_cell(0, 7, clean)
            pdf.ln(2)
    pdf.output(os.path.join("static", "products", filename))

async def run_autonomous_cycle():
    init_db()
    trends = await fetch_live_trends()
    if not trends:
        return {"status": "no_trends"}
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    selected = None
    for t in trends:
        topic_key = t["title"][:85].strip()
        c.execute("SELECT id FROM assets WHERE topic = ?", (topic_key,))
        if not c.fetchone():
            selected = t
            break
    if not selected:
        conn.close()
        return {"status": "done"}
    topic_key = selected["title"][:85].strip()
    logging.info(f">>> Building asset for: {topic_key}")
    try:
        pdf_text = await call_groq(f"Write a step-by-step Action Playbook & 5 AI Prompts worth ${PRICE_USDC} USD on: {topic_key}. Plain text with clear headings.")
        slug = "".join(ch if ch.isalnum() else "_" for ch in topic_key[:28]).strip("_").lower()
        pdf_file = f"{slug}_{int(datetime.utcnow().timestamp())}.pdf"
        create_pdf_guide(pdf_file, f"PRO PLAYBOOK: {topic_key}", pdf_text)
        art_html = await call_groq(f"Write a 400-word blog post in clean HTML (<p>, <h3>, <ul>, <li> tags only) on: {topic_key}. End with a CTA to buy the full PDF playbook for ${PRICE_USDC} USDC.")
        now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        c.execute("INSERT INTO assets (topic, title, article_html, pdf_filename, created_at) VALUES (?, ?, ?, ?, ?)", (topic_key, topic_key, art_html, pdf_file, now_str))
        asset_id = c.lastrowid
        conn.commit()
        conn.close()
        devto_url = await publish_to_devto(topic_key, art_html, asset_id)
        promo_post = await call_groq(f"Write a punchy 3-sentence X/LinkedIn hook about: {topic_key}. End with: Get the full AI Playbook PDF here: {PUBLIC_SITE_URL.rstrip('/')}/post/{asset_id}")
        dev_line = f"\n<b>Dev.to Live Link:</b> {devto_url}" if devto_url else ""
        await send_telegram(f"<b>New Money Asset Created!</b>\n<b>Title:</b> {topic_key}{dev_line}\n\n<b>Copy-Paste Social Post:</b>\n<code>{promo_post}</code>")
        logging.info(f">>> SUCCESS! Created Asset #{asset_id}")
        return {"status": "created", "asset_id": asset_id}
    except Exception as e:
        conn.close()
        logging.error(f"Cycle error: {e}")
        return {"status": "error", "detail": str(e)}

DEVTO_API_KEY = os.getenv("DEVTO_API_KEY", "")
PUBLIC_SITE_URL = os.getenv("PUBLIC_SITE_URL", "http://localhost:8000")

async def publish_to_devto(title: str, html_body: str, asset_id: int) -> str:
    if not DEVTO_API_KEY or "your_" in DEVTO_API_KEY:
        return ""
    store_link = f"{PUBLIC_SITE_URL.rstrip('/')}/checkout/{asset_id}"
    md_body = f"{html_body}\n\n---\n### Get the Complete Copy-Paste AI Playbook & Prompt Pack\nDownload the full step-by-step PDF blueprint here: **[Unlock Pro Playbook (${PRICE_USDC} USDC)]({store_link})**"
    api_url = "https://dev." + "to/api/articles"
    headers = {"api-key": DEVTO_API_KEY, "Content-Type": "application/json"}
    payload = {
        "article": {
            "title": title,
            "published": True,
            "body_markdown": md_body,
            "tags": ["ai", "automation", "productivity", "saas"]
        }
    }
    async with httpx.AsyncClient(timeout=20) as client:
        try:
            r = await client.post(api_url, headers=headers, json=payload)
            if r.status_code in (200, 201):
                return r.json().get("url", "")
        except Exception as e:
            logging.warning(f"Dev.to publish error: {e}")
    return ""
