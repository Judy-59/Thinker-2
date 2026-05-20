# 考务追踪系统 - 部署指南

## 一、项目简介

学管部考务管理系统，功能覆盖：学生管理、课程管理、课表排期、课堂记录、错题本、学情统计、学管师管理。

**技术栈**：Flask + SQLite + Gunicorn，零外部数据库依赖，一台轻量云服务器即可运行。

---

## 二、服务器要求

| 项目 | 最低配置 |
|------|---------|
| CPU | 1核 |
| 内存 | 1GB |
| 硬盘 | 20GB |
| 系统 | Ubuntu 20.04+ / CentOS 7+ |
| 带宽 | 1Mbps+ |

腾讯云轻量应用服务器（2核2G，50元/月左右）完全够用。

---

## 三、部署步骤

### 方式一：一键部署（推荐）

1. 将整个 `exam-tracker` 文件夹上传到服务器（如 `/root/exam-tracker`）
2. 运行部署脚本：

```bash
cd /root/exam-tracker
bash deploy.sh
```

3. 云服务器安全组/防火墙放行 **8000** 端口
4. 浏览器访问 `http://服务器公网IP:8000`

### 方式二：手动部署

```bash
# 1. 上传项目到服务器
scp -r exam-tracker root@服务器IP:/root/

# 2. 进入项目目录
cd /root/exam-tracker

# 3. 创建虚拟环境
python3 -m venv venv
source venv/bin/activate

# 4. 安装依赖
pip install -r requirements.txt

# 5. 初始化数据库（首次）
python3 -c "import database; database.init_db()"

# 6. 创建管理员（首次）
python3 -c "
import database
database.add_user('admin', 'admin123', 'admin', '主管')
"

# 7. 启动服务
nohup gunicorn --bind 0.0.0.0:8000 --workers 2 --timeout 120 app:app > tracker.log 2>&1 &
```

---

## 四、安全加固（生产环境必做）

### 1. 修改默认密码

登录后在「学管管理」中修改 admin 密码。

### 2. 配置Nginx反向代理（推荐）

安装Nginx：
```bash
apt install -y nginx   # Ubuntu
yum install -y nginx   # CentOS
```

配置文件 `/etc/nginx/sites-available/exam-tracker`：
```nginx
server {
    listen 80;
    server_name your-domain.com;  # 换成你的域名或IP

    client_max_body_size 25M;  # 允许上传大文件

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location /uploads/ {
        alias /root/exam-tracker/uploads/;
    }
}
```

启用并重启：
```bash
ln -s /etc/nginx/sites-available/exam-tracker /etc/nginx/sites-enabled/
nginx -t && systemctl restart nginx
```

### 3. 配置HTTPS（可选但推荐）

如有域名，可用 Let's Encrypt 免费证书：
```bash
apt install -y certbot python3-certbot-nginx
certbot --nginx -d your-domain.com
```

### 4. 防火墙配置

```bash
# 只开放必要端口
ufw allow 22      # SSH
ufw allow 80      # HTTP
ufw allow 443     # HTTPS
# 不需要再开放8000，因为Nginx反代了
ufw enable
```

---

## 五、日常运维

| 操作 | 命令 |
|------|------|
| 查看服务状态 | `systemctl status exam-tracker` |
| 重启服务 | `systemctl restart exam-tracker` |
| 停止服务 | `systemctl stop exam-tracker` |
| 查看实时日志 | `journalctl -u exam-tracker -f` |
| 查看最近日志 | `journalctl -u exam-tracker -n 100` |

### 数据库备份

```bash
# 手动备份
cp /root/exam-tracker/exam_tracker.db /root/exam_tracker_backup_$(date +%Y%m%d).db

# 定时备份（每天凌晨3点）
echo "0 3 * * * cp /root/exam-tracker/exam_tracker.db /root/exam_tracker_backup_\$(date +\%Y\%m\%d).db" | crontab -
```

### 更新代码

1. 重新上传项目文件
2. 重启服务：`systemctl restart exam-tracker`

数据库会自动迁移新增字段，旧数据不受影响。

---

## 六、功能概览

| 模块 | 功能 |
|------|------|
| 首页总览 | 学生/课程/出勤/作业统计，时间筛选，服务状态筛选，巡检告警，明日提醒 |
| 学生管理 | 增删改查，批量添加，服务状态（服务中/结束/暂停/退费），搜索 |
| 课程管理 | 增删改，关联学生，课表排期 |
| 课表管理 | 批量生成/导入课表，填写状态跟踪 |
| 课堂记录 | 出勤/作业/错题/测评/附件，班课批量填写，1V1单独记录 |
| 错题本 | 按学生分组，按上课日期展示，自动抓取作业附件，导出Excel+资料包 |
| 学管管理 | 账号管理，分组/主管设置，权限隔离 |
| 导出 | 学情报告Excel，课堂记录Excel，错题本Excel+作业资料包(zip) |

---

## 七、默认账号

| 角色 | 用户名 | 密码 |
|------|--------|------|
| 主管 | admin | admin123 |

⚠️ 首次登录后请立即修改密码！

---

## 八、目录结构

```
exam-tracker/
├── app.py              # 主程序（Flask路由）
├── database.py         # 数据库操作
├── requirements.txt    # Python依赖
├── deploy.sh           # 一键部署脚本
├── Procfile            # 进程配置
├── exam_tracker.db     # SQLite数据库（运行后自动创建）
├── uploads/            # 上传文件存储
├── static/             # 静态资源
└── templates/          # HTML模板
    ├── base.html
    ├── login.html
    ├── dashboard.html
    ├── students.html
    ├── edit_student.html
    ├── courses.html
    ├── schedules.html
    ├── records.html
    ├── add_record.html
    ├── edit_record.html
    ├── mistakes.html
    ├── add_mistake.html
    ├── edit_mistake.html
    ├── managers.html
    └── edit_manager.html
```
