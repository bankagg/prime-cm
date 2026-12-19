"""Inline UI and safe adapters for VKBottle messages/callback events.

All callback actions are routed back through the existing command handlers, so
text commands and buttons share exactly the same permission checks.
"""
from __future__ import annotations

import json
import logging
from collections import deque

log = logging.getLogger("prime_manager.ui")

# Only these commands may be invoked from callback payloads. The handlers remain
# the source of truth for authorization and argument validation.
CALLBACK_COMMANDS = {
    "help", "ping", "profile", "me", "rules", "stats", "chatinfo", "roles",
    "chatstaff", "role", "roleadd", "roledel", "crole", "warn", "warns",
    "warnhistory", "unwarn", "clearwarns", "mute", "unmute", "kick", "ban",
    "unban", "banlist", "modlog", "audit", "setrules", "setwelcome", "editcmd",
    "nicklist", "reports", "report", "getreport", "vhelp", "vc", "vrep",
    "banrep", "unbanrep", "static", "staffadd", "staffremove", "admins",
    "vipadd", "vipremove", "botstats", "mystats", "botsettings", "botban",
    "botunban", "owner", "tickets", "take", "focus", "transfer", "close",
    "reopen", "reply", "answer", "vip",
}

PAGE_TEXT = {
    "home": "💜 PRIME MANAGER GRAND 2.0\n\nВыбери раздел. Кнопки работают вместе с текстовыми командами — можно использовать оба способа.",
    "chat": "💬 УПРАВЛЕНИЕ БЕСЕДОЙ\n\nСтатистика, правила, информация и список администрации текущей беседы.",
    "moderation": "🛡 МОДЕРАЦИЯ\n\nВыбери действие. Для команд с параметрами бот покажет формат — после этого можно отправить обычную текстовую команду.",
    "roles": "👥 РОЛИ БЕСЕДЫ\n\nПросмотр ролей и состава, назначение роли и настройка списка ролей владельцем беседы.",
    "support": "🎫 ПОДДЕРЖКА\n\nСоздание обращений, VIP-инструменты и работа сотрудников с тикетами.",
    "global": "👑 PRIME CONTROL\n\nГлобальные инструменты. Каждое действие дополнительно проверяет права пользователя.",
}

# [label, action, color]
PAGE_BUTTONS = {
    "home": [
        [("💬 Беседа", "page:chat", "primary"), ("🛡 Модерация", "page:moderation", "negative")],
        [("👥 Роли", "page:roles", "primary"), ("🎫 Поддержка", "page:support", "secondary")],
        [("👑 PRIME Control", "page:global", "primary"), ("📖 Помощь", "cmd:/help", "secondary")],
        [("📊 Статистика", "cmd:/stats", "secondary"), ("📡 Проверка", "cmd:/ping", "secondary")],
    ],
    "chat": [
        [("📊 Статистика", "cmd:/stats", "primary"), ("ℹ️ Информация", "cmd:/chatinfo", "secondary")],
        [("📜 Правила", "cmd:/rules", "secondary"), ("🛡 Состав", "cmd:/chatstaff", "primary")],
        [("👥 Роли", "cmd:/roles", "secondary"), ("📋 Журнал", "cmd:/modlog", "secondary")],
        [("↩ Главное меню", "page:home", "secondary")],
    ],
    "moderation": [
        [("⚠️ Выдать WARN", "cmd:/warn", "negative"), ("🔇 Выдать мут", "cmd:/mute", "negative")],
        [("👢 Исключить", "cmd:/kick", "negative"), ("⛔ Заблокировать", "cmd:/ban", "negative")],
        [("📋 Предупреждения", "cmd:/warns", "secondary"), ("🚫 Список банов", "cmd:/banlist", "secondary")],
        [("📚 История", "cmd:/warnhistory", "secondary"), ("🧾 Журнал", "cmd:/modlog", "secondary")],
        [("↩ Главное меню", "page:home", "secondary")],
    ],
    "roles": [
        [("📋 Список ролей", "cmd:/roles", "primary"), ("🛡 Состав беседы", "cmd:/chatstaff", "primary")],
        [("🎯 Выдать роль", "cmd:/crole", "positive"), ("👤 Проверить роль", "cmd:/role", "secondary")],
        [("➕ Добавить роль", "cmd:/roleadd", "positive"), ("➖ Удалить роль", "cmd:/roledel", "negative")],
        [("↩ Главное меню", "page:home", "secondary")],
    ],
    "support": [
        [("✉️ Создать обращение", "cmd:/report", "positive"), ("📨 Мои обращения", "cmd:/getreport", "secondary")],
        [("🎫 Тикеты сотрудников", "cmd:/tickets", "primary"), ("🎯 Активный тикет", "cmd:/focus", "secondary")],
        [("💎 VIP-команды", "cmd:/vhelp", "primary"), ("🔴 VIP-репорт", "cmd:/vrep", "negative")],
        [("↩ Главное меню", "page:home", "secondary")],
    ],
    "global": [
        [("📊 Статистика", "cmd:/botstats", "primary"), ("📈 Статистика бесед", "cmd:/static", "secondary")],
        [("👥 Администрация", "cmd:/admins", "secondary"), ("📋 Моя статистика", "cmd:/mystats", "secondary")],
        [("⚙️ Настройки", "cmd:/botsettings", "secondary"), ("👑 Основатель", "cmd:/owner", "primary")],
        [("➕ Назначить сотрудника", "cmd:/staffadd", "positive"), ("➖ Снять сотрудника", "cmd:/staffremove", "negative")],
        [("💎 Выдать VIP", "cmd:/vipadd", "positive"), ("💎 Снять VIP", "cmd:/vipremove", "negative")],
        [("⛔ Глобальный бан", "cmd:/botban", "negative"), ("🔓 Снять глобальный бан", "cmd:/botunban", "secondary")],
        [("🚫 Бан репортов", "cmd:/banrep", "negative"), ("🔓 Снять бан репортов", "cmd:/unbanrep", "secondary")],
        [("↩ Главное меню", "page:home", "secondary")],
    ],
}


def _button(label: str, action: str, color: str = "secondary") -> dict:
    if action.startswith("cmd:"):
        payload = {"v": 2, "action": "command", "command": action[4:]}
    elif action.startswith("page:"):
        payload = {"v": 2, "action": "page", "page": action[5:]}
    else:
        raise ValueError(f"Unsupported inline action: {action}")
    return {
        "action": {"type": "callback", "label": label, "payload": payload},
        "color": color,
    }


def build_keyboard(page: str = "home") -> str:
    """Return VK API keyboard JSON (inline callback buttons)."""
    page = page if page in PAGE_BUTTONS else "home"
    buttons = [[_button(label, action, color) for label, action, color in row]
               for row in PAGE_BUTTONS[page]]
    return json.dumps({"one_time": False, "inline": True, "buttons": buttons}, ensure_ascii=False)


def build_ticket_keyboard(report_id: int) -> str:
    rid = int(report_id)
    rows = [
        [_button("✅ Взять в работу", f"cmd:/take {rid}", "positive"),
         _button("🔒 Закрыть", f"cmd:/close {rid}", "negative")],
        [_button("🎫 Все тикеты", "page:support", "secondary")],
    ]
    return json.dumps({"one_time": False, "inline": True, "buttons": rows}, ensure_ascii=False)


def build_ticket_list_keyboard(rows: list[dict], limit: int = 9) -> str:
    buttons = []
    for item in rows[:limit]:
        rid = int(item["id"])
        buttons.append([
            _button(f"▶ Взять №{rid:04d}", f"cmd:/take {rid}", "positive"),
            _button(f"🔒 №{rid:04d}", f"cmd:/close {rid}", "negative"),
        ])
    buttons.append([_button("↩ Поддержка", "page:support", "secondary")])
    return json.dumps({"one_time": False, "inline": True, "buttons": buttons}, ensure_ascii=False)


class MessageAdapter:
    """Adds persistent inline navigation to every ordinary bot response."""
    def __init__(self, message, default_page: str = "home", inline_enabled: bool = True):
        self._message = message
        self.inline_enabled = bool(inline_enabled)
        self.default_keyboard = build_keyboard(default_page) if self.inline_enabled else ""

    def __getattr__(self, name):
        return getattr(self._message, name)

    async def answer(self, text=None, **kwargs):
        if text is None:
            text = kwargs.pop("message", "")
        requested_keyboard = kwargs.pop("keyboard", self.default_keyboard)
        keyboard = requested_keyboard if self.inline_enabled else ""
        return await self._message.answer(message=text, keyboard=keyboard, **kwargs)


class CallbackMessageAdapter:
    """Message-like adapter so callbacks use the exact same command handlers."""
    def __init__(self, bot, peer_id: int, user_id: int, command: str, default_page: str = "home", inline_enabled: bool = True):
        self.bot = bot
        self.peer_id = int(peer_id)
        self.from_id = int(user_id)
        self.text = command
        self.reply_message = None
        self.inline_enabled = bool(inline_enabled)
        self.default_keyboard = build_keyboard(default_page) if self.inline_enabled else ""

    async def answer(self, text=None, **kwargs):
        if text is None:
            text = kwargs.pop("message", "")
        requested_keyboard = kwargs.pop("keyboard", self.default_keyboard)
        keyboard = requested_keyboard if self.inline_enabled else ""
        return await self.bot.api.messages.send(
            peer_id=self.peer_id,
            random_id=0,
            message=text,
            keyboard=keyboard,
            **kwargs,
        )


class CallbackDeduplicator:
    """Bounded in-memory deduplication for VK callback retries/double delivery."""
    def __init__(self, max_items: int = 2048):
        self.max_items = max_items
        self._seen: set[str] = set()
        self._order: deque[str] = deque()

    def claim(self, event_id) -> bool:
        if not event_id:
            return True
        key = str(event_id)
        if key in self._seen:
            return False
        self._seen.add(key)
        self._order.append(key)
        while len(self._order) > self.max_items:
            self._seen.discard(self._order.popleft())
        return True


def validate_callback_command(command: str) -> bool:
    if not isinstance(command, str) or not command.startswith("/") or len(command) > 180:
        return False
    parts = command.strip().split()
    if not parts:
        return False
    name = parts[0][1:].lower()
    if name not in CALLBACK_COMMANDS:
        return False
    # Disallow control characters in arguments from callback payloads.
    return not any(ord(ch) < 32 for ch in command)


async def _ack_callback(event, bot) -> bool:
    """Acknowledge VK callback using the documented MessageEvent shortcuts.

    A visible snackbar is used instead of an empty answer: it gives VK an
    explicit message_event_answer response and makes failures observable.
    """
    try:
        await event.show_snackbar("Принято")
        return True
    except Exception:
        log.exception("MessageEvent.show_snackbar failed; trying send_empty_answer")

    try:
        await event.send_empty_answer()
        return True
    except Exception:
        log.exception("MessageEvent.send_empty_answer failed; trying direct API")

    try:
        await bot.api.messages.send_message_event_answer(
            event_id=event.event_id,
            user_id=event.user_id,
            peer_id=event.peer_id,
            event_data=json.dumps(
                {"type": "show_snackbar", "text": "Принято"},
                ensure_ascii=False,
            ),
        )
        return True
    except Exception:
        log.exception(
            "VK callback acknowledgement failed (event_id=%s, peer_id=%s, user_id=%s)",
            getattr(event, "event_id", None),
            getattr(event, "peer_id", None),
            getattr(event, "user_id", None),
        )
        return False


def _read_callback_payload(event):
    """Read payload across VKBottle versions and raw string/dict payloads."""
    getter = getattr(event, "get_payload_json", None)
    if callable(getter):
        try:
            value = getter()
            if value is not None:
                return value
        except Exception:
            log.debug("get_payload_json unavailable for this event", exc_info=True)

    value = getattr(event, "payload", None)
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return None
    return value


async def dispatch_callback(event, bot, commands, grand, deduplicator: CallbackDeduplicator):
    """Acknowledge VK callback immediately, then route the action safely."""
    event_id = getattr(event, "event_id", None)
    peer_id = int(event.peer_id)
    user_id = int(event.user_id)
    log.info(
        "VK callback received: event_id=%s peer_id=%s user_id=%s",
        event_id, peer_id, user_id,
    )

    # Always acknowledge before database/API work. A snackbar is an explicit
    # VK event answer; this prevents the client's loading spinner from hanging.
    acknowledged = await _ack_callback(event, bot)
    if not acknowledged:
        log.error("Callback %s could not be acknowledged by VK", event_id)

    if not deduplicator.claim(event_id):
        log.info("Duplicate VK callback ignored: %s", event_id)
        return

    inline_enabled = True
    try:
        database = getattr(grand, "db", None)
        if database is not None and hasattr(database, "get_inline_enabled"):
            inline_enabled = await database.get_inline_enabled(user_id)
        if not inline_enabled:
            await CallbackMessageAdapter(
                bot, peer_id, user_id, "/menu", inline_enabled=False
            ).answer("🔕 У тебя inline-кнопки отключены. Используй текстовые команды или /inline для включения.")
            return
        payload = _read_callback_payload(event)
        log.debug("VK callback payload: %r", payload)
        if not isinstance(payload, dict) or payload.get("v") != 2:
            adapter = CallbackMessageAdapter(bot, peer_id, user_id, "/menu", inline_enabled=inline_enabled)
            await adapter.answer("⚠️ Эта кнопка устарела. Открой /menu и попробуй снова.")
            return

        action = payload.get("action")
        if action == "page":
            page = payload.get("page", "home")
            if page not in PAGE_TEXT:
                await CallbackMessageAdapter(bot, peer_id, user_id, "/menu", inline_enabled=inline_enabled).answer(
                    "Неизвестный раздел. Открой /menu заново."
                )
                return
            adapter = CallbackMessageAdapter(bot, peer_id, user_id, "/menu", page, inline_enabled=inline_enabled)
            await adapter.answer(PAGE_TEXT[page], keyboard=build_keyboard(page))
            return

        if action == "command":
            command = payload.get("command", "")
            if not validate_callback_command(command):
                await CallbackMessageAdapter(bot, peer_id, user_id, "/menu", inline_enabled=inline_enabled).answer(
                    "⛔ Недопустимое действие кнопки. Открой /menu заново."
                )
                return
            adapter = CallbackMessageAdapter(bot, peer_id, user_id, command, inline_enabled=inline_enabled)
            handled = await grand.handle(adapter, command)
            if not handled:
                await commands.handle(adapter, command)
            return

        await CallbackMessageAdapter(bot, peer_id, user_id, "/menu", inline_enabled=inline_enabled).answer(
            "Неизвестное действие. Открой /menu заново."
        )
    except Exception:
        log.exception(
            "Ошибка обработки inline callback (event_id=%s, peer_id=%s, user_id=%s)",
            event_id, peer_id, user_id,
        )
        try:
            await CallbackMessageAdapter(bot, peer_id, user_id, "/menu", inline_enabled=inline_enabled).answer(
                "⚠️ Не удалось выполнить действие. Проверь права бота и повтори попытку."
            )
        except Exception:
            log.exception("Не удалось отправить сообщение об ошибке callback")
