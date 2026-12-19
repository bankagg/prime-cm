def _value(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def extract_joined_member(event):
    """Return (peer_id, user_id) for VK chat-invite system events only."""
    obj = _value(event, "object", event)
    msg = _value(obj, "message", obj)
    action = _value(msg, "action")
    action_type = _value(action, "type", "")
    if action_type not in {"chat_invite_user", "chat_invite_user_by_link"}:
        return None
    peer_id = _value(msg, "peer_id")
    member_id = _value(action, "member_id")
    if not peer_id or not member_id:
        return None
    try:
        peer_id, member_id = int(peer_id), int(member_id)
    except (TypeError, ValueError):
        return None
    if peer_id < 2_000_000_000 or member_id <= 0:
        return None
    return peer_id, member_id


def render_welcome(template, user_id, first_name=""):
    name = first_name.strip() or "новый участник"
    mention = f"[id{int(user_id)}|{name}]"
    template = (template or "").strip() or "Добро пожаловать в беседу!"
    for key, value in {
        "{mention}": mention, "{user}": mention,
        "{id}": str(int(user_id)), "{name}": name,
    }.items():
        template = template.replace(key, value)
    if mention not in template:
        template = f"{template} {mention}"
    return template[:4000]
