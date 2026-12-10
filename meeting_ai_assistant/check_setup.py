"""起動前チェック。APIキー・ネットワーク・モデル名が正しいかを確かめる。

使い方: python check_setup.py
"""
import sys

import config


def main():
    ok = True
    print("=== Meeting AI Assistant 設定チェック ===")
    errs = config.config_errors()
    for e in errs:
        print("[NG]", e)
    if errs:
        return 1

    try:
        from openai import APIConnectionError, AuthenticationError
        client = config.get_client()
        available = {m.id for m in client.models.list()}
        print(f"[OK] APIキー有効・接続成功（利用可能モデル {len(available)} 件）")
    except AuthenticationError:
        print("[NG] APIキーが無効です。.env の OPENAI_API_KEY を確認してください。")
        return 1
    except APIConnectionError:
        print("[NG] api.openai.com に接続できません。社内プロキシ・ファイアウォールを確認してください。")
        return 1

    for label, name, keyword in [
        ("回答生成", config.CHAT_MODEL, "gpt"),
        ("Embedding", config.EMBED_MODEL, "embedding"),
        ("音声認識", config.TRANSCRIBE_MODEL, "transcribe"),
    ]:
        if name in available:
            print(f"[OK] {label}モデル: {name}")
        else:
            ok = False
            cands = sorted(m for m in available if keyword in m)[:15]
            print(f"[NG] {label}モデル '{name}' はこのアカウントで使えません。")
            print("     候補:", ", ".join(cands) or "(なし)")
    if "whisper-1" in available and config.TRANSCRIBE_MODEL not in available:
        print("     ※音声認識は whisper-1 でも動きます。")

    if ok:
        try:
            emb = client.embeddings.create(model=config.EMBED_MODEL, input=["接続テスト"])
            print(f"[OK] Embedding 試験呼び出し成功（{len(emb.data[0].embedding)}次元）")
            r = client.responses.create(model=config.CHAT_MODEL, input="「OK」とだけ返してください。")
            print(f"[OK] 回答生成 試験呼び出し成功: {r.output_text.strip()[:20]}")
        except Exception as e:
            ok = False
            print("[NG] 試験呼び出しに失敗:", e)

    print("=== 結果:", "すべてOK。streamlit run app.py で起動できます。" if ok else "NGの項目を直してください。")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
