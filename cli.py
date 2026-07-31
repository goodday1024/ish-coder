"""
CLI 界面模块 - 基于 Rich + prompt_toolkit 的终端交互界面
复刻 Claude Code / Codex CLI 风格
"""

import json
import os
import re
import sys
import threading
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.syntax import Syntax
from rich.text import Text
from rich.live import Live
from rich.table import Table
from rich.layout import Layout
from rich.spinner import Spinner
from rich.columns import Columns
from rich import box

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.styles import Style
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.lexers import PygmentsLexer
from prompt_toolkit.shortcuts import clear as pt_clear

from config import load_config, save_config, update_model_config, Config, CONFIG_DIR
from llm import LLMClient
from tools import TOOL_DEFINITIONS, execute_tool
from commands import COMMANDS, cmd_clear, cmd_exit
from session import SessionManager, list_sessions


console = Console()
session_manager = SessionManager()

# ─── 样式 ──────────────────────────────────────────────────────

CLI_STYLE = Style.from_dict({
    "prompt": "#00ff87 bold",
    "input": "#ffffff",
    "thinking": "#888888 italic",
    "tool": "#ffaa00",
    "error": "#ff4444",
    "success": "#00ff87",
    "info": "#4488ff",
    "separator": "#444444",
    "user": "#4488ff bold",
    "assistant": "#00ff87 bold",
    "header": "#ffaa00 bold",
})


# ─── 命令补全器 ────────────────────────────────────────────────

class CommandCompleter(Completer):
    """提供 / 命令的自动补全"""

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if text.startswith("/"):
            for cmd_name, cmd_info in sorted(COMMANDS.items()):
                if cmd_name.startswith(text[1:]) and cmd_name == list(COMMANDS.keys())[
                    list(COMMANDS.keys()).index(cmd_name)
                ]:
                    # 简化处理：只补全主命令名
                    pass
                if cmd_name.startswith(text[1:]):
                    yield Completion(
                        cmd_name,
                        start_position=-len(text) + 1,
                        display=cmd_name,
                        display_meta=cmd_info.get("description", ""),
                    )


# ─── 渲染辅助 ──────────────────────────────────────────────────

def render_markdown(text: str) -> str:
    """渲染 Markdown 文本为 Rich 可渲染的格式"""
    return Markdown(text, code_theme="monokai", inline_code_theme="monokai")


def render_code_block(code: str, language: str = "") -> str:
    """渲染代码块"""
    lang = language or guess_language(code)
    return Syntax(code, lang or "text", theme="monokai", line_numbers=True)


def guess_language(code: str) -> Optional[str]:
    """尝试猜测代码语言"""
    first_line = code.strip().split("\n")[0].lower() if code.strip() else ""
    if "python" in first_line or "import " in code[:20] or "def " in code[:50]:
        return "python"
    if "function" in first_line or "const " in code[:50] or "let " in code[:50]:
        return "javascript"
    if "package " in code[:50] or "import (" in code[:100]:
        return "go"
    if "use std::" in code[:50] or "fn " in code[:50]:
        return "rust"
    if "#include" in code[:50]:
        return "cpp"
    if "<html" in code[:50].lower():
        return "html"
    return None


# ─── 主界面类 ──────────────────────────────────────────────────

class CoderCLI:
    """iSH-Coder 主界面"""

    def __init__(self):
        self.config = load_config()
        self.llm = LLMClient(self.config)
        self.history: list = []          # 对话历史 [{role, content}]
        self.current_session_id: Optional[str] = None
        self.running = True
        self.tool_confirmations: dict = {}  # 待确认的工具调用

        # 初始化 prompt_toolkit session
        prompt_history_file = CONFIG_DIR / ".input_history"
        prompt_history_file.parent.mkdir(parents=True, exist_ok=True)
        prompt_history_file.touch(exist_ok=True)

        self.pt_session = PromptSession(
            history=FileHistory(str(prompt_history_file)),
            auto_suggest=AutoSuggestFromHistory(),
            completer=CommandCompleter(),
            style=CLI_STYLE,
            lexer=None,
            key_bindings=self._create_key_bindings(),
        )

    def _create_key_bindings(self) -> KeyBindings:
        kb = KeyBindings()

        @kb.add("c-c")
        def _(event):
            """Ctrl+C 中断"""
            console.print("\n[dim]按 Ctrl+D 或输入 /exit 退出[/dim]")

        @kb.add("c-d")
        def _(event):
            """Ctrl+D 退出"""
            event.app.exit(result="__EXIT__")

        @kb.add("escape", "enter")
        def _(event):
            """Alt+Enter 插入换行"""
            event.app.current_buffer.insert_text("\n")

        return kb

    # ─── 启动 ──────────────────────────────────────────────────

    def start(self):
        """启动 CLI"""
        self._show_welcome()

        while self.running:
            try:
                user_input = self._get_input()
                if user_input is None:
                    break

                user_input = user_input.strip()
                if not user_input:
                    continue

                # 处理 / 命令
                if user_input.startswith("/"):
                    result = self._handle_command(user_input)
                    if result == "__EXIT__":
                        self.running = False
                    elif result == "__CLEAR__":
                        self.history = []
                        console.print("[green]对话历史已清除[/green]")
                    elif result:
                        console.print(result)
                    continue

                # 普通对话
                self._handle_chat(user_input)

            except KeyboardInterrupt:
                console.print("\n[yellow]按 Ctrl+C 再次中断，或输入 /exit 退出[/yellow]")
            except EOFError:
                self.running = False
                break

        self._shutdown()

    def _shutdown(self):
        """关闭时保存"""
        if self.history and self.current_session_id:
            session_manager.save_messages(
                self.current_session_id, self.history, self.config
            )
        save_config(self.config)
        console.print("\n[dim]再见![/dim]")

    # ─── 欢迎界面 ──────────────────────────────────────────────

    def _show_welcome(self):
        """显示欢迎界面"""
        m = self.config.model
        console.clear()

        # 用 Panel 包裹的 Logo
        logo = Text()
        logo.append("◆ iSH-Coder", style="bold #00ff87")
        logo.append(f"  v1.0.0\n", style="dim")
        logo.append(f"模型: {m.provider}/{m.model}", style="dim")
        if m.api_key:
            logo.append(f"  |  API: {m.api_base}", style="dim")
        logo.append(f"\n\n输入消息或 /help 查看命令", style="italic")

        panel = Panel(
            logo,
            title="iSH-Coder",
            border_style="bright_cyan",
            box=box.ROUNDED,
            padding=(1, 2),
        )
        console.print(panel)
        console.print()

    # ─── 输入处理 ──────────────────────────────────────────────

    def _get_input(self) -> Optional[str]:
        """获取用户输入"""
        cwd = os.getcwd()
        home = str(Path.home())
        if cwd.startswith(home):
            cwd = "~" + cwd[len(home):]
        if len(cwd) > 40:
            cwd = "..." + cwd[-37:]

        prompt_html = HTML(f'<prompt>{cwd}</prompt> <assistant>❯</assistant> ')

        try:
            result = self.pt_session.prompt(prompt_html)
            return result
        except (EOFError, KeyboardInterrupt):
            return None

    # ─── 命令处理 ──────────────────────────────────────────────

    def _handle_command(self, raw: str) -> Optional[str]:
        """处理 / 命令"""
        parts = raw.split(maxsplit=1)
        cmd_name = parts[0][1:]  # 去掉 /
        args = parts[1] if len(parts) > 1 else ""

        cmd = COMMANDS.get(cmd_name)
        if not cmd:
            return f"[red]未知命令: /{cmd_name}[/red]\n输入 /help 查看可用命令"

        result = cmd["func"](args, self.config)

        # 处理特殊命令
        if cmd_name in ("clear",):
            self.history = []
            return "__CLEAR__"

        if cmd_name in ("exit", "quit"):
            return "__EXIT__"

        if cmd_name == "save":
            # 立即保存当前历史
            self.current_session_id = result.split(": ")[-1].strip() if ": " in result else result
            session_manager.save_messages(
                self.current_session_id, self.history, self.config,
                name=args.strip() or None
            )
            return result

        if cmd_name == "load":
            session_id = args.strip()
            if session_id:
                session = session_manager.load(session_id)
                if session:
                    self.history = session.get("messages", [])
                    self.current_session_id = session_id
                    # 恢复配置
                    snap = session.get("config_snapshot", {})
                    if snap.get("model"):
                        update_model_config(model=snap["model"])
                    if snap.get("provider"):
                        update_model_config(provider=snap["provider"])
                    self.config = load_config()
                    self.llm = LLMClient(self.config)
            return result

        return result

    # ─── 对话处理 ──────────────────────────────────────────────

    def _handle_chat(self, user_input: str):
        """处理普通对话"""
        # 显示用户输入
        console.print()
        user_text = Panel(
            Text(user_input, style="bold"),
            title="You",
            title_align="left",
            border_style="blue",
            box=box.ROUNDED,
            padding=(0, 1),
        )
        console.print(user_text)

        # 添加用户消息
        self.history.append({"role": "user", "content": user_input})

        # 流式获取回复
        full_response = ""
        tool_calls_buffer: list = []
        current_tool_call: dict = {"id": "", "name": "", "arguments": ""}

        try:
            console.print()
            console.print("[dim]⏳ 思考中...[/dim]", end="\r")

            chunks = self.llm.chat_stream(
                user_input, self.history[:-1],
                tools=TOOL_DEFINITIONS
            )

            content_started = False

            for chunk in chunks:
                delta = chunk.get("choices", [{}])[0].get("delta", {})

                # 处理文本内容
                if "content" in delta and delta["content"]:
                    if not content_started:
                        console.print(" " * 30, end="\r")  # 清除"思考中"
                        console.print()
                        content_started = True
                    content = delta["content"]
                    full_response += content
                    # 实时打印
                    console.print(content, end="", style="white", highlight=False)

                # 处理工具调用
                if "tool_calls" in delta:
                    for tc in delta["tool_calls"]:
                        idx = tc.get("index", 0)
                        # 确保 buffer 足够
                        while len(tool_calls_buffer) <= idx:
                            tool_calls_buffer.append({"id": "", "name": "", "arguments": ""})

                        if "id" in tc and tc["id"]:
                            tool_calls_buffer[idx]["id"] = tc["id"]
                        if "function" in tc:
                            if "name" in tc["function"]:
                                tool_calls_buffer[idx]["name"] = tc["function"]["name"]
                            if "arguments" in tc["function"]:
                                tool_calls_buffer[idx]["arguments"] += tc["function"]["arguments"]

            if content_started:
                console.print()

            # 处理工具调用
            if tool_calls_buffer:
                self._execute_tools(tool_calls_buffer, full_response)

            # 保存助手消息
            if full_response:
                self.history.append({"role": "assistant", "content": full_response})
            console.print()

        except Exception as e:
            console.print(f"\n[red]错误: {e}[/red]")
            console.print()

    def _execute_tools(self, tool_calls: list, assistant_content: str):
        """执行工具调用并继续对话"""
        # 检查是否需要确认
        if not self.config.preferences.auto_approve_tools:
            for tc in tool_calls:
                if tc["name"]:
                    console.print()
                    console.print(
                        f"[yellow]⚡ 工具调用: {tc['name']}[/yellow]",
                        highlight=False,
                    )
                    try:
                        args = json.loads(tc["arguments"]) if tc["arguments"] else {}
                        args_preview = json.dumps(args, ensure_ascii=False, indent=2)
                        if len(args_preview) > 300:
                            args_preview = args_preview[:300] + "..."
                        console.print(f"[dim]{args_preview}[/dim]")
                    except json.JSONDecodeError:
                        console.print(f"[dim]{tc['arguments'][:200]}[/dim]")

                    console.print("[yellow]执行? [Y/n][/yellow] ", end="")
                    try:
                        confirm = input().strip().lower()
                    except (EOFError, KeyboardInterrupt):
                        confirm = "n"
                    if confirm and confirm != "y" and confirm != "yes":
                        console.print("[dim]已取消[/dim]")
                        return

        # 执行工具
        tool_results = []
        for tc in tool_calls:
            if not tc["name"]:
                continue
            try:
                args = json.loads(tc["arguments"]) if tc["arguments"] else {}
            except json.JSONDecodeError:
                args = {}

            console.print(f"[dim]执行: {tc['name']}...[/dim]", end="\r")
            result = execute_tool(tc["name"], args)
            console.print(" " * 30, end="\r")

            # 显示结果摘要
            if result.get("success"):
                if tc["name"] == "read_file":
                    console.print(f"[dim]读取 {result.get('total_lines', 0)} 行[/dim]")
                elif tc["name"] == "write_file":
                    console.print(f"[dim]写入 {result.get('filepath', '')}[/dim]")
                elif tc["name"] == "run_shell":
                    output = result.get("stdout", "")[:100]
                    if output:
                        console.print(f"[dim]{output}[/dim]")
                elif tc["name"] == "list_dir":
                    console.print(f"[dim]{result.get('count', 0)} 个条目[/dim]")
                elif tc["name"] == "search_files":
                    console.print(f"[dim]找到 {result.get('count', 0)} 个匹配[/dim]")
            else:
                console.print(f"[red]{result.get('error', '失败')[:100]}[/red]")

            tool_results.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(result, ensure_ascii=False),
            })

        if not tool_results:
            return

        # 继续对话：将工具结果发送给 LLM
        console.print()
        console.print("[dim]⏳ 处理结果中...[/dim]", end="\r")

        # 构建继续对话的消息
        continuation_msgs = []
        if assistant_content:
            continuation_msgs.append({
                "role": "assistant",
                "content": assistant_content,
                "tool_calls": [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": tc["arguments"],
                        },
                    }
                    for tc in tool_calls if tc["name"]
                ],
            })
        continuation_msgs.extend(tool_results)

        full_response = ""
        content_started = False

        try:
            for chunk in self.llm.chat_stream(
                "", self.history + continuation_msgs,
                tools=TOOL_DEFINITIONS
            ):
                delta = chunk.get("choices", [{}])[0].get("delta", {})

                if "content" in delta and delta["content"]:
                    if not content_started:
                        console.print(" " * 30, end="\r")
                        console.print()
                        content_started = True
                    content = delta["content"]
                    full_response += content
                    console.print(content, end="", style="white", highlight=False)

            if content_started:
                console.print()

            if full_response:
                self.history.append({"role": "assistant", "content": full_response})
                # 添加工具调用和结果到历史
                self.history.extend(continuation_msgs)

        except Exception as e:
            console.print(f"\n[red]错误: {e}[/red]")


# ─── 入口 ──────────────────────────────────────────────────────

def main():
    """主入口"""
    try:
        cli = CoderCLI()
        cli.start()
    except Exception as e:
        console.print(f"\n[red]致命错误: {e}[/red]")
        sys.exit(1)


if __name__ == "__main__":
    main()