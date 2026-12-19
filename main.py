import os
import sqlite3
from datetime import datetime
from contextlib import asynccontextmanager
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, RedirectResponse
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv
from bot_engine import (
    init_db, run_autonomous_cycle, send_telegram,
    DB_PATH, SOLANA_WALLET, PRICE_USDC
)

load_dotenv()
scheduler = AsyncIOScheduler()

@asynccontextmanager
async def lifespan(app):
    init_db()
    scheduler.add_job(run_autonomous_cycle, "interval", hours=6, id="auto_money_job", replace_existing=True)
    scheduler.start()
    yield
    scheduler.shutdown()

def base_layout(title: str, content: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title}</title>
  <script src="https://tailwindcss.com"></script>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen font-sans">
  <nav class="border-b border-slate-800 bg-slate-900/80 sticky top-0 z-10 backdrop-blur">
    <div class="max-w-4xl mx-auto px-4 py-4 flex justify-between items-center">
      <a href="/" class="text-xl font-bold text-emerald-400">AI Alpha Vault</a>
      <div class="space-x-4 text-sm">
        <a href="/" class="hover:text-emerald-400">Guides & Store</a>
        <a href="/admin" class="text-slate-400 hover:text-white">Admin</a>
      </div>
    </div>
  </nav>
  <main class="max-w-4xl mx-auto px-4 py-8">
    {content}
  </main>
</body>
</html>"""

async def storefront(request):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, title, article_html, created_at FROM assets ORDER BY id DESC")
    rows = c.fetchall()
    conn.close()

    if not rows:
        cards = """
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-8 text-center">
          <h2 class="text-2xl font-bold mb-2">Autonomous Engine Ready</h2>
          <p class="text-slate-400 mb-6">No guides generated yet. Trigger the first live internet hunt now.</p>
          <a href="/admin" class="bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold px-6 py-3 rounded-lg">Open Admin & Run Bot</a>
        </div>"""
    else:
        cards = ""
        for r in rows:
            cards += f"""
            <article class="bg-slate-900 border border-slate-800 rounded-xl p-6 mb-6">
              <div class="text-xs text-emerald-400 mb-1">{r[3]}</div>
              <h2 class="text-2xl font-bold mb-3"><a href="/post/{r[0]}" class="hover:text-emerald-400">{r[1]}</a></h2>
              <div class="text-slate-300 space-y-3 mb-5">{r[2][:420]}...</div>
              <div class="flex flex-wrap gap-3">
                <a href="/post/{r[0]}" class="bg-slate-800 hover:bg-slate-700 px-4 py-2 rounded-lg text-sm font-semibold">Read Full Guide</a>
                <a href="/checkout/{r[0]}" class="bg-emerald-500 hover:bg-emerald-400 text-slate-950 px-4 py-2 rounded-lg text-sm font-bold">Unlock Pro PDF (${PRICE_USDC} USDC)</a>
              </div>
            </article>"""

    hero = f"""
    <div class="mb-8">
      <h1 class="text-3xl font-extrabold mb-2">Daily AI Workflows, Reviews & Pro Playbooks</h1>
      <p class="text-slate-400">Actionable automation blueprints updated automatically from live global trends. Instant Solana USDC checkout.</p>
    </div>
    {cards}"""
    return HTMLResponse(base_layout("AI Alpha Vault - Global Storefront", hero))

async def view_post(request):
    asset_id = int(request.path_params["asset_id"])
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, title, article_html, created_at FROM assets WHERE id = ?", (asset_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")

    html = f"""
    <article class="bg-slate-900 border border-slate-800 rounded-xl p-6 md:p-8">
      <div class="text-xs text-emerald-400 mb-2">{row[3]}</div>
      <h1 class="text-3xl font-extrabold mb-6">{row[1]}</h1>
      <div class="prose prose-invert max-w-none space-y-4 text-slate-200 leading-relaxed mb-8">
        {row[2]}
      </div>
      <div class="border-t border-slate-800 pt-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h3 class="text-lg font-bold text-white">Want the Complete Copy-Paste Playbook PDF?</h3>
          <p class="text-sm text-slate-400">Includes full prompts, templates & step-by-step execution checklist.</p>
        </div>
        <a href="/checkout/{row[0]}" class="bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold px-6 py-3 rounded-lg text-center">
          Buy PDF (${PRICE_USDC} USDC)
        </a>
      </div>
    </article>"""
    return HTMLResponse(base_layout(row[1], html))

async def checkout_page(request):
    asset_id = int(request.path_params["asset_id"])
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, title FROM assets WHERE id = ?", (asset_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")

    solana_pay_uri = f"solana:{SOLANA_WALLET}?amount={PRICE_USDC}&label=AIAlphaVault&message=Playbook_{asset_id}"
    html = f"""
    <div class="max-w-xl mx-auto bg-slate-900 border border-slate-800 rounded-xl p-6 md:p-8">
      <h1 class="text-2xl font-bold mb-2">Instant Crypto Checkout</h1>
      <p class="text-slate-400 text-sm mb-6">Item: <span class="text-white font-semibold">{row[1]}</span></p>

      <div class="bg-slate-950 border border-slate-800 rounded-lg p-4 mb-6">
        <div class="text-xs text-slate-400 uppercase mb-1">Step 1: Send Exact Amount</div>
        <div class="text-2xl font-extrabold text-emerald-400 mb-3">{PRICE_USDC} USDC <span class="text-xs font-normal text-slate-400">(Solana Network)</span></div>
        <div class="text-xs text-slate-400 mb-1">To Solana Address:</div>
        <div class="bg-slate-900 p-3 rounded text-xs font-mono break-all select-all border border-slate-700 text-emerald-300">{SOLANA_WALLET}</div>
        <div class="mt-3">
          <a href="{solana_pay_uri}" class="inline-block text-xs bg-indigo-600 hover:bg-indigo-500 text-white px-3 py-2 rounded font-semibold">Open in Phantom / Solflare App</a>
        </div>
      </div>

      <form action="/confirm-order/{asset_id}" method="post" class="space-y-4">
        <div>
          <label class="block text-sm font-medium mb-1">Step 2: Paste Solana Transaction Signature (TxID)</label>
          <input type="text" name="tx_signature" required placeholder="e.g. 5xK9..." class="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
        </div>
        <div>
          <label class="block text-sm font-medium mb-1">Your Email (for backup receipt)</label>
          <input type="email" name="buyer_email" required placeholder="you@example.com" class="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
        </div>
        <button type="submit" class="w-full bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold py-3 rounded-lg">
          Verify Payment & Download PDF
        </button>
      </form>
    </div>"""
    return HTMLResponse(base_layout("Checkout - USDC", html))

async def confirm_order(request):
    asset_id = int(request.path_params["asset_id"])
    form = await request.form()
    tx_signature = str(form.get("tx_signature", "")).strip()
    buyer_email = str(form.get("buyer_email", "")).strip()
    if len(tx_signature) < 20:
        raise HTTPException(status_code=400, detail="Invalid Solana transaction signature")

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT title, pdf_filename FROM assets WHERE id = ?", (asset_id,))
    asset = c.fetchone()
    if not asset:
        conn.close()
        raise HTTPException(status_code=404, detail="Product not found")

    now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    c.execute(
        "INSERT INTO orders (asset_id, tx_signature, buyer_email, status, created_at) VALUES (?, ?, ?, ?, ?)",
        (asset_id, tx_signature, buyer_email, "SUBMITTED", now_str)
    )
    conn.commit()
    conn.close()

    await send_telegram(
        f"<b>New USDC Order Submitted!</b>\n"
        f"<b>Product:</b> {asset[0]}\n"
        f"<b>Amount:</b> ${PRICE_USDC} USDC\n"
        f"<b>Buyer:</b> {buyer_email}\n"
        f"<b>TxID:</b> <code>{tx_signature}</code>"
    )
    return RedirectResponse(url=f"/static/products/{asset[1]}", status_code=303)

async def admin_panel(request):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM assets")
    asset_count = c.fetchone()[0]
    c.execute("SELECT id, asset_id, tx_signature, buyer_email, created_at FROM orders ORDER BY id DESC LIMIT 10")
    orders = c.fetchall()
    conn.close()

    order_rows = "".join([
        f"<tr class='border-b border-slate-800'><td class='py-2'>#{o[0]}</td><td>Asset #{o[1]}</td><td class='font-mono text-xs'>{o[2][:18]}...</td><td>{o[3]}</td><td class='text-xs text-slate-400'>{o[4]}</td></tr>"
        for o in orders
    ]) or "<tr><td colspan='5' class='py-4 text-slate-500 text-center'>No orders yet.</td></tr>"

    html = f"""
    <div class="space-y-6">
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-6 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <h1 class="text-2xl font-bold">Bot Control Center</h1>
          <p class="text-sm text-slate-400">Wallet: <span class="font-mono text-emerald-400">{SOLANA_WALLET[:12]}...{SOLANA_WALLET[-6:]}</span> | Published Assets: <b>{asset_count}</b></p>
        </div>
        <form action="/admin/run-now" method="post">
          <button type="submit" class="bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold px-5 py-2.5 rounded-lg">
            Run Live Hunt & Build Now
          </button>
        </form>
      </div>

      <div class="bg-slate-900 border border-slate-800 rounded-xl p-6 overflow-x-auto">
        <h2 class="text-lg font-bold mb-4">Recent Crypto Orders</h2>
        <table class="w-full text-left text-sm">
          <thead><tr class="border-b border-slate-700 text-slate-400"><th class="py-2">Order</th><th>Item</th><th>Solana TxID</th><th>Email</th><th>Time</th></tr></thead>
          <tbody>{order_rows}</tbody>
        </table>
      </div>
    </div>"""
    return HTMLResponse(base_layout("Admin Control Center", html))

async def trigger_run(request):
    await run_autonomous_cycle()
    return RedirectResponse(url="/admin", status_code=303)

os.makedirs("static/products", exist_ok=True)
routes = [
    Route("/", storefront),
    Route("/post/{asset_id:int}", view_post),
    Route("/checkout/{asset_id:int}", checkout_page),
    Route("/confirm-order/{asset_id:int}", confirm_order, methods=["POST"]),
    Route("/admin", admin_panel),
    Route("/admin/run-now", trigger_run, methods=["POST"]),
    Mount("/static", app=StaticFiles(directory="static"), name="static"),
]

app = Starlette(routes=routes, lifespan=lifespan)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=int(os.getenv("PORT", 8000)), reload=False)
