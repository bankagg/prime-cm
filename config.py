import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

# Основной владелец PRIME Manager. Значение из .env дополняет, а не заменяет этот список.
BUILTIN_OWNER_IDS = {1121818404}


def _csv_ints(value: str) -> set[int]:
    result = set()
    for item in value.split(","):
        item = item.strip()
        if item:
            try:
                result.add(int(item))
            except ValueError:
                raise ValueError(f"Некорректный ID в OWNER_IDS: {item}")
    return result


@dataclass(frozen=True)
class Settings:
    vk_token: str = os.getenv("VK_TOKEN", "").strip()
    command_prefix: str = os.getenv("COMMAND_PREFIX", "/")
    owner_ids: set[int] = None
    database_path: str = os.getenv("DATABASE_PATH", "data/prime_manager.sqlite3")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    flood_limit: int = int(os.getenv("FLOOD_LIMIT", "5"))
    flood_window: float = float(os.getenv("FLOOD_WINDOW", "6"))


settings = Settings(owner_ids=BUILTIN_OWNER_IDS | _csv_ints(os.getenv("OWNER_IDS", "")))

if len(settings.command_prefix) != 1:
    raise ValueError("COMMAND_PREFIX должен состоять из одного символа.")
