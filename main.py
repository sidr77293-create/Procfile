# -*- coding: utf-8 -*-
import asyncio

# Fix for "RuntimeError: There is no current event loop" in Python 3.12+
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from pyrogram import Client, filters, StopPropagation
from pyrogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton, \
    CallbackQuery, ReplyKeyboardRemove
from pyrogram.errors import FloodWait, PeerIdInvalid, RPCError, UsernameNotOccupied, UserNotParticipant
import asyncio
import logging
import re
import random
import json
import os
import pytz
import gc
import datetime
import time
from pyrogram.raw.functions.contacts import ResolvePhone
from pyrogram.raw.functions.users import GetFullUser
from pyrogram.raw.functions.contacts import ImportContacts
from pyrogram.raw.types import InputPhoneContact

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('bot.log')
    ]
)
logger = logging.getLogger(__name__)
logging.getLogger("pyrogram").setLevel(logging.WARNING)

# Telegram API credentials
api_id = 22520485
api_hash = "f7b13678281d89e5deb5b02f8bc718a3"
bot_token = "7207111042:AAEClG6lFCf-_yf9CMn1BP2kN_2dqvmlQyI"

# Premium System Settings
PREMIUM_PLANS = {
    "1day": {"price": 100, "duration": 86400, "label": "1 Day Plan"},
    "7days": {"price": 700, "duration": 604800, "label": "7 Days Plan"},
    "30days": {"price": 3000, "duration": 2592000, "label": "30 Days Plan"}
}
ADMINS = [5718596664]
MANDATORY_CHANNELS = ["@BotSeller25", "@DailyEarningTips25"]

# Payment Details (Defaults)
PAYMENT_DETAILS = {
    "bkash": "01904452508",
    "binance": "xxxxx"
}

# Storage
premium_users = {}
BOT_FREE_MODE = False
user_sessions = {}
user_accounts = {}
account_daily_usage = {}
BD_TIMEZONE = pytz.timezone('Asia/Dhaka')

class UserState:
    AWAITING_PHONE = 1
    AWAITING_CODE = 2
    AWAITING_2FA_PASSWORD = 3
    LOGGED_IN = 4
    AWAITING_BULK_NUMBERS = 5
    CHOOSING_ACCOUNT = 6
    ADDING_ACCOUNT = 7
    AWAITING_ADMIN_INPUT = 9

# Initialize the bot
time.sleep(1)
bot = Client("number_checker_bot", api_id=api_id, api_hash=api_hash, bot_token=bot_token, workdir=".")

# ============ HELPERS ============

def get_current_date_bd():
    return datetime.datetime.now(BD_TIMEZONE).strftime("%Y-%m-%d")

def save_accounts():
    try:
        with open("accounts_data.json", "w") as f:
            data = {str(k): [{"phone": a["phone"], "session_name": a["session_name"], "is_active": a.get("is_active", False)} for a in v] for k, v in user_accounts.items()}
            json.dump(data, f, indent=2)
    except Exception: pass

def load_accounts():
    global user_accounts
    try:
        if os.path.exists("accounts_data.json"):
            with open("accounts_data.json", "r") as f:
                data = json.load(f)
                user_accounts = {int(k): [{"phone": a["phone"], "session_name": a["session_name"], "is_active": a["is_active"], "client": None} for a in v] for k, v in data.items()}
    except Exception: pass

def save_daily_usage():
    try:
        with open("daily_usage.json", "w") as f: json.dump(account_daily_usage, f, indent=2)
    except Exception: pass

def load_daily_usage():
    global account_daily_usage
    try:
        if os.path.exists("daily_usage.json"):
            with open("daily_usage.json", "r") as f: account_daily_usage = json.load(f)
    except Exception: pass

def save_premium():
    try:
        with open("premium_users.json", "w") as f: json.dump(premium_users, f)
        with open("premium_prices.json", "w") as f: json.dump({
            "plans": PREMIUM_PLANS,
            "payments": PAYMENT_DETAILS,
            "free_mode": BOT_FREE_MODE
        }, f)
    except Exception: pass

def load_premium():
    global premium_users, PAYMENT_DETAILS, BOT_FREE_MODE
    try:
        if os.path.exists("premium_users.json"):
            with open("premium_users.json", "r") as f: premium_users = json.load(f)
        if os.path.exists("premium_prices.json"):
            with open("premium_prices.json", "r") as f:
                data = json.load(f)
                if "plans" in data:
                    for k, v in data["plans"].items():
                        if k in PREMIUM_PLANS: PREMIUM_PLANS[k]["price"] = v["price"]
                if "payments" in data:
                    PAYMENT_DETAILS.update(data["payments"])
                if "free_mode" in data:
                    BOT_FREE_MODE = data["free_mode"]
    except Exception: pass

def is_premium(user_id):
    if BOT_FREE_MODE: return True
    uid = str(user_id)
    if uid in premium_users:
        if premium_users[uid]["expiry"] > time.time(): return True
        else:
            del premium_users[uid]
            save_premium()
    return False

def get_account_usage_key(user_id, phone, date=None):
    if not date: date = get_current_date_bd()
    cleaned_phone = re.sub(r'[^\d]', '', phone)
    return f"{user_id}_{cleaned_phone}_{date}"

async def init_client(user_id, account):
    if account.get("client"): return account["client"]
    try:
        client = Client(account["session_name"], api_id=api_id, api_hash=api_hash, workdir=".")
        await client.start()
        try:
            db_conn = client.storage.conn
            db_conn.execute("PRAGMA journal_mode=WAL")
            db_conn.commit()
        except: pass
        account["client"] = client
        return client
    except Exception:
        account["is_active"] = False
        return None

async def check_number(client, phone):
    try:
        contact = InputPhoneContact(client_id=random.randint(1, 1e9), phone=phone, first_name="Check", last_name="")
        res = await client.invoke(ImportContacts(contacts=[contact]))
        if res.users:
            user = res.users[0]
            try: await client.delete_contacts([user.id])
            except: pass
            return {"exists": True, "user": user}
    except: pass
    try:
        user = await client.get_users(phone)
        if user: return {"exists": True, "user": user}
    except: pass
    return {"exists": False}

# ============ KEYBOARDS ============

def create_main_menu_keyboard(is_admin=False):
    buttons = []
    if is_admin:
        buttons.append([KeyboardButton("💰 Price Panel"), KeyboardButton("📊 Admin Stats")])
    buttons.append([KeyboardButton("🚀 Bulk Check"), KeyboardButton("💎 Premium")])
    buttons.append([KeyboardButton("➕ Add Account"), KeyboardButton("📱 Manager")])
    buttons.append([KeyboardButton("🔄 Status"), KeyboardButton("🗑️ Delete")])
    buttons.append([KeyboardButton("🚪 Logout"), KeyboardButton("🏠 Home")])
    return ReplyKeyboardMarkup(buttons, resize_keyboard=True)

def create_account_list_keyboard(accounts, action_type):
    buttons = []
    for i in range(0, len(accounts), 2):
        row = []
        for j in range(2):
            if i + j < len(accounts):
                acc = accounts[i+j]
                status = "ON" if acc.get("is_active") else "OFF"
                label = f"{i+j+1}. {acc['phone']} ({status})" if action_type == "toggle" else f"{i+j+1}. {acc['phone']}"
                row.append(KeyboardButton(label))
        buttons.append(row)
    buttons.append([KeyboardButton("🏠 Home")])
    return ReplyKeyboardMarkup(buttons, resize_keyboard=True)

# ============ UNIVERSAL BUTTON HANDLER (High Priority) ============

@bot.on_message(filters.private, group=-1)
async def button_router(client, message):
    text = message.text.strip() if message.text else ""
    user_id = message.from_user.id
    is_admin = user_id in ADMINS

    # Check if the text matches any button
    if "🏠 Home" in text or text == "/start":
        if user_id in user_sessions: del user_sessions[user_id]
        await message.reply_text(
            "✨ **Welcome to Telegram Checker Pro**\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "Select an action from the dashboard below:",
            reply_markup=create_main_menu_keyboard(is_admin)
        )
        raise StopPropagation

    # Premium check for all non-admin buttons
    if not is_admin and not is_premium(user_id) and text in [
        "🚀 Bulk Check", "➕ Add Account", "📱 Manager", "🔄 Status", "🗑️ Delete", "🚪 Logout"
    ]:
        msg_pre = (
            "💎 **Premium Required**\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "This feature is only available for premium users.\n\n"
            "💵 **Packages:**\n"
            f"• 1 Day: `{PREMIUM_PLANS['1day']['price']} BDT`\n"
            f"• 7 Days: `{PREMIUM_PLANS['7days']['price']} BDT`\n"
            f"• 30 Days: `{PREMIUM_PLANS['30days']['price']} BDT`\n\n"
            "💳 **Payment:**\n"
            f"• Bkash: `{PAYMENT_DETAILS['bkash']}`\n"
            f"• Binance: `{PAYMENT_DETAILS['binance']}`\n\n"
            "Send proof to @lutfunna24"
        )
        await message.reply_text(msg_pre, reply_markup=create_main_menu_keyboard(is_admin))
        raise StopPropagation

    if "📱 Manager" in text:
        accounts = user_accounts.get(user_id, [])
        active = sum(1 for a in accounts if a.get("is_active"))
        today = get_current_date_bd()
        msg_text = (
            "📊 **Manager Dashboard**\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📱 Total Linked: `{len(accounts)}` | 🟢 Active: `{active}`\n\n"
            "**Session List:**\n"
        )
        for i, a in enumerate(accounts, 1):
            s = "🟢" if a.get("is_active") else "🔴"
            u = account_daily_usage.get(get_account_usage_key(user_id, a['phone'], today), 0)
            msg_text += f"{i}. {s} `{a['phone']}` ({u}/200)\n"
        await message.reply_text(msg_text or "No accounts found.", reply_markup=create_main_menu_keyboard(is_admin))
        raise StopPropagation

    if "🚀 Bulk Check" in text:
        accounts = [a for a in user_accounts.get(user_id, []) if a.get("is_active")]
        if not accounts: 
            await message.reply_text("❌ No active sessions found. Add one first.")
        else:
            user_sessions[user_id] = {"state": UserState.AWAITING_BULK_NUMBERS}
            await message.reply_text("📋 **Bulk Verifier**\nSend phone numbers (one per line):", reply_markup=ReplyKeyboardMarkup([[KeyboardButton("🏠 Home")]], resize_keyboard=True))
        raise StopPropagation

    if "➕ Add Account" in text:
        user_sessions[user_id] = {"state": UserState.AWAITING_PHONE}
        await message.reply_text("📱 **Adding Account**\nEnter phone number (+880...):", reply_markup=ReplyKeyboardMarkup([[KeyboardButton("🏠 Home")]], resize_keyboard=True))
        raise StopPropagation

    if "🔄 Status" in text:
        accounts = user_accounts.get(user_id, [])
        if not accounts: 
            await message.reply_text("❌ No accounts found.")
        else:
            user_sessions[user_id] = {"state": UserState.CHOOSING_ACCOUNT, "action": "toggle"}
            await message.reply_text("🔄 Select account to **Toggle Status**:", reply_markup=create_account_list_keyboard(accounts, "toggle"))
        raise StopPropagation

    if "🗑️ Delete" in text:
        accounts = user_accounts.get(user_id, [])
        if not accounts: 
            await message.reply_text("❌ No accounts found.")
        else:
            user_sessions[user_id] = {"state": UserState.CHOOSING_ACCOUNT, "action": "delete"}
            await message.reply_text("🗑️ Select account to **Delete**:", reply_markup=create_account_list_keyboard(accounts, "delete"))
        raise StopPropagation

    if "🚪 Logout" in text:
        if user_id in user_accounts: del user_accounts[user_id]
        if user_id in user_sessions: del user_sessions[user_id]
        save_accounts()
        await message.reply_text("👋 Logged out successfully.", reply_markup=create_main_menu_keyboard(is_admin))
        raise StopPropagation

    if "💎 Premium" in text:
        msg_pre = (
            "💎 **Premium Subscription**\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• 1 Day: `{PREMIUM_PLANS['1day']['price']} BDT`\n"
            f"• 7 Days: `{PREMIUM_PLANS['7days']['price']} BDT`\n"
            f"• 30 Days: `{PREMIUM_PLANS['30days']['price']} BDT`\n\n"
            "💳 **Payment:**\n"
            f"• Bkash: `{PAYMENT_DETAILS['bkash']}`\n"
            f"• Binance: `{PAYMENT_DETAILS['binance']}`\n\n"
            "Send proof to @RJ_MEMORY"
        )
        await message.reply_text(msg_pre, reply_markup=create_main_menu_keyboard(is_admin))
        raise StopPropagation

    if is_admin:
        if "💰 Price Panel" in text:
            await price_control_handler(client, message)
            raise StopPropagation
        if "📊 Admin Stats" in text:
            t_acc = sum(len(v) for v in user_accounts.values())
            await message.reply_text(f"📊 **Global Stats**\nUsers: `{len(user_accounts)}` | Sessions: `{t_acc}`")
            raise StopPropagation

# ============ ADMIN PRICE UI ============

async def price_control_handler(client, message):
    mode_text = "🟢 Enabled" if BOT_FREE_MODE else "🔴 Disabled"
    text = (
        "👑 **Admin Dashboard Panel**\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🆓 **Free Mode:** {mode_text}\n"
        "💵 **Current Package Prices:**\n"
        f"• 1 Day: `{PREMIUM_PLANS['1day']['price']} BDT`\n"
        f"• 7 Days: `{PREMIUM_PLANS['7days']['price']} BDT`\n"
        f"• 30 Days: `{PREMIUM_PLANS['30days']['price']} BDT`\n\n"
        "💳 **Payment Details:**\n"
        f"• Bkash: `{PAYMENT_DETAILS['bkash']}`\n"
        f"• Binance: `{PAYMENT_DETAILS['binance']}`"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"Toggle Free Mode ({'Disable' if BOT_FREE_MODE else 'Enable'})", callback_data="toggle_free_mode")],
        [InlineKeyboardButton("Update 1 Day", callback_data="up_p_1day"), InlineKeyboardButton("Update 7 Days", callback_data="up_p_7days")],
        [InlineKeyboardButton("Update 30 Days", callback_data="up_p_30days")],
        [InlineKeyboardButton("Update Bkash", callback_data="up_m_bkash"), InlineKeyboardButton("Update Binance", callback_data="up_m_binance")],
        [InlineKeyboardButton("Close", callback_data="close_admin")]
    ])
    await message.reply_text(text, reply_markup=kb)

@bot.on_callback_query(filters.regex("^toggle_free_mode$"))
async def toggle_free_mode_callback(client, callback_query):
    global BOT_FREE_MODE
    if callback_query.from_user.id not in ADMINS:
        return await callback_query.answer("❌ Admin Only!", show_alert=True)
    
    BOT_FREE_MODE = not BOT_FREE_MODE
    save_premium()
    
    mode_text = "🟢 Enabled" if BOT_FREE_MODE else "🔴 Disabled"
    await callback_query.answer(f"Free Mode: {mode_text}")
    
    # Update the admin panel message
    text = (
        "👑 **Admin Dashboard Panel**\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🆓 **Free Mode:** {mode_text}\n"
        "💵 **Current Package Prices:**\n"
        f"• 1 Day: `{PREMIUM_PLANS['1day']['price']} BDT`\n"
        f"• 7 Days: `{PREMIUM_PLANS['7days']['price']} BDT`\n"
        f"• 30 Days: `{PREMIUM_PLANS['30days']['price']} BDT`\n\n"
        "💳 **Payment Details:**\n"
        f"• Bkash: `{PAYMENT_DETAILS['bkash']}`\n"
        f"• Binance: `{PAYMENT_DETAILS['binance']}`"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"Toggle Free Mode ({'Disable' if BOT_FREE_MODE else 'Enable'})", callback_data="toggle_free_mode")],
        [InlineKeyboardButton("Update 1 Day", callback_data="up_p_1day"), InlineKeyboardButton("Update 7 Days", callback_data="up_p_7days")],
        [InlineKeyboardButton("Update 30 Days", callback_data="up_p_30days")],
        [InlineKeyboardButton("Update Bkash", callback_data="up_m_bkash"), InlineKeyboardButton("Update Binance", callback_data="up_m_binance")],
        [InlineKeyboardButton("Close", callback_data="close_admin")]
    ])
    await callback_query.edit_message_text(text, reply_markup=kb)

@bot.on_callback_query(filters.regex("^close_admin$"))
async def close_admin_callback(client, callback_query):
    await callback_query.message.delete()

@bot.on_callback_query(filters.regex("^up_"))
async def admin_update_callback(client, callback):
    data = callback.data.split("_")
    action_type, target = data[1], data[2]
    user_sessions[callback.from_user.id] = {"state": UserState.AWAITING_ADMIN_INPUT, "type": action_type, "target": target}
    await callback.message.reply_text(f"📝 Enter NEW value for **{target.capitalize()}**:", reply_markup=ReplyKeyboardMarkup([[KeyboardButton("🏠 Home")]], resize_keyboard=True))
    await callback.answer()

# ============ MAIN STATE PROCESSOR ============

@bot.on_message(filters.private)
async def message_processor(client, message):
    user_id = message.from_user.id
    text = message.text.strip() if message.text else ""
    if not text or user_id not in user_sessions: return

    state_data = user_sessions[user_id]
    state = state_data.get("state")

    if state == UserState.AWAITING_ADMIN_INPUT:
        a_type, target = state_data["type"], state_data["target"]
        if a_type == 'p':
            if text.isdigit():
                PREMIUM_PLANS[target]["price"] = int(text); save_premium()
                await message.reply_text(f"✅ Price updated!")
            else: await message.reply_text("❌ Use numbers.")
        else:
            PAYMENT_DETAILS[target] = text; save_premium()
            await message.reply_text(f"✅ Payment info updated!")
        del user_sessions[user_id]
        await price_control_handler(client, message)

    elif state == UserState.AWAITING_PHONE:
        phone = re.sub(r'[^\d+]', '', text)
        if not phone.startswith('+'): phone = '+' + phone
        acc_client = Client(f"sessions/u{user_id}_{phone[1:]}", api_id=api_id, api_hash=api_hash, workdir=".")
        try:
            await acc_client.connect()
            sent_code = await acc_client.send_code(phone)
            user_sessions[user_id].update({"state": UserState.AWAITING_CODE, "client": acc_client, "phone": phone, "hash": sent_code.phone_code_hash})
            await message.reply_text(f"📲 Code sent. Enter it:")
        except Exception as e: await message.reply_text(f"❌ Error: {e}")

    elif state == UserState.AWAITING_CODE:
        session = user_sessions[user_id]
        try:
            await session["client"].sign_in(session["phone"], session["hash"], text)
            accounts = user_accounts.setdefault(user_id, [])
            accounts.append({"phone": session["phone"], "session_name": session["client"].name, "is_active": True, "client": session["client"]})
            save_accounts()
            await message.reply_text("✅ Success!", reply_markup=create_main_menu_keyboard(user_id in ADMINS))
            del user_sessions[user_id]
        except Exception as e:
            if "TWO_STEP_VERIFICATION_CODE_REQUIRED" in str(e):
                user_sessions[user_id]["state"] = UserState.AWAITING_2FA_PASSWORD
                await message.reply_text("🔐 Enter 2FA Password:")
            else: await message.reply_text(f"❌ Error: {e}")

    elif state == UserState.AWAITING_2FA_PASSWORD:
        session = user_sessions[user_id]
        try:
            await session["client"].check_password(text)
            accounts = user_accounts.setdefault(user_id, [])
            accounts.append({"phone": session["phone"], "session_name": session["client"].name, "is_active": True, "client": session["client"]})
            save_accounts()
            await message.reply_text("✅ Success!", reply_markup=create_main_menu_keyboard(user_id in ADMINS))
            del user_sessions[user_id]
        except Exception as e: await message.reply_text(f"❌ Error: {e}")

    elif state == UserState.CHOOSING_ACCOUNT:
        action = state_data.get("action")
        try:
            idx = int(re.search(r'\d+', text).group()) - 1
            accounts = user_accounts.get(user_id, [])
            if 0 <= idx < len(accounts):
                acc = accounts[idx]
                if action == "toggle":
                    acc["is_active"] = not acc.get("is_active")
                    save_accounts()
                    await message.reply_text(f"✅ Status changed.", reply_markup=create_main_menu_keyboard(user_id in ADMINS))
                elif action == "delete":
                    accounts.pop(idx); save_accounts()
                    await message.reply_text(f"🗑️ Deleted.", reply_markup=create_main_menu_keyboard(user_id in ADMINS))
                del user_sessions[user_id]
            else: await message.reply_text("❌ Choice out of range.")
        except: await message.reply_text("❌ Click a button.")

    elif state == UserState.AWAITING_BULK_NUMBERS:
        nums = [re.sub(r'[^\d+]', '', n) for n in text.splitlines() if len(n) > 5]
        if not nums: return
        p_msg = await message.reply_text(f"🚀 Processing {len(nums)} numbers...")
        found, not_found = [], []
        active_accs = [a for a in user_accounts.get(user_id, []) if a.get("is_active")]
        clients = []
        for a in active_accs:
            c = await init_client(user_id, a)
            if c: clients.append((c, a))
        if not clients: return await p_msg.edit_text("❌ No active sessions.")

        today = get_current_date_bd()
        for i, num in enumerate(nums[:500]):
            c, a = clients[i % len(clients)]
            key = get_account_usage_key(user_id, a['phone'], today)
            if account_daily_usage.get(key, 0) >= 200: continue
            res = await check_number(c, num)
            account_daily_usage[key] = account_daily_usage.get(key, 0) + 1
            if res["exists"]: found.append(num)
            else: not_found.append(num)

        save_daily_usage()
        report = f"📊 Result:\n✅ Found: {len(found)}\n❌ Empty: {len(not_found)}\n\n" + "\n".join(found)
        if len(report) > 4000:
            with open(f"res_{user_id}.txt", "w") as f: f.write(report)
            await message.reply_document(f"res_{user_id}.txt")
        else: await message.reply_text(report, reply_markup=create_main_menu_keyboard(user_id in ADMINS))
        await p_msg.delete(); del user_sessions[user_id]

if __name__ == "__main__":
    load_accounts(); load_daily_usage(); load_premium()
    print("🚀 PRO Bot starting...")
    bot.run()
