# -*- coding: utf-8 -*-
"""
反诈卫士 API — FastAPI（部署于 Vercel Python Serverless Functions）

路由约定：所有端点均以 /api 为前缀，由 vercel.json 将 /api/(.*)
重写到本文件（api/index.py）承载。

环境变量（在 Vercel Project Settings -> Environment Variables 配置）:
  ZHIPU_API_KEY        智谱开放平台 API Key（必需）
  ZHIPU_BASE_URL       智谱 API 基础地址（默认 https://open.bigmodel.cn/api/paas/v4）
  LLM_MODEL            对话/分析模型（默认 glm-4.7-flash，免费）
  EMBEDDING_MODEL      向量模型（默认 embedding-3）
  RAG_TOP_K            检索条数（默认 5）
"""

import json
import math
import os
import re
import time
from pathlib import Path
from typing import List, Optional

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

app = FastAPI(
    title="反诈卫士 API",
    description="反诈骗智能问答 / 风险检测 / 知识库服务",
    version="1.0.0",
)

# 本地开发时前端端口与 API 不同源，放开 CORS；线上同域无影响
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 挂载静态前端文件（CSS/JS 等）
app.mount(
    "/static",
    StaticFiles(directory=str(Path(__file__).resolve().parent.parent / "public")),
    name="static",
)


@app.get("/")
async def root():
    """首页：返回前端聊天页面"""
    return FileResponse(str(Path(__file__).resolve().parent.parent / "public" / "index.html"))


# ---------------------------------------------------------------- 本地 .env 加载
def _load_dotenv():
    """本地开发便利：若无同名环境变量，则从项目根 .env 读取（线上环境不受影响）"""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())
    except Exception:  # noqa: BLE001
        pass


_load_dotenv()


# ---------------------------------------------------------------- 配置
ZHIPU_API_KEY = (os.environ.get("ZHIPU_API_KEY") or "").strip()
ZHIPU_BASE_URL = (os.environ.get("ZHIPU_BASE_URL") or
                  "https://open.bigmodel.cn/api/paas/v4").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL") or "glm-4.7-flash"
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL") or "embedding-3"
RAG_TOP_K = max(1, min(10, int(os.environ.get("RAG_TOP_K") or 5)))
# 免费模型高峰期常限流（1305），主模型 429 时自动切换备用模型链
FALLBACK_LLM_MODELS = [
    m.strip() for m in (os.environ.get("FALLBACK_LLM_MODELS")
                        or "glm-4.5-flash,glm-4-flash-250414").split(",")
    if m.strip()
]
LLM_RETRIES_PER_MODEL = int(os.environ.get("LLM_RETRIES_PER_MODEL") or 1)
LLM_TIMEOUT = int(os.environ.get("LLM_TIMEOUT") or 30)    # 单请求超时（秒）
LLM_TOTAL_BUDGET = int(os.environ.get("LLM_TOTAL_BUDGET") or 45)  # call_llm 总时间预算（秒），须小于 Vercel 函数时长上限
EMBED_TIMEOUT = 15        # 秒
MAX_CONTEXT_CHARS = 1200  # 单条知识注入 prompt 的最大长度

# 基于文件位置定位（Vercel 上工作目录即项目根，此写法两者兼容）
VECTORS_PATH = Path(__file__).resolve().parent.parent / "data" / "vectors.json"


# ---------------------------------------------------------------- 知识库
def _load_kb() -> dict:
    try:
        with open(VECTORS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {"meta": {}, "docs": [],
                "knowledge": {"types": [], "topics": [], "faqs": []}}


KB = _load_kb()
DOCS = [d for d in KB.get("docs", []) if d.get("text")]
HAS_VECTORS = any(d.get("embedding") for d in DOCS)
KB_DIM = int(KB.get("meta", {}).get("dimensions") or 0)


# ---------------------------------------------------------------- 请求模型
class ChatMessage(BaseModel):
    role: str = "user"
    content: str = ""


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    history: Optional[List[ChatMessage]] = None


class DetectRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


# ---------------------------------------------------------------- 检索
def cosine_similarity(a: list, b: list) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _grams(s: str) -> set:
    """轻量中文分词替代：提取词块 + 字符二元组"""
    tokens = re.findall(r"[a-zA-Z0-9\u4e00-\u9fa5]+", s.lower())
    grams = set()
    for t in tokens:
        if len(t) <= 2:
            grams.add(t)
        else:
            grams.update(t[i:i + 2] for i in range(len(t) - 1))
    return grams


def keyword_score(q_grams: set, text: str) -> float:
    t_grams = _grams(text)
    if not q_grams or not t_grams:
        return 0.0
    return len(q_grams & t_grams) / len(q_grams)


def embed_query(text: str):
    """查询向量：调用智谱 embedding 接口，失败返回 None（触发降级）"""
    if not ZHIPU_API_KEY or not KB_DIM:
        return None
    payload = {"model": EMBEDDING_MODEL, "input": [text]}
    if KB_DIM in (256, 512, 1024, 2048):
        payload["dimensions"] = KB_DIM
    try:
        resp = requests.post(
            f"{ZHIPU_BASE_URL}/embeddings",
            headers={"Authorization": f"Bearer {ZHIPU_API_KEY}",
                     "Content-Type": "application/json"},
            json=payload, timeout=EMBED_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()["data"][0]["embedding"]
    except Exception:  # noqa: BLE001
        return None


def retrieve(query: str, k: int = RAG_TOP_K) -> list:
    """RAG 检索：优先向量余弦相似度，失败自动降级为关键词匹配"""
    if not DOCS:
        return []

    # 1) 向量检索
    if HAS_VECTORS and ZHIPU_API_KEY:
        q_vec = embed_query(query)
        if q_vec:
            doc_vec = next(d["embedding"] for d in DOCS if d.get("embedding"))
            if len(q_vec) == len(doc_vec):
                scored = sorted(
                    ((cosine_similarity(q_vec, d["embedding"]), d)
                     for d in DOCS if d.get("embedding")),
                    key=lambda x: x[0], reverse=True,
                )[:k]
                return [{"id": d["id"], "kind": d["kind"], "type": d["type"],
                         "title": d["title"], "source": d["source"],
                         "text": d["text"], "score": round(s, 4)}
                        for s, d in scored]

    # 2) 关键词降级检索
    q_grams = _grams(query)
    scored = sorted(
        ((keyword_score(q_grams, f"{d.get('title', '')} {d.get('type', '')} {d['text']}"), d)
         for d in DOCS),
        key=lambda x: x[0], reverse=True,
    )
    hits = [{"id": d["id"], "kind": d["kind"], "type": d["type"],
             "title": d["title"], "source": d["source"],
             "text": d["text"], "score": round(s, 4)}
            for s, d in scored if s > 0][:k]
    return hits


# ---------------------------------------------------------------- LLM 调用
def _require_key():
    if not ZHIPU_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="服务端未配置 ZHIPU_API_KEY 环境变量。"
                   "请在 Vercel 项目 Settings -> Environment Variables 中添加后重新部署。",
        )


def call_llm(messages: list, temperature: float = 0.6,
             max_tokens: int = 1500) -> tuple:
    """调用 LLM：主模型 429 退避重试后自动切换备用免费模型链。
    返回 (回复文本, 实际使用的模型名)。"""
    models = [LLM_MODEL] + [m for m in FALLBACK_LLM_MODELS if m != LLM_MODEL]
    last_detail = "未知错误"
    started = time.time()

    for model in models:
        if time.time() - started > LLM_TOTAL_BUDGET:
            last_detail = "总时间预算耗尽"
            break
        for attempt in range(1, LLM_RETRIES_PER_MODEL + 1):
            try:
                resp = requests.post(
                    f"{ZHIPU_BASE_URL}/chat/completions",
                    headers={"Authorization": f"Bearer {ZHIPU_API_KEY}",
                             "Content-Type": "application/json"},
                    json={"model": model, "messages": messages,
                          "temperature": temperature,
                          "max_tokens": max_tokens},
                    timeout=LLM_TIMEOUT,
                )
            except requests.RequestException as e:
                last_detail = f"连接模型服务失败: {e}"
                time.sleep(1)
                continue

            if resp.status_code == 200:
                try:
                    content = resp.json()["choices"][0]["message"]["content"]
                    return (content, model)
                except (KeyError, IndexError, TypeError) as e:
                    raise HTTPException(status_code=502,
                                        detail=f"模型响应格式异常: {e}")

            try:
                detail = resp.json().get("error", {}).get("message",
                                                          resp.text[:200])
            except Exception:  # noqa: BLE001
                detail = resp.text[:200]

            if resp.status_code == 429:
                # 高峰限流：退避后重试当前模型
                last_detail = f"{model} 高峰限流: {detail}"
                time.sleep(min(2 * attempt, 4))
                continue

            if resp.status_code in (401, 403):
                # Key 无效：换模型也没用，直接报错
                raise HTTPException(
                    status_code=502,
                    detail=f"API Key 无效或无权限({resp.status_code}): {detail}")

            # 其他错误（400/5xx 等）：跳到下一个模型
            last_detail = f"{model} 返回错误({resp.status_code}): {detail}"
            break

    raise HTTPException(
        status_code=503,
        detail=f"模型服务繁忙（已尝试 {len(models)} 个模型），请稍后重试。"
               f"最后错误: {last_detail}")


def build_context(sources: list) -> str:
    if not sources:
        return "（本次未检索到直接相关的知识条目，请结合你的通用反诈知识谨慎回答）"
    parts = []
    for i, s in enumerate(sources, 1):
        text = s["text"]
        if len(text) > MAX_CONTEXT_CHARS:
            text = text[:MAX_CONTEXT_CHARS] + "……"
        parts.append(f"[{i}] 《{s['title']}》（{s['type']}｜{s['source']}）\n{text}")
    return "\n\n".join(parts)


def extract_json(text: str):
    """从模型输出中容错提取 JSON 对象"""
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    return None


# ---------------------------------------------------------------- Prompt
CHAT_SYSTEM_TEMPLATE = """你是"反诈卫士"，一位专业、耐心、值得信赖的反诈骗智能助手。

【回答规范】
1. 优先依据下方"参考资料"回答问题；引用时在相应句子末尾标注 [1]、[2] 等编号。
2. 资料未覆盖且你不确定的内容，如实说明无法确认，并建议用户拨打反诈专线 96110 咨询。
3. 分析可疑情况时，指出其符合哪些诈骗类型的典型话术特征，并给出具体、可操作的防范建议。
4. 使用简体中文，语气亲切自然，条理清晰，善用列表；回答适度精炼，不堆砌冗长说明。
5. 涉及转账汇款、验证码、屏幕共享、下载陌生APP 等高危行为时，必须明确给出警示。
6. 若判断用户可能正在被骗，第一时间建议：立即停止转账、拨打 96110 或 110、保存证据。
7. 不提供具体法律意见，法律问题建议咨询律师或报警。

【参考资料】（来自反诈知识库的检索结果）
{context}"""

DETECT_SYSTEM_TEMPLATE = """你是反诈骗风险检测引擎。用户将提交一段可疑内容（短信、聊天记录、话术、链接描述等），请结合参考资料进行研判，并只输出一个 JSON 对象，不要输出 JSON 以外的任何文字。

输出 JSON 结构如下：
{{
  "risk_level": "高风险|中风险|低风险|未见明显风险",
  "fraud_type": "命中的诈骗类型，如：刷单返利类、虚假投资理财类、冒充公检法类、冒充电商客服类、虚假贷款类、注销校园贷/虚假征信类、虚假购物类、冒充熟人类、婚恋交友类、游戏交易类；未命中已知类型则写：疑似其他可疑内容",
  "summary": "用一段话（80字以内）概括研判结论",
  "suspicious_points": ["可疑点1（尽量引用原文中的关键词句）", "可疑点2"],
  "advice": ["具体可操作的防范建议1", "建议2"]
}}

判定标准：
- 高风险：命中明确诈骗话术（要求转账/垫资/先交费、索要验证码、要求屏幕共享、诱导下载不明APP、冒充公检法恐吓、承诺保本高收益等）
- 中风险：存在可疑要素但未构成完整骗局（陌生链接、诱导脱离平台私下交易、无法核实的身份等）
- 低风险：疑似营销骚扰、夸大宣传或诱导消费
- 未见明显风险：普通正常内容

【参考资料】（来自反诈知识库的检索结果）
{context}"""


# ---------------------------------------------------------------- 端点
@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "llm_model": LLM_MODEL,
        "api_key_configured": bool(ZHIPU_API_KEY),
        "kb_doc_count": len(DOCS),
        "kb_embedded": HAS_VECTORS,
        "retrieval_mode": "vector" if (HAS_VECTORS and ZHIPU_API_KEY) else "keyword",
    }


@app.post("/api/chat")
def chat(req: ChatRequest):
    _require_key()
    sources = retrieve(req.message)
    system = CHAT_SYSTEM_TEMPLATE.replace("{context}", build_context(sources))

    messages = [{"role": "system", "content": system}]
    if req.history:
        for m in req.history[-8:]:  # 最多携带最近 8 条历史，控制 token
            if m.role in ("user", "assistant") and m.content:
                messages.append({"role": m.role, "content": m.content[:2000]})
    messages.append({"role": "user", "content": req.message})

    reply, used_model = call_llm(messages, temperature=0.6, max_tokens=1500)
    return {
        "reply": reply,
        "model": used_model,
        "sources": [{"title": s["title"], "type": s["type"],
                     "source": s["source"]} for s in sources],
    }


@app.post("/api/detect")
def detect(req: DetectRequest):
    _require_key()
    sources = retrieve(req.text)
    system = DETECT_SYSTEM_TEMPLATE.replace("{context}", build_context(sources))
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"请研判以下内容：\n\n{req.text}"},
    ]
    raw, used_model = call_llm(messages, temperature=0.2, max_tokens=1200)
    result = extract_json(raw)

    if not isinstance(result, dict):
        # 模型未按要求输出 JSON 时的兜底
        result = {
            "risk_level": "中风险",
            "fraud_type": "疑似其他可疑内容",
            "summary": (raw or "")[:200],
            "suspicious_points": [],
            "advice": ["如无法判断，请拨打反诈专线 96110 咨询。"],
        }

    result.setdefault("risk_level", "中风险")
    result.setdefault("fraud_type", "疑似其他可疑内容")
    result.setdefault("summary", "")
    result.setdefault("suspicious_points", [])
    result.setdefault("advice", [])

    result["model"] = used_model
    result["sources"] = [{"title": s["title"], "type": s["type"],
                          "source": s["source"]} for s in sources]
    return result


@app.get("/api/knowledge")
def knowledge():
    k = KB.get("knowledge", {})
    return {
        "types": k.get("types", []),
        "topics": k.get("topics", []),
        "faqs": k.get("faqs", []),
        "meta": KB.get("meta", {}),
        "kb_doc_count": len(DOCS),
    }

