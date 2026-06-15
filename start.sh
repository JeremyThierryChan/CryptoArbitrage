#!/bin/bash
set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

echo "=== CryptoArbitrage 启动脚本 ==="

# NAS 历史数据目录检测
NAS_PATH="/Volumes/Projects/行情历史数据"
if [ -d "$NAS_PATH" ]; then
  echo "✅ NAS 已挂载 → 历史数据目录: $NAS_PATH"
  export HISTORICAL_DATA_DIR="$NAS_PATH"
else
  FALLBACK_DIR="$HOME/cryptoarbitrage-data/historical"
  mkdir -p "$FALLBACK_DIR"
  echo "⚠️  NAS 未挂载 → 使用本地目录: $FALLBACK_DIR"
  export HISTORICAL_DATA_DIR="$FALLBACK_DIR"
fi

# 检查 .env
if [ ! -f .env ]; then
  echo "⚠️  未发现 .env 文件，从模板创建..."
  cp .env.example .env
  echo "请编辑 .env 填写 API Key，然后重新运行此脚本"
  exit 1
fi

# Python 虚拟环境（需要 Python 3.12，3.14 不支持 pydantic）
PYTHON_BIN=""
for p in python3.12 python3.11 python3.13; do
  if command -v $p &>/dev/null; then
    PYTHON_BIN=$(command -v $p)
    break
  fi
done
if [ -z "$PYTHON_BIN" ]; then
  # macOS 标准安装路径
  for p in /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 \
            /Library/Frameworks/Python.framework/Versions/3.11/bin/python3.11; do
    if [ -f "$p" ]; then PYTHON_BIN=$p; break; fi
  done
fi
if [ -z "$PYTHON_BIN" ]; then
  echo "❌ 未找到 Python 3.11/3.12，请安装后重试"
  exit 1
fi
echo "→ 使用 Python: $PYTHON_BIN ($($PYTHON_BIN --version))"

if [ ! -d "venv" ]; then
  echo "→ 创建 Python 虚拟环境..."
  $PYTHON_BIN -m venv venv
fi

echo "→ 激活虚拟环境并安装依赖..."
source venv/bin/activate
pip install -q -r backend/requirements.txt

# 前端依赖
if [ ! -d "frontend/node_modules" ]; then
  echo "→ 安装前端依赖..."
  cd frontend && npm install && cd ..
fi

echo "→ 启动后端 (端口 8000)..."
source venv/bin/activate
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!
echo "  后端 PID: $BACKEND_PID"

sleep 2

echo "→ 启动前端 (端口 5173)..."
cd frontend && npm run dev &
FRONTEND_PID=$!
echo "  前端 PID: $FRONTEND_PID"

echo ""
echo "✅ 系统已启动"
echo "   后端 API: http://0.0.0.0:8000"
echo "   API 文档: http://0.0.0.0:8000/docs"
echo "   前端控制台: http://0.0.0.0:5173"
echo ""
echo "按 Ctrl+C 停止所有服务"

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; echo '已停止'" EXIT INT TERM
wait
