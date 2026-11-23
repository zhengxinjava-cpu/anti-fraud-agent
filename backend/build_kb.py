#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
反诈知识库构建脚本（离线运行，不参与线上部署）

将 backend/knowledge/ 下的结构化知识（诈骗类型、案例、常识、FAQ）
组装为检索文档，并可选调用智谱 Embedding-3 接口预计算向量，
输出 data/vectors.json 供 API 端检索使用。

用法:
  1) 生成"无向量"初始版本（API 端会自动降级为关键词检索）:
     python backend/build_kb.py --no-embed

  2) 生成完整向量版本（推荐，检索效果更好）:
     Windows:      set ZHIPU_API_KEY=你的key && python backend/build_kb.py
     macOS/Linux:  export ZHIPU_API_KEY=你的key && python backend/build_kb.py

可选参数:
  --dim N       向量维度: 256/512/1024/2048，默认 1024
  --out PATH    输出路径，默认 data/vectors.json
  --api-key K   智谱 API Key（也可用环境变量 ZHIPU_API_KEY）
"""

import argparse
import datetime
import json
import os
import sys
import time
from pathlib import Path

try:
    import requests
except ImportError:
    requests = None

ROOT = Path(__file__).resolve().parent.parent          # 项目根目录
KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge"
TYPES_DIR = KNOWLEDGE_DIR / "types"
EMBED_API = "https://open.bigmodel.cn/api/paas/v4/embeddings"
EMBED_MODEL = "embedding-3"
BATCH_SIZE = 10  # 智谱单次数组上限 64 条，保守分批
MAX_RETRY = 3


def load_json(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 组装文档
def build_type_docs(data: dict, file_stem: str) -> list:
    """每个诈骗类型文件 -> 1 个类型科普文档 + N 个案例文档"""
    docs = []
    alias_str = "、".join(data.get("aliases", []))
    tactics = "\n".join(f"- {t}" for t in data.get("tactics", []))
    tips = "\n".join(f"- {t}" for t in data.get("tips", []))

    profile_text = (
        f"【诈骗类型】{data['type']}"
        + (f"（别名：{alias_str}）" if alias_str else "")
        + f"\n【风险等级】{data.get('risk_level', '高发')}"
        + f"\n【类型简介】{data['profile']}"
        + f"\n【易受骗人群】{data.get('victims', '')}"
        + f"\n【常见话术特征】\n{tactics}"
        + f"\n【防骗要点】\n{tips}"
    )
    docs.append({
        "id": f"{file_stem}-profile",
        "kind": "type_profile",
        "type": data["type"],
        "title": f"{data['type']} · 类型科普",
        "source": "反诈知识库",
        "text": profile_text,
        "embedding": None,
    })

    for i, case in enumerate(data.get("cases", []), 1):
        case_text = (
            f"【典型案例】{case['title']}（{data['type']}）\n{case['text']}"
            f"\n【该类型常见话术】\n{tactics}"
            f"\n【防骗要点】\n{tips}"
        )
        docs.append({
            "id": f"{file_stem}-case-{i:02d}",
            "kind": "case",
            "type": data["type"],
            "title": case["title"],
            "source": "反诈知识库·典型案例",
            "text": case_text,
            "embedding": None,
        })
    return docs


def build_general_docs(data: dict) -> list:
    docs = []
    for i, topic in enumerate(data.get("topics", []), 1):
        docs.append({
            "id": f"general-{i:02d}",
            "kind": "topic",
            "type": data.get("type", "通用反诈常识"),
            "title": topic["title"],
            "source": "反诈知识库·通用常识",
            "text": f"【{topic['title']}】\n{topic['text']}",
            "embedding": None,
        })
    return docs


def build_qa_docs(items: list) -> list:
    docs = []
    for i, item in enumerate(items, 1):
        docs.append({
            "id": f"qa-{i:02d}",
            "kind": "qa",
            "type": "常见问答",
            "title": item["q"],
            "source": "反诈知识库·常见问答",
            "text": f"【问】{item['q']}\n【答】{item['a']}",
            "embedding": None,
        })
    return docs


# ---------------------------------------------------------------- 向量化
def embed_texts(texts: list, api_key: str, dim: int) -> list:
    """分批调用智谱 Embedding API，返回向量列表（顺序与 texts 对齐）"""
    if requests is None:
        raise RuntimeError("缺少 requests 库，请先执行: pip install requests")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    vectors = []
    total = len(texts)
    for start in range(0, total, BATCH_SIZE):
        chunk = texts[start:start + BATCH_SIZE]
        payload = {"model": EMBED_MODEL, "input": chunk, "dimensions": dim}
        last_err = None
        for attempt in range(1, MAX_RETRY + 1):
            try:
                resp = requests.post(EMBED_API, headers=headers,
                                     json=payload, timeout=60)
                resp.raise_for_status()
                data = resp.json()["data"]
                data.sort(key=lambda d: d.get("index", 0))
                vectors.extend([item["embedding"] for item in data])
                last_err = None
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                print(f"  第 {attempt} 次请求失败: {e}")
                if attempt < MAX_RETRY:
                    time.sleep(2 * attempt)
        if last_err is not None:
            raise RuntimeError(
                f"向量化批次失败（文本 {start + 1}-{start + len(chunk)}）: {last_err}")
        print(f"  向量化进度: {min(start + BATCH_SIZE, total)}/{total}")
    return vectors


# ---------------------------------------------------------------- 主流程
def main() -> int:
    parser = argparse.ArgumentParser(description="反诈知识库构建脚本")
    parser.add_argument("--no-embed", action="store_true",
                        help="不调用 embedding API，生成无向量初始版本")
    parser.add_argument("--dim", type=int, default=1024,
                        choices=[256, 512, 1024, 2048],
                        help="向量维度，默认 1024")
    parser.add_argument("--out", type=str,
                        default=str(ROOT / "data" / "vectors.json"),
                        help="输出文件路径")
    parser.add_argument("--api-key", type=str, default="",
                        help="智谱 API Key（默认读环境变量 ZHIPU_API_KEY）")
    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("ZHIPU_API_KEY", "")

    if not TYPES_DIR.exists():
        print(f"[错误] 知识目录不存在: {TYPES_DIR}")
        return 1

    # 1. 加载知识
    docs = []
    knowledge_types = []
    for tf in sorted(TYPES_DIR.glob("*.json")):
        data = load_json(tf)
        docs.extend(build_type_docs(data, tf.stem))
        knowledge_types.append(data)
        print(f"[加载] {tf.name}: {data['type']} "
              f"({1 + len(data.get('cases', []))} 篇文档)")

    general = load_json(KNOWLEDGE_DIR / "general.json")
    docs.extend(build_general_docs(general))
    print(f"[加载] general.json: {len(general.get('topics', []))} 篇通用常识")

    faqs = load_json(KNOWLEDGE_DIR / "qa.json")
    docs.extend(build_qa_docs(faqs))
    print(f"[加载] qa.json: {len(faqs)} 条问答")

    print(f"[汇总] 共 {len(docs)} 篇检索文档")

    # 2. 向量化
    embedded = False
    if not args.no_embed:
        if not api_key:
            print("[错误] 未提供 API Key。请设置环境变量 ZHIPU_API_KEY，"
                  "或使用 --api-key 参数。也可先运行 --no-embed 生成初始版本。")
            return 1
        print(f"[向量化] 模型={EMBED_MODEL} 维度={args.dim} ...")
        texts = [d["text"] for d in docs]
        vectors = embed_texts(texts, api_key, args.dim)
        for d, v in zip(docs, vectors):
            d["embedding"] = v
        embedded = True
        print("[向量化] 完成")
    else:
        print("[提示] --no-embed 模式：向量留空，线上检索将自动降级为关键词匹配")

    # 3. 输出
    output = {
        "meta": {
            "built_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "embedding_model": EMBED_MODEL if embedded else None,
            "dimensions": args.dim if embedded else 0,
            "doc_count": len(docs),
            "embedded": embedded,
        },
        "docs": docs,
        "knowledge": {
            "types": knowledge_types,
            "topics": general.get("topics", []),
            "faqs": faqs,
        },
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False)

    size_kb = out_path.stat().st_size / 1024
    print(f"[输出] {out_path} ({size_kb:.1f} KB)")
    print("[完成] 知识库构建成功！")
    return 0


if __name__ == "__main__":
    sys.exit(main())
