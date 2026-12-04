"""Installed optional console features and their lifecycle checks."""

from digital_life.adapters.storage.presentation import read_setting
from digital_life.errors import ApplicationError

SERVER = "builtin.server-management"
SKILLS = "builtin.skill-library"
ACCOUNTS = "builtin.channel-accounts"

CONSOLE_PLUGINS = {
    SERVER: ("服务器管理", "查看运行状态、控制角色进程并配置每轮模型调用上限。", "/console/server"),
    SKILLS: ("Skill 库", "管理 Markdown 技能及触发词，按对话需要提供指令。", "/console/skills"),
    ACCOUNTS: ("账号连接", "配置 Telegram、OneBot 并管理会话白名单。", "/console/accounts"),
}


def enabled(connection, character_id: str, plugin_id: str) -> bool:
    return read_setting(connection, character_id, plugin_id, default_enabled=True)["enabled"]


def require_enabled(connection, character_id: str, plugin_id: str) -> None:
    if not enabled(connection, character_id, plugin_id):
        raise ApplicationError(403, "console_plugin_disabled")
