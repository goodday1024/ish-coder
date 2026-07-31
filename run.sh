#!/bin/sh
# iSH-Coder 启动脚本
# 在 iSH 中运行: chmod +x run.sh && ./run.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "╔══════════════════════════════════════════╗"
echo "║        ◆ iSH-Coder v1.0.0              ║"
echo "║   iPadOS iSH AI Coding Agent          ║"
echo "╚══════════════════════════════════════════╝"
echo ""

# 检查 Python3
if ! command -v python3 >/dev/null 2>&1; then
    echo "[!] 需要 Python 3，请先在 iSH 中安装:"
    echo "    apk add python3 py3-pip"
    exit 1
fi

PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
echo "[✓] Python $PYTHON_VERSION"

# 国内 pip 镜像源
PIP_MIRROR="https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple"
PIP_MIRROR_FALLBACK="https://mirrors.aliyun.com/pypi/simple"

# 安装依赖
echo "[*] 检查依赖..."
if [ ! -f ".deps_installed" ]; then
    echo "[*] 安装依赖 (首次运行，使用清华镜像源)..."
    pip3 install -r requirements.txt \
        -i "$PIP_MIRROR" \
        --trusted-host mirrors.tuna.tsinghua.edu.cn \
        --break-system-packages 2>/dev/null || \
    pip3 install -r requirements.txt \
        -i "$PIP_MIRROR_FALLBACK" \
        --trusted-host mirrors.aliyun.com \
        --break-system-packages 2>/dev/null || \
    pip3 install -r requirements.txt \
        -i "$PIP_MIRROR" \
        --trusted-host mirrors.tuna.tsinghua.edu.cn \
        --user 2>/dev/null || \
    pip3 install -r requirements.txt \
        -i "$PIP_MIRROR" \
        --trusted-host mirrors.tuna.tsinghua.edu.cn
    touch .deps_installed
    echo "[✓] 依赖安装完成"
else
    echo "[✓] 依赖已就绪"
fi

# 显示系统信息
echo ""
echo "  系统信息:"
echo "  ├─ 架构: $(uname -m)"
echo "  ├─ 系统: $(uname -s)"
echo "  ├─ CPU 核心: $(nproc 2>/dev/null || echo '未知')"
echo "  └─ 内存: $(free -h 2>/dev/null | awk '/Mem:/{print $2}' || echo '未知')"
echo ""

# 启动
exec python3 main.py "$@"