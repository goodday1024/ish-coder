#!/usr/bin/env python3
"""
iSH-Coder - 运行在 iPadOS iSH 上的 AI 编程助手
复刻 Claude Code / Codex CLI 体验
"""

import sys
import os

# 确保项目根目录在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def run_diagnose():
    """诊断模式"""
    print("=== iSH-Coder 诊断 ===\n")
    print(f"Python: {sys.version}")
    print(f"平台:   {sys.platform}")
    print(f"路径:   {os.path.dirname(os.path.abspath(__file__))}")
    print()

    from config import diagnose
    diagnose()

    print("\n--- 依赖检查 ---")
    deps = ["rich", "prompt_toolkit", "pygments"]
    for dep in deps:
        try:
            __import__(dep)
            print(f"  ✓ {dep}")
        except ImportError:
            print(f"  ✗ {dep} (未安装)")

    print("\n--- 网络检查 ---")
    from config import load_config
    config = load_config()
    if config.model.api_key:
        from llm import LLMClient
        client = LLMClient(config)
        ok, msg = client.test_connection()
        print(f"  API 连接: {'✓' if ok else '✗'} {msg}")
    else:
        print("  跳过 (未设置 API Key)")

    print("\n诊断完成。如果没有错误，运行 ./run.sh 启动。")


if __name__ == "__main__":
    if "--check" in sys.argv or "--diagnose" in sys.argv:
        run_diagnose()
    else:
        from cli import main
        main()