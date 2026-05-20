#!/bin/bash
# 考务追踪系统 - 一键部署脚本
# 使用方法：上传整个 exam-tracker 目录到服务器后运行 bash deploy.sh
# 支持：腾讯云CVM / 阿里云ECS / 任何Ubuntu/CentOS服务器

set -e

echo "========================================="
echo "   考务追踪系统 - 一键部署"
echo "========================================="

# 1. 安装Python3和pip
if ! command -v python3 &> /dev/null; then
    echo "[1/6] 安装Python3..."
    if command -v apt-get &> /dev/null; then
        apt-get update && apt-get install -y python3 python3-pip python3-venv
    elif command -v yum &> /dev/null; then
        yum install -y python3 python3-pip
    else
        echo "❌ 不支持的系统，请手动安装Python3"; exit 1
    fi
else
    echo "[1/6] Python3 已安装 ✓"
fi

# 2. 创建虚拟环境并安装依赖
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

if [ ! -d "venv" ]; then
    echo "[2/6] 创建虚拟环境..."
    python3 -m venv venv
else
    echo "[2/6] 虚拟环境已存在 ✓"
fi

source venv/bin/activate
echo "安装依赖..."
pip install -r requirements.txt -q

# 3. 创建必要目录
mkdir -p uploads
echo "[3/6] 目录准备完成 ✓"

# 4. 初始化数据库
echo "[4/6] 初始化数据库..."
python3 -c "
import database
database.init_db()
if not database.get_user_by_username('admin'):
    database.add_user('admin', 'admin123', 'admin', '主管')
    print('✅ 默认管理员账号已创建: admin / admin123')
else:
    print('✅ 数据库已存在，跳过初始化')
"

# 5. 配置systemd开机自启
echo "[5/6] 配置开机自启..."
SERVICE_FILE="/etc/systemd/system/exam-tracker.service"
cat > "$SERVICE_FILE" << EOF
[Unit]
Description=考务追踪系统
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=$DIR
ExecStart=$DIR/venv/bin/gunicorn --bind 0.0.0.0:8000 --workers 2 --timeout 120 app:app
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable exam-tracker
pkill -f "gunicorn.*app:app" 2>/dev/null || true
pkill -f "python3 app.py" 2>/dev/null || true
sleep 1
systemctl start exam-tracker

# 6. 检查服务
echo "[6/6] 检查服务..."
sleep 3
if curl -s http://localhost:8000/login > /dev/null 2>&1; then
    LOCAL_IP=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "服务器IP")
    echo ""
    echo "========================================="
    echo "  ✅ 部署成功！"
    echo "========================================="
    echo ""
    echo "  本地访问：http://$LOCAL_IP:8000"
    echo "  公网访问：http://公网IP:8000"
    echo ""
    echo "  默认账号：admin / admin123"
    echo "  ⚠️ 首次登录后请立即修改密码！"
    echo ""
    echo "  常用命令："
    echo "    查看状态：systemctl status exam-tracker"
    echo "    重启服务：systemctl restart exam-tracker"
    echo "    查看日志：journalctl -u exam-tracker -f"
    echo ""
    echo "  ⚠️ 云服务器需在安全组放行8000端口"
    echo "========================================="
else
    echo "❌ 启动失败，查看日志：journalctl -u exam-tracker -n 50"
fi
