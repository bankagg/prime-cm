"""VK callback-кнопки PRIME Manager. Все права повторно проверяются здесь."""
import json
from vkbottle import GroupEventType
from vkbottle.bot import MessageEvent
from keyboards import main_menu, moderation_menu, owner_menu, back_menu, settings_menu
from services.permissions import level

class CallbackHandler:
    def __init__(self, bot, db, settings, staff):
        self.bot, self.db, self.settings, self.staff = bot, db, settings, staff

    def register(self):
        @self.bot.on.raw_event(GroupEventType.MESSAGE_EVENT, dataclass=MessageEvent)
        async def on_callback(event: MessageEvent):
            try:
                payload = event.payload or {}
                if isinstance(payload, str): payload = json.loads(payload)
                action = payload.get("prime", "")
                peer_id, user_id = int(event.peer_id), int(event.user_id)
                if action == "home":
                    is_staff = await self.staff.can(user_id, "support")
                    is_owner = user_id in self.settings.owner_ids
                    await self._send(peer_id, "💜 PRIME MANAGER PRO\nВыбери нужный раздел:", main_menu(is_staff, is_owner))
                elif action == "help":
                    await self._send(peer_id, "📚 Команды: /help, /profile, /stats, /rules, /report текст.\nМодерация: /warn, /mute, /ban, /kick и соответствующие команды снятия.", back_menu())
                elif action == "profile":
                    if peer_id < 2_000_000_000: await self._send(peer_id, "Открой профиль в беседе.", back_menu()); return
                    stats = await self.db.user_stats(peer_id, user_id)
                    role = await self.db.get_role(peer_id, user_id)
                    await self._send(peer_id, f"👤 ПРОФИЛЬ PRIME\nVK ID: {user_id}\nРоль: {role}\nСообщений: {stats['messages']}\nНик: {stats['nickname'] or 'не установлен'}", back_menu())
                elif action == "stats":
                    if peer_id < 2_000_000_000: await self._send(peer_id, "Статистика доступна в беседе.", back_menu()); return
                    s = await self.db.chat_stats(peer_id)
                    await self._send(peer_id, f"📊 СТАТИСТИКА\nУчастников в базе: {s['members']}\nСообщений учтено: {s['messages']}", back_menu())
                elif action == "rules":
                    rules = await self.db.get_rules(peer_id) if peer_id >= 2_000_000_000 else "Правила доступны в беседе."
                    await self._send(peer_id, "📜 ПРАВИЛА\n" + (rules or "Правила ещё не установлены."), back_menu())
                elif action == "settings":
                    if peer_id < 2_000_000_000 or level(await self.db.get_role(peer_id, user_id)) < 60:
                        await self._send(peer_id, "⛔ Настройки доступны администраторам беседы.", back_menu()); return
                    enabled = bool(await self.db.get_chat_setting(peer_id, "antiflood_enabled", 1))
                    await self._send(peer_id, "⚙️ НАСТРОЙКИ БЕСЕДЫ\nУправляй защитой от флуда.", settings_menu(enabled))
                elif action == "toggle_antiflood":
                    if peer_id < 2_000_000_000 or level(await self.db.get_role(peer_id, user_id)) < 60:
                        await self._send(peer_id, "⛔ Недостаточно прав.", back_menu()); return
                    enabled = not bool(await self.db.get_chat_setting(peer_id, "antiflood_enabled", 1))
                    await self.db.set_chat_setting(peer_id, "antiflood_enabled", enabled)
                    await self._send(peer_id, f"🛡 Антифлуд {'включён' if enabled else 'выключен'}.", settings_menu(enabled))
                elif action == "moderation":
                    if peer_id < 2_000_000_000 or level(await self.db.get_role(peer_id, user_id)) < 20:
                        await self._send(peer_id, "⛔ Недостаточно прав.", back_menu()); return
                    await self._send(peer_id, "🛡 ИНСТРУМЕНТЫ МОДЕРАЦИИ\nИспользуй команды /warn, /mute, /ban, /kick. Списки: /banlist, /audit.", moderation_menu())
                elif action == "reports":
                    if not await self.staff.can(user_id, "support"):
                        await self._send(peer_id, "⛔ Раздел доступен сотрудникам поддержки.", back_menu()); return
                    rows = await self.db.global_report_list(10)
                    body = "📨 ОБРАЩЕНИЯ\n" + ("\n".join(f"№{r['id']:04d} · {r['status']} · VK {r['user_id']} · {r['body'][:70]}" for r in rows) or "Новых обращений нет.")
                    await self._send(peer_id, body, back_menu())
                elif action == "owner":
                    if user_id not in self.settings.owner_ids:
                        await self._send(peer_id, "⛔ Только владелец может открыть PRIME Control.", back_menu()); return
                    await self._send(peer_id, "👑 PRIME CONTROL\nПанель глобального управления ботом.", owner_menu())
                elif action == "staff":
                    if user_id not in self.settings.owner_ids:
                        await self._send(peer_id, "⛔ Доступ запрещён.", back_menu()); return
                    rows = await self.staff.list()
                    body = "👥 СОТРУДНИКИ\n" + ("\n".join(f"{r['user_id']} · {r['role']} · {r['status']}" for r in rows) or "Сотрудников пока нет.")
                    await self._send(peer_id, body, back_menu("owner"))
                elif action in ("bot_stats", "bot_settings", "global_audit"):
                    if user_id not in self.settings.owner_ids:
                        await self._send(peer_id, "⛔ Доступ запрещён.", back_menu()); return
                    if action == "bot_stats":
                        s = await self.db.global_stats()
                        body = f"📈 СТАТИСТИКА БОТА\nОбращений: {s['reports']}\nСотрудников: {s['staff']}\nБесед: {s['chats']}"
                    elif action == "bot_settings": body = "⚙️ Глобальные настройки задаются через .env и конфигурацию проекта."
                    else: body = "🧾 Глобальный журнал доступен в базе данных global_staff_audit."
                    await self._send(peer_id, body, back_menu("owner"))
                elif action in ("mod_warns", "mod_mutes", "mod_bans", "audit"):
                    if peer_id < 2_000_000_000 or level(await self.db.get_role(peer_id, user_id)) < 20:
                        await self._send(peer_id, "⛔ Недостаточно прав.", back_menu()); return
                    if action == "mod_warns": rows = await self.db.recent_warnings(peer_id)
                    elif action == "mod_mutes": rows = await self.db.recent_mutes(peer_id)
                    elif action == "mod_bans": rows = await self.db.ban_list(peer_id)
                    else: rows = await self.db.recent_audit(peer_id)
                    body = "\n".join(str(dict(r)) for r in rows) or "Записей нет."
                    await self._send(peer_id, "📋 РАЗДЕЛ МОДЕРАЦИИ\n" + body[:3500], moderation_menu())
                else:
                    await self._send(peer_id, "Эта кнопка пока не поддерживается. Используй /help.", back_menu())
                await self.bot.api.messages.send_message_event_answer(event_id=event.event_id, user_id=user_id, peer_id=peer_id,
                    event_data={"type": "show_snackbar", "text": "PRIME Manager"})
            except Exception:
                # Callback не должен ломать основной polling; подробности пишет общий логгер.
                import logging
                logging.getLogger("prime_manager.callbacks").exception("Ошибка callback")

    async def _send(self, peer_id, text, keyboard=None):
        kwargs = {"peer_id": peer_id, "message": text, "random_id": 0}
        if keyboard is not None: kwargs["keyboard"] = keyboard.get_json()
        await self.bot.api.messages.send(**kwargs)
