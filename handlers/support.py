"""Глобальная поддержка в личных сообщениях боту."""
class GlobalSupportHandler:
    def __init__(self, bot, db, staff): self.bot, self.db, self.staff = bot, db, staff

    async def handle_private(self, message, text):
        uid = int(message.from_id)
        parts = text.strip().split(maxsplit=2)
        cmd = parts[0].lower().lstrip("/!")
        args = parts[1:]
        if cmd in ("help", "помощь"):
            await message.answer("💜 PRIME MANAGER PRO\n/menu — меню\n/report текст — создать обращение\n/myreports — мои обращения\n\nСотрудникам: /staff, /appoint ID роль, /reply номер текст, /take_ticket номер, /close_ticket номер.")
            return True
        if cmd in ("start", "menu", "start_menu"):
            from keyboards import main_menu
            is_staff = await self.staff.can(uid, "support")
            await message.answer("💜 PRIME MANAGER PRO\nПанель управления и поддержки.", keyboard=main_menu(is_staff, uid in self.staff.owner_ids).get_json())
            return True
        if cmd in ("report", "обращение"):
            body = " ".join(args).strip()
            if not body:
                await message.answer("🎫 Чтобы создать обращение, напиши: /report текст проблемы")
                return True
            rid = await self.db.create_global_report(uid, body)
            await message.answer(f"✅ Обращение №{rid:04d} создано. Ответ придёт сюда, в личные сообщения.")
            return True
        if cmd in ("getreport", "обращениестатус"):
            if not args or not args[0].isdigit():
                await message.answer("Использование: /getreport номер"); return True
            report = await self.db.get_global_report(int(args[0]), uid)
            if not report:
                await message.answer("Обращение не найдено."); return True
            await message.answer(f"🎫 Обращение №{int(args[0]):04d}\nСтатус: {report['status']}\nСоздано: {report['created_at']}\nТема: {report['body'][:1000]}")
            return True
        if cmd in ("myreports", "моиобращения"):
            with self.db.connect() as con:
                rows = con.execute("SELECT id,status,updated_at FROM global_reports WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)).fetchall()
            await message.answer("🎫 ТВОИ ОБРАЩЕНИЯ\n" + ("\n".join(f"№{r['id']:04d} · {r['status']} · {r['updated_at']}" for r in rows) or "Обращений пока нет."))
            return True
        if cmd in ("reply", "ответ"):
            if not await self.staff.can(uid, "support"):
                await message.answer("⛔ Команда доступна сотрудникам поддержки."); return True
            if len(parts) < 3 or not parts[1].isdigit():
                await message.answer("Использование: /reply номер текст"); return True
            rid, body = int(parts[1]), parts[2]
            report = await self.db.get_global_report(rid)
            if not report:
                await message.answer("Обращение не найдено."); return True
            await self.db.add_global_report_message(rid, uid, body, True)
            await self.db.update_global_report(rid, "in_progress", uid)
            await self.bot.api.messages.send(peer_id=report["user_id"], message=f"💬 Ответ по обращению №{rid:04d}:\n{body}", random_id=0)
            await message.answer(f"✅ Ответ отправлен пользователю по обращению №{rid:04d}.")
            return True
        if cmd in ("take_ticket", "close_ticket"):
            if not await self.staff.can(uid, "support"):
                await message.answer("⛔ Команда доступна сотрудникам поддержки."); return True
            if not args or not args[0].isdigit():
                await message.answer(f"Использование: /{cmd} номер"); return True
            rid = int(args[0]); report = await self.db.get_global_report(rid)
            if not report:
                await message.answer("Обращение не найдено."); return True
            status = "in_progress" if cmd == "take_ticket" else "closed"
            await self.db.update_global_report(rid, status, uid)
            await self.bot.api.messages.send(peer_id=report["user_id"], message=f"🎫 Статус обращения №{rid:04d}: {'в работе' if status == 'in_progress' else 'закрыто'}.", random_id=0)
            await message.answer("✅ Статус обращения обновлён.")
            return True
        if cmd in ("appoint", "назначить"):
            if uid not in self.staff.owner_ids:
                await message.answer("⛔ Только владелец может назначать сотрудников."); return True
            if len(parts) < 3 or not parts[1].isdigit():
                await message.answer("Использование: /appoint VK_ID support|moderator|admin"); return True
            ok, result = await self.staff.appoint(uid, int(parts[1]), parts[2].lower())
            await message.answer(("✅ " if ok else "⛔ ") + result)
            return True
        if cmd in ("staffstatus", "статуссотрудника"):
            if uid not in self.staff.owner_ids:
                await message.answer("⛔ Только владелец может менять статусы сотрудников."); return True
            tail = text.strip().split(maxsplit=1)[1] if len(text.strip().split(maxsplit=1)) > 1 else ""
            values = tail.split(maxsplit=2)
            if len(values) < 2 or not values[0].isdigit():
                await message.answer("Использование: /staffstatus VK_ID active|warned|restricted|frozen|dismissed [причина]"); return True
            reason = values[2] if len(values) > 2 else ""
            ok = await self.staff.set_status(uid, int(values[0]), values[1].lower(), reason)
            await message.answer("✅ Статус обновлён." if ok else "⛔ Не удалось изменить статус.")
            return True
        if cmd in ("staff", "сотрудники"):
            if uid not in self.staff.owner_ids:
                await message.answer("⛔ Только владелец может просматривать глобальный состав."); return True
            rows = await self.staff.list()
            await message.answer("👥 СОТРУДНИКИ\n" + ("\n".join(f"{r['user_id']} · {r['role']} · {r['status']}" for r in rows) or "Сотрудников пока нет."))
            return True
        if cmd == "ticket_history":
            if not await self.staff.can(uid, "support"):
                await message.answer("⛔ Доступ запрещён."); return True
            if not args or not args[0].isdigit():
                await message.answer("Использование: /ticket_history номер"); return True
            rows = await self.db.global_report_history(int(args[0]))
            await message.answer("📜 ИСТОРИЯ ОБРАЩЕНИЯ\n" + ("\n".join(f"{r['sender_id']}: {r['body']}" for r in rows) or "Сообщений нет."))
            return True
        return False
