# 🛡️ 反诈卫士 · AI 反诈骗智能助手

一个基于 **RAG（检索增强生成）** 的反诈 Agent 网站：用户可以与 AI 对话咨询反诈问题、粘贴可疑短信/话术进行**风险检测**，并浏览内置的反诈知识库（十大高发诈骗类型、典型案例、防骗要点、常见问答）。

> ⚠️ 本工具仅供辅助参考，不能替代官方反诈渠道。如遇诈骗请立即拨打 **110** 报警或 **96110** 反诈专线。

## ✨ 功能特性

| 模块 | 说明 |
|------|------|
| 💬 智能问答 | 与 AI 反诈助手多轮对话，回答有理有据（标注知识来源） |
| 🚨 风险检测 | 粘贴可疑短信/话术/链接 → 输出风险等级、诈骗类型、可疑点分析、防范建议 |
| 📚 反诈知识库 | 十大高发诈骗类型 + 20 个典型案例 + 通用常识 + 常见问答，可点击展开学习 |
| 🔎 RAG 检索 | 智谱 Embedding-3 向量检索（余弦相似度 Top-K），内置关键词降级兜底 |

## 🏗️ 技术架构

```
┌─────────────────────────────────────────────────────┐
│                    Render 部署                         │
│                                                      │
│  public/ (静态前端 CDN)        api/index.py (FastAPI) │
│  HTML + CSS + 原生JS    ───►   Python Web Service     │
│                              /api/chat   智能问答     │
│                              /api/detect 风险检测     │
│                              /api/knowledge 知识库   │
│                              /api/health 健康检查    │
│                                      │               │
│                 data/vectors.json ◄──┘               │
│                 （预计算知识向量，随项目部署）           │
└──────────────────────┬──────────────────────────────┘
                       │
                       ▼
          智谱开放平台 (open.bigmodel.cn)
          · glm-4.5-flash   免费 LLM（对话/研判，备用降级）
          · embedding-3     向量模型（0.5元/百万tokens，可选）
```

**RAG 流程**：用户提问 → 调用 embedding 接口向量化 → 与 `data/vectors.json` 中的预计算向量做余弦相似度检索 Top-K → 将知识片段注入 System Prompt → 调用 glm-4.7-flash 生成回答（带引用来源）。
**降级策略**：若向量缺失或 embedding 调用失败，自动切换为关键词（字符二元组）匹配检索，保证服务可用。

## 📁 目录结构

```
anti-fraud-agent/
├── api/
│   └── index.py              # FastAPI 应用（Render Web Service）
├── backend/                  # 离线工具（不参与线上部署）
│   ├── build_kb.py           # 知识库构建脚本（生成 vectors.json）
│   ├── requirements.txt      # 脚本依赖
│   └── knowledge/            # 知识源（可持续扩充）
│       ├── types/            # 十大高发诈骗类型（含案例）
│       ├── general.json      # 通用反诈常识
│       └── qa.json           # 常见问答
├── data/
│   └── vectors.json          # 预计算知识向量 + 结构化知识（构建产物）
├── public/                   # 前端静态文件
│   ├── index.html
│   ├── css/style.css
│   └── js/{ui.js, app.js}
├── requirements.txt          # 线上依赖（fastapi + requests + uvicorn）
├── render.yaml               # Render 部署配置
├── .env.example              # 环境变量示例
└── README.md
```

## 🚀 快速开始（本地开发）

### 1. 准备 API Key

前往 [智谱开放平台](https://bigmodel.cn/usercenter/proj-mgmt/apikeys) 注册并创建 API Key。

### 2. 配置环境变量

```powershell
# Windows PowerShell
copy .env.example .env
# 编辑 .env，填入 ZHIPU_API_KEY=你的Key
```

### 3. 构建知识库（可选但推荐）

```powershell
# 方式一：生成完整向量版（推荐，检索效果最好）
pip install -r backend/requirements.txt
python backend/build_kb.py

# 方式二：生成无向量初始版（检索走关键词降级）
python backend/build_kb.py --no-embed
```

### 4. 本地启动

```powershell
pip install -r requirements.txt

# 启动后端 API
python -m uvicorn api.index:app --reload --port 8000

# 启动前端静态服务器（另开一个 PowerShell 窗口）
python -m http.server 5500 --directory public

# 浏览器打开：http://127.0.0.1:5500/index.html?api=http://127.0.0.1:8000
```

## ☁️ 部署上线（GitHub + Render）

### 1. 推送到 GitHub

```powershell
git init
git add .
git commit -m "init: 反诈卫士 AI 反诈助手"
git branch -M main
git remote add origin https://github.com/<你的用户名>/anti-fraud-agent.git
git push -u origin main
```

### 2. 导入 Render

1. 打开 [render.com](https://render.com)，用 GitHub 账号登录
2. 点击 **New + → Web Service**
3. 连接 GitHub 账号，选择仓库 **`anti-fraud-agent`**
4. 环境（Environment）选 **Python**
5. Region 选离你最近的区域（如 `Oregon`、`Singapore`）
6. Render 会自动识别 `render.yaml`，构建命令和启动命令会自动填好：
   - **Build Command**：`pip install -r requirements.txt`
   - **Start Command**：`uvicorn api.index:app --host 0.0.0.0 --port $PORT`
7. 直接点 **Create Web Service**

### 3. 配置环境变量（关键步骤）

Render 项目 → **Environment Variables**：

| 变量名 | 值 | 说明 |
|--------|-----|------|
| `ZHIPU_API_KEY` | 你的智谱 API Key | ✅ 必填 |
| `LLM_MODEL` | `glm-4.5-flash` | 可选，默认免费模型（实测可用） |
| `RAG_TOP_K` | `5` | 可选，检索条数 |

添加完成后点击 **Save Changes**，Render 会自动重新部署。

### 4. 升级为向量检索（强烈推荐）

仓库初始自带的 `vectors.json` 是无向量版本（检索走关键词降级）。在本地执行一次构建并推送，即可启用向量检索：

```powershell
# PowerShell
$env:ZHIPU_API_KEY = "你的key"
python backend/build_kb.py        # 调用智谱 embedding-3，约几秒钟

git add data/vectors.json
git commit -m "feat: 知识库向量构建"
git push                          # Render 检测到推送会自动重新部署
```

> 成本参考：52 篇文档 × 约 300 字 ≈ 5 万 tokens ≈ **0.025 元**，几乎免费。

### 5. 验证部署

浏览器访问 `https://<你的域名>.onrender.com/api/health`，应返回：

```json
{
  "status": "ok",
  "api_key_configured": true,
  "kb_doc_count": 52,
  "kb_embedded": true,
  "retrieval_mode": "vector"
}
```

`retrieval_mode` 为 `vector` 表示向量检索已生效；`keyword` 表示当前为关键词降级模式（服务仍可用）。

## 🔧 环境变量总览

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `ZHIPU_API_KEY` | 无 | 智谱 API Key，**必需** |
| `ZHIPU_BASE_URL` | `https://open.bigmodel.cn/api/paas/v4` | API 地址（一般无需修改） |
| `LLM_MODEL` | `glm-4.5-flash` | 对话/研判模型（免费）；可换 `glm-4.7-flash`、`glm-4-flash-250414` 等 |
| `FALLBACK_LLM_MODELS` | `glm-4.7-flash,glm-4-flash-250414` | 备用免费模型链：主模型 429 限流时自动降级，保证可用性 |
| `LLM_TIMEOUT` | `30` | 单次 LLM 请求超时（秒） |
| `LLM_TOTAL_BUDGET` | `45` | 单次请求 LLM 环节总时间预算（秒） |
| `EMBEDDING_MODEL` | `embedding-3` | 向量模型 |
| `RAG_TOP_K` | `5` | 每次检索注入的知识条数（1-10） |

## 📚 如何扩充知识库

1. 在 `backend/knowledge/types/` 下**参照现有文件结构**新增 JSON（一个诈骗类型一个文件），或在 `qa.json` / `general.json` 中追加条目
2. 重新构建并推送：

```powershell
python backend/build_kb.py
git add backend/knowledge data/vectors.json
git commit -m "docs: 知识库更新"
git push
```

知识字段说明：`type` 类型名、`aliases` 别名（提升检索命中）、`profile` 类型简介、`victims` 易受骗人群、`tactics` 话术特征、`tips` 防骗要点、`cases[].{title,text}` 典型案例。

## ❓ 常见问题

- **前端能打开但 AI 无响应？** 访问 `/api/health` 查看 `api_key_configured` 是否为 `true`；为 `false` 说明 `ZHIPU_API_KEY` 未配置或未重新部署。
- **`retrieval_mode` 一直是 `keyword`？** `data/vectors.json` 里还没有向量，按「升级为向量检索」一节重新构建。
- **调用报 429 限流？** 已内置应对：主模型限流时自动退避重试并切换备用免费模型链（`glm-4.5-flash` → `glm-4-flash-250414`），全部失败才返回错误。免费模型高峰期（晚间）偶发限流属正常现象。
- **构建向量时报"余额不足"（错误码 1113）？** 智谱赠送额度通常不包含 `embedding-3`。两个选择：① 在智谱控制台充值少量金额（52 篇文档构建成本约 0.03 元）；② 暂不启用向量检索——项目已内置关键词降级检索（实测精准命中），网站功能完整可用。
- **`api_key_configured` 为 true 但聊天报 502？** 检查 Key 是否有效（智谱控制台），以及账户是否有免费额度。
- **数据隐私？** 用户提问内容仅用于实时调用智谱 API 生成回答，本项目不存储任何用户数据与对话记录。

## ⚖️ 免责声明

本项目为技术学习与反诈公益科普用途。AI 生成内容可能存在不准确之处，**不构成法律意见**；涉及资金安全，请以公安机关、96110 反诈专线及「国家反诈中心」APP 的官方指引为准。

## License

MIT

