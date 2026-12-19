"""Глобальная администрация PRIME Manager (не роли внутри бесед)."""
from datetime import datetime, timezone

ROLE_LABELS = {
    "support_agent": "Агент поддержки",
    "bot_moderator": "Модератор бота",
    "bot_admin": "Администратор бота",
}
ROLE_LEVELS = {"user": 0, "support_agent": 1, "bot_moderator": 2, "bot_admin": 3, "owner": 4}


class BotAdminHandler:
    def __init__(self, bot, db, settings, flood=None):
        self.bot = bot
        self.db = db
        self.settings = settings
        self.flood = flood

    def _parse_target(self, value):
        value = (value or "").strip()
        if value.startswith("[id") and "|" in value:
            value = value[3:value.index("|")]
        try:
            uid = int(value)
            return uid if uid > 0 else None
        except (TypeError, ValueError):
            return None

    async def _role(self, uid):
        if uid in self.settings.owner_ids:
            return "owner"
        return await self.db.get_bot_staff_role(uid)

    async def _reply(self, message, text):
        await message.answer(text)

    async def _log(self, actor, action, target=None, details=""):
        await self.db.add_staff_log(actor, action, target, details)

    async def _send_report_reply(self, report, sender_id, text):
        # Ответ в личные сообщения; если пользователь ещё не открывал диалог с сообществом,
        # VK может запретить исходящее сообщение — тогда сотрудник увидит предупреждение.
        try:
            await self.bot.api.messages.send(peer_id=int(report["reporter_id"]), random_id=0,
                                             message=f"💜 PRIME Manager | Ответ по обращению №{report['id']}\n\n{text}")
            return True
        except Exception:
            return False

    async def handle(self, message, raw_text):
        parts = raw_text.strip().split(maxsplit=1)
        if not parts:
            return False
        command = parts[0][len(self.settings.command_prefix):].lower()
        tail = parts[1].strip() if len(parts) > 1 else ""
        commands = {
            "report", "жалоба", "reports", "репорты", "take", "взять", "reply", "ответ",
            "close", "закрыть", "staff", "состав", "staffinfo", "сотрудник", "addagent",
            "addmoder", "addbotadmin", "staffremove", "снятьсотрудника", "staffrestrict",
            "staffunrestrict", "gban", "гбан", "ungban", "разбан", "botstats", "setstats",
            "stafflogs", "botsettings", "setbotsetting"
        }
        if command not in commands:
            return False

        actor = int(message.from_id)
        role = await self._role(actor)
        restriction = await self.db.get_staff_restriction(actor) if role != "owner" else None
        if role == "user":
            if command in ("report", "жалоба"):
                if await self.db.is_global_banned(actor):
                    await self._reply(message, "⛔ Доступ к PRIME Manager ограничен. Обратитесь в поддержку сообщества.")
                    return True
                if "|" not in tail:
                    await self._reply(message, "Использование: /report Тема | Подробное описание")
                    return True
                topic, body = [x.strip() for x in tail.split("|", 1)]
                if not topic or not body:
                    await self._reply(message, "Укажи тему и подробное описание обращения.")
                    return True
                rid = await self.db.create_report(actor, topic[:120], body[:3000])
                await self._reply(message, f"✅ Обращение №{rid} создано. Сотрудники PRIME Manager рассмотрят его.")
                return True
            await self._reply(message, "⛔ Эта команда доступна только администрации PRIME Manager.")
            return True

        if restriction and restriction["status"] == "frozen":
            await self._reply(message, "⛔ Ваши административные функции заморожены. Обратитесь к администратору бота.")
            return True

        # Любой сотрудник может просматривать очередь и отвечать. Ограниченный сотрудник
        # не может назначать обращения, закрывать их, модерировать или управлять штатом.
        if command in ("reports", "репорты"):
            rows = await self.db.list_reports()
            if not rows:
                await self._reply(message, "📭 Открытых обращений нет.")
            else:
                lines = [f"№{r['id']} · {r['topic']} · VK ID {r['reporter_id']} · {r['status']}" for r in rows[:20]]
                await self._reply(message, "📨 ОТКРЫТЫЕ ОБРАЩЕНИЯ\n" + "\n".join(lines))
            return True

        if command in ("reply", "ответ"):
            p = tail.split(maxsplit=1)
            if len(p) < 2 or not p[0].isdigit():
                await self._reply(message, "Использование: /reply НОМЕР текст ответа")
                return True
            report = await self.db.get_report(int(p[0]))
            if not report:
                await self._reply(message, "Обращение не найдено.")
                return True
            await self.db.add_report_message(int(p[0]), actor, p[1])
            sent = await self._send_report_reply(report, actor, p[1])
            await self._log(actor, "report_reply", int(p[0]), p[1][:300])
            suffix = " Ответ отправлен пользователю." if sent else " Ответ сохранён, но VK не разрешил написать пользователю в личные сообщения. Попросите его написать сообществу."
            await self._reply(message, "✅ Ответ сохранён." + suffix)
            return True

        if command in ("take", "взять"):
            if restriction:
                await self._reply(message, "⛔ Ограниченный сотрудник не может брать обращения в работу.")
                return True
            if not tail.isdigit():
                await self._reply(message, "Использование: /take НОМЕР")
                return True
            ok = await self.db.assign_report(int(tail), actor)
            if ok:
                await self._log(actor, "report_take", int(tail))
            await self._reply(message, "✅ Обращение закреплено за вами." if ok else "Обращение не найдено или уже закрыто.")
            return True

        if command in ("close", "закрыть"):
            if restriction:
                await self._reply(message, "⛔ Ограниченный сотрудник не может закрывать обращения.")
                return True
            if not tail.isdigit():
                await self._reply(message, "Использование: /close НОМЕР")
                return True
            ok = await self.db.close_report(int(tail))
            if ok:
                await self._log(actor, "report_close", int(tail))
            await self._reply(message, "✅ Обращение закрыто." if ok else "Открытое обращение не найдено.")
            return True

        if command in ("staff", "состав"):
            rows = await self.db.list_bot_staff()
            lines = [f"{r['user_id']} — {ROLE_LABELS.get(r['role'], r['role'])}" for r in rows]
            await self._reply(message, "👥 АДМИНИСТРАЦИЯ PRIME MANAGER\n" + ("\n".join(lines) if lines else "Сотрудников пока нет."))
            return True

        if command in ("staffinfo", "сотрудник"):
            uid = self._parse_target(tail)
            if not uid:
                await self._reply(message, "Использование: /staffinfo VK_ID")
                return True
            r = await self._role(uid)
            restriction_info = await self.db.get_staff_restriction(uid)
            await self._reply(message, f"👤 VK ID: {uid}\nДолжность: {ROLE_LABELS.get(r, 'Не состоит в администрации')}\nОграничение: {restriction_info['status'] if restriction_info else 'нет'}")
            return True

        if restriction and command in {"addagent", "addmoder", "addbotadmin", "staffremove", "снятьсотрудника", "staffrestrict", "staffunrestrict", "gban", "гбан", "ungban", "разбан", "setstats", "stafflogs", "botstats", "setbotsetting"}:
            await self._reply(message, "⛔ Ограниченный сотрудник не может выполнять это действие.")
            return True

        if command in ("addagent", "addmoder", "addbotadmin"):
            target = self._parse_target(tail)
            if not target:
                await self._reply(message, f"Использование: /{command} VK_ID")
                return True
            new_role = {"addagent": "support_agent", "addmoder": "bot_moderator", "addbotadmin": "bot_admin"}[command]
            if new_role == "bot_admin" and role != "owner":
                await self._reply(message, "⛔ Назначать администраторов бота может только владелец.")
                return True
            if new_role != "bot_admin" and ROLE_LEVELS[role] < ROLE_LEVELS["bot_admin"]:
                await self._reply(message, "⛔ Назначать сотрудников может только администратор бота.")
                return True
            target_role = await self._role(target)
            if target in self.settings.owner_ids or ROLE_LEVELS.get(target_role, 0) >= ROLE_LEVELS[role]:
                await self._reply(message, "⛔ Нельзя изменить должность владельца или сотрудника равного/более высокого уровня.")
                return True
            await self.db.set_bot_staff(target, new_role, actor)
            await self._log(actor, "staff_assign", target, new_role)
            await self._reply(message, f"✅ VK ID {target} назначен: {ROLE_LABELS[new_role]}.")
            return True

        if command in ("staffremove", "снятьсотрудника"):
            target = self._parse_target(tail)
            if not target:
                await self._reply(message, "Использование: /staffremove VK_ID")
                return True
            target_role = await self._role(target)
            if target in self.settings.owner_ids or target_role == "bot_admin" and role != "owner" or ROLE_LEVELS.get(target_role, 0) >= ROLE_LEVELS[role]:
                await self._reply(message, "⛔ Недостаточно прав для снятия этого сотрудника.")
                return True
            await self.db.remove_bot_staff(target)
            await self._log(actor, "staff_remove", target)
            await self._reply(message, f"✅ VK ID {target} снят с должности.")
            return True

        if command == "staffrestrict":
            p = tail.split(maxsplit=2)
            if len(p) < 2 or not p[0].isdigit() or p[1] not in ("limited", "frozen"):
                await self._reply(message, "Использование: /staffrestrict VK_ID limited|frozen причина")
                return True
            target = int(p[0]); target_role = await self._role(target)
            if ROLE_LEVELS.get(role, 0) < ROLE_LEVELS["bot_admin"] or target in self.settings.owner_ids or ROLE_LEVELS.get(target_role, 0) >= ROLE_LEVELS[role]:
                await self._reply(message, "⛔ Недостаточно прав для ограничения этого сотрудника.")
                return True
            reason = p[2] if len(p) > 2 else "Причина не указана"
            await self.db.set_staff_restriction(target, p[1], reason, actor)
            await self._log(actor, "staff_restrict", target, f"{p[1]}: {reason}")
            await self._reply(message, f"✅ Для сотрудника {target} установлено ограничение {p[1]}.")
            return True

        if command == "staffunrestrict":
            target = self._parse_target(tail)
            if not target:
                await self._reply(message, "Использование: /staffunrestrict VK_ID")
                return True
            target_role = await self._role(target)
            if ROLE_LEVELS.get(role, 0) < ROLE_LEVELS["bot_admin"] or target in self.settings.owner_ids or ROLE_LEVELS.get(target_role, 0) >= ROLE_LEVELS[role]:
                await self._reply(message, "⛔ Недостаточно прав.")
                return True
            await self.db.clear_staff_restriction(target)
            await self._log(actor, "staff_unrestrict", target)
            await self._reply(message, f"✅ Ограничения сотрудника {target} сняты.")
            return True

        if command in ("gban", "гбан", "ungban", "разбан"):
            if ROLE_LEVELS[role] < ROLE_LEVELS["bot_moderator"]:
                await self._reply(message, "⛔ Глобальные баны доступны модераторам бота и выше.")
                return True
            p = tail.split(maxsplit=1)
            target = self._parse_target(p[0] if p else "")
            if not target or target in self.settings.owner_ids or ROLE_LEVELS.get(await self._role(target), 0) >= ROLE_LEVELS[role]:
                await self._reply(message, "⛔ Укажи пользователя ниже по уровню доступа.")
                return True
            if command in ("gban", "гбан"):
                reason = p[1] if len(p) > 1 else "Причина не указана"
                await self.db.global_ban(target, actor, reason)
                await self._log(actor, "global_ban", target, reason)
                await self._reply(message, f"🔨 Пользователь {target} заблокирован в PRIME Manager. Причина: {reason}")
            else:
                ok = await self.db.global_unban(target)
                await self._log(actor, "global_unban", target)
                await self._reply(message, "✅ Глобальная блокировка снята." if ok else "Активный бан не найден.")
            return True

        if command == "botstats":
            if ROLE_LEVELS[role] < ROLE_LEVELS["bot_admin"]:
                await self._reply(message, "⛔ Команда доступна администраторам бота.")
                return True
            s = await self.db.bot_overview()
            await self._reply(message, f"📊 PRIME MANAGER\nСотрудников: {s['staff']}\nОткрытых обращений: {s['reports']}\nГлобальных банов: {s['bans']}\nПользователей: {s['users']}\nСообщений в беседах: {s['messages']}")
            return True

        if command == "setstats":
            if ROLE_LEVELS[role] < ROLE_LEVELS["bot_admin"]:
                await self._reply(message, "⛔ Команда доступна администраторам бота.")
                return True
            p = tail.split()
            if len(p) != 3 or not p[0].isdigit() or p[1] != "messages" or not p[2].isdigit():
                await self._reply(message, "Использование: /setstats VK_ID messages ЧИСЛО")
                return True
            target, value = int(p[0]), int(p[2])
            if value < 0 or value > 2_000_000_000:
                await self._reply(message, "Значение вне допустимого диапазона.")
                return True
            await self.db.set_stats_override(target, "messages", value, actor)
            await self._log(actor, "stats_override", target, f"messages={value}")
            await self._reply(message, f"✅ Отображаемая статистика сообщений пользователя {target} установлена: {value}.")
            return True


        if command == "botsettings":
            if ROLE_LEVELS[role] < ROLE_LEVELS["bot_admin"]:
                await self._reply(message, "⛔ Команда доступна администраторам бота.")
                return True
            cfg = await self.db.get_bot_settings()
            enabled = cfg.get("antiflood_enabled", "true") == "true"
            limit = int(cfg.get("flood_limit", str(self.settings.flood_limit)))
            window = float(cfg.get("flood_window", str(self.settings.flood_window)))
            await self._reply(message, f"⚙ НАСТРОЙКИ PRIME MANAGER\nАнтифлуд: {'включён' if enabled else 'выключен'}\nЛимит: {limit} сообщений\nОкно: {window:g} сек.\n\nИзменение: /setbotsetting antiflood_enabled true|false\n/setbotsetting flood_limit 2-20\n/setbotsetting flood_window 1-60")
            return True

        if command == "setbotsetting":
            if ROLE_LEVELS[role] < ROLE_LEVELS["bot_admin"]:
                await self._reply(message, "⛔ Команда доступна администраторам бота.")
                return True
            p = tail.split(maxsplit=1)
            if len(p) != 2:
                await self._reply(message, "Использование: /setbotsetting параметр значение")
                return True
            key, value = p[0].lower(), p[1].lower()
            if key == "antiflood_enabled" and value in ("true", "false"):
                if self.flood:
                    self.flood.enabled = value == "true"
            elif key == "flood_limit" and value.isdigit() and 2 <= int(value) <= 20:
                if self.flood:
                    self.flood.limit = int(value)
            elif key == "flood_window":
                try:
                    number = float(value)
                except ValueError:
                    number = 0
                if not 1 <= number <= 60:
                    await self._reply(message, "Окно антифлуда должно быть от 1 до 60 секунд.")
                    return True
                if self.flood:
                    self.flood.window = number
                value = str(number)
            else:
                await self._reply(message, "Неизвестный параметр или значение. Используй /botsettings.")
                return True
            await self.db.set_bot_setting(key, value, actor)
            await self._log(actor, "bot_setting", None, f"{key}={value}")
            await self._reply(message, f"✅ Настройка {key} обновлена: {value}.")
            return True

        if command == "stafflogs":
            if ROLE_LEVELS[role] < ROLE_LEVELS["bot_admin"]:
                await self._reply(message, "⛔ Команда доступна администраторам бота.")
                return True
            rows = await self.db.staff_logs(15)
            lines = [f"{r['created_at']} · {r['actor_id']} · {r['action']} · {r['target_id'] or '-'} · {r['details']}" for r in rows]
            await self._reply(message, "🧾 ЖУРНАЛ АДМИНИСТРАЦИИ\n" + ("\n".join(lines) if lines else "Записей пока нет."))
            return True

        return False
