"""
CLI 界面模块 - 基于 Rich + prompt_toolkit 的终端交互界面
复刻 Claude Code 风格：流式输出、Token 用量统计、智能卡片
"""

import json
import os
import re
import sys
import time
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
from rich.rule import Rule
from rich.tree import Tree

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.styles import Style
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.shortcuts import clear as pt_clear

from config import load_config, save_config, update_model_config, Config, get_config_dir, get_sessions_dir
from llm import LLMClient
from tools import TOOL_DEFINITIONS, execute_tool
from commands import COMMANDS
from session import SessionManager, list_sessions


console = Console()
session_manager = SessionManager()

# ─── 样式 ──────────────────────────────────────────────────────

CLI_STYLE = Style.from_dict({
    "prompt": "#00d4aa bold",
    "input": "#ffffff",
    "thinking": "#888888 italic",
    "tool": "#ffaa00",
    "error": "#ff4444",
    "success": "#00d4aa",
    "info": "#4488ff",
    "separator": "#444444",
    "user": "#4488ff bold",
    "assistant": "#00d4aa bold",
    "header": "#ffaa00 bold",
    "token": "#666666",
    "dim": "#666666",
})

# ─── 工具图标映射 ──────────────────────────────────────────────

TOOL_ICONS = {
    "read_file": "📖",
    "write_file": "✏️",
    "list_dir": "📁",
    "run_shell": "⚡",
    "search_files": "🔍",
}

TOOL_LABELS = {
    "read_file": "Read",
    "write_file": "Write",
    "list_dir": "List",
    "run_shell": "Bash",
    "search_files": "Grep",
}


# ─── 命令补全器 ────────────────────────────────────────────────

class CommandCompleter(Completer):
    """提供 / 命令的自动补全"""

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if text.startswith("/"):
            for cmd_name, cmd_info in sorted(COMMANDS.items()):
                if cmd_name.startswith(text[1:]):
                    yield Completion(
                        cmd_name,
                        start_position=-len(text) + 1,
                        display=cmd_name,
                        display_meta=cmd_info.get("description", ""),
                    )


# ─── Token 格式化 ──────────────────────────────────────────────

def format_tokens(count: int) -> str:
    """格式化 token 数量"""
    if count >= 1000:
        return f"{count/1000:.1f}k"
    return str(count)


def format_cost(input_tokens: int, output_tokens: int, model: str) -> str:
    """估算费用（基于常见模型定价）"""
    # 粗略定价（每百万 token）
    pricing = {
        "gpt-4o": (2.50, 10.00),
        "gpt-4o-mini": (0.15, 0.60),
        "gpt-4-turbo": (10.00, 30.00),
        "claude-sonnet-4": (3.00, 15.00),
        "claude-opus-4": (15.00, 75.00),
        "deepseek-chat": (0.14, 0.28),
        "deepseek-reasoner": (0.55, 2.19),
    }
    price_in, price_out = pricing.get(model, (0, 0))
    cost = (input_tokens / 1_000_000) * price_in + (output_tokens / 1_000_000) * price_out
    if cost < 0.01:
        return "<$0.01"
    return f"${cost:.2f}"


# ─── 主界面类 ──────────────────────────────────────────────────

class CoderCLI:
    """iSH-Coder 主界面"""

    def __init__(self):
        self.config = load_config()
        self.llm = LLMClient(self.config)
        self.history: list = []
        self.current_session_id: Optional[str] = None
        self.running = True
        self.total_input_tokens = 0
        self.total_output_tokens = 0

        prompt_history_file = get_config_dir() / ".input_history"
        prompt_history_file.parent.mkdir(parents=True, exist_ok=True)
        prompt_history_file.touch(exist_ok=True)

        self.pt_session = PromptSession(
            history=FileHistory(str(prompt_history_file)),
            auto_suggest=AutoSuggestFromHistory(),
            completer=CommandCompleter(),
            style=CLI_STYLE,
            key_bindings=self._create_key_bindings(),
        )

    def _create_key_bindings(self) -> KeyBindings:
        kb = KeyBindings()

        @kb.add("c-c")
        def _(event):
            console.print("\n[dim]按 Ctrl+D 或输入 /exit 退出[/dim]")

        @kb.add("c-d")
        def _(event):
            event.app.exit(result="__EXIT__")

        @kb.add("escape", "enter")
        def _(event):
            event.app.current_buffer.insert_text("\n")

        return kb

    # ─── 启动 / 关闭 ────────────────────────────────────────────

    def start(self):
        self._show_welcome()
        while self.running:
            try:
                user_input = self._get_input()
                if user_input is None:
                    break
                user_input = user_input.strip()
                if not user_input:
                    continue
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
                self._handle_chat(user_input)
            except KeyboardInterrupt:
                console.print("\n[yellow]按 Ctrl+C 再次中断，或输入 /exit 退出[/yellow]")
            except EOFError:
                self.running = False
                break
        self._shutdown()

    def _shutdown(self):
        if self.history and self.current_session_id:
            session_manager.save_messages(self.current_session_id, self.history, self.config)
        save_config(self.config)
        console.print("\n[dim]再见![/dim]")

    # ─── 欢迎界面 ──────────────────────────────────────────────

    def _show_welcome(self):
        m = self.config.model
        console.clear()
        logo = Text()
        logo.append("◆ iSH-Coder", style="bold #00d4aa")
        logo.append("  v1.1.0\n", style="dim")
        logo.append(f"模型: {m.provider}/{m.model}", style="dim")
        if m.api_key:
            logo.append(f"  |  API: {m.api_base}", style="dim")
        logo.append("\n\n输入消息或 /help 查看命令", style="italic")
        panel = Panel(logo, title="iSH-Coder", border_style="bright_cyan", box=box.ROUNDED, padding=(1, 2))
        console.print(panel)
        console.print()

    # ─── 输入处理 ──────────────────────────────────────────────

    def _get_input(self) -> Optional[str]:
        cwd = os.getcwd()
        home = str(Path.home())
        if cwd.startswith(home):
            cwd = "~" + cwd[len(home):]
        if len(cwd) > 40:
            cwd = "..." + cwd[-37:]
        prompt_html = HTML(f'<prompt>{cwd}</prompt> <assistant>❯</assistant> ')
        try:
            return self.pt_session.prompt(prompt_html)
        except (EOFError, KeyboardInterrupt):
            return None

    # ─── 命令处理 ──────────────────────────────────────────────

    def _handle_command(self, raw: str) -> Optional[str]:
        parts = raw.split(maxsplit=1)
        cmd_name = parts[0][1:]
        args = parts[1] if len(parts) > 1 else ""
        cmd = COMMANDS.get(cmd_name)
        if not cmd:
            return f"[red]未知命令: /{cmd_name}[/red]\n输入 /help 查看可用命令"

        result = cmd["func"](args, self.config)

        # 配置修改类命令执行后重新加载
        CONFIG_CMDS = {"model", "api-key", "api-base", "temperature", "temp",
                       "max-tokens", "system-prompt", "preferences", "prefs", "provider"}
        if cmd_name in CONFIG_CMDS:
            self.config = load_config()
            self.llm = LLMClient(self.config)

        if cmd_name in ("clear",):
            self.history = []
            return "__CLEAR__"
        if cmd_name in ("exit", "quit"):
            return "__EXIT__"
        if cmd_name == "save":
            self.current_session_id = result.split(": ")[-1].strip() if ": " in result else result
            session_manager.save_messages(self.current_session_id, self.history, self.config, name=args.strip() or None)
            return result
        if cmd_name == "load":
            session_id = args.strip()
            if session_id:
                session = session_manager.load(session_id)
                if session:
                    self.history = session.get("messages", [])
                    self.current_session_id = session_id
                    snap = session.get("config_snapshot", {})
                    if snap.get("model"):
                        update_model_config(model=snap["model"])
                    if snap.get("provider"):
                        update_model_config(provider=snap["provider"])
                    self.config = load_config()
                    self.llm = LLMClient(self.config)
            return result
        return result

    # ═══════════════════════════════════════════════════════════════
    #  对话处理（核心）
    # ═══════════════════════════════════════════════════════════════

    def _handle_chat(self, user_input: str):
        """处理普通对话"""
        console.print()
        self._show_user_message(user_input)
        self.history.append({"role": "user", "content": user_input})

        full_response = ""
        tool_calls_buffer: list = []
        usage_info: dict = {}

        try:
            # 流式获取回复
            chunks = self.llm.chat_stream(user_input, self.history[:-1], tools=TOOL_DEFINITIONS)
            content_started = False

            for chunk in chunks:
                # 收集 token 用量（usage 可能在单独的 chunk 中，choices 为空）
                if "usage" in chunk:
                    usage_info = chunk["usage"]

                choices = chunk.get("choices", [])
                if not choices:
                    continue
                delta = choices[0].get("delta", {})

                # 文本内容
                if "content" in delta and delta["content"]:
                    if not content_started:
                        console.print(" " * 30, end="\r")
                        console.print()
                        content_started = True
                    content = delta["content"]
                    full_response += content
                    console.print(content, end="", style="white", highlight=False)

                # 工具调用
                if "tool_calls" in delta:
                    for tc in delta["tool_calls"]:
                        idx = tc.get("index", 0)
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

            # 显示 token 用量
            if usage_info:
                self._show_token_usage(usage_info)

            # 处理工具调用
            if tool_calls_buffer:
                self._execute_tools_claude_style(tool_calls_buffer, full_response)

            if full_response:
                self.history.append({"role": "assistant", "content": full_response})
            console.print()

        except Exception as e:
            console.print(f"\n[red]错误: {e}[/red]")
            console.print()

    # ═══════════════════════════════════════════════════════════════
    #  用户消息卡片
    # ═══════════════════════════════════════════════════════════════

    def _show_user_message(self, text: str):
        """显示用户消息"""
        msg = Panel(
            Text(text, style="bold white"),
            title="You",
            title_align="left",
            border_style="#4488ff",
            box=box.ROUNDED,
            padding=(0, 1),
        )
        console.print(msg)

    # ═══════════════════════════════════════════════════════════════
    #  Token 用量显示（Claude Code 风格）
    # ═══════════════════════════════════════════════════════════════

    def _show_token_usage(self, usage: dict):
        """显示 token 用量统计"""
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        total = usage.get("total_tokens", input_tokens + output_tokens)

        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens

        model = self.config.model.model
        cost = format_cost(input_tokens, output_tokens, model)

        parts = []
        if input_tokens:
            parts.append(f"Input: {format_tokens(input_tokens)}")
        if output_tokens:
            parts.append(f"Output: {format_tokens(output_tokens)}")
        if total:
            parts.append(f"Total: {format_tokens(total)}")
        if cost != "$0.00":
            parts.append(cost)

        line = "  " + "  ·  ".join(parts) + "  "
        console.print(Rule(line, style="dim", align="left", characters="─"))

    # ═══════════════════════════════════════════════════════════════
    #  工具调用智能卡片（Claude Code 风格）
    # ═══════════════════════════════════════════════════════════════

    def _execute_tools_claude_style(self, tool_calls: list, assistant_content: str):
        """以 Claude Code 风格的卡片展示工具调用和结果"""

        # 确认
        if not self.config.preferences.auto_approve_tools:
            if not self._confirm_tools(tool_calls):
                return

        tool_results = []
        for i, tc in enumerate(tool_calls):
            if not tc["name"]:
                continue
            try:
                args = json.loads(tc["arguments"]) if tc["arguments"] else {}
            except json.JSONDecodeError:
                args = {}

            # ── 显示工具调用卡片 ──
            self._show_tool_call_card(tc["name"], args)
            console.print()

            # ── 执行工具 ──
            start_time = time.time()
            result = execute_tool(tc["name"], args)
            elapsed = (time.time() - start_time) * 1000

            # ── 显示结果卡片 ──
            self._show_tool_result_card(tc["name"], args, result, elapsed)

            tool_results.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(result, ensure_ascii=False),
            })

        if not tool_results:
            return

        # ── 继续对话：发送工具结果给 LLM ──
        continuation_msgs = []
        if assistant_content:
            continuation_msgs.append({
                "role": "assistant",
                "content": assistant_content,
                "tool_calls": [{
                    "id": tc["id"], "type": "function",
                    "function": {"name": tc["name"], "arguments": tc["arguments"]},
                } for tc in tool_calls if tc["name"]],
            })
        continuation_msgs.extend(tool_results)

        full_response = ""
        usage_info = {}
        content_started = False

        try:
            for chunk in self.llm.chat_stream("", self.history + continuation_msgs, tools=TOOL_DEFINITIONS):
                if "usage" in chunk:
                    usage_info = chunk["usage"]
                choices = chunk.get("choices", [])
                if not choices:
                    continue
                delta = choices[0].get("delta", {})
                if "content" in delta and delta["content"]:
                    if not content_started:
                        console.print()
                        content_started = True
                    content = delta["content"]
                    full_response += content
                    console.print(content, end="", style="white", highlight=False)

            if content_started:
                console.print()
            if usage_info:
                self._show_token_usage(usage_info)
            if full_response:
                self.history.append({"role": "assistant", "content": full_response})
                self.history.extend(continuation_msgs)

        except Exception as e:
            console.print(f"\n[red]错误: {e}[/red]")

    def _confirm_tools(self, tool_calls: list) -> bool:
        """确认工具调用"""
        for tc in tool_calls:
            if not tc["name"]:
                continue
            icon = TOOL_ICONS.get(tc["name"], "🔧")
            label = TOOL_LABELS.get(tc["name"], tc["name"])
            console.print(f"\n[yellow]{icon} {label}[/yellow]")
            try:
                args = json.loads(tc["arguments"]) if tc["arguments"] else {}
                for k, v in args.items():
                    val = str(v)
                    if len(val) > 80:
                        val = val[:77] + "..."
                    console.print(f"  [dim]{k}:[/dim] {val}")
            except json.JSONDecodeError:
                pass
            console.print("[yellow]执行? [Y/n][/yellow] ", end="")
            try:
                confirm = input().strip().lower()
            except (EOFError, KeyboardInterrupt):
                confirm = "n"
            if confirm and confirm not in ("y", "yes"):
                console.print("[dim]已取消[/dim]")
                return False
        return True

    # ─── 工具调用卡片 ───────────────────────────────────────────

    def _show_tool_call_card(self, tool_name: str, args: dict):
        """显示工具调用卡片"""
        icon = TOOL_ICONS.get(tool_name, "🔧")
        label = TOOL_LABELS.get(tool_name, tool_name)

        # 构建参数摘要
        arg_lines = []
        for k, v in args.items():
            val = str(v)
            if len(val) > 100:
                val = val[:97] + "..."
            arg_lines.append(f"  [dim]{k}:[/dim] {val}")

        content = Text()
        content.append(f"{icon}  ", style="bold")
        content.append(f"{label}", style="bold #ffaa00")
        if arg_lines:
            content.append("\n")
            for line in arg_lines:
                content.append(line + "\n")

        panel = Panel(
            content,
            border_style="#ffaa00",
            box=box.ROUNDED,
            padding=(0, 1),
        )
        console.print(panel)

    # ─── 工具结果卡片 ───────────────────────────────────────────

    def _show_tool_result_card(self, tool_name: str, args: dict, result: dict, elapsed_ms: float):
        """根据工具类型显示不同风格的结果卡片"""
        success = result.get("success", False)

        if tool_name == "read_file":
            self._show_read_result(result, success, elapsed_ms)
        elif tool_name == "write_file":
            self._show_write_result(result, success, elapsed_ms)
        elif tool_name == "list_dir":
            self._show_list_result(result, success, elapsed_ms)
        elif tool_name == "run_shell":
            self._show_shell_result(result, success, elapsed_ms)
        elif tool_name == "search_files":
            self._show_search_result(result, success, elapsed_ms)
        else:
            self._show_generic_result(result, success, elapsed_ms)

    def _result_header(self, success: bool, elapsed_ms: float) -> Text:
        """构建结果卡片头部"""
        status = "[green]✓[/green]" if success else "[red]✗[/red]"
        header = Text()
        header.append(f"{status}  ", style="bold")
        if elapsed_ms > 1000:
            header.append(f"({elapsed_ms/1000:.1f}s)", style="dim")
        else:
            header.append(f"({elapsed_ms:.0f}ms)", style="dim")
        return header

    def _show_read_result(self, result: dict, success: bool, elapsed_ms: float):
        """文件读取结果卡片"""
        if not success:
            console.print(f"[red]✗ {result.get('error', '')}[/red]")
            return

        filepath = result.get("filepath", "")
        total = result.get("total_lines", 0)
        content = result.get("content", "")

        header = self._result_header(success, elapsed_ms)
        header.append(f"  Read [cyan]{filepath}[/cyan]")
        header.append(f"  ([dim]{total} lines[/dim])")

        panel_content = Text()
        panel_content.append(header)
        panel_content.append("\n")

        if content:
            # 截断过长内容
            preview = content
            if len(preview) > 2000:
                preview = preview[:1997] + "..."
            # 尝试语法高亮
            lang = self._guess_lang(filepath)
            if lang:
                panel_content.append(Syntax(preview.strip(), lang, theme="monokai", line_numbers=False, background_color="default"))
            else:
                panel_content.append(Text(preview.strip(), style="dim"))

        panel = Panel(panel_content, border_style="#4488ff", box=box.ROUNDED, padding=(0, 1))
        console.print(panel)

    def _show_write_result(self, result: dict, success: bool, elapsed_ms: float):
        """文件写入结果卡片"""
        if not success:
            console.print(f"[red]✗ {result.get('error', '')}[/red]")
            return

        filepath = result.get("filepath", "")
        size = result.get("size", 0)

        content = Text()
        content.append(self._result_header(success, elapsed_ms))
        content.append(f"  Wrote [cyan]{filepath}[/cyan]")
        content.append(f"  ([dim]{self._format_size(size)}[/dim])")

        panel = Panel(content, border_style="#00d4aa", box=box.ROUNDED, padding=(0, 1))
        console.print(panel)

    def _show_list_result(self, result: dict, success: bool, elapsed_ms: float):
        """目录列表结果卡片"""
        if not success:
            console.print(f"[red]✗ {result.get('error', '')}[/red]")
            return

        dirpath = result.get("dirpath", "")
        entries = result.get("entries", [])
        count = result.get("count", 0)

        content = Text()
        content.append(self._result_header(success, elapsed_ms))
        content.append(f"  Listed [cyan]{dirpath}[/cyan]")
        content.append(f"  ([dim]{count} entries[/dim])\n")

        # 分类显示
        dirs = [e for e in entries if e["type"] == "dir"]
        files = [e for e in entries if e["type"] == "file"]

        if dirs:
            content.append("\n[bold]Directories:[/bold]\n")
            for d in dirs[:20]:
                content.append(f"  📁 [cyan]{d['name']}[/cyan]/\n")
            if len(dirs) > 20:
                content.append(f"  [dim]...and {len(dirs) - 20} more[/dim]\n")

        if files:
            content.append("\n[bold]Files:[/bold]\n")
            for f in files[:20]:
                content.append(f"  📄 {f['name']}  [dim]({self._format_size(f['size'])})[/dim]\n")
            if len(files) > 20:
                content.append(f"  [dim]...and {len(files) - 20} more[/dim]\n")

        panel = Panel(content, border_style="#4488ff", box=box.ROUNDED, padding=(0, 1))
        console.print(panel)

    def _show_shell_result(self, result: dict, success: bool, elapsed_ms: float):
        """Shell 命令结果卡片"""
        exit_code = result.get("exit_code", -1)
        stdout = result.get("stdout", "")
        stderr = result.get("stderr", "")
        error = result.get("error", "")

        content = Text()
        if error:
            content.append(f"[red]✗ {error}[/red]")
        else:
            status_icon = "[green]✓[/green]" if exit_code == 0 else f"[red]✗ exit:{exit_code}[/red]"
            content.append(f"{status_icon}  ")
            content.append(f"({elapsed_ms:.0f}ms)", style="dim")

        if stdout:
            content.append("\n")
            preview = stdout[:1500]
            if len(stdout) > 1500:
                preview = preview[:1497] + "..."
            content.append(Text(preview.strip(), style="white"))

        if stderr:
            content.append("\n")
            content.append(Text(stderr[:500].strip(), style="yellow"))

        border = "#00d4aa" if exit_code == 0 else "#ff4444"
        panel = Panel(content, border_style=border, box=box.ROUNDED, padding=(0, 1))
        console.print(panel)

    def _show_search_result(self, result: dict, success: bool, elapsed_ms: float):
        """搜索结果卡片"""
        if not success:
            console.print(f"[red]✗ {result.get('error', '')}[/red]")
            return

        pattern = result.get("pattern", "")
        results = result.get("results", [])
        count = result.get("count", 0)

        content = Text()
        content.append(self._result_header(success, elapsed_ms))
        content.append(f"  Grep for [yellow]\"{pattern}\"[/yellow]")
        content.append(f"  ([dim]{count} matches[/dim])\n")

        for r in results[:30]:
            # 解析 grep 输出: file:line:content
            if ":" in r:
                parts = r.split(":", 2)
                if len(parts) == 3:
                    content.append(f"  [cyan]{parts[0]}[/cyan]:[dim]{parts[1]}[/dim]: {parts[2][:100]}\n")
                else:
                    content.append(f"  [dim]{r[:120]}[/dim]\n")
            else:
                content.append(f"  [dim]{r[:120]}[/dim]\n")

        if len(results) > 30:
            content.append(f"\n  [dim]...and {len(results) - 30} more results[/dim]")

        panel = Panel(content, border_style="#4488ff", box=box.ROUNDED, padding=(0, 1))
        console.print(panel)

    def _show_generic_result(self, result: dict, success: bool, elapsed_ms: float):
        """通用结果卡片"""
        if success:
            console.print(f"[green]✓[/green] ({elapsed_ms:.0f}ms) [dim]{json.dumps(result, ensure_ascii=False)[:200]}[/dim]")
        else:
            console.print(f"[red]✗ {result.get('error', '')}[/red]")

    # ─── 辅助方法 ───────────────────────────────────────────────

    @staticmethod
    def _format_size(size: int) -> str:
        if size >= 1024 * 1024:
            return f"{size/(1024*1024):.1f}MB"
        if size >= 1024:
            return f"{size/1024:.1f}KB"
        return f"{size}B"

    @staticmethod
    def _guess_lang(filepath: str) -> Optional[str]:
        ext = Path(filepath).suffix.lower()
        mapping = {
            ".py": "python", ".js": "javascript", ".ts": "typescript",
            ".go": "go", ".rs": "rust", ".c": "c", ".cpp": "cpp",
            ".h": "c", ".java": "java", ".sh": "bash", ".json": "json",
            ".yaml": "yaml", ".yml": "yaml", ".toml": "toml",
            ".html": "html", ".css": "css", ".sql": "sql",
            ".md": "markdown", ".xml": "xml", ".rb": "ruby",
            ".php": "php", ".swift": "swift", ".kt": "kotlin",
        }
        return mapping.get(ext)


# ─── 入口 ──────────────────────────────────────────────────────

def main():
    try:
        cli = CoderCLI()
        cli.start()
    except Exception as e:
        console.print(f"\n[red]致命错误: {e}[/red]")
        sys.exit(1)


if __name__ == "__main__":
    main()