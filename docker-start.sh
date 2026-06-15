#!/bin/bash
# Docker 启动脚本（自动检测 NAS）
# 用法：./docker-start.sh [--build] [其他 docker compose 参数]

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

NAS_PATH="/Volumes/Projects/行情历史数据"

# ── 1. 检测宿主机 NAS 挂载（最多等 10 秒）──────────────────────────────────
NAS_MOUNTED=false
for i in 1 2 3 4 5; do
    ls /Volumes/Projects > /dev/null 2>&1 || true   # 唤醒 Finder 延迟挂载
    if [ -d "$NAS_PATH" ]; then
        NAS_MOUNTED=true
        break
    fi
    [ $i -lt 5 ] && echo "⏳ 等待 NAS 挂载... ($i/5)" && sleep 2
done

if $NAS_MOUNTED; then
    echo "✅ NAS 已挂载 → 历史数据将读写 $NAS_PATH"
    COMPOSE_FILES="-f docker-compose.yml -f docker-compose.nas.yml"
else
    echo "⚠️  NAS 未挂载（自动等待 10 秒仍未就绪）"
    echo ""
    echo "   请在 Finder 中手动连接 NAS，然后按 [Enter] 重试，或按 [s] 跳过继续启动..."
    read -r -n 1 USER_INPUT
    echo ""

    if [[ "$USER_INPUT" != "s" && "$USER_INPUT" != "S" ]]; then
        ls /Volumes/Projects > /dev/null 2>&1 || true
        sleep 1
        if [ -d "$NAS_PATH" ]; then
            echo "✅ NAS 已挂载 → 历史数据将读写 $NAS_PATH"
            NAS_MOUNTED=true
            COMPOSE_FILES="-f docker-compose.yml -f docker-compose.nas.yml"
        else
            echo "❌ NAS 仍未就绪，以无 NAS 模式继续启动"
            COMPOSE_FILES="-f docker-compose.yml"
        fi
    else
        echo "⏭️  跳过 NAS，历史 K 线下载功能不可用"
        COMPOSE_FILES="-f docker-compose.yml"
    fi

    if ! $NAS_MOUNTED; then
        mkdir -p "$HOME/cryptoarbitrage-data/historical"
    fi
fi

# ── 2. 检测容器内 NAS 挂载是否已过期（stale bind mount）─────────────────────
# macOS NAS 断连后 Docker bind mount 变成 "Bad file descriptor"，
# 必须强制重建容器才能刷新，单纯 up -d 不会重建已运行的容器。
BACKEND_RUNNING=$(docker ps -q -f name=CryptoArbitrage --filter "status=running" 2>/dev/null | head -1)
if $NAS_MOUNTED && [ -n "$BACKEND_RUNNING" ]; then
    STALE_CHECK=$(docker exec CryptoArbitrage ls /app/data/historical 2>&1 || true)
    if echo "$STALE_CHECK" | grep -qiE "bad file descriptor|transport endpoint|input/output error|stale"; then
        echo "🔄 容器内 NAS 挂载已过期，重建后端容器以刷新..."
        docker compose $COMPOSE_FILES up -d --force-recreate backend
        echo ""
        echo "✅ Docker 容器已启动"
        echo "   前端：http://localhost:5173"
        echo "   API：http://localhost:8000/api"
        exit 0
    fi
fi

# ── 3. 正常启动 ──────────────────────────────────────────────────────────────
docker compose $COMPOSE_FILES up -d "$@"
echo ""
echo "✅ Docker 容器已启动"
echo "   前端：http://localhost:5173"
echo "   API：http://localhost:8000/api"
echo "   NAS 状态：curl http://localhost:8000/api/opportunities/backfill/nas-status"
