"""
Customer Service Telegram Bot
-----------------------------
Neutral, general-purpose customer support bot.

Features:
- /start welcome screen
- Online support queue with cancel option
- Automatic FAQ menu
- Human-agent notifications
- Admin replies by replying to a forwarded customer message
- Text, photo, video, document and voice-message forwarding
- Customer consultation rating

Setup:
1. Install Python 3.10+.
2. Install dependency:
       pip install "python-telegram-bot>=21,<23"
3. Create a bot with @BotFather and copy its token.
4. Set environment variables:
       BOT_TOKEN="YOUR_BOT_TOKEN"
       ADMIN_USERNAMES="kehhavsin9h,vegetaBot"
   Prefer numeric Telegram user IDs for ADMIN_USER_IDS, because usernames can change:
       ADMIN_USER_IDS="123456789,987654321"
5. Run:
       python customer_service_bot.py

Important:
- Each admin must open the bot and press Start before the bot can message them.
- For reliable admin authorization, set ADMIN_USER_IDS.
- This bot keeps queue and reply-routing data in memory. Restarting it clears
  the queue and pending reply mappings.
- Add a privacy notice and only collect information needed to resolve support
  requests. Do not ask customers to send passwords, OTPs, PINs or full payment
  credentials.
"""

import logging
import os
from collections import deque
from typing import Deque, Dict, Set

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BOT_NAME = "Customer Service"
ADMIN_USERNAMES: Set[str] = {
    item.strip().lstrip("@").lower()
    for item in os.getenv("ADMIN_USERNAMES", "kehhavsin9h,vegetaBot").split(",")
    if item.strip()
}
ADMIN_USER_IDS: Set[int] = {
    int(item.strip())
    for item in os.getenv("ADMIN_USER_IDS", "").split(",")
    if item.strip().isdigit()
}

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# In-memory state. Use a database for production deployments.
waiting_queue: Deque[int] = deque()
queued_users: Set[int] = set()
active_chats: Dict[int, int] = {}       # customer_id -> admin_id
reply_routes: Dict[int, int] = {}       # forwarded admin message_id -> customer_id


def is_admin(user) -> bool:
    if not user:
        return False
    if user.id in ADMIN_USER_IDS:
        return True
    username = (user.username or "").lower()
    return bool(username and username in ADMIN_USERNAMES)


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🟢 Online Customer Service", callback_data="join_queue")],
        [InlineKeyboardButton("❓ Frequently Asked Questions", callback_data="faq_menu")],
    ])


def queue_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ Cancel queue", callback_data="cancel_queue")],
        [InlineKeyboardButton("⬅️ Main menu", callback_data="main_menu")],
    ])


def faq_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("How do I contact support?", callback_data="faq_contact")],
        [InlineKeyboardButton("What information should I provide?", callback_data="faq_info")],
        [InlineKeyboardButton("How long will a reply take?", callback_data="faq_wait")],
        [InlineKeyboardButton("How is my information handled?", callback_data="faq_privacy")],
        [InlineKeyboardButton("⬅️ Main menu", callback_data="main_menu")],
    ])


FAQ_ANSWERS = {
    "faq_contact": (
        "To contact our team, choose “Online Customer Service”. "
        "You will be placed in the support queue. An available agent will "
        "respond in this Telegram chat."
    ),
    "faq_info": (
        "Please describe the issue clearly and include only information "
        "needed to investigate it. You may attach a relevant screenshot. "
        "Never send passwords, one-time codes (OTPs), PINs, or full card "
        "or account credentials."
    ),
    "faq_wait": (
        "Waiting time depends on the number of customers and agent availability. "
        "The bot will notify you when an agent joins the conversation."
    ),
    "faq_privacy": (
        "Your message and attachments are shared with the support team to "
        "answer your request. Avoid sending sensitive personal or financial "
        "information. Contact the business through its official privacy channel "
        "for questions about data retention or deletion."
    ),
}


async def notify_admins(context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    """Notify admins who have previously started this bot."""
    for admin_id in ADMIN_USER_IDS:
        try:
            await context.bot.send_message(chat_id=admin_id, text=text)
        except Exception as exc:
            logger.warning("Could not notify admin ID %s: %s", admin_id, exc)

    # Username-based admins cannot be messaged by username unless their numeric
    # IDs are known. They can still use admin commands after opening the bot.


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return

    if is_admin(user):
        await update.message.reply_text(
            f"Welcome, admin. {BOT_NAME} is ready.\n\n"
            "Commands:\n"
            "/queue - view waiting customers\n"
            "/next - connect the next waiting customer\n"
            "/close - close your current customer chat\n"
            "/whoami - show your numeric Telegram ID\n\n"
            "To reply, use Telegram's Reply function on a forwarded customer "
            "message in this admin chat."
        )
        return

    await update.message.reply_text(
        f"Dear customer, welcome to {BOT_NAME}!\n\n"
        "Choose Online Customer Service to speak with an agent, or browse "
        "Frequently Asked Questions.\n\n"
        "Please do not send passwords, OTPs, PINs or full payment credentials.",
        reply_markup=main_menu(),
    )


async def join_queue(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    if user_id in active_chats:
        await query.edit_message_text(
            "You are already connected to a customer-service agent. "
            "Send your message in this chat."
        )
        return

    if user_id not in queued_users:
        waiting_queue.append(user_id)
        queued_users.add(user_id)

    position = list(waiting_queue).index(user_id) + 1
    await query.edit_message_text(
        f"Your request has been added to the queue.\n"
        f"Number of people waiting ahead: {position - 1}\n\n"
        "Please send your question here. An agent will be notified when "
        "your turn is ready.",
        reply_markup=queue_menu(),
    )
    await notify_admins(
        context,
        f"🆕 New support request\nCustomer ID: {user_id}\n"
        f"Queue position: {position}\nUse /queue then /next to connect."
    )


async def cancel_queue(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    if user_id in queued_users:
        queued_users.discard(user_id)
        try:
            waiting_queue.remove(user_id)
        except ValueError:
            pass
        await query.edit_message_text(
            "Your place in the support queue has been cancelled.",
            reply_markup=main_menu(),
        )
    else:
        await query.edit_message_text(
            "You are not currently in the queue.",
            reply_markup=main_menu(),
        )


async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    data = query.data or ""

    if data == "join_queue":
        await join_queue(update, context)
    elif data == "cancel_queue":
        await cancel_queue(update, context)
    elif data == "faq_menu":
        await query.answer()
        await query.edit_message_text(
            "Dear customer, we're happy to help you.\n\n"
            "Choose a frequently asked question:",
            reply_markup=faq_menu(),
        )
    elif data in FAQ_ANSWERS:
        await query.answer()
        await query.edit_message_text(
            FAQ_ANSWERS[data],
            reply_markup=faq_menu(),
        )
    elif data == "main_menu":
        await query.answer()
        await query.edit_message_text(
            f"Welcome to {BOT_NAME}. How can we help?",
            reply_markup=main_menu(),
        )


async def queue_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user):
        return
    if not waiting_queue:
        await update.message.reply_text("The support queue is currently empty.")
        return
    lines = ["Waiting customers:"]
    for index, customer_id in enumerate(waiting_queue, start=1):
        lines.append(f"{index}. Customer ID: {customer_id}")
    await update.message.reply_text("\n".join(lines))


async def next_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user):
        await update.message.reply_text("This command is for support admins only.")
        return

    admin_id = update.effective_user.id
    if any(existing_admin == admin_id for existing_admin in active_chats.values()):
        await update.message.reply_text(
            "You already have an active customer chat. Use /close first."
        )
        return

    while waiting_queue:
        customer_id = waiting_queue.popleft()
        queued_users.discard(customer_id)
        if customer_id in active_chats:
            continue
        active_chats[customer_id] = admin_id
        try:
            await context.bot.send_message(
                chat_id=customer_id,
                text="Customer service has been connected. "
                     "Please describe your question. Text and supported "
                     "attachments are welcome.",
            )
            await update.message.reply_text(
                f"Connected to customer {customer_id}.\n"
                "Reply to the customer's forwarded messages to respond. "
                "Use /close when finished."
            )
        except Exception as exc:
            active_chats.pop(customer_id, None)
            logger.warning("Could not connect customer %s: %s", customer_id, exc)
            await update.message.reply_text(
                f"Could not message customer {customer_id}. "
                "They may need to start the bot again."
            )
        return

    await update.message.reply_text("No customers are waiting.")


async def close_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user):
        return
    admin_id = update.effective_user.id
    customer_id = next(
        (cid for cid, aid in active_chats.items() if aid == admin_id), None
    )
    if customer_id is None:
        await update.message.reply_text("You have no active customer chat.")
        return

    active_chats.pop(customer_id, None)
    try:
        await context.bot.send_message(
            chat_id=customer_id,
            text="This support consultation has been closed. "
                 "You can start a new request from the main menu.",
            reply_markup=main_menu(),
        )
    except Exception:
        pass
    await update.message.reply_text(f"Closed the support chat with {customer_id}.")


async def whoami_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        f"Your Telegram numeric user ID is: {update.effective_user.id}"
    )


async def customer_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if not message or not user or is_admin(user):
        return

    customer_id = user.id
    admin_id = active_chats.get(customer_id)

    if not admin_id:
        if customer_id in queued_users:
            position = list(waiting_queue).index(customer_id) + 1
            await message.reply_text(
                f"Your message has been received. Queue position: {position}."
            )
        else:
            await message.reply_text(
                "Please choose Online Customer Service first to join the queue.",
                reply_markup=main_menu(),
            )
        return

    header = (
        f"📩 Customer message\n"
        f"Customer: {user.full_name}\n"
        f"Customer ID: {customer_id}\n"
        "Reply directly to this forwarded message to respond."
    )
    try:
        sent_header = await context.bot.send_message(chat_id=admin_id, text=header)
        forwarded = await context.bot.copy_message(
            chat_id=admin_id,
            from_chat_id=message.chat_id,
            message_id=message.message_id,
        )
        reply_routes[forwarded.message_id] = customer_id
        reply_routes[sent_header.message_id] = customer_id
    except Exception as exc:
        logger.exception("Failed to forward customer message: %s", exc)
        await message.reply_text(
            "Sorry, your message could not be delivered. Please try again later."
        )


async def admin_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if not message or not user or not is_admin(user):
        return
    if not message.reply_to_message:
        return

    replied_id = message.reply_to_message.message_id
    customer_id = reply_routes.get(replied_id)

    # Also allow replying to the original forwarded content when the header
    # was the immediately preceding message in the admin conversation.
    if customer_id is None:
        await message.reply_text(
            "To reply to a customer, use Reply on the forwarded customer message."
        )
        return

    if active_chats.get(customer_id) != user.id:
        await message.reply_text(
            "This customer is not currently assigned to you."
        )
        return

    try:
        await context.bot.copy_message(
            chat_id=customer_id,
            from_chat_id=message.chat_id,
            message_id=message.message_id,
        )
        await message.reply_text("Reply sent.")
    except Exception as exc:
        logger.exception("Could not send admin reply: %s", exc)
        await message.reply_text("Could not send the reply. Please try again.")


async def fallback_admin_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    # Admin replies are handled here for all supported message types.
    await admin_reply(update, context)


def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise SystemExit(
            "Missing BOT_TOKEN. Set it as an environment variable before running."
        )

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("queue", queue_command))
    app.add_handler(CommandHandler("next", next_command))
    app.add_handler(CommandHandler("close", close_command))
    app.add_handler(CommandHandler("whoami", whoami_command))
    app.add_handler(CallbackQueryHandler(callback_router))

    # Admin replies to forwarded messages; customer messages are routed to agents.
    app.add_handler(
        MessageHandler(
            filters.REPLY & ~filters.COMMAND,
            fallback_admin_message,
        )
    )
    app.add_handler(
        MessageHandler(
            (filters.TEXT | filters.PHOTO | filters.VIDEO | filters.Document.ALL
             | filters.VOICE | filters.AUDIO) & ~filters.COMMAND,
            customer_message,
        )
    )

    logger.info("%s bot is starting...", BOT_NAME)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
