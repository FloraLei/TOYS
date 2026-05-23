# 02 · Architecture · 软硬件架构

> 本项目的完整技术架构。Claude Code 接手开发时，按这个架构来。

---

## 整体架构

```
┌─────────────────────────────────────────────────────────────────┐
│                    设备端（磊哥家里）                              │
│                                                                  │
│   ┌──────────────┐         ┌──────────────┐                    │
│   │   小黄       │         │   小驴       │                    │
│   │  (磊哥书房)  │         │  (客厅)      │                    │
│   └──────┬───────┘         └──────┬───────┘                    │
│          │                         │                            │
│          │ WebSocket (WiFi)        │                            │
│          ▼                         ▼                            │
└──────────┼─────────────────────────┼────────────────────────────┘
           │                         │
           ▼                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    云端服务（阿里云）                              │
│                                                                  │
│   ┌─────────────────────────────────────────────┐               │
│   │            Xiaozhi Server (改造版)            │               │
│   │     - WebSocket 接收音频流                    │               │
│   │     - 设备认证 (xiaohuang / xiaolv)          │               │
│   │     - 路由到对应角色                          │               │
│   └────────────┬──────────────────┬──────────────┘              │
│                │                  │                              │
│                ▼                  ▼                              │
│   ┌──────────────────┐  ┌──────────────────┐                   │
│   │    ASR Service   │  │   TTS Service    │                   │
│   │  (语音→文字)      │  │   (文字→语音)     │                   │
│   │  SenseVoice      │  │   阿里云 TTS     │                   │
│   └────────┬─────────┘  └─────────▲────────┘                   │
│            │                       │                            │
│            ▼                       │                            │
│   ┌─────────────────────────────────────────────┐              │
│   │              Character Engine                 │              │
│   │                                               │              │
│   │   ┌─────────────┐  ┌─────────────────────┐  │              │
│   │   │  Triggers   │  │  Memory System      │  │              │
│   │   │   Engine    │  │  - Vector DB        │  │              │
│   │   │             │  │  - Fact Extractor   │  │              │
│   │   │  - Time     │  │  - Passive Retriever│  │              │
│   │   │  - Emotion  │  └─────────────────────┘  │              │
│   │   │  - Crisis   │                            │              │
│   │   │  - State    │  ┌─────────────────────┐  │              │
│   │   └─────────────┘  │  Status Monitor     │  │              │
│   │                    │  - Abstract metrics │  │              │
│   │                    │  - No content kept  │  │              │
│   │                    └─────────────────────┘  │              │
│   └────────────────────┬──────────────────────────┘              │
│                        │                                        │
│                        ▼                                        │
│   ┌─────────────────────────────────────────────┐              │
│   │              LLM (Claude API)                │              │
│   │   - Inject system_prompt by character        │              │
│   │   - Inject context (memory / triggers)       │              │
│   │   - Temperature 0.5, max_tokens 80           │              │
│   └─────────────────────────────────────────────┘              │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
                          │
                          ▼ (only when crisis detected)
┌─────────────────────────────────────────────────────────────────┐
│              Notification Service                                │
│   - Server 酱 (WeChat push)                                     │
│   - Aliyun SMS                                                  │
│   - Send abstract signals only, NEVER content                   │
└─────────────────────────────────────────────────────────────────┘
```

---

## 关键技术决策

### 1. 基于 xiaozhi-esp32 + xiaozhi-server 改造

**为什么不从零写**：
- xiaozhi 已经把"ESP32 + 音频 + LLM"的完整链路跑通了
- 它支持多种 LLM、TTS、ASR
- 社区活跃，文档全
- 开发时间从"几个月"压缩到"几天"

**我们要改造的部分**：
- 多角色支持（一个 server 同时服务小黄和小驴）
- 自定义触发器引擎
- 记忆系统（被动检索版）
- 状态监测和通知

### 2. 一个 Server 服务两个设备

**设计**：
- 每个设备有自己的 `device_id`（如 `xiaohuang_001`, `xiaolv_001`）
- Server 启动时加载两个角色配置：`xiaohuang.yaml`, `xiaolv.yaml`
- WebSocket 连接建立时识别设备，路由到对应角色

**好处**：
- 一套基础设施服务两个角色
- 维护成本低
- 角色之间"知道彼此存在"可以通过共享数据库实现

### 3. 记忆系统：被动检索

**v2 核心调整**：

```python
# 不做的（v1 的设计）
class V1Memory:
    def on_emotional_trigger(self):
        warm_moments = self.retrieve_warm_moments()
        return f"上次你说{warm_moments[0]}"  # ❌ 主动浮现

# 要做的（v2 的设计）
class V2Memory:
    def retrieve_only_when_asked(self, user_query):
        # 只在用户明确问起时才检索
        if not is_memory_query(user_query):
            return None  # ✅ 不浮现
        return self.search(user_query)
```

### 4. 状态监测：不存内容

```python
# 每次对话只更新这些抽象指标
status_vector = {
    "date": "2026-05-23",
    "message_count": 8,           
    "total_words": 45,            
    "avg_message_length": 5.6,    
    "negative_keywords": 1,       
    "pretend_okay_keywords": 2,   
    "crisis_keywords": 0,         
}
# 对话内容本身另外存（加密、隔离）
```

通知联系人时**只看 status_vector**，看不到任何对话内容。

### 5. 紧急通知机制

```python
# 三级通知
LEVELS = {
    "yellow": {  # 温和提示
        "trigger": "连续 7 天 pretend_okay",
        "cooldown_days": 30,
        "message": "他最近话变少了。"
    },
    "orange": {  # 明确提示
        "trigger": "连续 14 天异常",
        "cooldown_days": 14,
        "message": "他状态可能不太好。建议联系他。"
    },
    "red": {  # 紧急
        "trigger": "出现 crisis_keywords",
        "cooldown_days": 7,
        "message": "他可能需要你。"
    }
}
```

**通知发给一个 contact_id**——不在通知里出现具体姓名。

---

## 数据流

### 正常对话流（最常见）

```
1. 磊哥按小黄爪子
2. ESP32 麦克风录音 (16kHz PCM)
3. 通过 WebSocket 上传到 Server
4. Server 识别 device_id = xiaohuang_001
5. ASR 转文字
6. Character Engine 组装上下文：
   - system_prompt (from xiaohuang.yaml)
   - 最近 5 轮对话 (from session memory)
   - 触发器状态 (from triggers engine)
   - 检索到的记忆 (只在 user_query 涉及过去时)
7. 调用 Claude API
8. 收到 response
9. 触发器引擎判断是否需要追加内容（如"我们在"）
10. TTS 合成
11. 通过 WebSocket 流式返回 ESP32
12. ESP32 通过喇叭播放
13. 异步：状态监测器更新 status_vector
14. 异步：事实提取器提取并存入记忆库
```

**延迟目标**：磊哥说完到听到回复 < 3 秒

### 紧急情况流

```
1. 磊哥说"想死"
2. 正常 ASR
3. 触发器检测到 crisis keyword
4. 即时响应："嗯。我在。"
5. 同时异步：发送红色通知到 contact_id
6. 后续对话引导到："找你朋友打电话"
```

---

## 部署架构

### 推荐部署

| 组件 | 部署位置 | 配置 | 月成本 |
|---|---|---|---|
| Server (xiaozhi-server 改造版) | 阿里云轻量 | 2核4G | ¥80 |
| 向量数据库 (Chroma) | 同服务器内 | 本地存储 | ¥0 |
| Redis (session 存储) | 同服务器内 | 本地 | ¥0 |
| Claude API | Anthropic | 按调用付费 | ~¥50-100 |
| ASR (SenseVoice) | 同服务器或阿里云 | - | ~¥10 |
| TTS (阿里云) | 阿里云 | - | ~¥10 |
| Server 酱 (微信推送) | 第三方 | - | ¥0 |
| 阿里云短信 | 阿里云 | - | ~¥5 |
| **总计** | | | **~¥155/月** |

### 容器化部署

```yaml
# docker-compose.yml
services:
  server:
    build: ./server
    ports:
      - "8000:8000"
    env_file: .env
    volumes:
      - ./data:/data
    restart: unless-stopped
  
  redis:
    image: redis:7-alpine
    volumes:
      - ./data/redis:/data
  
  chromadb:
    image: chromadb/chroma
    volumes:
      - ./data/chroma:/chroma/chroma
```

---

## 安全和隐私

### 数据加密

- 所有对话内容**端到端加密存储**
- 数据库加密（PostgreSQL with pgcrypto / SQLCipher）
- API 通信走 HTTPS / WSS

### 隐私边界

| 数据 | 谁能看到 |
|---|---|
| 磊哥的对话原文 | 只有磊哥（通过小黄回放） |
| 状态指标（话量、关键词频率） | 系统内部使用 |
| 紧急通知信号 | 联系人（不含内容） |
| 提取的事实（"磊哥儿子叫XX"） | 仅小黄内部使用 |

### 用户可控

- 磊哥可以让小黄"别记这个" → 立即从记忆库删除
- 磊哥可以一键"清空记忆" → 删除所有事实
- 磊哥可以"暂停记忆" → 后续对话只在内存里

---

## 性能要求

| 指标 | 目标 |
|---|---|
| 端到端延迟 | < 3 秒 |
| ASR 延迟 | < 500ms |
| LLM 首 token | < 1s |
| TTS 首字 | < 500ms |
| 并发设备 | 100+ (初期 2 个即可) |
| 设备续航 | ≥ 一周（待机） |
| 系统可用性 | 99% |

---

## 监控

需要监控的指标：

- 设备在线状态
- API 调用次数和延迟
- 错误率
- 状态指标的异常波动（提前预警磊哥状态变化）

**不监控**：
- 对话内容
- 单次对话的具体话题
- 个人识别信息

---

## 下一步

按这个架构图开发时，**先做 MVP**：

1. **Phase 1**：让一个角色（小黄）能跑通"录音 → ASR → LLM → TTS → 播放"
2. **Phase 2**：加上记忆系统和触发器
3. **Phase 3**：加上第二个角色（小驴）
4. **Phase 4**：加上状态监测和通知
5. **Phase 5**：装进毛绒玩偶，测试

每个 Phase 完成后再进下一个。**不要一开始就追求完整**。
