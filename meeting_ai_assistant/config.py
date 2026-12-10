"""設定の一元管理。

パスはすべてこのファイルの場所を基準にした絶対パスにする。
（どのフォルダから起動しても同じ data フォルダを使うため）
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
DOC_DIR = DATA_DIR / "documents"
CHROMA_DIR = DATA_DIR / "chroma"
HISTORY_DB = DATA_DIR / "history.db"
LOG_DIR = BASE_DIR / "logs"

for _d in (DATA_DIR, DOC_DIR, CHROMA_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "gpt-6.2-sol").strip()
EMBED_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small").strip()
TRANSCRIBE_MODEL = os.getenv("OPENAI_TRANSCRIBE_MODEL", "gpt-transcribe").strip()

# 検索で何件の候補をAIに渡すか
TOP_K = int(os.getenv("TOP_K", "6"))
# 類似度の足切り（コサイン距離。0=完全一致、大きいほど無関係）。
# これより遠い候補はAIに渡さない。実資料で調整すること。
MAX_DISTANCE = float(os.getenv("MAX_DISTANCE", "0.75"))

COLLECTION_NAME = "meeting_knowledge"


def config_errors():
    """起動前に分かる設定ミスを日本語で返す。"""
    errors = []
    if not OPENAI_API_KEY:
        errors.append(
            ".env に OPENAI_API_KEY が設定されていません。"
            "（.env.example をコピーして .env を作り、キーを貼り付けてください）"
        )
    elif not OPENAI_API_KEY.startswith("sk-"):
        errors.append("OPENAI_API_KEY の形式が正しくない可能性があります（通常 sk- で始まります）。")
    return errors


def get_client():
    """OpenAIクライアント。通信エラー時は自動で3回まで再試行する。"""
    from openai import OpenAI

    return OpenAI(api_key=OPENAI_API_KEY, max_retries=3, timeout=60)
