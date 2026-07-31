#!/usr/bin/env python3
"""
iSH-Coder - 运行在 iPadOS iSH 上的 AI 编程助手
复刻 Claude Code / Codex CLI 体验
"""

import sys
import os

# 确保项目根目录在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cli import main

if __name__ == "__main__":
    main()