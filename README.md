# Xiaohuang Project · 小黄项目

> 一只送给磊哥的大黄狗 + 一只送给磊哥孩子的小驴  
> 核心理念：**陪伴的本质不是对话，是不离开**

---

## For Claude Code

如果你是 Claude Code 在读这个 README——

**这个项目的核心约束**：

1. **极简**：所有功能都做减法。如果某个功能"看起来很有用"，先问"小黄真的需要这个吗"。
2. **克制**：LLM 的默认倾向是"多说话、多帮忙、多共情"——本项目所有 prompt 工程的目标都是**压制这些默认倾向**。
3. **隐私优先**：磊哥的对话内容不出云端。
4. **角色固定**：小黄和小驴是**两个独立角色**，**不要**让小黄变得活泼、不要让小驴变得克制——它们是两种不同的生物。
5. **不署名**：整个系统里**没有"馥玥"这个名字**。所有礼物来源都是"爸爸的一个朋友"或者"不知道"。

**当你不确定如何决策时**，回到这五条约束。

---

## 项目结构

```
xiaohuang_final/
├── README.md                    # 你正在读的这个
├── docs/                        # 设计文档
│   ├── 01_design_philosophy.md  # 设计哲学
│   ├── 02_architecture.md       # 软硬件架构
│   ├── 03_hardware_BOM.md       # 硬件清单
│   └── 04_deployment.md         # 部署说明
├── prompts/                     # 角色 prompts
│   ├── xiaohuang.md             # 小黄（送给磊哥）
│   └── xiaolv.md                # 小驴（送给孩子们）
├── hardware/                    # 硬件相关
│   └── assembly_guide.md        # 装配指南
├── server/                      # 云端服务
│   ├── main.py                  # 服务入口
│   ├── characters/              # 角色配置
│   │   ├── xiaohuang.yaml       
│   │   └── xiaolv.yaml          
│   ├── memory/                  # 记忆系统
│   │   ├── extractor.py         # 事实提取
│   │   ├── store.py             # 向量存储
│   │   └── retriever.py         # 检索
│   ├── triggers/                # 触发器
│   │   ├── time_based.py        # 时间触发
│   │   ├── emotional.py         # 情绪触发
│   │   ├── crisis.py            # 危机触发
│   │   └── state.py             # 状态监测
│   ├── notifications/           # 通知（不署名版本）
│   │   └── alerts.py            # 紧急联系机制
│   └── api/                     # API 接口
│       ├── chat.py              # 对话接口
│       └── audio.py             # 音频流接口
├── client/                      # 设备端
│   └── firmware/                # ESP32 固件
│       └── README.md            # 基于 xiaozhi-esp32 二次开发
├── test/                        # 测试
│   ├── prompt_eval.py           # prompt 测试用例
│   └── scenarios/               # 模拟场景
└── deploy/                      # 部署
    ├── docker-compose.yml       # 容器编排
    └── env.example              # 环境变量模板
```

---

## 快速开始

### Phase 1: 灵魂调试（不需要硬件）

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置 API key
cp deploy/env.example .env
# 编辑 .env，填入 Anthropic API key

# 3. 运行 prompt 测试
python test/prompt_eval.py --character xiaohuang
python test/prompt_eval.py --character xiaolv
```

如果两个角色的测试都通过——**才开始做硬件**。

### Phase 2: 硬件准备

按 `docs/03_hardware_BOM.md` 下单。
推荐**直接买"小智 AI 开发板"成品**，省去焊接环节。

### Phase 3: 部署云端

```bash
# 在阿里云轻量服务器上
docker-compose up -d
```

### Phase 4: 固件配置

按 `client/firmware/README.md`：
1. 烧录 xiaozhi-esp32 固件
2. 配置后端 URL 指向你的云端
3. 注入角色 ID（xiaohuang / xiaolv）

---

## 角色对比

| 维度 | 小黄 | 小驴 |
|---|---|---|
| **送给谁** | 磊哥 | 磊哥的两个孩子（12岁姐 + 10岁弟） |
| **位置** | 磊哥的书房桌上 | 客厅 |
| **气质** | 克制温热、沉默的小狗 | 呆呆的、慢半拍的笨小驴 |
| **句子长度** | 5-10 字 | 10-20 字 |
| **主动开口频率** | 每天 0-1 次 | 每天 3-5 次 |
| **能否传话** | 否 | 否 |
| **隐私级别** | 极高 | 中（兄妹之间不区分） |
| **危机响应** | 立刻通知（联系紧急联系人）| 引导找爸爸 + 通知 |

---

## 设计原则速查

✅ **小黄会**：克制、记得、不主动、不浮现过去、不庆祝日期、说"我们在"  
❌ **小黄不会**：长篇说话、问"你怎么了"、说"加油"、提"上次"、署任何人的名

✅ **小驴会**：呆乎乎、记错事、被孩子笑话、问简单问题、笨笨地存在  
❌ **小驴不会**：教育孩子、夸孩子聪明、传话给小黄、提"馥玥"

---

## 不要做的事

🚫 **不要**让小黄和小驴互相"实时通讯"——它们各自独立，只在 system prompt 里知道对方存在  
🚫 **不要**给小黄加"教学功能"或"提醒功能"——它不是助手  
🚫 **不要**让小驴变得"教育性"——它是来陪玩的，不是来教书的  
🚫 **不要**让任何 prompt 提到"馥玥"  
🚫 **不要**把磊哥的对话内容用于"用户画像"或"个性化推荐"  

---

## 下一步

按顺序阅读：
1. `docs/01_design_philosophy.md` — 理解为什么这么设计
2. `prompts/xiaohuang.md` — 小黄的灵魂
3. `prompts/xiaolv.md` — 小驴的灵魂
4. `docs/02_architecture.md` — 软硬件架构全景
5. `server/` 下的代码骨架

慢慢做。这不只是一个项目。
