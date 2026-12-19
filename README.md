# PRIME Manager GRAND 2.0 — GLOBAL PATCH-FIX

VK community management bot built with Python, VKBottle 4.x and SQLite. GRAND 2.0 keeps the existing text-command interface and adds a real inline control panel based on VK `message_event` callbacks.

## 2.0.1 callback fix

- Each callback now receives an explicit `show_snackbar` acknowledgement before command execution.
- Fallbacks and diagnostic logging identify VK API acknowledgement failures.
- Payload parsing supports dict and JSON-string payloads.

## What's new in 2.0

- `/start` and `/menu` open a multi-section inline control panel.
- Inline sections: conversation, moderation, roles, support and PRIME Control.
- Every ordinary bot response sent through the message handlers receives persistent inline navigation; the user can continue with text commands at any time.
- Callback buttons are routed through the same `GrandHandler` and `CommandHandler` as text commands. There is no separate permission bypass for buttons.
- Callback payloads are versioned and allow-listed; unknown commands and malformed payloads are rejected.
- Callback events are acknowledged immediately, before slower database/API work.
- Duplicate callback event IDs are ignored using a bounded in-memory deduplicator.
- Staff ticket notifications have direct **Take** and **Close** buttons; the `/tickets` list has per-ticket action buttons.
- Support, VIP and staff notifications include relevant inline navigation.
- All previous text commands and prefixes `/`, `!`, `+`, `-` remain supported.

## Inline navigation

- `/menu` — main panel.
- **Беседа** — `/stats`, `/chatinfo`, `/rules`, `/chatstaff`, `/roles`, `/modlog`.
- **Модерация** — shortcuts for WARN, mute, kick, ban, warning history and ban list. Buttons for commands requiring arguments show the command format; complete the action with a normal text command.
- **Роли** — `/roles`, `/chatstaff`, `/crole`, `/roleadd`, `/roledel`, `/role`.
- **Поддержка** — `/report`, `/getreport`, `/tickets`, `/focus`, `/vhelp`, `/vrep`.
- **PRIME Control** — global statistics, staff list, settings and Founder tools. Existing permission checks still apply.

## Preserved systems

- Protected Founder («Основатель»): VK ID `1121818404`.
- Global staff roles: `admin`, `moderator`, `agent`; the Founder remains protected and is not duplicated in the public staff list.
- VIP: `/vhelp`, `/vc текст`, `/vrep текст`; VIP reports carry the red/highest priority.
- Timed report restrictions: `/banrep ID|@username 1 минута|1 час|1 день` and `/unbanrep`.
- Per-chat role directory and owner-only role-list editing: `/roles`, `/roleadd`, `/roledel`, `/crole`.
- `/crole ID|@username priority` assigns a role from the current chat's configured role list. The Founder can assign a local role to himself in any chat; the protected global Founder identity remains intact.
- `/chatstaff` lists the conversation owner and locally assigned chat moderators/admins.
- Moderation: WARN history, mute, kick, ban, audit log and automatic removal after five active warnings. Founder/staff exclusions and warning history are preserved.
- Support tickets, ordinary-message ticket conversations, ticket focus/transfer/close/reopen, VIP support priority and global statistics.
- SQLite migrations are additive; existing data is not intentionally dropped.

## Windows update

1. Stop the old process with `Ctrl+C`.
2. Back up the entire project folder, especially `.env` and `data\prime_manager.sqlite3`.
3. Extract the archive over `C:\Users\HP\Desktop\PRIME_Manager`, replacing program files. Do **not** overwrite `.env` or delete `data`.
4. In PowerShell:

```powershell
cd C:\Users\HP\Desktop\PRIME_Manager
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m compileall -q .
python -m unittest discover -s tests -v
python main.py
```

The SQLite initializer performs additive migrations. Keep the existing database and real VK token in `.env`; never share the token.

## VK community configuration

- Enable community messages.
- Enable Long Poll API and the `message_event` (button press) event for the community.
- Ensure the bot token has access to messages and the community has the moderation permissions needed in each target conversation.
- Add the community to the test conversation and grant the necessary administrator permissions.

If a keyboard is visible but pressing it does nothing, check that `message_event` updates are enabled for the community and that the bot is receiving Long Poll updates. The callback handler is registered in `main.py` with VKBottle's raw `MESSAGE_EVENT` listener.

## Verification boundaries

The project is syntax-checked and the local unit suite covers database workflows, permissions, moderation, ticket state transitions, keyboard payloads, callback routing, callback deduplication and text-command compatibility. This environment cannot connect to the user's VK community. Real button delivery, VK API moderation permissions, and live message-event delivery must still be verified in the actual community.


### Автоприветствие новых участников (2.0.2)
Команда `/setwelcome текст` задаёт приветствие. Поддерживаются `{mention}` / `{user}`, `{name}`, `{id}`. Если упоминание не указано, бот добавит его автоматически. В Long Poll API включите событие «Входящее сообщение» (MESSAGE_NEW).


### Персональные inline-кнопки и активность бесед (2.0.3)
- `/inline` переключает кнопки только для текущего пользователя; состояние сохраняется в SQLite.
- Выключение кнопок не отключает текстовые команды и не меняет настройки других участников.
- `/static` показывает ссылки на активные беседы и определяет самую активную по числу сообщений.
