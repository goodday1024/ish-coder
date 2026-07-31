"""
会话管理 - 对话历史持久化
"""

import json
import time
import uuid
from pathlib import Path
from typing import Optional

from config import SESSIONS_DIR, Config


class SessionManager:
    """管理对话会话的保存和加载"""

    def __init__(self):
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _session_path(session_id: str) -> Path:
        return SESSIONS_DIR / f"{session_id}.json"

    def save(self, config: Config, name: Optional[str] = None) -> str:
        """保存当前会话（由外部传入消息列表）"""
        # 这是一个占位方法，实际保存由 cli.py 处理
        session_id = uuid.uuid4().hex[:12]
        data = {
            "id": session_id,
            "name": name or f"session-{session_id}",
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
            "messages": [],
            "config_snapshot": {
                "model": config.model.model,
                "provider": config.model.provider,
            },
        }
        path = self._session_path(session_id)
        with open(path, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return session_id

    def save_messages(self, session_id: str, messages: list, config: Config, name: Optional[str] = None):
        """保存消息到会话"""
        path = self._session_path(session_id)
        current = {}
        if path.exists():
            with open(path, "r") as f:
                current = json.load(f)

        current["messages"] = messages
        current["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        current["config_snapshot"] = {
            "model": config.model.model,
            "provider": config.model.provider,
        }
        if name:
            current["name"] = name

        with open(path, "w") as f:
            json.dump(current, f, indent=2, ensure_ascii=False)

    def load(self, session_id: str) -> Optional[dict]:
        """加载会话"""
        path = self._session_path(session_id)
        if not path.exists():
            return None
        with open(path, "r") as f:
            return json.load(f)

    def delete(self, session_id: str) -> bool:
        """删除会话"""
        path = self._session_path(session_id)
        if path.exists():
            path.unlink()
            return True
        return False


def list_sessions() -> list:
    """列出所有已保存的会话"""
    sessions = []
    for path in sorted(SESSIONS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            with open(path, "r") as f:
                data = json.load(f)
            sessions.append({
                "id": data.get("id", path.stem),
                "name": data.get("name", path.stem),
                "message_count": len(data.get("messages", [])),
                "created": data.get("created", ""),
                "updated": data.get("updated", ""),
            })
        except Exception:
            continue
    return sessions