# -*- coding: utf-8 -*-
"""
Telegram Menu Bot + Admin Panel
Features: category menu, wallet, referral, withdraw, full control from inside the bot (/admin)
Install:    pip install "python-telegram-bot==21.*"
Run:       python bot.py
"""
import sqlite3, time, datetime, secrets
from telegram import (Update, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo,
                      InlineKeyboardButton as B, InlineKeyboardMarkup as M)
from telegram.ext import (ApplicationBuilder, CommandHandler, MessageHandler,
                          CallbackQueryHandler, ContextTypes, filters)

# ================= SETTINGS =================
BOT_TOKEN = "PUT_YOUR_BOTFATHER_TOKEN_HERE"
ADMIN_IDS = [8709550556]   # Your Telegram ID (get it from @userinfobot)
# Link of your ad page on GitHub Pages (e.g. https://yourname.github.io/adpage/)
WEBAPP_URL = "https://arifulislam50.github.io/adpage/"

# ================= DATABASE =================
db = sqlite3.connect("bot.db", check_same_thread=False)
db.executescript("""
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, name TEXT, balance REAL DEFAULT 0,
    referred_by INTEGER, referrals INTEGER DEFAULT 0, banned INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS withdraws(
    wid INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount REAL,
    method TEXT, account TEXT, status TEXT DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS items(
    id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT, name TEXT, price REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS ad_views(
    user_id INTEGER, day TEXT, count INTEGER DEFAULT 0, last_ts REAL DEFAULT 0,
    PRIMARY KEY(user_id, day));
CREATE TABLE IF NOT EXISTS ad_nonces(
    nonce TEXT PRIMARY KEY, user_id INTEGER, ts REAL, used INTEGER DEFAULT 0);
""")
MIN_AD_SECONDS = 10   # a reward link used faster than this is rejected
DEFAULTS = {
    "bot_name": "🔥 FAST SERVICE BOT",
    "welcome": "Welcome {name}, please select an option from the menu.",
    "ref_bonus": "1", "min_withdraw": "20",
    "support": "@your_support_username", "bot_on": "1",
    "ad_reward": "0.10",     # TK per ad watched
    "ad_limit": "20",        # max ads per user per day
    "ad_cooldown": "30",     # seconds between two ads
}
for k, v in DEFAULTS.items():
    db.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
db.commit()
# one-time update: old default minimum withdraw 50 -> 20 (only if it was never changed)
db.execute("UPDATE settings SET value='20' WHERE key='min_withdraw' AND value='50'")
db.commit()

def S(key):
    return db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0]

def set_S(key, val):
    db.execute("UPDATE settings SET value=? WHERE key=?", (str(val), key)); db.commit()

def get_user(uid):
    return db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    # (0 id, 1 name, 2 balance, 3 referred_by, 4 referrals, 5 banned)

def add_balance(uid, amt):
    db.execute("UPDATE users SET balance=balance+? WHERE id=?", (amt, uid)); db.commit()

def is_admin(uid): return uid in ADMIN_IDS

# ================= KEYBOARDS =================
def main_menu():
    return ReplyKeyboardMarkup(
        [["🎬 WATCH AD & EARN"], ["🛒 SERVICES", "📊 STATUS"], ["👥 INVITE FRIEND", "💳 WALLET"], ["💬 SUPPORT"]],
        resize_keyboard=True)

def today():
    return datetime.date.today().isoformat()

def ad_status(uid):
    row = db.execute("SELECT count,last_ts FROM ad_views WHERE user_id=? AND day=?",
                     (uid, today())).fetchone()
    return row if row else (0, 0)

def categories():
    return [r[0] for r in db.execute("SELECT DISTINCT category FROM items ORDER BY category")]

def category_kb():
    rows = [[B(c, callback_data=f"cat|{c}")] for c in categories()]
    rows.append([B("🔙 BACK", callback_data="close")])
    return M(rows)

def items_kb(cat):
    rows = [[B(f"{n} - {p:g} TK", callback_data=f"item|{i}")] for i, n, p in
            db.execute("SELECT id,name,price FROM items WHERE category=?", (cat,))]
    rows.append([B("🔙 BACK", callback_data="cats")])
    return M(rows)

def admin_kb():
    on = S("bot_on") == "1"
    return M([
        [B("📊 Statistics", callback_data="a|stats"), B("🔍 Find User", callback_data="a|find")],
        [B("➕ Add Balance", callback_data="a|add"), B("➖ Cut Balance", callback_data="a|cut")],
        [B("🚫 Ban", callback_data="a|ban"), B("✅ Unban", callback_data="a|unban")],
        [B("💸 Pending Withdrawals", callback_data="a|wds")],
        [B("📦 Add Item", callback_data="a|additem"), B("🗑 Delete Item", callback_data="a|items")],
        [B("📢 Broadcast", callback_data="a|bc")],
        [B("⚙️ Settings", callback_data="a|settings")],
        [B(f"{'🟢 Bot ON' if on else '🔴 Bot OFF'} (tap to switch)", callback_data="a|toggle")],
        [B("❌ Close", callback_data="close")],
    ])

def settings_kb():
    names = {"bot_name": "Bot Name", "welcome": "Welcome Message", "ref_bonus": "Referral Bonus",
             "min_withdraw": "Min Withdraw", "support": "Support Username",
             "ad_reward": "Ad Reward (TK)", "ad_limit": "Ads per Day", "ad_cooldown": "Ad Cooldown (sec)"}
    rows = [[B(f"✏️ {v}: {S(k)[:20]}", callback_data=f"set|{k}")] for k, v in names.items()]
    rows.append([B("🔙 BACK", callback_data="a|home")])
    return M(rows)

BACK_ADMIN = M([[B("🔙 Admin Panel", callback_data="a|home")]])

# ================= USER SIDE =================
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not get_user(u.id):
        ref = None
        if ctx.args and ctx.args[0].isdigit() and int(ctx.args[0]) != u.id and get_user(int(ctx.args[0])):
            ref = int(ctx.args[0])
            bonus = float(S("ref_bonus"))
            add_balance(ref, bonus)
            db.execute("UPDATE users SET referrals=referrals+1 WHERE id=?", (ref,))
            try: await ctx.bot.send_message(ref, f"🎉 New referral! +{bonus:g} TK")
            except Exception: pass
        db.execute("INSERT INTO users(id,name,referred_by) VALUES(?,?,?)", (u.id, u.first_name, ref))
        db.commit()
    if ctx.args and ctx.args[0].startswith("ad_"):
        return await give_ad_reward(update, ctx, ctx.args[0][3:])
    await update.message.reply_text(
        f"{S('bot_name')}\n\n" + S("welcome").replace("{name}", u.first_name),
        reply_markup=main_menu())

async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid, text = update.effective_user.id, update.message.text
    user = get_user(uid)
    if not user:
        return await start(update, ctx)

    # ---- admin input step ----
    if is_admin(uid) and ctx.user_data.get("adm"):
        return await admin_input(update, ctx)

    if user[5]:
        return await update.message.reply_text("🚫 You have been banned from this bot.")
    if S("bot_on") != "1" and not is_admin(uid):
        return await update.message.reply_text("🛠 The bot is under maintenance. Please try again later.")

    # ---- withdraw account number ----
    if ctx.user_data.get("wd_method"):
        method = ctx.user_data.pop("wd_method")
        amount = user[2]
        if amount < float(S("min_withdraw")):
            return await update.message.reply_text("❌ Insufficient balance.")
        db.execute("INSERT INTO withdraws(user_id,amount,method,account) VALUES(?,?,?,?)",
                   (uid, amount, method, text))
        db.execute("UPDATE users SET balance=0 WHERE id=?", (uid,)); db.commit()
        wid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        await update.message.reply_text(f"✅ Withdraw request #{wid} submitted.")
        for a in ADMIN_IDS:
            try:
                await ctx.bot.send_message(a, wd_text(wid), reply_markup=wd_kb(wid))
            except Exception: pass
        return

    if text == "🎬 WATCH AD & EARN":
        return await ad_menu(update, ctx)
    if text == "🛒 SERVICES":
        if not categories():
            return await update.message.reply_text("No items available yet.")
        await update.message.reply_text("🌍 Select Category:", reply_markup=category_kb())
    elif text == "💳 WALLET":
        await update.message.reply_text(
            f"━━━━━━━━━━━━\n💳 BALANCE → {user[2]:.2f} TK\n━━━━━━━━━━━━",
            reply_markup=M([[B("💸 Withdraw", callback_data="withdraw")]]))
    elif text == "👥 INVITE FRIEND":
        me = await ctx.bot.get_me()
        await update.message.reply_text(
            f"👥 Your referral link:\nhttps://t.me/{me.username}?start={uid}\n\n"
            f"Per referral: {float(S('ref_bonus')):g} TK\nTotal referrals: {user[4]}")
    elif text == "📊 STATUS":
        total = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        await update.message.reply_text(f"📊 Total users: {total}")
    elif text == "💬 SUPPORT":
        await update.message.reply_text(f"💬 Support: {S('support')}")

def wd_text(wid):
    u, a, m, acc, st = db.execute(
        "SELECT user_id,amount,method,account,status FROM withdraws WHERE wid=?", (wid,)).fetchone()
    return f"💸 Withdraw #{wid}\nUser: {u}\nAmount: {a:.2f} TK\n{m}: {acc}\nStatus: {st}"

def wd_kb(wid):
    return M([[B("✅ Paid", callback_data=f"wd|ok|{wid}"), B("❌ Reject", callback_data=f"wd|no|{wid}")]])

# ================= AD REWARD =================
async def ad_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    count, last = ad_status(uid)
    limit, cooldown = int(float(S("ad_limit"))), float(S("ad_cooldown"))
    head = f"🎬 Earn {float(S('ad_reward')):g} TK per ad\n📊 Today: {count}/{limit}\n\n"
    if not WEBAPP_URL.startswith("https://"):
        return await update.message.reply_text(head + "⚠️ Ad page is not set up yet.")
    if count >= limit:
        return await update.message.reply_text(head + "⛔ Daily limit reached. Come back tomorrow!")
    wait = int(cooldown - (time.time() - last))
    if wait > 0:
        return await update.message.reply_text(head + f"⏳ Please wait {wait} seconds.")
    nonce = secrets.token_hex(8)
    db.execute("INSERT INTO ad_nonces(nonce,user_id,ts) VALUES(?,?,?)", (nonce, uid, time.time()))
    db.commit()
    me = await ctx.bot.get_me()
    url = f"{WEBAPP_URL}?n={nonce}&b={me.username}"
    await update.message.reply_text(
        head + "👇 Tap the button, watch the full ad, then come back here.",
        reply_markup=M([[B("▶ WATCH AD", web_app=WebAppInfo(url=url))]]))

async def give_ad_reward(update: Update, ctx: ContextTypes.DEFAULT_TYPE, nonce):
    uid = update.effective_user.id
    msg = update.effective_message
    row = db.execute("SELECT user_id,ts,used FROM ad_nonces WHERE nonce=?", (nonce,)).fetchone()
    if not row or row[0] != uid or row[2]:
        return await msg.reply_text("❌ This reward link is invalid or already used.", reply_markup=main_menu())
    age = time.time() - row[1]
    if age < MIN_AD_SECONDS or age > 1800:
        return await msg.reply_text("❌ Reward not accepted. Please watch the full ad.", reply_markup=main_menu())
    db.execute("UPDATE ad_nonces SET used=1 WHERE nonce=?", (nonce,))
    db.commit()
    count, _ = ad_status(uid)
    limit = int(float(S("ad_limit")))
    if count >= limit:
        return await msg.reply_text(f"⛔ Daily limit reached ({limit} ads).", reply_markup=main_menu())
    reward = float(S("ad_reward"))
    db.execute("""INSERT INTO ad_views(user_id,day,count,last_ts) VALUES(?,?,1,?)
                  ON CONFLICT(user_id,day) DO UPDATE SET count=count+1, last_ts=excluded.last_ts""",
               (uid, today(), time.time()))
    db.commit()
    add_balance(uid, reward)
    await msg.reply_text(
        f"✅ +{reward:g} TK added!\n💳 Balance: {get_user(uid)[2]:.2f} TK\n🎬 Today: {count + 1}/{limit}",
        reply_markup=main_menu())

async def on_webapp_data(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """The ad page sends 'ad_done' here after the user finished the ad."""
    uid = update.effective_user.id
    user = get_user(uid)
    if not user or user[5]:
        return
    if update.effective_message.web_app_data.data != "ad_done":
        return
    count, last = ad_status(uid)
    limit, cooldown = int(float(S("ad_limit"))), float(S("ad_cooldown"))
    if count >= limit:
        return await update.effective_message.reply_text(
            f"⛔ Daily limit reached ({limit} ads). Come back tomorrow!", reply_markup=main_menu())
    if time.time() - last < cooldown:
        return await update.effective_message.reply_text(
            f"⏳ Please wait {int(cooldown - (time.time() - last))} seconds before the next ad.",
            reply_markup=main_menu())
    reward = float(S("ad_reward"))
    db.execute("""INSERT INTO ad_views(user_id,day,count,last_ts) VALUES(?,?,1,?)
                  ON CONFLICT(user_id,day) DO UPDATE SET count=count+1, last_ts=excluded.last_ts""",
               (uid, today(), time.time()))
    db.commit()
    add_balance(uid, reward)
    await update.effective_message.reply_text(
        f"✅ +{reward:g} TK added!\n💳 Balance: {get_user(uid)[2]:.2f} TK\n"
        f"🎬 Today: {count + 1}/{limit}", reply_markup=main_menu())

# ================= ADMIN PANEL =================
async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    ctx.user_data.pop("adm", None)
    await update.message.reply_text("👑 Admin Panel", reply_markup=admin_kb())

PROMPTS = {
    "find": "🔍 Send the user ID:",
    "add": "➕ Send: USER_ID AMOUNT\nExample: 12345678 50",
    "cut": "➖ Send: USER_ID AMOUNT",
    "ban": "🚫 Send the user ID to ban:",
    "unban": "✅ Send the user ID to unban:",
    "additem": "📦 Send: Category | Item name | Price\nExample: 📦 Package A | Item 1 | 10",
    "bc": "📢 Send the message to broadcast (text, photo or video):",
}

async def admin_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    mode = ctx.user_data.pop("adm")
    msg = update.message
    text = (msg.text or "").strip()
    try:
        if mode == "find":
            u = get_user(int(text))
            if not u:
                return await msg.reply_text("❌ User not found.", reply_markup=BACK_ADMIN)
            await msg.reply_text(
                f"👤 {u[1]} ({u[0]})\n💳 Balance: {u[2]:.2f} TK\n👥 Referrals: {u[4]}\n"
                f"Status: {'🚫 Banned' if u[5] else '✅ Active'}", reply_markup=BACK_ADMIN)
        elif mode in ("add", "cut"):
            uid, amt = text.split()
            uid, amt = int(uid), float(amt)
            if not get_user(uid):
                return await msg.reply_text("❌ User not found.", reply_markup=BACK_ADMIN)
            add_balance(uid, amt if mode == "add" else -amt)
            await msg.reply_text(f"✅ {uid} → {'+' if mode == 'add' else '-'}{amt:g} TK",
                                 reply_markup=BACK_ADMIN)
            try: await ctx.bot.send_message(uid, f"💳 Your balance was updated: {'+' if mode == 'add' else '-'}{amt:g} TK")
            except Exception: pass
        elif mode in ("ban", "unban"):
            db.execute("UPDATE users SET banned=? WHERE id=?", (1 if mode == "ban" else 0, int(text)))
            db.commit()
            await msg.reply_text(f"✅ {text} has been {'banned' if mode == 'ban' else 'unbanned'}.",
                                 reply_markup=BACK_ADMIN)
        elif mode == "additem":
            cat, name, price = [p.strip() for p in text.split("|")]
            db.execute("INSERT INTO items(category,name,price) VALUES(?,?,?)", (cat, name, float(price)))
            db.commit()
            await msg.reply_text(f"✅ Added: {cat} → {name} ({price} TK)", reply_markup=BACK_ADMIN)
        elif mode == "bc":
            sent = fail = 0
            for (uid,) in db.execute("SELECT id FROM users WHERE banned=0").fetchall():
                try:
                    await msg.copy(uid); sent += 1
                except Exception:
                    fail += 1
            await msg.reply_text(f"📢 Sent: {sent}, Failed: {fail}", reply_markup=BACK_ADMIN)
        elif mode.startswith("set:"):
            key = mode[4:]
            if key in ("ref_bonus", "min_withdraw", "ad_reward", "ad_limit", "ad_cooldown"):
                float(text)  # must be a number
            set_S(key, text)
            await msg.reply_text("✅ Saved.", reply_markup=settings_kb())
    except Exception:
        await msg.reply_text("❌ Wrong format, please try again.", reply_markup=BACK_ADMIN)

async def admin_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """broadcast with media"""
    if is_admin(update.effective_user.id) and ctx.user_data.get("adm") == "bc":
        await admin_input(update, ctx)

# ================= BUTTON HANDLER =================
async def buttons(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    d = q.data.split("|")
    uid = q.from_user.id

    # ---- user buttons ----
    if d[0] == "close":
        return await q.message.delete()
    if d[0] == "cats":
        return await q.edit_message_text("🌍 Select Category:", reply_markup=category_kb())
    if d[0] == "cat":
        return await q.edit_message_text(f"{d[1]}\nSelect an item:", reply_markup=items_kb(d[1]))
    if d[0] == "item":
        row = db.execute("SELECT category,name,price FROM items WHERE id=?", (int(d[1]),)).fetchone()
        if not row: return
        return await q.edit_message_text(
            f"━━━━━━━━━━━━\n✅ {row[1]}\n💰 Price: {row[2]:g} TK\n━━━━━━━━━━━━\n"
            f"To order, contact: {S('support')}",
            reply_markup=M([[B("🔙 BACK", callback_data=f"cat|{row[0]}")]]))
    if d[0] == "withdraw":
        bal, mn = get_user(uid)[2], float(S("min_withdraw"))
        if bal < mn:
            return await q.message.reply_text(f"❌ Minimum withdraw is {mn:g} TK")
        return await q.message.reply_text("Select payment method:", reply_markup=M([[
            B("bKash", callback_data="wm|bKash"), B("Nagad", callback_data="wm|Nagad"),
            B("Rocket", callback_data="wm|Rocket")]]))
    if d[0] == "wm":
        ctx.user_data["wd_method"] = d[1]
        return await q.message.reply_text(f"Enter your {d[1]} number:")

    # ---- admin buttons ----
    if not is_admin(uid):
        return
    if d[0] == "wd":
        wid = int(d[2])
        row = db.execute("SELECT user_id,amount,status FROM withdraws WHERE wid=?", (wid,)).fetchone()
        if not row or row[2] != "pending":
            return await q.edit_message_text("Already processed.")
        if d[1] == "ok":
            db.execute("UPDATE withdraws SET status='paid' WHERE wid=?", (wid,))
            note = f"✅ Withdraw #{wid} has been paid."
        else:
            db.execute("UPDATE withdraws SET status='rejected' WHERE wid=?", (wid,))
            add_balance(row[0], row[1])
            note = f"❌ Withdraw #{wid} rejected, amount refunded to your balance."
        db.commit()
        try: await ctx.bot.send_message(row[0], note)
        except Exception: pass
        return await q.edit_message_text(wd_text(wid))
    if d[0] == "set":
        ctx.user_data["adm"] = f"set:{d[1]}"
        hint = "\n(Use {name} in the welcome message to insert the user's name)" if d[1] == "welcome" else ""
        return await q.message.reply_text(f"Send the new value:{hint}")
    if d[0] == "delitem":
        db.execute("DELETE FROM items WHERE id=?", (int(d[1]),)); db.commit()
        d = ["a", "items"]  # show the list again
    if d[0] != "a":
        return

    act = d[1]
    if act == "home":
        ctx.user_data.pop("adm", None)
        await q.edit_message_text("👑 Admin Panel", reply_markup=admin_kb())
    elif act == "stats":
        users = db.execute("SELECT COUNT(*), COALESCE(SUM(balance),0) FROM users").fetchone()
        banned = db.execute("SELECT COUNT(*) FROM users WHERE banned=1").fetchone()[0]
        pend = db.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM withdraws WHERE status='pending'").fetchone()
        paid = db.execute("SELECT COALESCE(SUM(amount),0) FROM withdraws WHERE status='paid'").fetchone()[0]
        ads_today = db.execute("SELECT COALESCE(SUM(count),0) FROM ad_views WHERE day=?", (today(),)).fetchone()[0]
        await q.edit_message_text(
            f"📊 Statistics\n\n👥 Total users: {users[0]}\n🚫 Banned: {banned}\n"
            f"💳 Total user balance: {users[1]:.2f} TK\n"
            f"⏳ Pending withdrawals: {pend[0]} ({pend[1]:.2f} TK)\n✅ Total paid: {paid:.2f} TK\n"
            f"🎬 Ads watched today: {ads_today}",
            reply_markup=BACK_ADMIN)
    elif act == "toggle":
        set_S("bot_on", "0" if S("bot_on") == "1" else "1")
        await q.edit_message_reply_markup(admin_kb())
    elif act == "settings":
        await q.edit_message_text("⚙️ Settings — tap one to change it:", reply_markup=settings_kb())
    elif act == "wds":
        rows = db.execute("SELECT wid FROM withdraws WHERE status='pending' ORDER BY wid LIMIT 20").fetchall()
        if not rows:
            return await q.edit_message_text("✅ No pending withdrawals.", reply_markup=BACK_ADMIN)
        await q.edit_message_text(f"⏳ Pending withdrawals: {len(rows)}", reply_markup=BACK_ADMIN)
        for (wid,) in rows:
            await q.message.reply_text(wd_text(wid), reply_markup=wd_kb(wid))
    elif act == "items":
        rows = db.execute("SELECT id,category,name,price FROM items ORDER BY category").fetchall()
        kb = [[B(f"🗑 {c} → {n} ({p:g})", callback_data=f"delitem|{i}")] for i, c, n, p in rows]
        kb.append([B("🔙 BACK", callback_data="a|home")])
        await q.edit_message_text("Tap an item to delete it:" if rows else "No items.",
                                  reply_markup=M(kb))
    elif act in PROMPTS:
        ctx.user_data["adm"] = act
        await q.message.reply_text(PROMPTS[act])

# ================= RUN =================
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, on_webapp_data))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(filters.PHOTO | filters.VIDEO | filters.Document.ALL, admin_photo))
    print("Bot running...")
    import asyncio; asyncio.set_event_loop(asyncio.new_event_loop())
    app.run_polling()

if __name__ == "__main__":
    main()
