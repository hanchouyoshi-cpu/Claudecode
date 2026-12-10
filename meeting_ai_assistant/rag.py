"""資料のベクトル化・検索・回答生成。

元版からの主な変更点:
- 保存先を絶対パスに（起動フォルダに左右されない）
- 距離をコサイン距離にし、MAX_DISTANCE より遠い候補は捨てる（無関係な資料をAIに渡さない）
- 再登録は「新データのベクトル化が全部成功してから旧データを消す」順にした（途中失敗で資料が消えない）
- 資料一覧・削除の関数を追加
- 回答をストリーミング（1文字目が早く出る）
- 空DB時の検索エラーを最初から回避
"""
import hashlib
from datetime import datetime

import chromadb

import config

SYSTEM_PROMPT = """あなたは建物の維持管理業務の会議を支援するAIです。
以下の【参照資料】だけを根拠として、日本語で回答してください。

【ルール】
1. 参照資料に書かれていない内容を事実として断定しない。
2. 根拠が見当たらない場合は「資料内に記載を確認できません」とだけ答え、推測で埋めない。
3. 資料間で矛盾があれば、どの資料とどの資料が食い違うかを明示する。
4. 推測を述べる場合は「（推測）」と明記し、資料に明記された事実と区別する。
5. 期限・数値・回数・提出先・責任者などの条件は省略せず、資料の表現のまま書く。
6. 会議中に読めるよう、最初の1〜2行で結論を書き、その後に補足を書く。
7. 文ごとに根拠の資料番号を [資料1] のように付ける。番号は【参照資料】に付いている番号だけを使う。
"""

_collection = None


def get_collection():
    global _collection
    if _collection is None:
        db = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        _collection = db.get_or_create_collection(
            name=config.COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


def _doc_id(filename):
    return hashlib.sha1(filename.encode("utf-8")).hexdigest()[:12]


def split_text(text, chunk_size=1000, overlap=150):
    text = text.strip()
    if len(text) <= chunk_size:
        return [text] if text else []
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return chunks


def embed_texts(texts):
    client = config.get_client()
    response = client.embeddings.create(model=config.EMBED_MODEL, input=texts)
    return [item.embedding for item in response.data]


def add_document(filename, sections, progress=None):
    """資料を登録（同名があれば置き換え）。登録したチャンク数を返す。"""
    collection = get_collection()
    doc_id = _doc_id(filename)
    registered_at = datetime.now().isoformat(timespec="seconds")

    texts, metadatas = [], []
    for section in sections:
        heading = section.get("heading", "")
        for i, chunk in enumerate(split_text(section["text"])):
            # 長い節を分割したとき、2つ目以降にも見出しを付けて文脈を残す
            if i > 0 and heading and not chunk.startswith(heading):
                chunk = f"{heading}\n…{chunk}"
            texts.append(chunk)
            metadatas.append({
                "source": filename,
                "doc_id": doc_id,
                "location": section["location"],
                "registered_at": registered_at,
            })
    if not texts:
        return 0

    # 1) まず全部ベクトル化する（ここで失敗しても旧データは無傷）
    embeddings = []
    batch_size = 100
    for start in range(0, len(texts), batch_size):
        embeddings.extend(embed_texts(texts[start:start + batch_size]))
        if progress:
            progress(min(start + batch_size, len(texts)) / len(texts))

    # 2) 旧データを消して 3) 新データを入れる
    collection.delete(where={"doc_id": doc_id})
    ids = [f"{doc_id}-{i:05d}" for i in range(len(texts))]
    for start in range(0, len(texts), batch_size):
        collection.add(
            ids=ids[start:start + batch_size],
            documents=texts[start:start + batch_size],
            embeddings=embeddings[start:start + batch_size],
            metadatas=metadatas[start:start + batch_size],
        )
    return len(texts)


def list_documents():
    """登録済み資料の一覧: [{"source", "chunks", "registered_at"}]"""
    collection = get_collection()
    if collection.count() == 0:
        return []
    data = collection.get(include=["metadatas"])
    docs = {}
    for meta in data["metadatas"]:
        d = docs.setdefault(meta["source"], {"source": meta["source"], "chunks": 0,
                                             "registered_at": meta.get("registered_at", "")})
        d["chunks"] += 1
    return sorted(docs.values(), key=lambda d: d["source"])


def delete_document(filename):
    get_collection().delete(where={"doc_id": _doc_id(filename)})
    path = config.DOC_DIR / filename
    if path.exists():
        path.unlink()


def search_documents(question, top_k=None, max_distance=None):
    """関連チャンクを返す。距離が遠すぎるものは除外する。"""
    top_k = top_k or config.TOP_K
    max_distance = config.MAX_DISTANCE if max_distance is None else max_distance
    collection = get_collection()
    count = collection.count()
    if count == 0:
        return []

    embedding = embed_texts([question])[0]
    result = collection.query(query_embeddings=[embedding], n_results=min(top_k, count))
    if not result["documents"] or not result["documents"][0]:
        return []

    contexts = []
    for text, meta, dist in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
        if dist > max_distance:
            continue
        contexts.append({
            "text": text,
            "source": meta["source"],
            "location": meta["location"],
            "distance": round(float(dist), 3),
        })
    return contexts


def build_prompt(question, contexts):
    refs = []
    for i, item in enumerate(contexts, start=1):
        refs.append(
            f"[資料{i}]\nファイル: {item['source']}\n位置: {item['location']}\n内容:\n{item['text']}"
        )
    return "【参照資料】\n" + "\n\n".join(refs) + f"\n\n【質問】\n{question}"


NOT_FOUND = "資料内に記載を確認できません。（登録資料に関連する箇所が見つかりませんでした）"


def stream_answer(question, contexts):
    """回答を少しずつ返すジェネレーター（st.write_stream 用）。"""
    if not contexts:
        yield NOT_FOUND
        return
    client = config.get_client()
    stream = client.responses.create(
        model=config.CHAT_MODEL,
        instructions=SYSTEM_PROMPT,
        input=build_prompt(question, contexts),
        stream=True,
    )
    for event in stream:
        if event.type == "response.output_text.delta":
            yield event.delta
        elif event.type == "error":
            raise RuntimeError(getattr(event, "message", "回答生成中にエラーが発生しました"))


def generate_answer(question):
    """ストリーミングを使わない版（テストや別画面用）。(回答, 根拠) を返す。"""
    contexts = search_documents(question)
    return "".join(stream_answer(question, contexts)), contexts
