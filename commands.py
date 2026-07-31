"""
命令系统 - 处理以 / 开头的内置指令
"""

from config import (
    load_config, save_config, update_model_config, update_preferences,
    PRESET_MODELS, Config,
)
from llm import LLMClient
from session import SessionManager, list_sessions


session_manager = SessionManager()


# ─── 命令注册表 ───────────────────────────────────────────────

COMMANDS = {}


def register(name: str, aliases: list = None, description: str = ""):
    """装饰器：注册命令"""
    def decorator(func):
        COMMANDS[name] = {"func": func, "description": description, "aliases": aliases or []}
        for alias in (aliases or []):
            COMMANDS[alias] = {"func": func, "description": f"(别名: {name})", "aliases": []}
        return func
    return decorator


def get_command(name: str):
    """获取命令"""
    return COMMANDS.get(name)


def get_all_commands() -> dict:
    """获取所有命令"""
    return {k: v for k, v in COMMANDS.items() if k == v["aliases"] or not v["aliases"]}


# ─── 命令实现 ──────────────────────────────────────────────────

@register("model", description="查看或切换模型配置")
def cmd_model(args: str, config: Config) -> str:
    if not args.strip():
        m = config.model
        return (
            f"[bold]当前模型配置:[/bold]\n"
            f"  提供商: {m.provider}\n"
            f"  模型:   {m.model}\n"
            f"  端点:   {m.api_base}\n"
            f"  温度:   {m.temperature}\n"
            f"  最大 Tokens: {m.max_tokens}\n\n"
            f"[bold]用法:[/bold]\n"
            f"  /model list                          查看预设\n"
            f"  /model <provider> <name>            使用预设模型\n"
            f"  /model set <model_name>             自定义模型名\n"
            f"  /model custom <name> <api_base>     自定义模型+端点\n"
        )

    parts = args.strip().split()
    if parts[0] == "list":
        lines = ["[bold]可用的预设模型:[/bold]\n"]
        for provider, models in PRESET_MODELS.items():
            lines.append(f"  [cyan]{provider}[/cyan]:")
            for name, cfg in models.items():
                lines.append(f"    - {name}  ({cfg['model']})")
        lines.append("\n[dim]也可以使用 /model set <模型名> 自定义任意模型[/dim]")
        return "\n".join(lines)

    if parts[0] == "set" and len(parts) >= 2:
        # /model set <model_name>  — 自定义模型名
        model_name = " ".join(parts[1:])
        config = update_model_config(model=model_name)
        return f"[green]模型已设置为: {model_name}[/green]\n端点: {config.model.api_base}"

    if parts[0] == "custom" and len(parts) >= 3:
        # /model custom <model_name> <api_base>
        model_name = parts[1]
        api_base = " ".join(parts[2:])
        config = update_model_config(model=model_name, api_base=api_base)
        return f"[green]自定义模型: {model_name}[/green]\n端点: {config.model.api_base}"

    if len(parts) == 2:
        # /model <provider> <model_name> (预设快捷方式)
        provider, model_name = parts
        if provider in PRESET_MODELS and model_name in PRESET_MODELS[provider]:
            preset = PRESET_MODELS[provider][model_name]
            config = update_model_config(
                provider=provider,
                model=preset["model"],
                api_base=preset["api_base"],
            )
            return f"[green]已切换至 {provider}/{model_name}[/green]"
        else:
            return f"[red]未找到预设: {provider}/{model_name}[/red]\n使用 /model list 查看可用预设，或 /model set <名称> 自定义"

    return "[red]用法: /model | /model list | /model set <名称> | /model <provider> <name>[/red]"


@register("provider", description="设置模型提供商名称")
def cmd_provider(args: str, config: Config) -> str:
    if not args.strip():
        return f"当前提供商: {config.model.provider}\n使用 /provider <名称> 设置"

    update_model_config(provider=args.strip())
    return f"[green]提供商已设置为: {args.strip()}[/green]"


@register("api-key", description="设置 API 密钥")
def cmd_api_key(args: str, config: Config) -> str:
    if not args.strip():
        masked = config.model.api_key[:8] + "..." if len(config.model.api_key) > 8 else "(未设置)"
        return f"当前 API 密钥: {masked}\n使用 /api-key <key> 设置"

    update_model_config(api_key=args.strip())
    return "[green]API 密钥已更新[/green]"


@register("api-base", description="设置 API 端点")
def cmd_api_base(args: str, config: Config) -> str:
    if not args.strip():
        return f"当前 API 端点: {config.model.api_base}"

    update_model_config(api_base=args.strip())
    return f"[green]API 端点已更新为: {args.strip()}[/green]"


@register("temperature", aliases=["temp"], description="设置模型温度 (0.0-2.0)")
def cmd_temperature(args: str, config: Config) -> str:
    if not args.strip():
        return f"当前温度: {config.model.temperature}"

    try:
        val = float(args.strip())
        if 0.0 <= val <= 2.0:
            update_model_config(temperature=val)
            return f"[green]温度已设置为 {val}[/green]"
        return "[red]温度必须在 0.0 到 2.0 之间[/red]"
    except ValueError:
        return "[red]请输入有效数字[/red]"


@register("max-tokens", description="设置最大输出 Token 数")
def cmd_max_tokens(args: str, config: Config) -> str:
    if not args.strip():
        return f"当前最大 Tokens: {config.model.max_tokens}"

    try:
        val = int(args.strip())
        if val > 0:
            update_model_config(max_tokens=val)
            return f"[green]最大 Tokens 已设置为 {val}[/green]"
        return "[red]必须大于 0[/red]"
    except ValueError:
        return "[red]请输入有效整数[/red]"


@register("system-prompt", description="设置系统提示词")
def cmd_system_prompt(args: str, config: Config) -> str:
    if not args.strip():
        return f"当前系统提示词:\n{config.model.system_prompt[:500]}..."

    update_model_config(system_prompt=args.strip())
    return "[green]系统提示词已更新[/green]"


@register("preferences", aliases=["prefs"], description="查看或修改偏好设置")
def cmd_preferences(args: str, config: Config) -> str:
    p = config.preferences
    if not args.strip():
        return (
            f"[bold]当前偏好设置:[/bold]\n"
            f"  主题:           {p.theme}\n"
            f"  显示思考过程:   {p.show_thinking}\n"
            f"  自动批准工具:   {p.auto_approve_tools}\n"
            f"  最大历史:       {p.max_history}\n"
            f"  编辑器:         {p.editor}\n"
            f"  语言:           {p.language}\n"
            f"  流式输出:       {p.stream}\n\n"
            f"修改: /preferences <key> <value>"
        )

    parts = args.strip().split(maxsplit=1)
    if len(parts) == 2:
        key, value = parts
        valid_keys = {
            "theme": str, "show_thinking": lambda v: v.lower() in ("true", "1", "yes"),
            "auto_approve_tools": lambda v: v.lower() in ("true", "1", "yes"),
            "max_history": int, "editor": str, "language": str,
            "stream": lambda v: v.lower() in ("true", "1", "yes"),
        }
        if key in valid_keys:
            try:
                converter = valid_keys[key]
                converted = converter(value)
                update_preferences(**{key: converted})
                return f"[green]{key} 已更新为 {converted}[/green]"
            except (ValueError, TypeError):
                return f"[red]无效的值: {value}[/red]"
        else:
            return f"[red]未知的偏好键: {key}[/red]\n可用: {', '.join(valid_keys.keys())}"
    return "[red]用法: /preferences | /preferences <key> <value>[/red]"


@register("config", description="显示完整配置")
def cmd_config(args: str, config: Config) -> str:
    import json
    from dataclasses import asdict
    data = {
        "model": asdict(config.model),
        "preferences": asdict(config.preferences),
        "version": config.version,
    }
    # 隐藏 API 密钥
    if data["model"]["api_key"]:
        data["model"]["api_key"] = data["model"]["api_key"][:8] + "..." + data["model"]["api_key"][-4:]
    return json.dumps(data, indent=2, ensure_ascii=False)


@register("test", description="测试 API 连接")
def cmd_test(args: str, config: Config) -> str:
    client = LLMClient(config)
    ok, msg = client.test_connection()
    if ok:
        return f"[green]✓ {msg}[/green]"
    return f"[red]✗ {msg}[/red]"


@register("save", description="保存当前对话")
def cmd_save(args: str, config: Config) -> str:
    name = args.strip() or None
    session_id = session_manager.save(config, name)
    return f"[green]对话已保存: {session_id}[/green]"


@register("load", description="加载历史对话")
def cmd_load(args: str, config: Config) -> str:
    if not args.strip():
        sessions = list_sessions()
        if not sessions:
            return "没有已保存的对话"
        lines = ["[bold]已保存的对话:[/bold]"]
        for s in sessions:
            lines.append(f"  {s['id']} - {s['name']} ({s['message_count']} 条消息, {s['created']})")
        return "\n".join(lines)

    session_id = args.strip()
    session = session_manager.load(session_id)
    if session:
        return f"[green]已加载对话: {session_id}[/green]\n消息数: {len(session.get('messages', []))}"
    return f"[red]未找到对话: {session_id}[/red]"


@register("clear", description="清除当前对话历史")
def cmd_clear(args: str, config: Config) -> str:
    return "__CLEAR__"


@register("help", description="显示帮助信息")
def cmd_help(args: str, config: Config) -> str:
    lines = [
        "[bold]iSH-Coder 命令帮助[/bold]\n",
        "[bold]模型配置:[/bold]",
        "  /model              查看当前模型",
        "  /model list         查看预设模型",
        "  /model set <名称>   自定义模型名",
        "  /model custom <名> <url>  自定义模型+端点",
        "  /model <provider> <name>  使用预设",
        "  /provider <名称>    设置提供商",
        "  /api-key <key>      设置 API 密钥",
        "  /api-base <url>     设置 API 端点",
        "  /temperature <值>   设置温度 (0.0-2.0)",
        "  /max-tokens <值>    设置最大输出 Token",
        "  /system-prompt      设置系统提示词",
        "  /test               测试 API 连接",
        "",
        "[bold]偏好设置:[/bold]",
        "  /preferences        查看/修改偏好",
        "  /config             查看完整配置",
        "",
        "[bold]对话管理:[/bold]",
        "  /save [name]        保存对话",
        "  /load [id]          加载历史对话",
        "  /clear              清除当前对话",
        "",
        "[bold]其他:[/bold]",
        "  /help               显示此帮助",
        "  /exit | /quit       退出程序",
        "",
        "[bold]提示:[/bold]",
        "  直接输入文本即可与 AI 对话",
        "  AI 可以读写文件、执行命令、搜索代码",
    ]
    return "\n".join(lines)


@register("exit", aliases=["quit"], description="退出程序")
def cmd_exit(args: str, config: Config) -> str:
    return "__EXIT__"