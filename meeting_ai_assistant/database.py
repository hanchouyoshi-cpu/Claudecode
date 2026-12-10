"""質問・回答履歴（SQLite）。根拠資料も一緒に保存する。"""
import json
import sqlite3
from datetime import datetime

import config


def _connect():
    return sqlite3.connect(config.HISTORY_DB)


def init_db():
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        # 旧版のDBにも根拠・入力方法の列を追加する
        cols = {row[1] for row in conn.execute("PRAGMA table_info(history)")}
        if "sources_json" not in cols:
            conn.execute("ALTER TABLE history ADD COLUMN sources_json TEXT DEFAULT '[]'")
        if "input_type" not in cols:
            conn.execute("ALTER TABLE history ADD COLUMN input_type TEXT DEFAULT 'text'")
        if "model" not in cols:
            conn.execute("ALTER TABLE history ADD COLUMN model TEXT DEFAULT ''")


def save_history(question, answer, sources=None, input_type="text", model=""):
    sources = [
        {"source": s["source"], "location": s["location"], "distance": s.get("distance")}
        for s in (sources or [])
    ]
    with _connect() as conn:
        conn.execute(
            "INSERT INTO history (question, answer, created_at, sources_json, input_type, model)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (question, answer, datetime.now().isoformat(timespec="seconds"),
             json.dumps(sources, ensure_ascii=False), input_type, model),
        )


def get_history(limit=50, keyword=""):
    sql = "SELECT id, question, answer, created_at, sources_json, input_type FROM history"
    params = []
    if keyword:
        sql += " WHERE question LIKE ? OR answer LIKE ?"
        params += [f"%{keyword}%", f"%{keyword}%"]
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with _connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        {"id": r[0], "question": r[1], "answer": r[2], "created_at": r[3],
         "sources": json.loads(r[4] or "[]"), "input_type": r[5]}
        for r in rows
    ]
