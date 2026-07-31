"""
iSH-Coder 配置管理模块
管理模型配置、API 密钥、偏好设置等
"""

import json
import os
import sys
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional


# ─── 配置路径 ──────────────────────────────────────────────────

def _find_config_dir() -> Path:
    """找到可写的配置目录"""
    candidates = []

    # 1. 优先 HOME
    home = os.environ.get("HOME", "")
    if home:
        candidates.append(Path(home) / ".ish-coder")

    # 2. 当前目录
    candidates.append(Path(os.getcwd()) / ".ish-coder")

    # 3. /tmp 回退
    candidates.append(Path("/tmp") / ".ish-coder")

    for d in candidates:
        try:
            d.mkdir(parents=True, exist_ok=True)
            # 测试是否可写
            test_file = d / ".write_test"
            test_file.write_text("ok")
            test_file.unlink()
            return d
        except Exception:
            continue

    # 最后的回退
    return Path(os.getcwd()) / ".ish-coder"


def get_config_dir() -> Path:
    return _config_dir


def get_config_file() -> Path:
    return _config_dir / "config.json"


def get_sessions_dir() -> Path:
    return _config_dir / "sessions"


# 模块加载时确定目录
_config_dir = _find_config_dir()
_config_dir.mkdir(parents=True, exist_ok=True)
(get_sessions_dir()).mkdir(parents=True, exist_ok=True)


# ─── 数据类 ────────────────────────────────────────────────────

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


# ─── 加载 / 保存 ──────────────────────────────────────────────

def load_config() -> Config:
    """加载配置"""
    config_file = get_config_file()

    if not config_file.exists():
        return Config()

    try:
        text = config_file.read_text(encoding="utf-8")
        if not text.strip():
            return Config()

        data = json.loads(text)
        model_data = data.get("model", {})
        prefs_data = data.get("preferences", {})

        model_fields = {f.name for f in ModelConfig.__dataclass_fields__.values()}
        prefs_fields = {f.name for f in Preferences.__dataclass_fields__.values()}

        model = ModelConfig(**{k: v for k, v in model_data.items() if k in model_fields})
        prefs = Preferences(**{k: v for k, v in prefs_data.items() if k in prefs_fields})
        return Config(model=model, preferences=prefs, version=data.get("version", "1.1.0"))

    except json.JSONDecodeError as e:
        print(f"[!] 配置文件 JSON 损坏: {e}", file=sys.stderr)
        # 备份损坏的文件
        try:
            config_file.rename(config_file.with_suffix(".json.bak"))
        except Exception:
            pass
        return Config()
    except (TypeError, KeyError) as e:
        print(f"[!] 配置文件字段错误: {e}", file=sys.stderr)
        return Config()
    except OSError as e:
        print(f"[!] 无法读取配置文件 ({config_file}): {e}", file=sys.stderr)
        return Config()


def save_config(config: Config):
    """保存配置"""
    config_file = get_config_file()
    data = {
        "model": asdict(config.model),
        "preferences": asdict(config.preferences),
        "version": config.version,
    }
    json_str = json.dumps(data, indent=2, ensure_ascii=False)

    try:
        config_file.write_text(json_str, encoding="utf-8")
    except OSError as e:
        print(f"[!] 无法保存配置 ({config_file}): {e}", file=sys.stderr)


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


# ─── 诊断 ──────────────────────────────────────────────────────

def diagnose():
    """打印诊断信息"""
    print(f"配置目录: {_config_dir}")
    print(f"配置文件: {get_config_file()}")
    print(f"会话目录: {get_sessions_dir()}")
    print(f"HOME: {os.environ.get('HOME', '(未设置)')}")
    print(f"PWD:  {os.getcwd()}")
    print(f"配置目录存在: {_config_dir.exists()}")
    print(f"配置目录可写: {os.access(str(_config_dir), os.W_OK)}")

    config = load_config()
    print(f"当前模型: {config.model.provider}/{config.model.model}")
    print(f"API Key:  {'已设置' if config.model.api_key else '未设置'}")
    print(f"API Base: {config.model.api_base}")


# ─── 预设模型配置 ──────────────────────────────────────────────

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