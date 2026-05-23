# 04 · Deployment · 部署指南

> 给 Claude Code：这份文档让你能从零部署整个系统到云端。

---

## 推荐架构

**云端**：阿里云轻量服务器（2核4G，~¥80/月）
**容器化**：Docker + Docker Compose
**域名**：随便买一个，配 SSL 证书

---

## 环境准备

### 服务器要求

- Ubuntu 22.04 LTS
- 2 核 CPU
- 4 GB 内存
- 40 GB 存储
- 公网 IP + 开放 443/80/8000 端口

### 安装基础环境

```bash
# 更新系统
sudo apt update && sudo apt upgrade -y

# 安装 Docker
curl -fsSL https://get.docker.com | sh
sudo systemctl enable docker

# 安装 Docker Compose
sudo apt install docker-compose-plugin

# 配置 Docker 国内镜像
sudo mkdir -p /etc/docker
sudo tee /etc/docker/daemon.json <<EOF
{
  "registry-mirrors": ["https://docker.mirrors.ustc.edu.cn"]
}
EOF
sudo systemctl restart docker
```

---

## 环境变量

复制 `deploy/env.example` 为 `.env`，填入：

```bash
# LLM API
ANTHROPIC_API_KEY=sk-ant-xxx
ANTHROPIC_MODEL=claude-sonnet-4-6-20250929

# 阿里云 ASR/TTS
ALIYUN_ACCESS_KEY=xxx
ALIYUN_ACCESS_SECRET=xxx
ALIYUN_TTS_APP_KEY=xxx

# 数据库
POSTGRES_PASSWORD=xxx
REDIS_PASSWORD=xxx

# 紧急通知
SERVER_CHAN_TOKEN=xxx  # 微信推送（Server酱）
ALIYUN_SMS_SIGN=xxx    # 短信签名
ALIYUN_SMS_TEMPLATE=xxx
EMERGENCY_CONTACT_PHONE=+86xxxxxxxxxx  # 紧急联系人手机号

# 设备配置
DEVICE_XIAOHUANG_TOKEN=xxx  # 小黄设备认证 token
DEVICE_XIAOLV_TOKEN=xxx     # 小驴设备认证 token

# 角色配置
XIAOLV_CHILD_SISTER_NAME=xxx  # 姐姐名字
XIAOLV_CHILD_BROTHER_NAME=xxx # 弟弟名字

# 服务配置
SERVER_HOST=0.0.0.0
SERVER_PORT=8000
LOG_LEVEL=INFO
```

---

## Docker Compose 配置

```yaml
# deploy/docker-compose.yml
version: '3.8'

services:
  server:
    build:
      context: ../server
      dockerfile: Dockerfile
    container_name: xiaohuang-server
    ports:
      - "8000:8000"
    env_file: ../.env
    volumes:
      - ./data/audio:/data/audio
      - ./data/logs:/data/logs
    depends_on:
      - postgres
      - redis
      - chromadb
    restart: unless-stopped
    networks:
      - xiaohuang-net

  postgres:
    image: postgres:16-alpine
    container_name: xiaohuang-postgres
    environment:
      POSTGRES_DB: xiaohuang
      POSTGRES_USER: xiaohuang
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - ./data/postgres:/var/lib/postgresql/data
    restart: unless-stopped
    networks:
      - xiaohuang-net

  redis:
    image: redis:7-alpine
    container_name: xiaohuang-redis
    command: redis-server --requirepass ${REDIS_PASSWORD}
    volumes:
      - ./data/redis:/data
    restart: unless-stopped
    networks:
      - xiaohuang-net

  chromadb:
    image: chromadb/chroma:latest
    container_name: xiaohuang-chroma
    volumes:
      - ./data/chroma:/chroma/chroma
    restart: unless-stopped
    networks:
      - xiaohuang-net

  nginx:
    image: nginx:alpine
    container_name: xiaohuang-nginx
    ports:
      - "443:443"
      - "80:80"
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf:ro
      - ./certs:/etc/nginx/certs:ro
    depends_on:
      - server
    restart: unless-stopped
    networks:
      - xiaohuang-net

networks:
  xiaohuang-net:
    driver: bridge
```

---

## Nginx 配置（WSS over HTTPS）

```nginx
# deploy/nginx.conf
worker_processes auto;
events { worker_connections 1024; }

http {
    upstream xiaohuang_server {
        server server:8000;
    }

    server {
        listen 443 ssl;
        server_name your-domain.com;

        ssl_certificate /etc/nginx/certs/fullchain.pem;
        ssl_certificate_key /etc/nginx/certs/privkey.pem;

        location /ws {
            proxy_pass http://xiaohuang_server;
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection "upgrade";
            proxy_set_header Host $host;
            proxy_read_timeout 86400;
        }

        location / {
            proxy_pass http://xiaohuang_server;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
        }
    }

    server {
        listen 80;
        server_name your-domain.com;
        return 301 https://$server_name$request_uri;
    }
}
```

---

## 数据库初始化

```sql
-- deploy/init.sql

-- 设备表
CREATE TABLE devices (
    device_id VARCHAR(64) PRIMARY KEY,
    character VARCHAR(32) NOT NULL,  -- 'xiaohuang' or 'xiaolv'
    token VARCHAR(128) NOT NULL UNIQUE,
    last_seen_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);

-- 对话日志（加密存储）
CREATE TABLE conversations (
    id BIGSERIAL PRIMARY KEY,
    device_id VARCHAR(64) NOT NULL REFERENCES devices(device_id),
    role VARCHAR(16) NOT NULL,  -- 'user' or 'assistant'
    content_encrypted BYTEA NOT NULL,  -- AES 加密的内容
    timestamp TIMESTAMP DEFAULT NOW(),
    INDEX (device_id, timestamp)
);

-- 状态指标（抽象）
CREATE TABLE daily_status (
    device_id VARCHAR(64) NOT NULL REFERENCES devices(device_id),
    date DATE NOT NULL,
    message_count INT DEFAULT 0,
    total_words INT DEFAULT 0,
    avg_message_length FLOAT DEFAULT 0,
    negative_keywords INT DEFAULT 0,
    pretend_okay_keywords INT DEFAULT 0,
    crisis_keywords INT DEFAULT 0,
    PRIMARY KEY (device_id, date)
);

-- 触发器历史
CREATE TABLE trigger_history (
    id BIGSERIAL PRIMARY KEY,
    device_id VARCHAR(64) NOT NULL REFERENCES devices(device_id),
    trigger_type VARCHAR(64) NOT NULL,
    triggered_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB
);

-- 通知日志
CREATE TABLE notifications_sent (
    id BIGSERIAL PRIMARY KEY,
    device_id VARCHAR(64) NOT NULL REFERENCES devices(device_id),
    level VARCHAR(16) NOT NULL,  -- 'yellow', 'orange', 'red'
    sent_at TIMESTAMP DEFAULT NOW(),
    channel VARCHAR(32) NOT NULL  -- 'wechat', 'sms', 'email'
);

-- 初始化两个设备
INSERT INTO devices (device_id, character, token) VALUES
    ('xiaohuang_001', 'xiaohuang', 'PLACEHOLDER_REPLACE_WITH_REAL_TOKEN'),
    ('xiaolv_001', 'xiaolv', 'PLACEHOLDER_REPLACE_WITH_REAL_TOKEN');
```

---

## 部署步骤

```bash
# 1. 克隆代码
git clone <your-repo-url> xiaohuang
cd xiaohuang

# 2. 配置环境变量
cp deploy/env.example .env
nano .env  # 填入真实值

# 3. 申请 SSL 证书（用 Let's Encrypt）
sudo apt install certbot
sudo certbot certonly --standalone -d your-domain.com
sudo cp /etc/letsencrypt/live/your-domain.com/*.pem deploy/certs/

# 4. 启动服务
cd deploy
docker compose up -d

# 5. 初始化数据库
docker exec -i xiaohuang-postgres psql -U xiaohuang xiaohuang < init.sql

# 6. 查看日志
docker compose logs -f server
```

---

## 设备端配置（ESP32）

### 第一次配置

1. 烧录基于 xiaozhi-esp32 的固件
2. 设备开机后进入配网模式（开启自己的 WiFi 热点）
3. 手机连接热点 `xiaohuang-config-xxxx`
4. 浏览器打开 `192.168.4.1`
5. 配置：
   - WiFi SSID 和密码
   - 后端 URL：`wss://your-domain.com/ws`
   - Device ID：`xiaohuang_001` 或 `xiaolv_001`
   - Token：（从 `.env` 里复制对应的 token）
6. 保存并重启

### 故障排查

- **连不上 WiFi**：检查是否 2.4G、密码是否有特殊字符
- **连不上后端**：检查 SSL 证书是否有效、域名是否解析
- **认证失败**：检查 token 是否和数据库一致
- **录音无声**：检查麦克风接线
- **喇叭无声**：检查电源和接线

---

## 监控

### 应用日志

```bash
# 实时查看
docker compose logs -f server

# 查看错误
docker compose logs server | grep ERROR

# 查看特定设备
docker compose logs server | grep xiaohuang_001
```

### 系统监控

推荐部署：
- **Prometheus + Grafana**：性能监控
- **Sentry**：错误追踪

但 MVP 阶段不需要——靠 docker logs 就够。

---

## 备份策略

### 数据备份

```bash
# 每天凌晨备份
0 3 * * * cd /path/to/xiaohuang && ./scripts/backup.sh
```

```bash
# scripts/backup.sh
#!/bin/bash
BACKUP_DIR="/backups/$(date +%Y%m%d)"
mkdir -p $BACKUP_DIR

# 备份 PostgreSQL
docker exec xiaohuang-postgres pg_dump -U xiaohuang xiaohuang | \
    gzip > $BACKUP_DIR/postgres.sql.gz

# 备份 Chroma
tar czf $BACKUP_DIR/chroma.tar.gz data/chroma/

# 保留 30 天
find /backups -mtime +30 -exec rm -rf {} +
```

### 异地备份

每周一次把 backup 同步到 OSS：

```bash
ossutil cp -r /backups/$(date +%Y%m%d) oss://xiaohuang-backup/
```

---

## 成本估算

| 项目 | 月成本 |
|---|---|
| 阿里云轻量服务器 (2c4g) | ¥80 |
| 域名 (.com) | ¥5（年付） |
| SSL 证书 | ¥0（Let's Encrypt） |
| Anthropic API | ¥50-150（看使用频率） |
| 阿里云 ASR/TTS | ¥20 |
| 阿里云短信 | ¥5 |
| OSS 备份存储 | ¥5 |
| **总计** | **~¥165-265/月** |

如果用 DeepSeek / Qwen 替代 Claude，月成本可压到 ¥100 以内。

但**第一版强烈推荐用 Claude**——它对"克制""不说漂亮话"的执行最好。

---

## 安全 checklist

- [ ] 所有 API key 在 `.env` 里，不入 git
- [ ] PostgreSQL 不暴露公网
- [ ] Redis 设密码
- [ ] WSS over HTTPS
- [ ] 设备 token 用 256-bit 随机字符串
- [ ] 数据库内容字段加密
- [ ] 防火墙只开放 80/443
- [ ] 定期更新系统和 Docker 镜像
- [ ] 日志不打印用户对话内容
