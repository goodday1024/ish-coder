"""
iSH-Coder 配置管理模块
管理模型配置、API 密钥、偏好设置等
"""

import json
import os
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional


CONFIG_DIR = Path.home() / ".ish-coder"
CONFIG_FILE = CONFIG_DIR / "config.json"
SESSIONS_DIR = CONFIG_DIR / "sessions"


@dataclass
class ModelConfig:
    """模型配置"""
    provider: str = "openai"           # openai / anthropic / openrouter / custom
    model: str = "gpt-4o"              # 模型名称
    api_key: str = ""                  # API 密钥
    api_base: str = "https://api.openai.com/v1"  # API 端点
    temperature: float = 0.7
    max_tokens: int = 4096
    top_p: float = 1.0
    system_prompt: str = "You are a helpful coding assistant. You can read and write files, run shell commands, and help with programming tasks. Be concise and direct."


@dataclass
class Preferences:
    """用户偏好"""
    theme: str = "dark"                # 终端主题
    show_thinking: bool = False        # 是否显示思考过程
    auto_approve_tools: bool = False   # 自动批准工具调用
    max_history: int = 50              # 最大对话历史
    editor: str = "vim"                # 默认编辑器
    language: str = "zh"               # 界面语言
    stream: bool = True                # 是否流式输出


@dataclass
class Config:
    """总配置"""
    model: ModelConfig = field(default_factory=ModelConfig)
    preferences: Preferences = field(default_factory=Preferences)
    version: str = "1.0.0"


def ensure_config_dir():
    """确保配置目录存在"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> Config:
    """加载配置"""
    ensure_config_dir()
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r") as f:
                data = json.load(f)
            model = ModelConfig(**data.get("model", {}))
            prefs = Preferences(**data.get("preferences", {}))
            return Config(model=model, preferences=prefs, version=data.get("version", "1.0.0"))
        except Exception:
            pass
    return Config()


def save_config(config: Config):
    """保存配置"""
    ensure_config_dir()
    data = {
        "model": asdict(config.model),
        "preferences": asdict(config.preferences),
        "version": config.version,
    }
    with open(CONFIG_FILE, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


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