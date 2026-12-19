import logging

from services.permissions import ROLE_LEVELS, ROLE_NAMES, can_moderate, level
from services.identity import IdentityResolver
from handlers.ui import build_keyboard

log = logging.getLogger("prime_manager.moderation")

HELP = """💜 PRIME MANAGER GRAND 2.0
━━━━━━━━━━━━━━━━━━
КОМАНДЫ БЕСЕДЫ

ОСНОВНОЕ
/help — список команд беседы
/menu — текстовое меню
/ping — проверка бота
/profile [ID|@username], /me — профиль участника
/rules — правила беседы
/stats — статистика беседы
/chatinfo — информация о беседе
/roles — доступные роли беседы
/chatstaff — список модерации и администрации беседы
/roleadd приоритет роль — добавить роль (владелец беседы)
/roledel приоритет — удалить роль (владелец беседы)
/crole ID приоритет — выдать роль по приоритету
/role [ID] — роль участника

МОДЕРАЦИЯ
/warn ID причина — предупреждение (5 активных = кик)
/warns ID — активные предупреждения
/warnhistory ID — история предупреждений
/unwarn ID — снять предупреждение
/clearwarns ID — снять все предупреждения
/mute ID минуты причина — выдать мут
/unmute ID — снять мут
/kick ID причина — исключить участника
/ban ID [дни] причина — заблокировать участника
/unban ID — снять бан
/banlist — список банов
/modlog [ID] — журнал модерации

УПРАВЛЕНИЕ БЕСЕДОЙ
/sethelper ID — назначить помощника
/setmoder ID — назначить модератора
/setadmin ID — назначить администратора
/setmain ID — назначить главного администратора
/delrole ID — снять роль
/setnick ID ник — установить ник
/rnick ID — удалить ник
/nicklist — список никнеймов
/setrules текст — изменить правила
/setwelcome текст — приветствие
/editcmd команда роль — права на команду
/audit — журнал действий

━━━━━━━━━━━━━━━━━━
Команды глобальной администрации и поддержки здесь не отображаются.
Префиксы команд: / ! + -
Управление беседой доступно внутри беседы.
━━━━━━━━━━━━━━━━━━"""

ROLE_ALIASES = {"user": "user", "пользователь": "user", "helper": "helper", "помощник": "helper",
                "moderator": "moderator", "модератор": "moderator", "moder": "moderator",
                "admin": "admin", "администратор": "admin", "main_admin": "main_admin",
                "главный": "main_admin", "главный_администратор": "main_admin"}


class CommandHandler:
    def __init__(self, bot, db, settings, flood):
        self.bot, self.db, self.settings, self.flood = bot, db, settings, flood
        self.identity = IdentityResolver(bot)

    async def _target(self, message, args):
        reply = getattr(message, "reply_message", None)
        if reply and getattr(reply, "from_id", None): return int(reply.from_id), args
        if args:
            first = args[0]
            if first.startswith("[id") and "|" in first:
                try: return int(first[3:first.index("|")]), args[1:]
                except ValueError: pass
            try: return int(first), args[1:]
            except ValueError: pass
            resolved = await self.identity.resolve(first)
            if resolved: return resolved, args[1:]
        return None, args

    async def _role(self, peer_id, user_id):
        # The protected bot owner may explicitly choose a local conversation role.
        # Without a local assignment, the implicit Founder role remains effective.
        if int(user_id) in self.settings.owner_ids:
            local_role = await self.db.get_role(peer_id, user_id)
            if local_role != "user":
                return local_role
        global_role = await self.db.get_global_role(user_id, self.settings.owner_ids)
        if global_role != "user": return global_role
        if await self.db.is_vip(user_id): return "vip"
        return await self.db.get_role(peer_id, user_id)

    async def _deny(self, message):
        await message.answer("⛔ Недостаточно прав для этой команды.")

    async def _chat_owner_id(self, peer_id):
        """Return the VK conversation owner, refreshing the cached value from VK."""
        try:
            response = await self.bot.api.messages.get_conversations_by_id(peer_ids=[int(peer_id)])
            items = getattr(response, "items", []) or []
            if items:
                conversation = getattr(items[0], "conversation", items[0])
                owner_id = getattr(getattr(conversation, "chat_settings", None), "owner_id", None)
                if owner_id:
                    await self.db.set_chat_owner(peer_id, int(owner_id))
                    return int(owner_id)
        except Exception as exc:
            log.debug("Не удалось получить владельца беседы %s из VK: %s", peer_id, exc)
        return await self.db.get_chat_owner(peer_id)

    async def _is_chat_member(self, peer_id, user_id):
        try:
            response = await self.bot.api.messages.get_conversation_members(peer_id=int(peer_id))
            profiles = getattr(response, "profiles", []) or []
            return any(int(getattr(profile, "id", 0)) == int(user_id) for profile in profiles)
        except Exception as exc:
            log.warning("Не удалось проверить участника %s в беседе %s: %s", user_id, peer_id, exc)
            return False

    async def _moderation_target_check(self, message, peer_id, actor_id, target_id):
        if target_id == actor_id:
            await message.answer("⛔ Нельзя применять эту команду к самому себе."); return False
        actor_role = await self._role(peer_id, actor_id)
        target_role = await self._role(peer_id, target_id)
        if level(actor_role) <= level(target_role):
            await message.answer("⛔ Нельзя управлять участником с равной или более высокой ролью."); return False
        return True

    async def _enforce_warn_limit(self, peer_id, target_id, notify=None):
        """Kick a regular member once they reach five active warnings."""
        if target_id in self.settings.owner_ids:
            return False
        # Staff are not automatically removed by user-level warning escalation.
        if level(await self._role(peer_id, target_id)) >= 20:
            return False
        count = await self.db.warning_count(peer_id, target_id)
        if count < 5 or await self.db.warning_kick_done(peer_id, target_id):
            return False
        chat_id = peer_id - 2_000_000_000
        try:
            await self.bot.api.messages.remove_chat_user(chat_id=chat_id, user_id=target_id)
        except Exception as exc:
            log.exception("Не удалось автоматически исключить %s после пяти варнов", target_id)
            if notify is not None:
                await notify.answer(
                    f"⚠️ У участника {target_id} уже {count}/5 активных предупреждений, "
                    "но VK не разрешил исключение. Проверь права сообщества в беседе."
                )
            return False
        await self.db.mark_warning_kick(peer_id, target_id)
        await self.db.log_action(peer_id, 0, "warn_limit_kick", target_id, "Достигнут лимит: 5 активных предупреждений")
        text = f"👢 Участник {target_id} исключён из беседы: достигнут лимит 5 активных предупреждений."
        if notify is not None:
            await notify.answer(text)
        else:
            try:
                await self.bot.api.messages.send(peer_id=peer_id, random_id=0, message=text,
                    keyboard=build_keyboard("moderation"))
            except Exception:
                log.warning("Не удалось отправить уведомление об авто-кике %s", target_id)
        return True

    async def auto_warn(self, peer_id, user_id, reason):
        await self.db.add_warning(peer_id, user_id, 0, reason)
        await self.db.log_action(peer_id, 0, "auto_warn", user_id, reason)
        await self._enforce_warn_limit(peer_id, user_id)

    async def handle(self, message, raw_text):
        peer_id, user_id = int(message.peer_id), int(message.from_id)
        parts = raw_text.split()
        command = parts[0][1:].lower()
        args = parts[1:]
        aliases = {"помощь":"help", "команды":"help", "пинг":"ping", "статус":"ping", "профиль":"profile",
                   "правила":"rules", "установитьправила":"setrules", "пред":"warn", "варн":"warn",
                   "предупреждения":"warns", "снятьпред":"unwarn", "очиститьпред":"clearwarns", "кик":"kick", "мут":"mute",
                   "чатадмины":"chatstaff", "состав":"chatstaff", "модерация":"chatstaff",
                   "унмут":"unmute", "бан":"ban", "унбан":"unban", "помощник":"sethelper",
                   "модер":"setmoder", "админ":"setadmin", "глав":"setmain", "снятьроль":"delrole"}
        command = aliases.get(command, command)

        if command in ("help", "ping"):
            await message.answer(HELP if command == "help" else "💜 PRIME Manager работает."); return

        # Глобальная администрация бота. Работает и в ЛС, и в беседах.
        is_owner = user_id in self.settings.owner_ids
        is_dev = is_owner
        if command == "owner":
            await message.answer("👑 Основатель PRIME Manager\nVK ID: 1121818404\nСтатус защищён от изменения командами бота."); return
        if command == "devadd":
            if not is_owner: await self._deny(message); return
            if not args or not args[0].isdigit(): await message.answer("Использование: /devadd VK_ID"); return
            target_id = int(args[0])
            if target_id in self.settings.owner_ids: await message.answer("Этот пользователь уже является Основателем."); return
            await self.db.add_developer(target_id, user_id)
            await message.answer(f"💻 VK ID {target_id} назначен Основателем. Полный доступ активирован."); return
        if command == "devremove":
            if not is_owner: await self._deny(message); return
            if not args or not args[0].isdigit(): await message.answer("Использование: /devremove VK_ID"); return
            target_id = int(args[0])
            if target_id in self.settings.owner_ids: await message.answer("⛔ Нельзя снять защищённого владельца."); return
            ok = await self.db.remove_developer(target_id)
            await message.answer("Разработчик снят." if ok else "Такого разработчика нет."); return
        if command == "devlist":
            if not (is_owner or is_dev): await self._deny(message); return
            rows = await self.db.list_developers()
            body = "\n".join(f"• {r['user_id']} (назначил {r['added_by']})" for r in rows) or "Разработчиков пока нет."
            await message.answer("💻 РАЗРАБОТЧИКИ PRIME MANAGER\n" + body); return
        if command == "botstats":
            if not (is_owner or is_dev): await self._deny(message); return
            st = await self.db.global_stats()
            await message.answer(f"📊 PRIME MANAGER — ГЛОБАЛЬНАЯ СТАТИСТИКА\nБесед: {st['chats']}\nПользователей: {st['users']}\nСообщений: {st['messages']}\nОснователей/разработчиков в старой таблице: {st['developers']}"); return
        if command == "botsettings":
            if not (is_owner or is_dev): await self._deny(message); return
            await message.answer(f"⚙️ НАСТРОЙКИ БОТА\nПрефикс: {self.settings.command_prefix}\nБаза данных: {self.settings.database_path}\nАнтифлуд: {self.settings.flood_limit} сообщений за {self.settings.flood_window:g} сек."); return
        if command in ("botban", "botunban"):
            if not (is_owner or is_dev): await self._deny(message); return
            if not args or not args[0].isdigit(): await message.answer(f"Использование: /{command} VK_ID" + (" причина" if command == "botban" else "")); return
            target_id = int(args[0])
            if target_id in self.settings.owner_ids: await message.answer("⛔ Нельзя глобально заблокировать Основателя."); return
            if command == "botban":
                await self.db.global_ban(target_id, user_id, " ".join(args[1:]) or "Причина не указана")
                await message.answer(f"⛔ VK ID {target_id} добавлен в глобальный бан-лист.")
            else:
                ok = await self.db.global_unban(target_id)
                await message.answer("Глобальная блокировка снята." if ok else "Пользователь не найден в глобальном бан-листе.")
            return

        if peer_id < 2_000_000_000:
            if command in ("profile", "me"):
                target, _ = await self._target(message, args)
                target = target or user_id
                global_role = await self.db.get_global_role(target, self.settings.owner_ids)
                if global_role == "user" and await self.db.is_vip(target):
                    global_role = "vip"
                await message.answer(f"👤 ПРОФИЛЬ PRIME\nАккаунт: {await self.identity.get(target)}\nГлобальная роль: {ROLE_NAMES.get(global_role, global_role)}")
                return
            await message.answer("Эта команда управления беседой работает только внутри беседы. Добавь PRIME Manager в нужную беседу."); return
        await self.db.ensure_chat(peer_id)
        custom_min_role = await self.db.get_command_permission(peer_id, command)
        if custom_min_role and level(await self._role(peer_id, user_id)) < level(custom_min_role):
            await self._deny(message)
            return

        if command in ("profile", "me"):
            target, _ = await self._target(message, args); target = target or user_id
            stats = await self.db.user_stats(peer_id, target); warns = await self.db.warning_count(peer_id, target)
            role = await self._role(peer_id, target)
            await message.answer(f"👤 ПРОФИЛЬ PRIME\nАккаунт: {await self.identity.get(target)}\nНик в беседе: {stats['nickname'] or 'не установлен'}\nРоль: {ROLE_NAMES.get(role, role)}\nСообщений: {stats['messages']}\nПредупреждений: {warns}"); return
        if command == "rules":
            await message.answer("📜 Правила беседы:\n" + (await self.db.get_rules(peer_id) or "Правила ещё не установлены.")); return
        if command == "report":
            body = " ".join(args).strip()
            if not body: await message.answer("Использование: /report текст обращения"); return
            rid = await self.db.create_report(peer_id, user_id, body[:2000])
            await message.answer(f"✅ Обращение №{rid:04d} создано. Сохраните номер для проверки через /getreport {rid}."); return
        if command == "getreport":
            if not args or not args[0].isdigit(): await message.answer("Использование: /getreport номер"); return
            report = await self.db.get_report(int(args[0]), user_id)
            await message.answer(f"Обращение №{int(args[0]):04d}: {report['status']}\nТекст: {report['body']}" if report else "Обращение не найдено."); return
        if command == "stats":
            if args:
                try: target_stats_id = int(args[0])
                except ValueError: target_stats_id = await self.identity.resolve(args[0]) or user_id
                if level(await self._role(peer_id,user_id)) < 20: await self._deny(message); return
                target_stats = await self.db.user_stats(peer_id,target_stats_id)
                await message.answer(f"📊 СТАТИСТИКА {await self.identity.get(target_stats_id)}\nСообщений: {target_stats['messages']}\nРоль: {ROLE_NAMES.get(await self._role(peer_id,target_stats_id))}"); return
            s = await self.db.chat_stats(peer_id)
            await message.answer(f"📊 СТАТИСТИКА БЕСЕДЫ\nУчастников в базе: {s['members']}\nПолучено сообщений: {s['messages']}"); return
        if command == "chatinfo":
            s = await self.db.chat_stats(peer_id)
            await message.answer(f"ℹ️ ИНФОРМАЦИЯ О БЕСЕДЕ\nPeer ID: {peer_id}\nУчастников в базе: {s['members']}\nСообщений учтено: {s['messages']}"); return
        if command == "roles":
            rows = await self.db.list_chat_roles(peer_id)
            body = "\n".join(f"• {ROLE_NAMES.get(row['role'], row['role'])} — приоритет {row['priority']}" for row in rows)
            await message.answer("👑 РОЛИ ЭТОЙ БЕСЕДЫ\n" + (body or "Список ролей пуст.") +
                                 "\n\nИзменять список может только владелец беседы: /roleadd и /roledel.")
            return
        if command == "chatstaff":
            if peer_id < 2_000_000_000:
                await message.answer("⛔ Команда работает только внутри беседы.")
                return
            try:
                response = await self.bot.api.messages.get_conversation_members(peer_id=peer_id)
                profiles = getattr(response, "profiles", []) or []
                owner_id = await self._chat_owner_id(peer_id)
                entries = []
                seen = set()
                for profile in profiles:
                    member_id = int(getattr(profile, "id", 0) or 0)
                    if not member_id or member_id in seen:
                        continue
                    seen.add(member_id)
                    local_role = await self.db.get_role(peer_id, member_id)
                    if local_role not in ("helper", "moderator", "admin", "main_admin") and member_id != owner_id:
                        continue
                    first = getattr(profile, "first_name", "") or ""
                    last = getattr(profile, "last_name", "") or ""
                    screen = getattr(profile, "screen_name", None)
                    display = f"@{screen}" if screen and not str(screen).startswith("id") else (f"{first} {last}".strip() or f"id{member_id}")
                    if member_id == owner_id:
                        role_name, priority = "Владелец беседы", 100
                    else:
                        role_name = ROLE_NAMES.get(local_role, local_role)
                        priority = ROLE_LEVELS.get(local_role, 0)
                    entries.append((priority, member_id, display, role_name))
                # If VK omitted the owner from profiles, still show the cached/API owner.
                if owner_id and owner_id not in seen:
                    entries.append((100, owner_id, await self.identity.get(owner_id), "Владелец беседы"))
                entries.sort(key=lambda item: (-item[0], item[2].lower()))
                body = "\n".join(f"• {name} — {role} (ID: {member_id})" for _, member_id, name, role in entries)
                await message.answer("🛡 МОДЕРАЦИЯ И АДМИНИСТРАЦИЯ БЕСЕДЫ\n\n" +
                                     (body or "В этой беседе пока нет назначенных модераторов и администраторов.") +
                                     f"\n\nВсего: {len(entries)}")
            except Exception as exc:
                log.exception("Не удалось получить состав администрации беседы %s", peer_id)
                await message.answer("⚠️ Не удалось получить список участников. Проверь доступ бота к беседе и повтори команду.")
            return
        if command == "role":
            target, _ = await self._target(message,args); target = target or user_id
            role = await self._role(peer_id,target)
            await message.answer(f"Роль {await self.identity.get(target)}: {ROLE_NAMES.get(role,role)} ({ROLE_LEVELS.get(role,0)})"); return

        actor_role = await self._role(peer_id, user_id)
        role_admin_commands = ("roleadd", "roledel", "crole", "sethelper", "setmoder", "setadmin", "setmain", "delrole")
        chat_owner_id = await self._chat_owner_id(peer_id) if command in role_admin_commands else None
        is_chat_owner = chat_owner_id is not None and int(user_id) == int(chat_owner_id)

        if command in ("roleadd", "roledel"):
            if not is_chat_owner:
                await message.answer("⛔ Редактировать список ролей может только владелец этой беседы.")
                return
            if not args or not args[0].isdigit():
                await message.answer("Использование: /roleadd приоритет роль (например /roleadd 40 moderator)\n/roledel приоритет")
                return
            priority = int(args[0])
            if command == "roledel":
                if priority in (0, 120):
                    await message.answer("⛔ Базовую роль пользователя и защищённую роль Основателя удалить нельзя.")
                    return
                removed = await self.db.remove_chat_role(peer_id, priority)
                await message.answer("✅ Роль удалена из списка беседы." if removed else "Роль с таким приоритетом не найдена.")
                return
            if len(args) < 2 or args[1].lower() not in ROLE_ALIASES:
                await message.answer("Укажи роль: helper, moderator, admin или main_admin.")
                return
            role_key = ROLE_ALIASES[args[1].lower()]
            if role_key not in ("helper", "moderator", "admin", "main_admin") or priority != level(role_key):
                await message.answer("⛔ Можно добавлять только системные роли с их штатным приоритетом: helper 20, moderator 40, admin 60, main_admin 80.")
                return
            try:
                await self.db.add_chat_role(peer_id, priority, role_key)
            except Exception:
                await message.answer("Такая роль или приоритет уже есть в списке беседы.")
                return
            await message.answer(f"✅ Роль {ROLE_NAMES[role_key]} (приоритет {priority}) добавлена в список беседы.")
            return

        if command == "crole":
            if len(args) < 2 or not args[1].isdigit():
                await message.answer("Использование: /crole ID|@username приоритет\nПример: /crole @bardakow1 20")
                return
            target, _ = await self._target(message, args)
            if not target:
                await message.answer("Не удалось определить пользователя. Укажи VK ID или @username.")
                return
            priority = int(args[1])
            new_role = await self.db.get_chat_role_by_priority(peer_id, priority)
            if not new_role:
                await message.answer("⛔ Роли с таким приоритетом нет в списке этой беседы. Посмотри /roles.")
                return
            owner_override = int(user_id) in self.settings.owner_ids and int(target) == int(user_id)
            if not owner_override:
                if not is_chat_owner and level(actor_role) <= level(new_role):
                    await self._deny(message)
                    return
                if target != user_id and not await self._is_chat_member(peer_id, target):
                    await message.answer("⛔ Выдать роль можно только пользователю, который сейчас состоит в этой беседе.")
                    return
                if target in self.settings.owner_ids:
                    await message.answer("⛔ Нельзя изменять роль Основателя PRIME Manager.")
                    return
                if not is_chat_owner and level(actor_role) <= level(await self._role(peer_id, target)):
                    await message.answer("⛔ Нельзя изменять роль участника с равной или более высокой ролью.")
                    return
            await self.db.set_role(peer_id, target, new_role)
            await self.db.log_action(peer_id, user_id, "crole", target, f"{new_role}; priority={priority}")
            await message.answer(f"✅ {await self.identity.get(target)} получил роль {ROLE_NAMES[new_role]} (приоритет {priority}).")
            return

        target, tail = await self._target(message, args)
        # Global support agents are allowed to handle support tickets, not to
        # moderate unrelated VK conversations merely because they are staff.
        if actor_role == "agent" and command in ("warn", "warns", "warnhistory", "unwarn", "clearwarns", "mute", "unmute", "kick", "ban", "unban", "setnick", "rnick", "sethelper", "setmoder", "setadmin", "setmain", "delrole"):
            await self._deny(message)
            return
        if command in ("sethelper", "setmoder", "setadmin", "setmain", "delrole", "warn", "warns", "warnhistory", "unwarn", "clearwarns", "mute", "unmute", "kick", "ban", "unban", "setnick", "rnick"):
            if command in ("banlist",): target = None
            elif command not in ("banlist",) and not target:
                await message.answer(f"Укажи ID или ответь на сообщение. Пример: {self.settings.command_prefix}{command} 123456"); return

        if command in ("sethelper", "setmoder", "setadmin", "setmain", "delrole"):
            required_level = {"sethelper": 40, "setmoder": 60, "setadmin": 80, "setmain": 100, "delrole": 40}[command]
            if not is_chat_owner and level(actor_role) < required_level: await self._deny(message); return
            if target in self.settings.owner_ids:
                await message.answer("⛔ Нельзя изменить роль владельца PRIME Manager."); return
            new_role = {"sethelper":"helper","setmoder":"moderator","setadmin":"admin","setmain":"main_admin","delrole":"user"}[command]
            if new_role != "user" and await self.db.get_chat_role_by_priority(peer_id, level(new_role)) != new_role:
                await message.answer("⛔ Эта роль отключена владельцем беседы. Посмотри актуальный список через /roles."); return
            if not await self._is_chat_member(peer_id, target):
                await message.answer("⛔ Выдать роль можно только участнику текущей беседы."); return
            if not is_chat_owner and not await self._moderation_target_check(message,peer_id,user_id,target): return
            if not is_chat_owner and level(actor_role) <= level(new_role): await message.answer("⛔ Нельзя назначить роль своего или более высокого уровня."); return
            await self.db.set_role(peer_id,target,new_role)
            await self.db.log_action(peer_id,user_id,command,target,new_role)
            await message.answer(f"✅ {await self.identity.get(target)}: роль изменена на {ROLE_NAMES[new_role]}."); return

        if command == "setrules":
            if level(actor_role) < 80: await self._deny(message); return
            value = " ".join(args).strip()
            if not value: await message.answer("Использование: /setrules текст"); return
            await self.db.set_rules(peer_id,value[:4000]); await self.db.log_action(peer_id,user_id,"setrules",None,value[:200])
            await message.answer("✅ Правила беседы обновлены."); return
        if command == "setwelcome":
            if level(actor_role) < 80: await self._deny(message); return
            value = " ".join(args).strip()
            await self.db.set_welcome(peer_id,value[:1000]); await message.answer("✅ Приветствие сохранено." if value else "Приветствие очищено."); return
        if command == "editcmd":
            if level(actor_role) < 100: await self._deny(message); return
            if len(args) < 2 or args[1].lower() not in ROLE_ALIASES:
                await message.answer("Использование: /editcmd команда роль (например /editcmd warn moderator)"); return
            cmd = args[0].lstrip("/!").lower(); role = ROLE_ALIASES[args[1].lower()]
            await self.db.set_command_permission(peer_id,cmd,role)
            await message.answer(f"✅ Для команды {cmd} минимальная роль: {ROLE_NAMES[role]}."); return
        if command in ("audit", "modlog"):
            required_log_level = 80 if command == "audit" else 40
            if level(actor_role) < required_log_level: await self._deny(message); return
            log_target = None
            if command == "modlog" and args:
                log_target, _ = await self._target(message, args)
                if log_target is None:
                    await message.answer("Использование: /modlog [ID или @username]"); return
            rows = await self.db.audit_list(peer_id, log_target, 20)
            audit_lines = []
            for r in rows:
                actor_name = await self.identity.get(r['actor_id'])
                target_name = await self.identity.get(r['target_id']) if r['target_id'] else "—"
                audit_lines.append(f"{r['action']} | {actor_name} → {target_name} | {r['details']}")
            await message.answer("📋 ЖУРНАЛ ДЕЙСТВИЙ\n" + ("\n".join(audit_lines) or "Записей пока нет.")); return

        if command == "banlist":
            if not can_moderate(actor_role): await self._deny(message); return
            rows = await self.db.ban_list(peer_id)
            ban_lines = []
            for r in rows: ban_lines.append(f"{await self.identity.get(r['user_id'])} — {r['reason']} ({r['expires_at'] or 'бессрочно'})")
            await message.answer("⛔ БЛОКИРОВКИ\n" + ("\n".join(ban_lines) or "Активных блокировок нет.")); return

        if command in ("warn", "warns", "warnhistory", "unwarn", "clearwarns", "mute", "unmute", "kick", "ban", "unban", "setnick", "rnick"):
            needed = 20 if command in ("warn","warns","warnhistory","unwarn","mute","unmute","kick","setnick","rnick") else 40
            if level(actor_role) < needed: await self._deny(message); return
            if target in self.settings.owner_ids:
                await message.answer("⛔ Нельзя применять модерацию к владельцу PRIME Manager."); return
            if not await self._moderation_target_check(message,peer_id,user_id,target): return
            if command == "warn":
                reason=" ".join(tail) or "Причина не указана"; await self.db.add_warning(peer_id,target,user_id,reason[:300]); await self.db.log_action(peer_id,user_id,"warn",target,reason[:200])
                count = await self.db.warning_count(peer_id,target)
                await message.answer(f"⚠️ Выдано предупреждение {await self.identity.get(target)}. Причина: {reason}. Активных: {count}/5")
                if count >= 5:
                    await self._enforce_warn_limit(peer_id, target, notify=message)
                return
            if command == "clearwarns":
                if level(actor_role) < 60:
                    await self._deny(message); return
                count = await self.db.clear_warnings(peer_id, target)
                await self.db.log_action(peer_id, user_id, "clearwarns", target, f"Снято предупреждений: {count}")
                await message.answer(f"✅ Снято активных предупреждений: {count}. История сохранена."); return
            if command in ("warns","warnhistory"):
                rows = await (self.db.warnings_list(peer_id,target) if command=="warns" else self.db.warning_history(peer_id,target))
                warning_lines = []
                for r in rows: warning_lines.append(f"#{r['id']} {r['reason']} | выдал {await self.identity.get(r['moderator_id'])} | {'активно' if r['active'] else 'снято'}")
                await message.answer("⚠️ ИСТОРИЯ ПРЕДУПРЕЖДЕНИЙ\n" + ("\n".join(warning_lines) if rows else "Записей нет.")); return
            if command == "unwarn":
                ok=await self.db.remove_warning(peer_id,target); await message.answer("✅ Предупреждение снято." if ok else "Активных предупреждений нет."); return
            if command == "mute":
                if not tail or not tail[0].isdigit() or int(tail[0])<1: await message.answer("Использование: /mute ID минуты [причина]"); return
                mins=min(int(tail[0]),10080); reason=" ".join(tail[1:]) or "Причина не указана"
                await self.db.set_mute(peer_id,target,user_id,mins,reason); await self.db.log_action(peer_id,user_id,"mute",target,reason)
                await message.answer(f"🔇 {await self.identity.get(target)} ограничен на {mins} мин. Новые сообщения будут удаляться, пока действует мут."); return
            if command == "unmute":
                ok=await self.db.remove_mute(peer_id,target); await message.answer("🔊 Мут снят." if ok else "У участника нет активного мута."); return
            if command == "ban":
                days=int(tail[0]) if tail and tail[0].isdigit() else 0
                if days < 0:
                    await message.answer("Количество дней не может быть отрицательным."); return
                days=min(days,3650)
                reason=" ".join(tail[1:] if tail and tail[0].isdigit() else tail) or "Причина не указана"
                await self.db.add_ban(peer_id,target,user_id,reason,days); await self.db.log_action(peer_id,user_id,"ban",target,reason)
                await self._kick(peer_id,target,message, f"⛔ {await self.identity.get(target)} заблокирован в PRIME Manager."); return
            if command == "unban":
                ok=await self.db.remove_ban(peer_id,target); await message.answer("✅ Блокировка снята." if ok else "Активная блокировка не найдена."); return
            if command == "kick":
                await self.db.log_action(peer_id,user_id,"kick",target," ".join(tail))
                await self._kick(peer_id,target,message,f"👢 {await self.identity.get(target)} исключён."); return
            if command == "setnick":
                nick=" ".join(tail).strip()
                if not nick: await message.answer("Использование: /setnick ID никнейм"); return
                await self.db.set_nickname(peer_id,target,nick[:50]); await message.answer(f"✅ Никнейм участника {target}: {nick[:50]}"); return
            if command == "rnick":
                await self.db.set_nickname(peer_id,target,""); await message.answer("✅ Никнейм удалён."); return

        if command == "nicklist":
            rows=await self.db.nickname_list(peer_id)
            nick_lines = []
            for r in rows: nick_lines.append(f"{r['nickname']} — {await self.identity.get(r['user_id'])}")
            await message.answer("📛 НИКНЕЙМЫ\n"+("\n".join(nick_lines) or "Никнеймов нет.")); return

        if command == "reports":
            if level(actor_role)<20: await self._deny(message); return
            rows=await self.db.report_list(peer_id)
            report_lines = []
            for r in rows: report_lines.append(f"№{r['id']:04d} | {r['status']} | {await self.identity.get(r['user_id'])} | {r['body'][:80]}")
            await message.answer("📨 ОБРАЩЕНИЯ\n"+("\n".join(report_lines) or "Обращений нет.")); return
        if command in ("take", "close"):
            if level(actor_role)<20: await self._deny(message); return
            if not args or not args[0].isdigit(): await message.answer(f"Использование: /{command} номер"); return
            report=await self.db.get_report(int(args[0]))
            if not report or report["peer_id"]!=peer_id: await message.answer("Обращение не найдено."); return
            await self.db.update_report(int(args[0]),user_id,"in_progress" if command=="take" else "closed")
            await message.answer(f"✅ Обращение №{int(args[0]):04d}: {'взято в работу' if command=='take' else 'закрыто'}."); return

        await message.answer("Неизвестная команда. Напиши /help.")

    async def _kick(self, peer_id, target, message, success_text):
        chat_id = peer_id - 2_000_000_000
        try:
            await self.bot.api.messages.remove_chat_user(chat_id=chat_id, user_id=target)
            await message.answer(success_text)
        except Exception as exc:
            await message.answer("Не удалось исключить участника. Проверь права сообщества в беседе.\nОтвет VK: " + str(exc)[:220])
