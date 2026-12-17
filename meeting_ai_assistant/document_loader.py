"""PDF・Word・Excel の読み込み。

戻り値はすべて「セクション」のリスト:
    {"text": 本文, "location": 画面に出す位置情報, "heading": 見出し（無ければ空）}

元版からの主な変更点:
- Word: 表を読む（元版は doc.paragraphs だけで表が丸ごと抜けていた）
- Word: 見出し（第〇条・1.・(1)・見出しスタイル）ごとに段落をまとめる
- Excel: 1行ごとに「列名: 値」の形にする（ヘッダーなしだと意味が通らない）
- Excel: 結合セルの値を結合範囲全体に埋める
- PDF: 次ページの冒頭を少し付けて、ページまたぎの条項が割れにくくする
- PDF: 文字が取れない（スキャン画像）PDFは明示的にエラーにする
"""
import re
from pathlib import Path

import pymupdf
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook

# 「第3条」「第2章」「3.」「3.1」「(1)」「（1）」「１．」などを見出しとみなす
HEADING_RE = re.compile(
    r"^\s*("
    r"第[0-9０-９一二三四五六七八九十百]+[編章節条項款]"
    r"|[0-9０-９]+(\.[0-9０-９]+)*[\.．\s　]"
    r"|[（(][0-9０-９一二三四五六七八九十]+[)）]"
    r")"
)
SECTION_MAX_CHARS = 1200
PDF_CARRYOVER_CHARS = 300


class LoaderError(Exception):
    """利用者に見せる前提のエラー。"""


def _clean(text):
    return re.sub(r"[ \t　]+", " ", str(text)).strip()


# ---------------------------------------------------------------- PDF
def load_pdf(path):
    try:
        pdf = pymupdf.open(path)
    except Exception as e:
        raise LoaderError(f"PDFを開けません（破損・パスワード付きの可能性）: {e}")

    if pdf.needs_pass:
        raise LoaderError("パスワード付きPDFは登録できません。解除してから登録してください。")

    pages = [page.get_text("text").strip() for page in pdf]
    pdf.close()

    if not any(pages):
        raise LoaderError(
            "文字が取れませんでした。スキャン（画像）PDFの可能性があります。"
            "OCR済みPDFに変換してから登録してください。"
        )

    results = []
    for i, text in enumerate(pages):
        if not text:
            continue
        body = text
        # 次ページ冒頭を付け足す（ページをまたぐ条項対策）
        if i + 1 < len(pages) and pages[i + 1]:
            body += "\n（次ページへ続く）\n" + pages[i + 1][:PDF_CARRYOVER_CHARS]
        results.append({"text": body, "location": f"{i + 1}ページ", "heading": ""})

    empty = sum(1 for p in pages if not p)
    if empty:
        results[0]["warning"] = f"{empty}ページは文字が取れませんでした（画像ページの可能性）"
    return results


# ---------------------------------------------------------------- Word
def _iter_block_items(doc):
    """本文の段落と表を、文書に出てくる順番どおりに返す。"""
    body = doc.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, doc)
        elif tag == "tbl":
            yield Table(child, doc)


def _is_heading(paragraph):
    style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
    if style.startswith("heading") or style.startswith("見出し") or style == "title":
        return True
    text = paragraph.text.strip()
    return bool(text) and len(text) <= 60 and bool(HEADING_RE.match(text))


def _table_rows(table):
    """表を「列名: 値 / 列名: 値」の行に変換する。1行目をヘッダーとみなす。"""
    rows = []
    for row in table.rows:
        cells = []
        prev = None
        for cell in row.cells:
            # 横結合セルは同じセルが繰り返し返るので重複を除く
            if prev is not None and cell._tc is prev:
                continue
            prev = cell._tc
            cells.append(_clean(cell.text))
        rows.append(cells)
    if not rows:
        return []

    header = rows[0]
    has_header = len(rows) > 1 and all(h for h in header)
    out = []
    if not has_header:
        for cells in rows:
            line = " | ".join(c for c in cells if c)
            if line:
                out.append(line)
        return out

    for cells in rows[1:]:
        parts = []
        for h, v in zip(header, cells):
            if v:
                parts.append(f"{h}: {v}")
        if parts:
            out.append(" / ".join(parts))
    return out


def load_docx(path):
    try:
        doc = Document(path)
    except Exception as e:
        raise LoaderError(f"Wordファイルを開けません: {e}")

    results = []
    heading = ""
    buf = []
    buf_start = None
    para_no = 0
    table_no = 0

    def flush(end_no):
        nonlocal buf, buf_start
        if buf:
            loc = f"段落 {buf_start}" if buf_start == end_no else f"段落 {buf_start}〜{end_no}"
            if heading:
                loc = f"{heading[:30]} / {loc}"
            text = "\n".join(buf)
            if heading and not text.startswith(heading):
                text = f"{heading}\n{text}"
            results.append({"text": text, "location": loc, "heading": heading})
        buf = []
        buf_start = None

    for block in _iter_block_items(doc):
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                continue
            para_no += 1
            if _is_heading(block):
                flush(para_no - 1)
                heading = text
                buf_start = para_no
                buf = [text]
                continue
            if buf_start is None:
                buf_start = para_no
            buf.append(text)
            if sum(len(b) for b in buf) > SECTION_MAX_CHARS:
                flush(para_no)
        else:  # 表
            flush(para_no)
            table_no += 1
            rows = _table_rows(block)
            # 表は数行ずつまとめる（見出しを必ず付ける）
            chunk, start = [], 1
            for r_i, line in enumerate(rows, start=1):
                chunk.append(line)
                if sum(len(c) for c in chunk) > SECTION_MAX_CHARS:
                    _add_table_chunk(results, heading, table_no, start, r_i, chunk)
                    chunk, start = [], r_i + 1
            if chunk:
                _add_table_chunk(results, heading, table_no, start, len(rows), chunk)
    flush(para_no)
    return results


def _add_table_chunk(results, heading, table_no, start, end, lines):
    loc = f"表{table_no} {start}〜{end}行" if start != end else f"表{table_no} {start}行"
    if heading:
        loc = f"{heading[:30]} / {loc}"
    prefix = f"{heading}\n" if heading else ""
    results.append({"text": prefix + "\n".join(lines), "location": loc, "heading": heading})


# ---------------------------------------------------------------- Excel
def _sheet_matrix(sheet):
    """シートを2次元リストにし、結合セルの値を範囲全体に埋める。"""
    matrix = [list(row) for row in sheet.iter_rows(values_only=True)]
    for rng in sheet.merged_cells.ranges:
        value = sheet.cell(rng.min_row, rng.min_col).value
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                if r - 1 < len(matrix) and c - 1 < len(matrix[r - 1]):
                    matrix[r - 1][c - 1] = value
    return matrix


def _fmt(value):
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y/%m/%d") if not getattr(value, "hour", 0) else value.strftime("%Y/%m/%d %H:%M")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return _clean(value)


def load_xlsx(path):
    try:
        # read_only だと結合セル情報が取れないので通常モードで開く
        wb = load_workbook(path, data_only=True)
    except Exception as e:
        raise LoaderError(f"Excelファイルを開けません: {e}")

    results = []
    formula_none = 0
    for sheet in wb.worksheets:
        matrix = _sheet_matrix(sheet)
        # 最初に「値が2つ以上ある行」をヘッダー行とみなす
        header_idx = None
        for i, row in enumerate(matrix):
            values = [_fmt(v) for v in row if v not in (None, "")]
            # 値が2種類以上ある行をヘッダーとする（横結合の表題行は値が1種類なので除外）
            if len(set(values)) >= 2:
                header_idx = i
                break
        if header_idx is None:
            continue
        header = []
        for c, h in enumerate(matrix[header_idx]):
            name = _fmt(h) or f"列{c + 1}"
            header.append(name if name not in header else f"{name}({c + 1})")

        # ヘッダーより上（表題など）はシートの説明として扱う
        title_parts = []
        for row in matrix[:header_idx]:
            for v in row:
                v = _fmt(v)
                if v and v not in title_parts:  # 結合セルで同じ値が並ぶので重複を除く
                    title_parts.append(v)
        title = " ".join(title_parts)

        chunk, start = [], None
        for r_i in range(header_idx + 1, len(matrix)):
            row = matrix[r_i]
            parts = [f"{header[c]}: {_fmt(v)}" for c, v in enumerate(row) if c < len(header) and _fmt(v)]
            if not parts:
                continue
            if start is None:
                start = r_i + 1
            chunk.append(f"[{r_i + 1}行目] " + " / ".join(parts))
            last = r_i + 1
            if sum(len(c) for c in chunk) > SECTION_MAX_CHARS:
                _add_sheet_chunk(results, sheet.title, title, start, last, chunk)
                chunk, start = [], None
        if chunk:
            _add_sheet_chunk(results, sheet.title, title, start, last, chunk)

    wb.close()

    # 数式セルの計算結果が保存されていない（Excel以外で作成・保存された等）か検出
    try:
        wb_f = load_workbook(path)  # 数式そのものを読むモード
        wb_v = load_workbook(path, data_only=True)
        for ws_f in wb_f.worksheets:
            ws_v = wb_v[ws_f.title]
            for row in ws_f.iter_rows():
                for cell in row:
                    if cell.data_type == "f" and ws_v[cell.coordinate].value is None:
                        formula_none += 1
        wb_f.close()
        wb_v.close()
    except Exception:
        pass

    if results and formula_none:
        results[0]["warning"] = (
            f"計算結果が保存されていない数式セルが{formula_none}個あります（値が空として読まれます）。"
            "Excelで開いて上書き保存してから再登録してください。"
        )
    if not results:
        raise LoaderError("表として読めるデータが見つかりませんでした。")
    return results


def _add_sheet_chunk(results, sheet_title, title, start, end, lines):
    loc = f"シート: {sheet_title} / {start}行目" if start == end else f"シート: {sheet_title} / {start}〜{end}行目"
    head = f"シート: {sheet_title}" + (f"（{title}）" if title else "")
    results.append({"text": head + "\n" + "\n".join(lines), "location": loc, "heading": head})


# ---------------------------------------------------------------- 入口
def load_document(path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        return load_pdf(path)
    if ext == ".docx":
        return load_docx(path)
    if ext in (".xlsx", ".xlsm"):
        return load_xlsx(path)
    if ext in (".doc", ".xls"):
        raise LoaderError(f"旧形式（{ext}）は未対応です。Word/Excelで開いて .docx / .xlsx で保存し直してください。")
    raise LoaderError(f"未対応のファイル形式です: {ext}")
