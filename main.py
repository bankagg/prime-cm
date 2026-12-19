import logging
from vkbottle import GroupEventType
from vkbottle.bot import Bot, Message, MessageEvent
from config import settings
from database.db import Database
from handlers.commands import CommandHandler
from handlers.menu import MenuController
from handlers.grand import GrandHandler
from services.antiflood import AntiFlood
from handlers.ui import MessageAdapter, CallbackDeduplicator, dispatch_callback
from services.welcome import extract_joined_member, render_welcome

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("prime_manager")

if not settings.vk_token:
    raise RuntimeError("Не задан VK_TOKEN. Заполни файл .env.")

bot = Bot(token=settings.vk_token)
db = Database(settings.database_path)
flood = AntiFlood(settings.flood_limit, settings.flood_window)
commands = CommandHandler(bot, db, settings, flood)
menu = MenuController(bot, db, settings)
grand = GrandHandler(bot, db, settings)
callback_deduplicator = CallbackDeduplicator()


@bot.on.message()
async def on_message(message: Message):
    try:
        if message.from_id is None or message.from_id <= 0:
            return
        peer_id, user_id = int(message.peer_id), int(message.from_id)
        inline_enabled = await db.get_inline_enabled(user_id)
        message = MessageAdapter(message, inline_enabled=inline_enabled)
        text = (message.text or "").strip()
        await db.register_user(user_id)

        if user_id not in settings.owner_ids and await db.is_global_banned(user_id):
            return

        if peer_id >= 2_000_000_000:
            await db.ensure_chat(peer_id)
            if user_id not in settings.owner_ids:
                if await db.is_banned(peer_id, user_id):
                    try:
                        await bot.api.messages.remove_chat_user(
                            chat_id=peer_id - 2_000_000_000, user_id=user_id
                        )
                    except Exception:
                        log.warning("Не удалось удалить заблокированного участника %s", user_id)
                    return
                if await db.is_muted(peer_id, user_id):
                    message_id = getattr(message, "id", None) or getattr(message, "conversation_message_id", None)
                    if message_id:
                        try:
                            await bot.api.messages.delete(message_ids=[int(message_id)], delete_for_all=1)
                        except Exception:
                            log.warning("Не удалось удалить сообщение участника с мутом")
                    return
            await db.register_message(peer_id, user_id)
            if text and text[0] not in ("/", "!", "+", "-") and flood.check(peer_id, user_id):
                await commands.auto_warn(peer_id, user_id, "Флуд")
                message_id = getattr(message, "id", None) or getattr(message, "conversation_message_id", None)
                if message_id:
                    try:
                        await bot.api.messages.delete(message_ids=[int(message_id)], delete_for_all=1)
                    except Exception:
                        log.warning("Не удалось удалить сообщение, вызвавшее антифлуд")
                return

        # /start and /menu open the interactive inline control panel.
        if await menu.handle_message(message):
            return

        if text and text[0] in ("/", "!", "+", "-"):
            if await grand.handle(message, text):
                return
            await commands.handle(message, text)
            return

        # Ordinary private messages are routed to the active support ticket.
        # Group-chat messages continue through normal chat moderation/statistics.
        if peer_id == user_id and await grand.handle_private_message(message):
            return
    except Exception:
        log.exception("Ошибка обработки сообщения")


@bot.on.raw_event(GroupEventType.MESSAGE_NEW)
async def on_chat_member_join(event):
    """Send the chat's configured welcome when a person is invited."""
    try:
        joined = extract_joined_member(event)
        if not joined:
            return
        peer_id, user_id = joined
        await db.ensure_chat(peer_id)
        template = await db.get_welcome(peer_id)
        first_name = ""
        try:
            profiles = await bot.api.users.get(user_ids=[user_id])
            if profiles:
                first_name = getattr(profiles[0], "first_name", "") or ""
        except Exception:
            log.warning("Не удалось получить имя нового участника %s", user_id)
        welcome_text = render_welcome(template, user_id, first_name)
        await bot.api.messages.send(peer_id=peer_id, random_id=0, message=welcome_text)
        log.info("Приветствие отправлено участнику %s в беседу %s", user_id, peer_id)
    except Exception:
        log.exception("Ошибка отправки приветствия новому участнику")


@bot.on.raw_event(GroupEventType.MESSAGE_EVENT, dataclass=MessageEvent)
async def on_inline_callback(event: MessageEvent):
    await dispatch_callback(event, bot, commands, grand, callback_deduplicator)


if __name__ == "__main__":
    log.info(
        "Prime Manager GRAND 2.0.3 запускается в смешанном режиме (inline + текст). Владелец: %s",
        ", ".join(map(str, sorted(settings.owner_ids))),
    )
    bot.run()
