"""
iSH-Coder 配置管理模块
管理模型配置、API 密钥、偏好设置等
"""

import json
import os
import sys
import tempfile
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional


def _get_config_dir() -> Path:
    """获取配置目录，处理 iSH 特殊环境"""
    home = Path.home()
    if not home.exists() or str(home) == "/":
        # iSH 中可能 home 目录异常，回退到当前目录
        home = Path(os.getcwd())
    return home / ".ish-coder"


CONFIG_DIR = _get_config_dir()
CONFIG_FILE = CONFIG_DIR / "config.json"
SESSIONS_DIR = CONFIG_DIR / "sessions"


@dataclass
class ModelConfig:
    """模型配置"""
    provider: str = "openai"
    model: str = "gpt-4o"
    api_key: str = ""
    api_base: str = "https://api.openai.com/v1"
    temperature: float = 0.7
    max_tokens: int = 4096
    top_p: float = 1.0
    system_prompt: str = "You are a helpful coding assistant. You can read and write files, run shell commands, and help with programming tasks. Be concise and direct."


@dataclass
class Preferences:
    """用户偏好"""
    theme: str = "dark"
    show_thinking: bool = False
    auto_approve_tools: bool = False
    max_history: int = 50
    editor: str = "vim"
    language: str = "zh"
    stream: bool = True


@dataclass
class Config:
    """总配置"""
    model: ModelConfig = field(default_factory=ModelConfig)
    preferences: Preferences = field(default_factory=Preferences)
    version: str = "1.1.0"


def ensure_config_dir():
    """确保配置目录存在"""
    global CONFIG_DIR, CONFIG_FILE, SESSIONS_DIR
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        # 如果 home 目录不可写，回退到当前目录
        fallback = Path(os.getcwd()) / ".ish-coder"
        CONFIG_DIR = fallback
        CONFIG_FILE = fallback / "config.json"
        SESSIONS_DIR = fallback / "sessions"
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> Config:
    """加载配置"""
    ensure_config_dir()
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            model_data = data.get("model", {})
            prefs_data = data.get("preferences", {})
            # 只传递 dataclass 中实际存在的字段
            model_fields = {f.name for f in ModelConfig.__dataclass_fields__.values()}
            prefs_fields = {f.name for f in Preferences.__dataclass_fields__.values()}
            model = ModelConfig(**{k: v for k, v in model_data.items() if k in model_fields})
            prefs = Preferences(**{k: v for k, v in prefs_data.items() if k in prefs_fields})
            return Config(model=model, preferences=prefs, version=data.get("version", "1.1.0"))
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            print(f"[!] 配置文件损坏，使用默认配置: {e}", file=sys.stderr)
        except OSError as e:
            print(f"[!] 无法读取配置文件: {e}", file=sys.stderr)
    return Config()


def save_config(config: Config):
    """保存配置（原子写入）"""
    ensure_config_dir()
    data = {
        "model": asdict(config.model),
        "preferences": asdict(config.preferences),
        "version": config.version,
    }
    json_str = json.dumps(data, indent=2, ensure_ascii=False)
    try:
        # 原子写入：先写临时文件，再 rename
        fd, tmp_path = tempfile.mkstemp(dir=str(CONFIG_DIR), suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json_str)
            os.replace(tmp_path, str(CONFIG_FILE))
        except Exception:
            os.unlink(tmp_path)
            raise
    except OSError as e:
        print(f"[!] 无法保存配置文件: {e}", file=sys.stderr)
        # 尝试直接写入
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                f.write(json_str)
        except OSError:
            pass


def update_model_config(**kwargs) -> Config:
    """更新模型配置"""
    config = load_config()
    for key, value in kwargs.items():
        if hasattr(config.model, key):
            setattr(config.model, key, value)
    save_config(config)
    return config


def update_preferences(**kwargs) -> Config:
    """更新偏好设置"""
    config = load_config()
    for key, value in kwargs.items():
        if hasattr(config.preferences, key):
            setattr(config.preferences, key, value)
    save_config(config)
    return config


# 预设模型配置
PRESET_MODELS = {
    "openai": {
        "gpt-4o": {"api_base": "https://api.openai.com/v1", "model": "gpt-4o"},
        "gpt-4o-mini": {"api_base": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
        "gpt-4-turbo": {"api_base": "https://api.openai.com/v1", "model": "gpt-4-turbo"},
        "o3-mini": {"api_base": "https://api.openai.com/v1", "model": "o3-mini"},
    },
    "anthropic": {
        "claude-sonnet-4": {"api_base": "https://api.anthropic.com/v1", "model": "claude-sonnet-4-20250514"},
        "claude-opus-4": {"api_base": "https://api.anthropic.com/v1", "model": "claude-opus-4-20250514"},
        "claude-haiku-3.5": {"api_base": "https://api.anthropic.com/v1", "model": "claude-3-5-haiku-20241022"},
    },
    "openrouter": {
        "claude-sonnet-4": {"api_base": "https://openrouter.ai/api/v1", "model": "anthropic/claude-sonnet-4"},
        "gpt-4o": {"api_base": "https://openrouter.ai/api/v1", "model": "openai/gpt-4o"},
        "gemini-2.5-pro": {"api_base": "https://openrouter.ai/api/v1", "model": "google/gemini-2.5-pro"},
        "deepseek-v3": {"api_base": "https://openrouter.ai/api/v1", "model": "deepseek/deepseek-chat"},
    },
    "deepseek": {
        "deepseek-v3": {"api_base": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
        "deepseek-r1": {"api_base": "https://api.deepseek.com/v1", "model": "deepseek-reasoner"},
    },
    "groq": {
        "llama-4": {"api_base": "https://api.groq.com/openai/v1", "model": "meta-llama/llama-4-scout-17b-16e-instruct"},
        "mixtral": {"api_base": "https://api.groq.com/openai/v1", "model": "mistralai/mixtral-8x7b-32768"},
    },
    "ollama": {
        "llama3": {"api_base": "http://localhost:11434/v1", "model": "llama3"},
        "codellama": {"api_base": "http://localhost:11434/v1", "model": "codellama"},
        "qwen2.5": {"api_base": "http://localhost:11434/v1", "model": "qwen2.5-coder"},
    },
    "siliconflow": {
        "deepseek-v3": {"api_base": "https://api.siliconflow.cn/v1", "model": "deepseek-ai/DeepSeek-V3"},
        "qwen2.5": {"api_base": "https://api.siliconflow.cn/v1", "model": "Qwen/Qwen2.5-Coder-7B-Instruct"},
    },
}