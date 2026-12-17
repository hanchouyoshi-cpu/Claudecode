"""Meeting AI Assistant 画面（Streamlit）。

起動: streamlit run app.py
"""
import hashlib
import io
import logging
import traceback

import streamlit as st

import config

st.set_page_config(page_title="Meeting AI Assistant", page_icon="📚", layout="wide")

logging.basicConfig(
    filename=config.LOG_DIR / "app.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    encoding="utf-8",
)
log = logging.getLogger("meeting_ai")

# ------------------------------------------------------------ 設定チェック
errors = config.config_errors()
if errors:
    st.title("Meeting AI Assistant")
    for e in errors:
        st.error(e)
    st.info("設定を直したら、このページを再読み込み（F5）してください。")
    st.stop()

from openai import APIConnectionError, AuthenticationError, NotFoundError, RateLimitError  # noqa: E402

from database import get_history, init_db, save_history  # noqa: E402
from document_loader import LoaderError, load_document  # noqa: E402
from rag import add_document, delete_document, list_documents, search_documents, stream_answer  # noqa: E402

init_db()


def friendly_error(e):
    """よくあるエラーを、次に何をすればいいか分かる日本語に直す。"""
    log.error("%s\n%s", e, traceback.format_exc())
    if isinstance(e, AuthenticationError):
        return "APIキーが無効です。.env の OPENAI_API_KEY を確認してください。"
    if isinstance(e, NotFoundError):
        return (f"モデルが見つかりません（{e}）。check_setup.py を実行して、"
                ".env のモデル名を使えるものに変えてください。")
    if isinstance(e, RateLimitError):
        return "API の利用上限・残高不足・混雑のいずれかです。少し待つか、OpenAIの管理画面で残高を確認してください。"
    if isinstance(e, APIConnectionError):
        return "OpenAI に接続できません。ネットワーク（社内プロキシ・ファイアウォール）を確認してください。"
    if isinstance(e, LoaderError):
        return str(e)
    return f"予期しないエラー: {e}（詳細は logs/app.log）"


# ------------------------------------------------------------ サイドバー：資料管理
st.sidebar.header("資料管理")

with st.sidebar.form("upload_form", clear_on_submit=True):
    uploaded_files = st.file_uploader(
        "資料を登録（PDF / DOCX / XLSX）",
        type=["pdf", "docx", "xlsx", "xlsm"],
        accept_multiple_files=True,
    )
    submitted = st.form_submit_button("資料を登録する", type="primary")

if submitted:
    if not uploaded_files:
        st.sidebar.warning("資料を選択してください。")
    for file in uploaded_files or []:
        safe_name = file.name.replace("\\", "/").split("/")[-1]
        target = config.DOC_DIR / safe_name
        bar = st.sidebar.progress(0.0, text=f"{safe_name} を解析中…")
        try:
            target.write_bytes(file.getvalue())
            sections = load_document(target)
            for s in sections:
                if s.get("warning"):
                    st.sidebar.warning(f"{safe_name}: {s['warning']}")
            count = add_document(
                safe_name, sections,
                progress=lambda r, n=safe_name: bar.progress(r, text=f"{n} を登録中… {int(r * 100)}%"),
            )
            bar.empty()
            st.sidebar.success(f"{safe_name}: {count}件に分割して登録しました")
            log.info("registered %s chunks=%s", safe_name, count)
        except Exception as e:
            bar.empty()
            st.sidebar.error(f"{safe_name}: {friendly_error(e)}")

st.sidebar.subheader("登録済み資料")
docs = list_documents()
if not docs:
    st.sidebar.caption("まだ資料がありません。")
for d in docs:
    c1, c2 = st.sidebar.columns([5, 1])
    c1.markdown(f"**{d['source']}**  \n{d['chunks']}件・{d['registered_at'][:16].replace('T', ' ')}")
    if c2.button("🗑", key=f"del_{d['source']}", help="この資料を削除"):
        delete_document(d["source"])
        st.rerun()

st.sidebar.divider()
st.sidebar.caption(
    f"回答: {config.CHAT_MODEL}  \n検索: {config.EMBED_MODEL}  \n"
    f"音声: {config.TRANSCRIBE_MODEL}  \n足切り距離: {config.MAX_DISTANCE}"
)
st.sidebar.caption("Meeting AI Assistant v0.2")

# ------------------------------------------------------------ メイン
st.title("Meeting AI Assistant")
st.caption("会議中の確認用。回答は必ず根拠資料で確かめてから発言してください。")

left, right = st.columns([2, 1])

pending = None  # (質問, 入力方法)

with left:
    # --- 音声（録音が終わったら自動で文字起こし）
    audio = st.audio_input("🎤 マイクで質問（押して話し、もう一度押して終了）")
    if audio is not None:
        audio_bytes = audio.getvalue()
        digest = hashlib.sha1(audio_bytes).hexdigest()
        if st.session_state.get("last_audio") != digest:
            st.session_state["last_audio"] = digest
            try:
                with st.spinner("音声を文字に変換しています…"):
                    buf = io.BytesIO(audio_bytes)
                    buf.name = "question.wav"
                    transcript = config.get_client().audio.transcriptions.create(
                        model=config.TRANSCRIBE_MODEL, file=buf, language="ja",
                    )
                recognized = (transcript.text or "").strip()
                if recognized:
                    st.session_state["draft"] = recognized
                    pending = (recognized, "voice")
                else:
                    st.warning("音声を認識できませんでした。もう一度話すか、文字で入力してください。")
            except Exception as e:
                st.error(friendly_error(e))

    # --- テキスト
    with st.form("question_form"):
        question = st.text_area(
            "質問（音声認識の結果もここに入ります。直して再質問できます）",
            value=st.session_state.get("draft", ""),
            height=90,
            placeholder="例：月次報告書の提出期限は？",
        )
        ask = st.form_submit_button("AIに質問する（Ctrl+Enter）", type="primary")
    if ask:
        if question.strip():
            st.session_state["draft"] = question.strip()
            pending = (question.strip(), "text")
        else:
            st.warning("質問を入力してください。")

    st.divider()
    st.subheader("AI回答")

    if pending:
        q, input_type = pending
        st.markdown(f"**質問：** {q}")
        try:
            with st.spinner("資料を検索しています…"):
                sources = search_documents(q)
            answer = st.write_stream(stream_answer(q, sources))
            if isinstance(answer, list):
                answer = "".join(str(a) for a in answer)
            st.session_state["result"] = {"question": q, "answer": answer, "sources": sources}
            save_history(q, answer, sources, input_type=input_type, model=config.CHAT_MODEL)
        except Exception as e:
            st.error(friendly_error(e))
            st.session_state.pop("result", None)
    elif "result" in st.session_state:
        r = st.session_state["result"]
        st.markdown(f"**質問：** {r['question']}")
        st.markdown(r["answer"])

    result = st.session_state.get("result")
    if result:
        st.subheader("参照資料")
        if not result["sources"]:
            st.caption("関連する資料は見つかりませんでした。")
        for i, s in enumerate(result["sources"], start=1):
            with st.expander(f"[資料{i}] {s['source']}（{s['location']}）  距離 {s['distance']}"):
                st.text(s["text"])

with right:
    st.subheader("回答履歴")
    keyword = st.text_input("履歴を検索", placeholder="キーワード")
    for item in get_history(30, keyword.strip()):
        icon = "🎤" if item["input_type"] == "voice" else "⌨"
        with st.expander(f"{icon} {item['question'][:40]}"):
            st.caption(item["created_at"].replace("T", " "))
            st.markdown(item["answer"])
            if item["sources"]:
                st.caption("根拠: " + " ／ ".join(f"{s['source']}（{s['location']}）" for s in item["sources"]))
