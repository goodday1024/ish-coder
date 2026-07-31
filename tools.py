"""
工具系统 - 文件操作、Shell 命令执行
"""

import os
import subprocess
import json
from pathlib import Path
from typing import Optional


WORKSPACE_DIR = Path.cwd()
MAX_FILE_SIZE = 100 * 1024  # 100KB
MAX_OUTPUT_LINES = 200


def read_file(filepath: str, offset: int = 0, limit: int = 100) -> dict:
    """读取文件内容"""
    path = Path(filepath)
    if not path.is_absolute():
        path = WORKSPACE_DIR / path

    try:
        if not path.exists():
            return {"success": False, "error": f"文件不存在: {path}"}
        if path.is_dir():
            return {"success": False, "error": f"路径是目录: {path}"}
        if path.stat().st_size > MAX_FILE_SIZE:
            return {"success": False, "error": f"文件过大 ({path.stat().st_size} bytes > {MAX_FILE_SIZE} max)"}

        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()

        total = len(lines)
        selected = lines[offset:offset + limit]
        return {
            "success": True,
            "filepath": str(path),
            "total_lines": total,
            "offset": offset,
            "lines": selected,
            "content": "".join(selected),
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def write_file(filepath: str, content: str) -> dict:
    """写入文件"""
    path = Path(filepath)
    if not path.is_absolute():
        path = WORKSPACE_DIR / path

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return {"success": True, "filepath": str(path), "size": len(content)}
    except Exception as e:
        return {"success": False, "error": str(e)}


def list_dir(dirpath: str = ".") -> dict:
    """列出目录内容"""
    path = Path(dirpath)
    if not path.is_absolute():
        path = WORKSPACE_DIR / path

    try:
        if not path.exists():
            return {"success": False, "error": f"目录不存在: {path}"}
        if not path.is_dir():
            return {"success": False, "error": f"不是目录: {path}"}

        entries = []
        for entry in sorted(path.iterdir()):
            try:
                stat = entry.stat()
                entry_type = "dir" if entry.is_dir() else "file"
                # 隐藏文件和目录
                if entry.name.startswith(".") and entry.name not in (".gitignore",):
                    continue
                entries.append({
                    "name": entry.name,
                    "type": entry_type,
                    "size": stat.st_size if entry_type == "file" else 0,
                })
            except OSError:
                continue

        return {"success": True, "dirpath": str(path), "entries": entries, "count": len(entries)}
    except Exception as e:
        return {"success": False, "error": str(e)}


def run_shell(command: str, cwd: Optional[str] = None, timeout: int = 60) -> dict:
    """执行 Shell 命令"""
    work_dir = cwd or str(WORKSPACE_DIR)

    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=work_dir,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "PAGER": "cat", "TERM": "dumb"},
        )

        stdout = result.stdout
        stderr = result.stderr

        # 截断过长输出
        stdout_lines = stdout.split("\n")
        stderr_lines = stderr.split("\n")
        if len(stdout_lines) > MAX_OUTPUT_LINES:
            stdout = "\n".join(stdout_lines[:MAX_OUTPUT_LINES]) + f"\n... (截断，共 {len(stdout_lines)} 行)"
        if len(stderr_lines) > MAX_OUTPUT_LINES:
            stderr = "\n".join(stderr_lines[:MAX_OUTPUT_LINES]) + f"\n... (截断，共 {len(stderr_lines)} 行)"

        return {
            "success": result.returncode == 0,
            "exit_code": result.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "cwd": work_dir,
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": f"命令超时 ({timeout}s)"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def search_files(pattern: str, dirpath: str = ".") -> dict:
    """搜索文件内容 (grep)"""
    path = Path(dirpath)
    if not path.is_absolute():
        path = WORKSPACE_DIR / path

    try:
        result = subprocess.run(
            f'grep -rn --include="*.py" --include="*.js" --include="*.ts" --include="*.go" --include="*.rs" '
            f'--include="*.c" --include="*.cpp" --include="*.h" --include="*.java" --include="*.sh" '
            f'--include="*.json" --include="*.yaml" --include="*.yml" --include="*.toml" --include="*.md" '
            f'--include="*.html" --include="*.css" --include="*.sql" '
            f'-e "{pattern}" "{path}"',
            shell=True,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(path),
            env={**os.environ, "PAGER": "cat"},
        )

        lines = result.stdout.strip().split("\n") if result.stdout.strip() else []
        if len(lines) > MAX_OUTPUT_LINES:
            lines = lines[:MAX_OUTPUT_LINES] + [f"... (截断，共 {len(lines)} 行)"]

        return {
            "success": True,
            "pattern": pattern,
            "results": lines,
            "count": len(lines) if not any("截断" in l for l in lines) else len(lines) - 1,
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "搜索超时"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# 工具定义 (OpenAI function calling 格式)
TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取文件内容。可以指定起始行和行数限制。",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string", "description": "文件路径（相对或绝对）"},
                    "offset": {"type": "integer", "description": "起始行号（从 0 开始）", "default": 0},
                    "limit": {"type": "integer", "description": "读取行数", "default": 100},
                },
                "required": ["filepath"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "写入文件内容。会覆盖已有文件。",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string", "description": "文件路径"},
                    "content": {"type": "string", "description": "要写入的内容"},
                },
                "required": ["filepath", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "列出目录中的文件和子目录",
            "parameters": {
                "type": "object",
                "properties": {
                    "dirpath": {"type": "string", "description": "目录路径", "default": "."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "执行 Shell 命令（在 iSH Alpine Linux 环境中）",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的命令"},
                    "timeout": {"type": "integer", "description": "超时秒数", "default": 60},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "在代码文件中搜索匹配的文本（grep）",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "搜索模式"},
                    "dirpath": {"type": "string", "description": "搜索目录", "default": "."},
                },
                "required": ["pattern"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "read_file": read_file,
    "write_file": write_file,
    "list_dir": list_dir,
    "run_shell": run_shell,
    "search_files": search_files,
}


def execute_tool(tool_name: str, arguments: dict) -> dict:
    """执行工具调用"""
    func = TOOL_FUNCTIONS.get(tool_name)
    if not func:
        return {"success": False, "error": f"未知工具: {tool_name}"}
    try:
        return func(**arguments)
    except TypeError as e:
        return {"success": False, "error": f"参数错误: {e}"}