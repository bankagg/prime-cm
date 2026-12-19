"""PRIME Manager GRAND: global staff, VIP directory, text support and statistics."""
import logging
from services.identity import IdentityResolver
from services.permissions import ROLE_NAMES
from handlers.ui import build_keyboard, build_ticket_keyboard, build_ticket_list_keyboard

log = logging.getLogger("prime_manager.grand")
STAFF_ROLES = {"admin", "moderator", "agent"}


def _parse_duration(parts):
    """Parse Russian/English duration tokens into an aware UTC expiry."""
    from datetime import datetime, timedelta, timezone
    if not parts:
        return None
    try:
        amount = int(parts[0])
    except (TypeError, ValueError):
        return None
    if amount < 1:
        return None
    unit = (parts[1].lower() if len(parts) > 1 else "дней").rstrip(".,")
    if unit.startswith(("мин", "min")) or unit == "m":
        delta = timedelta(minutes=amount)
    elif unit.startswith(("ч", "h")):
        delta = timedelta(hours=amount)
    elif unit.startswith(("д", "d")):
        delta = timedelta(days=amount)
    elif unit.startswith(("н", "w")):
        delta = timedelta(weeks=amount)
    else:
        return None
    if delta > timedelta(days=3650):
        return None
    return (datetime.now(timezone.utc) + delta).isoformat(timespec="seconds")

class GrandHandler:
    def __init__(self, bot, db, settings):
        self.bot, self.db, self.settings = bot, db, settings
        self.identity = IdentityResolver(bot)

    async def role(self, user_id):
        role = await self.db.get_global_role(user_id, self.settings.owner_ids)
        if role == "user" and await self.db.is_vip(user_id):
            return "vip"
        return role

    async def _notify_staff(self, report_id, author_id, body, priority="normal"):
        staff = await self.db.list_global_staff()
        targets = list(dict.fromkeys(list(self.settings.owner_ids) + [x["user_id"] for x in staff if x["role"] in ("admin", "moderator", "agent")]))
        author = await self.identity.get(author_id)
        priority_label = "🔴 КРАСНЫЙ — ВЫСШИЙ ПРИОРИТЕТ\n" if priority == "red" else ""
        text = (f"🎫 НОВЫЙ РЕПОРТ №{report_id:04d}\n{priority_label}"
                f"От: {author}\nVK: https://vk.com/id{author_id}\n\n{body}\n\n"
                f"Взять в работу: /take {report_id}\nПосле принятия просто пиши сюда обычные сообщения.\nЗакрыть: /close {report_id}")
        delivered = 0
        for uid in targets:
            try:
                await self.bot.api.messages.send(
                    peer_id=uid, random_id=0, message=text,
                    keyboard=build_ticket_keyboard(report_id),
                )
                delivered += 1
            except Exception as exc:
                log.warning("Ticket notification to %s failed (user must open community DM): %s", uid, exc)
        log.info("Ticket %04d notifications delivered %d/%d", report_id, delivered, len(targets))
        return delivered, len(targets)

    @staticmethod
    def _global_stats_text(stats):
        return ("📊 ГЛОБАЛЬНАЯ СТАТИСТИКА PRIME\n"
                f"Пользователи: {stats['users']}\nБеседы: {stats['chats']}\n"
                f"Сообщения: {stats['messages']}\nСотрудники: {stats['staff']}\n"
                f"VIP: {stats['vip']}\nТикеты: {stats['reports']} "
                f"(открыто {stats['open']}, в работе {stats['progress']}, закрыто {stats['closed']})")

    @staticmethod
    def _staff_stats_text(stats):
        return ("📊 ЛИЧНАЯ СТАТИСТИКА PRIME\n"
                f"Принято: {stats['taken']}\nНазначено: {stats['assigned']}\n"
                f"Закрыто: {stats['closed']}\nОтветов: {stats['replies']}")

    async def handle_private_message(self, message):
        """Route ordinary VK private messages through the sender's active ticket."""
        uid = int(message.from_id)
        peer_id = int(message.peer_id)
        if peer_id != uid:
            return False
        body = (message.text or "").strip()
        if not body:
            return False

        role = await self.role(uid)
        staff_access = role in ("root_dev", "admin", "moderator", "agent")

        if staff_access:
            report = await self.db.get_staff_ticket_focus(uid)
            if report:
                if not await self.db.add_global_report_message(report["id"], uid, body, is_staff=True):
                    await message.answer("Не удалось сохранить сообщение. Проверь тикет через /tickets.")
                    return True
                try:
                    await self.bot.api.messages.send(
                        peer_id=int(report["user_id"]), random_id=0,
                        message=f"💜 Поддержка · обращение №{report['id']:04d}\n\n{body}",
                        keyboard=build_keyboard("support"),
                    )
                    await message.answer(f"✉️ Отправлено пользователю по тикету №{report['id']:04d}.")
                except Exception as exc:
                    log.exception("Ticket %s staff reply delivery failed", report["id"])
                    await message.answer(f"Сообщение сохранено, но VK не доставил его пользователю: {str(exc)[:140]}")
                return True
            # A staff member may also be a customer. If they have no selected
            # assigned ticket, allow their own active support conversation below.

        report = await self.db.get_user_active_global_report(uid)
        if not report:
            return False
        if not await self.db.add_global_report_message(report["id"], uid, body):
            await message.answer("Не удалось сохранить ответ. Попробуй ещё раз.")
            return True
        staff_id = int(report.get("staff_id") or 0)
        if staff_id:
            try:
                await self.bot.api.messages.send(
                    peer_id=staff_id, random_id=0,
                    message=f"💬 Ответ пользователя по тикету №{report['id']:04d}\n"
                            f"От: {await self.identity.get(uid)}\n\n{body}",
                    keyboard=build_keyboard("support"),
                )
            except Exception as exc:
                log.exception("Ticket %s user reply notification failed", report["id"])
                await message.answer("Ответ сохранён в тикете, но уведомление сотруднику не доставлено.")
                return True
        await message.answer(f"✉️ Ответ добавлен в обращение №{report['id']:04d}.")
        return True

    async def handle(self, message, raw_text):
        if not raw_text or raw_text[0] not in "/!+-":
            return False
        parts = raw_text.split()
        command = parts[0][1:].lower()
        args = parts[1:]
        uid, peer_id = int(message.from_id), int(message.peer_id)
        role = await self.role(uid)
        is_root = role == "root_dev"
        staff_access = role in ("root_dev", "admin", "moderator", "agent")

        if command == "inline":
            enabled = await self.db.toggle_inline(uid)
            if hasattr(message, "inline_enabled"):
                message.inline_enabled = enabled
                message.default_keyboard = build_keyboard("home") if enabled else ""
            if enabled:
                await message.answer("✅ Inline-кнопки включены только для тебя.\nОткрой /menu, чтобы показать меню.",
                                     keyboard=build_keyboard("home"))
            else:
                await message.answer("🔕 Inline-кнопки отключены только для тебя. Текстовые команды продолжают работать.",
                                     keyboard="")
            return True

        if command == "vhelp":
            if not await self.db.is_vip(uid):
                await message.answer("Команды доступны только обладателям VIP-статуса.")
            else:
                await message.answer("💎 VIP-КОМАНДЫ\n/vc текст — сообщение всем VIP-пользователям\n/vrep текст — срочный репорт с красным приоритетом")
            return True

        if command == "vc":
            if peer_id != uid:
                await message.answer("Команда /vc доступна только в личных сообщениях с сообществом."); return True
            if not await self.db.is_vip(uid):
                await message.answer("⛔ Команда доступна только VIP-пользователям."); return True
            body = " ".join(args).strip()
            if not body:
                await message.answer("Использование: /vc текст сообщения"); return True
            recipients = [x for x in await self.db.list_vips() if x != uid]
            sent = 0
            for target_id in recipients:
                try:
                    await self.bot.api.messages.send(peer_id=target_id, random_id=0,
                        message=f"💎 VIP-ЧАТ\nОт: {await self.identity.get(uid)}\n\n{body[:3000]}",
                        keyboard=build_keyboard("support"))
                    sent += 1
                except Exception as exc:
                    log.debug("VIP broadcast to %s failed: %s", target_id, exc)
            await message.answer(f"💎 Сообщение отправлено {sent} из {len(recipients)} VIP-пользователей.")
            return True

        if command == "vrep":
            if peer_id != uid:
                await message.answer("Команда /vrep доступна только в личных сообщениях с сообществом."); return True
            if not await self.db.is_vip(uid):
                await message.answer("⛔ Создавать VIP-репорты могут только VIP-пользователи."); return True
            if await self.db.is_report_banned(uid):
                await message.answer("У вас временно заблокирован доступ к репорту."); return True
            body = " ".join(args).strip()
            if not body:
                await message.answer("Использование: /vrep описание проблемы"); return True
            rid = await self.db.create_global_report(uid, body, priority="red")
            delivered, total = await self._notify_staff(rid, uid, body, priority="red")
            await message.answer(f"🔴 VIP-репорт №{rid:04d} создан с наивысшим приоритетом. Уведомления: {delivered}/{total}.")
            return True

        if command == "banrep":
            if role not in ("root_dev", "admin", "agent"):
                await message.answer("⛔ Команда доступна Основателю, администраторам и поддержке бота."); return True
            if len(args) < 2:
                await message.answer("Использование: /banrep ID|@username 1 минута|1 час|1 день"); return True
            target = await self.identity.resolve(args[0])
            if not target:
                await message.answer("Не удалось определить пользователя. Укажи VK ID или @username."); return True
            expiry = _parse_duration(args[1:3])
            if not expiry:
                await message.answer("Не удалось распознать срок. Примеры: 1 минута, 2 часа, 3 дня."); return True
            if target in self.settings.owner_ids:
                await message.answer("⛔ Нельзя ограничить репорты Основателю."); return True
            await self.db.set_report_ban(target, uid, expiry, "Временная блокировка репортов")
            await message.answer(f"⛔ Доступ к репортам для {await self.identity.get(target)} временно заблокирован до {expiry} UTC.")
            try:
                await self.bot.api.messages.send(peer_id=target, random_id=0,
                    message="У вас временно заблокирован доступ к репорту.",
                    keyboard=build_keyboard("support"))
            except Exception:
                pass
            return True

        if command == "unbanrep":
            if role not in ("root_dev", "admin", "agent"):
                await message.answer("⛔ Недостаточно прав."); return True
            if not args:
                await message.answer("Использование: /unbanrep ID|@username"); return True
            target = await self.identity.resolve(args[0])
            if not target:
                await message.answer("Не удалось определить пользователя."); return True
            ok = await self.db.remove_report_ban(target)
            await message.answer("✅ Блокировка репортов снята." if ok else "Активная блокировка не найдена.")
            return True

        if command == "static":
            if not is_root:
                await message.answer("⛔ Статистика бота доступна только Основателю."); return True
            stats = await self.db.new_global_stats()
            chats = await self.db.list_chats()
            # Refresh visible chat titles from VK where the API exposes them.
            if chats:
                peer_ids = [x["peer_id"] for x in chats]
                for start in range(0, len(peer_ids), 100):
                    try:
                        response = await self.bot.api.messages.get_conversations_by_id(peer_ids=peer_ids[start:start + 100])
                        items = getattr(response, "items", []) or []
                        for item in items:
                            conversation = getattr(item, "conversation", item)
                            peer = getattr(getattr(conversation, "peer", None), "id", None)
                            title = getattr(getattr(conversation, "chat_settings", None), "title", None)
                            if peer and title:
                                await self.db.set_chat_title(peer, title)
                    except Exception as exc:
                        log.debug("Could not refresh chat titles for /static: %s", exc)
                chats = await self.db.list_chats()
            activity = await self.db.chat_activity()
            active = [x for x in activity if int(x.get("messages", 0)) > 0]
            lines = [f"• {x['title'] or 'Название пока неизвестно'} — {x['messages']} сообщ.\n  ID: {x['peer_id']}\n  https://vk.com/im?sel={x['peer_id']}" for x in active]
            top = active[0] if active else None
            top_line = (f"🏆 Самая активная беседа: {top['title'] or 'Без названия'}\n"
                        f"Сообщений: {top['messages']} | ID: {top['peer_id']}\n"
                        f"Ссылка: https://vk.com/im?sel={top['peer_id']}" if top else "🏆 Самая активная беседа: пока нет данных")
            body = (f"📊 СТАТИСТИКА PRIME MANAGER\nПользователи: {stats['users']}\nБеседы: {stats['chats']}\n"
                    f"Сообщения: {stats['messages']}\nСотрудники: {stats['staff']}\nVIP: {stats['vip']}\n"
                    f"Тикеты: {stats['reports']} (открыто {stats['open']}, в работе {stats['progress']}, закрыто {stats['closed']})"
                    f"\n\n{top_line}\n\nАКТИВНЫЕ БЕСЕДЫ\n" + ("\n".join(lines) or "Активных бесед пока нет."))
            for offset in range(0, len(body), 3500):
                await message.answer(body[offset:offset+3500])
            return True

        if command in ("devadd", "devremove"):
            await message.answer("💜 В PRIME Manager GRAND: ROOT и DEV объединены в единую роль «Основатель». Управление глобальными сотрудниками: /staffadd ID admin|moderator|agent и /staffremove ID.")
            return True
        if command == "devlist":
            if not is_root:
                await message.answer("⛔ Список глобальных сотрудников доступен Основателю."); return True
            rows = await self.db.list_global_staff()
            lines = []
            for item in rows:
                lines.append(f"• {await self.identity.get(item['user_id'])} — {ROLE_NAMES[item['role']]}")
            await message.answer("👥 ГЛОБАЛЬНЫЕ СОТРУДНИКИ\n\n" + ("\n".join(lines) or "Сотрудников пока нет.") + "\nОснователь не дублируется в списке.")
            return True

        if command in ("report", "репорт"):
            if await self.db.is_report_banned(uid):
                await message.answer("У вас временно заблокирован доступ к репорту.")
                return True
            body = " ".join(args).strip()
            if not body:
                await message.answer("🎫 Создание обращения\nИспользование: /report описание проблемы")
                return True
            rid = await self.db.create_global_report(uid, body)
            delivered, total = await self._notify_staff(rid, uid, body)
            if delivered:
                result = f"Уведомления доставлены: {delivered}/{total}."
            else:
                result = "Уведомления пока не доставлены. Обращение сохранено, сотрудники увидят его в /tickets."
            await message.answer(f"✅ Обращение №{rid:04d} создано. {result}\n\nКогда сотрудник примет тикет, продолжай переписку обычными сообщениями в личных сообщениях сообщества — команды не нужны.")
            return True

        if command in ("getreport", "мойрепорт"):
            if not args or not args[0].isdigit():
                with self.db.connect() as con:
                    row = con.execute("SELECT id,status,body,created_at,staff_id FROM reports WHERE peer_id=0 AND user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
                if not row:
                    await message.answer("У тебя пока нет обращений. Создать: /report описание")
                else:
                    history = await self.db.report_history(row["id"])
                    recent_lines = []
                    for item in history[-4:]:
                        recent_lines.append(f"{await self.identity.get(item['sender_id'])}: {item['body'][:220]}")
                    recent = "\n".join(recent_lines)
                    await message.answer(f"🎫 №{row['id']:04d}\nСтатус: {row['status']}\nТекст: {row['body'][:500]}\n\nПоследние сообщения:\n{recent}")
                return True
            report = await self.db.get_report(int(args[0]), uid)
            if not report or report["peer_id"] != 0:
                await message.answer("Обращение не найдено или принадлежит другому пользователю.")
            else:
                history = await self.db.report_history(report["id"])
                recent_lines = []
                for item in history[-4:]:
                    recent_lines.append(f"{await self.identity.get(item['sender_id'])}: {item['body'][:220]}")
                recent = "\n".join(recent_lines)
                await message.answer(f"🎫 №{report['id']:04d}\nСтатус: {report['status']}\nТекст: {report['body']}\n\nПоследние сообщения:\n{recent}")
            return True

        if command == "staffadd":
            if not is_root:
                await message.answer("⛔ Назначать глобальных сотрудников может только Основатель."); return True
            if len(args) < 2 or args[1].lower() not in STAFF_ROLES:
                await message.answer("Использование: /staffadd VK_ID_или_@username admin|moderator|agent"); return True
            target = await self.identity.resolve(args[0])
            if not target:
                await message.answer("Не удалось найти пользователя VK по этому ID/username."); return True
            new_role = args[1].lower()
            if target in self.settings.owner_ids:
                await message.answer("Основатель уже имеет полный доступ и не назначается в штат."); return True
            await self.db.set_global_role(target, new_role, uid)
            await message.answer(f"✅ {await self.identity.get(target)} назначен: {ROLE_NAMES[new_role]}.")
            try: await self.bot.api.messages.send(peer_id=target, random_id=0,
                message=f"💜 Тебе выдана глобальная роль PRIME Manager: {ROLE_NAMES[new_role]}.",
                keyboard=build_keyboard("global"))
            except Exception: pass
            return True

        if command == "staffremove":
            if not is_root:
                await message.answer("⛔ Снимать глобальные роли может только Основатель."); return True
            if not args:
                await message.answer("Использование: /staffremove VK_ID_или_@username"); return True
            target = await self.identity.resolve(args[0])
            if not target:
                await message.answer("Не удалось найти пользователя VK."); return True
            if target in self.settings.owner_ids:
                await message.answer("⛔ Основатель защищён."); return True
            ok = await self.db.remove_global_role(target)
            await message.answer("✅ Глобальная роль снята." if ok else "Сотрудник не найден.")
            return True

        if command in ("admins", "админы", "stafflist"):
            if not (is_root or role == "vip" or role in STAFF_ROLES):
                await message.answer("Список глобальной администрации доступен VIP и администрации бота."); return True
            staff = await self.db.list_global_staff()
            lines = []
            for item in staff:
                name = await self.identity.get(item["user_id"])
                lines.append(f"• {name} — {ROLE_NAMES[item['role']]}")
            await message.answer("👥 АДМИНИСТРАЦИЯ PRIME MANAGER\n\n" + ("\n".join(lines) if lines else "Сотрудников пока нет.") + "\n\nОснователь не отображается в публичном списке.")
            return True

        if command == "vipadd":
            if not is_root:
                await message.answer("⛔ Выдавать VIP может только Основатель."); return True
            if not args:
                await message.answer("Использование: /vipadd VK_ID_или_@username"); return True
            target = await self.identity.resolve(args[0])
            if not target:
                await message.answer("Не удалось найти пользователя VK."); return True
            was_vip = await self.db.is_vip(target)
            await self.db.set_vip(target, uid)
            await message.answer(f"💜 VIP активирован для {await self.identity.get(target)}.")
            if not was_vip:
                try:
                    await self.bot.api.messages.send(peer_id=target, random_id=0,
                        message="Поздравляем! Вы стали обладателем VIP-статуса\nДля просмотра доступных команд напишите команду /vhelp",
                        keyboard=build_keyboard("support"))
                except Exception as exc:
                    log.info("VIP welcome DM to %s was not delivered: %s", target, exc)
            return True

        if command == "vipremove":
            if not is_root:
                await message.answer("⛔ Снимать VIP может только Основатель."); return True
            if not args:
                await message.answer("Использование: /vipremove VK_ID_или_@username"); return True
            target = await self.identity.resolve(args[0])
            if not target:
                await message.answer("Не удалось найти пользователя VK."); return True
            ok = await self.db.remove_vip(target)
            await message.answer("VIP отключён." if ok else "VIP-пользователь не найден.")
            return True

        if command in ("focus", "тикет"):
            if not staff_access:
                await message.answer("⛔ Эта команда доступна сотрудникам поддержки."); return True
            if not args or not args[0].isdigit():
                current = await self.db.get_staff_ticket_focus(uid)
                if current:
                    await message.answer(f"🎯 Активный диалог: тикет №{current['id']:04d}. Просто напиши сообщение сюда.")
                else:
                    await message.answer("Использование: /focus номер — выбрать свой принятый тикет для обычной переписки.")
                return True
            rid = int(args[0])
            if not await self.db.set_staff_ticket_focus(uid, rid):
                await message.answer("Этот тикет не назначен тебе или уже закрыт."); return True
            await message.answer(f"🎯 Активный диалог переключён на тикет №{rid:04d}. Теперь можно писать без команд.")
            return True

        if command in ("tickets", "тикеты"):
            if not staff_access:
                await message.answer("⛔ Список тикетов доступен сотрудникам поддержки."); return True
            rows = await self.db.list_global_reports(limit=25)
            if not rows:
                await message.answer("🎫 Глобальных обращений пока нет.")
            else:
                lines = []
                for item in rows:
                    author = await self.identity.get(item["user_id"])
                    priority = "🔴 КРАСНЫЙ · " if item.get("priority") == "red" else ""
                    lines.append(f"{priority}№{item['id']:04d} · {item['status']} · {author} · {item['body'][:70]}")
                await message.answer(
                    "🎫 ГЛОБАЛЬНЫЕ ТИКЕТЫ\n\n" + "\n".join(lines),
                    keyboard=build_ticket_list_keyboard(rows),
                )
            return True

        if command == "answer":
            if len(args) < 2 or not args[0].isdigit():
                await message.answer("Использование: /answer номер текст"); return True
            rid = int(args[0]); body = " ".join(args[1:]).strip()
            report = await self.db.get_report(rid, uid)
            if not report or report["peer_id"] != 0:
                await message.answer("Тикет не найден или принадлежит другому пользователю."); return True
            if report["status"] == "closed":
                await message.answer("Тикет закрыт. Создай новое обращение через /report."); return True
            await self.db.add_report_message(rid, uid, body)
            await message.answer(f"✉️ Сообщение добавлено в тикет №{rid:04d}.")
            await self._notify_staff(rid, uid, f"Дополнение к обращению:\n{body}")
            return True

        if command == "reopen":
            if not staff_access:
                await message.answer("⛔ Повторно открывать тикеты могут только сотрудники поддержки."); return True
            if not args or not args[0].isdigit():
                await message.answer("Использование: /reopen номер"); return True
            rid = int(args[0]); report = await self.db.get_report(rid)
            if not report or report["peer_id"] != 0:
                await message.answer("Глобальный тикет не найден."); return True
            if report["status"] != "closed":
                await message.answer("Тикет уже открыт."); return True
            if not await self.db.update_global_report(rid, uid, "open"):
                await message.answer("Не удалось открыть тикет: его состояние уже изменилось."); return True
            await message.answer(f"♻️ Тикет №{rid:04d} повторно открыт.")
            try:
                await self.bot.api.messages.send(peer_id=report["user_id"], random_id=0,
                    message=f"Ваше обращение №{rid:04d} повторно открыто сотрудником {await self.identity.get(uid)}.",
                    keyboard=build_keyboard("support"))
            except Exception:
                pass
            return True

        if command == "transfer":
            if not staff_access:
                await message.answer("⛔ Передавать тикеты могут только сотрудники поддержки."); return True
            if len(args) < 2 or not args[0].isdigit() or not args[1].isdigit():
                await message.answer("Использование: /transfer номер VK_ID_сотрудника"); return True
            rid, target_staff = int(args[0]), int(args[1])
            report = await self.db.get_report(rid)
            if not report or report["peer_id"] != 0:
                await message.answer("Глобальный тикет не найден."); return True
            if target_staff not in self.settings.owner_ids and not await self.db.is_global_staff(target_staff):
                await message.answer("Получатель не является глобальным сотрудником."); return True
            ok = await self.db.transfer_global_report(rid, uid, target_staff)
            if not ok:
                await message.answer("Тикет закрыт или не найден. Сначала откройте его командой /reopen."); return True
            await self.db.clear_staff_ticket_focus(uid, rid)
            await self.db.set_staff_ticket_focus(target_staff, rid)
            await message.answer(f"↗️ Тикет №{rid:04d} передан сотруднику {await self.identity.get(target_staff)}.")
            try:
                await self.bot.api.messages.send(peer_id=target_staff, random_id=0,
                    message=f"💜 Вам передан тикет №{rid:04d}.\nТеперь просто пишите обычные сообщения в этот диалог.\n/close {rid} — закрыть",
                    keyboard=build_ticket_keyboard(rid))
            except Exception:
                pass
            return True

        if command in ("take", "close", "reply"):
            if not staff_access:
                await message.answer("⛔ Работа с тикетами доступна сотрудникам поддержки."); return True
            if not args or not args[0].isdigit():
                await message.answer(f"Использование: /{command} номер" + (" текст" if command == "reply" else "")); return True
            rid = int(args[0]); report = await self.db.get_report(rid)
            if not report or report["peer_id"] != 0:
                await message.answer("Глобальный тикет не найден."); return True
            if command == "take":
                if report["status"] == "closed":
                    await message.answer("Тикет уже закрыт."); return True
                if report["status"] == "in_progress" and report.get("staff_id") == uid:
                    await self.db.set_staff_ticket_focus(uid, rid)
                    await message.answer(f"Этот тикет уже назначен тебе. Активный диалог переключён на №{rid:04d}; теперь можно писать обычными сообщениями."); return True
                if report["status"] == "in_progress" and report.get("staff_id") not in (None, 0):
                    await message.answer("Тикет уже принят другим сотрудником. Для передачи используй /transfer номер VK_ID."); return True
                ok = await self.db.update_global_report(rid, uid, "in_progress")
                if not ok:
                    await message.answer("Не удалось принять тикет: он уже изменён другим сотрудником."); return True
                await self.db.set_staff_ticket_focus(uid, rid)
                await message.answer(f"✅ Тикет №{rid:04d} принят в работу.\n\nТеперь просто отправляй обычные сообщения в этот диалог с сообществом — они будут доставляться пользователю. Чтобы переключиться на другой свой тикет, используй /focus номер.")
                try: await self.bot.api.messages.send(peer_id=report["user_id"], random_id=0, message=f"Ваше обращение №{rid:04d} взято в работу сотрудником {await self.identity.get(uid)}.\n\nТеперь можете просто писать сюда обычные сообщения — сотрудник получит ваши ответы в этом тикете.",
                    keyboard=build_keyboard("support"))
                except Exception: pass
            elif command == "close":
                if report["status"] == "closed":
                    await message.answer("Тикет уже закрыт."); return True
                ok = await self.db.update_global_report(rid, uid, "closed")
                if not ok:
                    await message.answer("Не удалось закрыть тикет: попробуй обновить список /tickets."); return True
                await self.db.clear_staff_ticket_focus(uid, rid)
                await message.answer(f"✅ Тикет №{rid:04d} закрыт.")
                try: await self.bot.api.messages.send(peer_id=report["user_id"], random_id=0, message=f"Ваше обращение №{rid:04d} закрыто. Если вопрос остался, создайте новое обращение через /report.",
                    keyboard=build_keyboard("support"))
                except Exception: pass
            else:
                if report["status"] == "closed":
                    await message.answer("Тикет закрыт. Сначала открой его командой /reopen."); return True
                body = " ".join(args[1:]).strip()
                if not body:
                    await message.answer("Использование: /reply номер текст"); return True
                await self.db.add_report_message(rid, uid, body)
                await message.answer(f"✉️ Ответ по тикету №{rid:04d} отправлен.")
                try: await self.bot.api.messages.send(peer_id=report["user_id"], random_id=0, message=f"💜 Ответ по обращению №{rid:04d}\n\n{body}\n\nМожете просто ответить на это сообщение — ответ попадёт в тикет.",
                    keyboard=build_keyboard("support"))
                except Exception as exc: await message.answer("Не удалось доставить ЛС пользователю: " + str(exc)[:120])
            return True

        if command == "botstats":
            if not (is_root or role == "admin"):
                await message.answer("⛔ Глобальная статистика доступна Основателю и администраторам бота.")
                return True
            stats = await self.db.new_global_stats()
            await message.answer(self._global_stats_text(stats))
            return True

        if command == "stats":
            if role in ("root_dev", "admin"):
                stats = await self.db.new_global_stats()
                await message.answer(self._global_stats_text(stats))
                return True
            if role in ("moderator", "agent") or await self.db.is_vip(uid):
                stats = await self.db.staff_stats(uid)
                await message.answer(self._staff_stats_text(stats))
                return True
            return False

        if command == "mystats":
            stats = await self.db.staff_stats(uid)
            await message.answer(self._staff_stats_text(stats))
            return True

        if command == "vip":
            active = await self.db.is_vip(uid)
            await message.answer("💎 VIP активен." if active else "VIP не активен.")
            return True
        return False
