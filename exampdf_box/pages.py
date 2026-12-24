"""卷小助 ExamPDF — 页面工坊与考试打印增强引擎。

提供 PDF 合并、按区间/等分拆分、可视化删页与旋转、A3 双栏矢量无损切 A4、
以及 A4 二合一/四合一省纸拼版等功能，所有输出均做字体子集化与压缩优化。
"""

from __future__ import annotations

import inspect
import os
import re
import tempfile
from pathlib import Path
from typing import Callable

import pymupdf as fitz
from PIL import Image

# 标准 A4 尺寸（单位：pt，72 pt = 1 inch）
A4_WIDTH: float = 595.28
A4_HEIGHT: float = 841.89

ProgressCallback = Callable[..., None] | None


def _emit_progress(
    progress_cb: ProgressCallback,
    current: int,
    total: int,
    message: str = "",
) -> None:
    """兼容 1 参(percent)、2 参(current, total)、3 参(current, total, msg) 进度回调。"""
    if progress_cb is None:
        return
    safe_total = max(total, 1)
    try:
        sig = inspect.signature(progress_cb)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        ]
        has_varargs = any(
            p.kind == inspect.Parameter.VAR_POSITIONAL
            for p in sig.parameters.values()
        )
        if has_varargs or len(params) >= 3:
            progress_cb(current, safe_total, message)
        elif len(params) == 2:
            progress_cb(current, safe_total)
        elif len(params) == 1:
            progress_cb(int(round(current / safe_total * 100)))
        else:
            progress_cb()
    except (TypeError, ValueError):
        try:
            progress_cb(current, safe_total)
        except TypeError:
            progress_cb(int(round(current / safe_total * 100)))


def _safe_save_pdf(doc: fitz.Document, output_pdf: str | Path) -> Path:
    """字体子集化 + 高压缩保存，并采用同目录临时文件原子替换避免原地覆盖冲突。"""
    out_path = Path(output_pdf).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        doc.subset_fonts()
    except Exception:
        pass

    fd, tmp_name = tempfile.mkstemp(
        prefix=".exampdf_tmp_", suffix=".pdf", dir=str(out_path.parent)
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        doc.save(str(tmp_path), garbage=4, deflate=True)
        os.replace(str(tmp_path), str(out_path))
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    return out_path


def get_pdf_page_count(pdf_path: str) -> int:
    """获取 PDF 总页数。"""
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")
    with fitz.open(str(path)) as doc:
        return len(doc)


def get_pdf_page_thumbnails(
    pdf_path: str, max_width: int = 180
) -> list[Image.Image]:
    """逐页渲染 PDF 缩略图，返回 Pillow RGB Image 列表。"""
    if max_width <= 0:
        raise ValueError("缩略图宽度 max_width 必须大于 0。")
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    thumbs: list[Image.Image] = []
    with fitz.open(str(path)) as doc:
        for page in doc:
            rect = page.rect
            scale = max_width / max(rect.width, 1.0)
            scale = max(0.05, min(scale, 3.0))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            thumbs.append(img)
    return thumbs


def parse_page_ranges(ranges_expr: str, total_pages: int) -> list[list[int]]:
    """解析页码范围表达式（如 '1-3, 5, 8-10'）为 0 基页码分组列表并校验越界。"""
    if total_pages <= 0:
        raise ValueError("PDF 总页数必须大于 0。")
    if not ranges_expr or not ranges_expr.strip():
        raise ValueError("页码范围不能为空，请输入如 '1-3, 5, 8-10'。")

    normalized = (
        ranges_expr.replace("，", ",")
        .replace("；", ",")
        .replace(";", ",")
        .replace("～", "-")
        .replace("~", "-")
        .replace("—", "-")
        .replace("–", "-")
        .replace("到", "-")
    )
    tokens = [tok.strip() for tok in normalized.split(",") if tok.strip()]
    if not tokens:
        raise ValueError("未解析到有效页码范围，请输入如 '1-3, 5, 8-10'。")

    groups: list[list[int]] = []
    for tok in tokens:
        if "-" in tok:
            match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", tok)
            if not match:
                raise ValueError(f"页码区间格式不正确：'{tok}'（示例：1-3）")
            start_1 = int(match.group(1))
            end_1 = int(match.group(2))
            if start_1 < 1 or end_1 < 1 or start_1 > total_pages or end_1 > total_pages:
                raise ValueError(
                    f"页码区间 '{tok}' 超出范围（当前 PDF 共 {total_pages} 页）。"
                )
            if start_1 > end_1:
                raise ValueError(f"页码区间起始页大于结束页：'{tok}'。")
            groups.append(list(range(start_1 - 1, end_1)))
        else:
            if not re.fullmatch(r"\d+", tok):
                raise ValueError(f"页码格式不正确：'{tok}'（必须为正整数）")
            page_1 = int(tok)
            if page_1 < 1 or page_1 > total_pages:
                raise ValueError(
                    f"页码 {page_1} 超出范围（当前 PDF 共 {total_pages} 页）。"
                )
            groups.append([page_1 - 1])

    return groups


def merge_pdfs(
    pdf_paths: list[str], output_pdf: str, progress_cb: ProgressCallback = None
) -> dict:
    """将多个 PDF 按顺序合并为一个 PDF。"""
    if not pdf_paths:
        raise ValueError("请至少提供一个待合并的 PDF 文件。")

    resolved_inputs: list[Path] = []
    for p in pdf_paths:
        path = Path(p)
        if not path.is_file():
            raise FileNotFoundError(f"找不到待合并文件：{p}")
        resolved_inputs.append(path)

    total = len(resolved_inputs)
    out_doc = fitz.open()
    try:
        for idx, path in enumerate(resolved_inputs, start=1):
            with fitz.open(str(path)) as src:
                out_doc.insert_pdf(src)
            _emit_progress(progress_cb, idx, total, f"已合并 {path.name}")

        total_pages = len(out_doc)
        out_path = _safe_save_pdf(out_doc, output_pdf)
    finally:
        out_doc.close()

    return {
        "pages": total_pages,
        "output_path": str(out_path),
        "output_bytes": out_path.stat().st_size,
    }


def split_pdf_by_ranges(
    pdf_path: str,
    output_dir: str,
    ranges_expr: str,
    progress_cb: ProgressCallback = None,
) -> list[str]:
    """按页码区间表达式将 PDF 拆分为多个独立 PDF。"""
    src_path = Path(pdf_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    out_dir = Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs: list[str] = []
    with fitz.open(str(src_path)) as src_doc:
        groups = parse_page_ranges(ranges_expr, len(src_doc))
        total = len(groups)
        stem = src_path.stem

        for idx, pages in enumerate(groups, start=1):
            first_p = pages[0] + 1
            last_p = pages[-1] + 1
            suffix = f"p{first_p}" if first_p == last_p else f"p{first_p}-{last_p}"
            out_file = out_dir / f"{stem}_part{idx:02d}_{suffix}.pdf"

            part_doc = fitz.open()
            try:
                if pages == list(range(pages[0], pages[-1] + 1)):
                    part_doc.insert_pdf(src_doc, from_page=pages[0], to_page=pages[-1])
                else:
                    for pno in pages:
                        part_doc.insert_pdf(src_doc, from_page=pno, to_page=pno)
                saved = _safe_save_pdf(part_doc, out_file)
                outputs.append(str(saved))
            finally:
                part_doc.close()

            _emit_progress(progress_cb, idx, total, f"已导出 {out_file.name}")

    return outputs


def split_pdf_every_n(
    pdf_path: str,
    output_dir: str,
    n: int,
    progress_cb: ProgressCallback = None,
) -> list[str]:
    """按固定每 N 页将 PDF 均匀拆分为多个 PDF。"""
    if n < 1:
        raise ValueError("每份页数 n 必须为大于等于 1 的整数。")

    src_path = Path(pdf_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    out_dir = Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs: list[str] = []
    with fitz.open(str(src_path)) as src_doc:
        total_pages = len(src_doc)
        if total_pages == 0:
            raise ValueError("源 PDF 为空，没有可拆分的页面。")

        chunks = [
            (start, min(start + n - 1, total_pages - 1))
            for start in range(0, total_pages, n)
        ]
        total_chunks = len(chunks)
        stem = src_path.stem

        for idx, (start, end) in enumerate(chunks, start=1):
            suffix = f"p{start + 1}" if start == end else f"p{start + 1}-{end + 1}"
            out_file = out_dir / f"{stem}_part{idx:02d}_{suffix}.pdf"

            part_doc = fitz.open()
            try:
                part_doc.insert_pdf(src_doc, from_page=start, to_page=end)
                saved = _safe_save_pdf(part_doc, out_file)
                outputs.append(str(saved))
            finally:
                part_doc.close()

            _emit_progress(progress_cb, idx, total_chunks, f"已导出 {out_file.name}")

    return outputs


def edit_pdf_pages(
    pdf_path: str,
    output_pdf: str,
    page_specs: list[tuple[int, int]],
    progress_cb: ProgressCallback = None,
) -> dict:
    """按 page_specs 重排、删页与顺时针旋转页面。

    Args:
        pdf_path: 源 PDF 路径。
        output_pdf: 输出 PDF 路径。
        page_specs: [(原0基页码, 顺时针增量旋转角度 0/90/180/270), ...]。
        progress_cb: 可选进度回调。
    """
    if not page_specs:
        raise ValueError("至少需要保留 1 页，page_specs 不能为空。")

    src_path = Path(pdf_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    total = len(page_specs)
    with fitz.open(str(src_path)) as src_doc:
        src_total = len(src_doc)
        for pno, angle in page_specs:
            if pno < 0 or pno >= src_total:
                raise ValueError(
                    f"页码索引 {pno} 越界（有效范围 0 ~ {src_total - 1}）。"
                )
            if angle % 90 != 0:
                raise ValueError(f"旋转角度必须为 90 的倍数，当前为：{angle}")

        out_doc = fitz.open()
        try:
            for idx, (pno, angle) in enumerate(page_specs, start=1):
                out_doc.insert_pdf(src_doc, from_page=pno, to_page=pno)
                rot = angle % 360
                if rot != 0:
                    page = out_doc[-1]
                    page.set_rotation((page.rotation + rot) % 360)
                _emit_progress(progress_cb, idx, total, f"正在处理第 {idx}/{total} 页")

            out_pages = len(out_doc)
            out_path = _safe_save_pdf(out_doc, output_pdf)
        finally:
            out_doc.close()

    return {
        "pages": out_pages,
        "output_path": str(out_path),
        "output_bytes": out_path.stat().st_size,
    }


def split_a3_to_a4(
    pdf_path: str,
    output_pdf: str,
    right_to_left: bool = False,
    progress_cb: ProgressCallback = None,
) -> dict:
    """将横向双栏页面（如 A3 试卷）矢量无损居中竖切为两张标准 A4 竖页。

    普通竖页（width <= height）原样保留并等比居中适配至标准 A4 竖页。
    """
    src_path = Path(pdf_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    a4_rect = fitz.Rect(0, 0, A4_WIDTH, A4_HEIGHT)
    split_sheets = 0

    with fitz.open(str(src_path)) as src_doc:
        total = len(src_doc)
        if total == 0:
            raise ValueError("源 PDF 为空，没有可处理的页面。")

        out_doc = fitz.open()
        try:
            for idx, page in enumerate(src_doc, start=1):
                pno = idx - 1
                rect = page.rect
                if rect.width > rect.height:
                    split_sheets += 1
                    mid_x = rect.x0 + rect.width / 2.0
                    left_clip = fitz.Rect(rect.x0, rect.y0, mid_x, rect.y1)
                    right_clip = fitz.Rect(mid_x, rect.y0, rect.x1, rect.y1)
                    clips = (
                        [right_clip, left_clip]
                        if right_to_left
                        else [left_clip, right_clip]
                    )
                    for clip_rect in clips:
                        dst_page = out_doc.new_page(width=A4_WIDTH, height=A4_HEIGHT)
                        dst_page.show_pdf_page(
                            a4_rect,
                            src_doc,
                            pno,
                            clip=clip_rect,
                            keep_proportion=True,
                        )
                else:
                    dst_page = out_doc.new_page(width=A4_WIDTH, height=A4_HEIGHT)
                    dst_page.show_pdf_page(
                        a4_rect,
                        src_doc,
                        pno,
                        keep_proportion=True,
                    )

                _emit_progress(progress_cb, idx, total, f"已切分第 {idx}/{total} 页")

            out_pages = len(out_doc)
            out_path = _safe_save_pdf(out_doc, output_pdf)
        finally:
            out_doc.close()

    return {
        "pages": out_pages,
        "input_pages": total,
        "split_sheets": split_sheets,
        "output_path": str(out_path),
        "output_bytes": out_path.stat().st_size,
    }


def impose_a4(
    pdf_path: str,
    output_pdf: str,
    per_sheet: int = 2,
    draw_cut_lines: bool = True,
    progress_cb: ProgressCallback = None,
) -> dict:
    """A4 二合一（横向 A4 左右 2 页）或四合一（竖向 A4 2x2 排 4 页）无损缩印拼版。"""
    if per_sheet not in (2, 4):
        raise ValueError("per_sheet 仅支持 2（二合一）或 4（四合一）。")

    src_path = Path(pdf_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    margin = 12.0
    gutter = 14.0
    cut_color = (0.72, 0.72, 0.72)

    if per_sheet == 2:
        sheet_w, sheet_h = A4_HEIGHT, A4_WIDTH
        half_w = (sheet_w - 2 * margin - gutter) / 2.0
        cell_h = sheet_h - 2 * margin
        cells = [
            fitz.Rect(margin, margin, margin + half_w, margin + cell_h),
            fitz.Rect(
                margin + half_w + gutter,
                margin,
                margin + 2 * half_w + gutter,
                margin + cell_h,
            ),
        ]
    else:
        sheet_w, sheet_h = A4_WIDTH, A4_HEIGHT
        cell_w = (sheet_w - 2 * margin - gutter) / 2.0
        cell_h = (sheet_h - 2 * margin - gutter) / 2.0
        x_left = margin
        x_right = margin + cell_w + gutter
        y_top = margin
        y_bottom = margin + cell_h + gutter
        cells = [
            fitz.Rect(x_left, y_top, x_left + cell_w, y_top + cell_h),
            fitz.Rect(x_right, y_top, x_right + cell_w, y_top + cell_h),
            fitz.Rect(x_left, y_bottom, x_left + cell_w, y_bottom + cell_h),
            fitz.Rect(x_right, y_bottom, x_right + cell_w, y_bottom + cell_h),
        ]

    with fitz.open(str(src_path)) as src_doc:
        total_in = len(src_doc)
        if total_in == 0:
            raise ValueError("源 PDF 为空，没有可拼版的页面。")

        total_sheets = (total_in + per_sheet - 1) // per_sheet
        out_doc = fitz.open()
        try:
            for sheet_idx in range(total_sheets):
                dst_page = out_doc.new_page(width=sheet_w, height=sheet_h)
                base = sheet_idx * per_sheet
                for slot in range(per_sheet):
                    pno = base + slot
                    if pno >= total_in:
                        break
                    dst_page.show_pdf_page(
                        cells[slot],
                        src_doc,
                        pno,
                        keep_proportion=True,
                    )

                if draw_cut_lines:
                    shape = dst_page.new_shape()
                    mid_x = sheet_w / 2.0
                    shape.draw_line(fitz.Point(mid_x, margin / 2), fitz.Point(mid_x, sheet_h - margin / 2))
                    if per_sheet == 4:
                        mid_y = sheet_h / 2.0
                        shape.draw_line(
                            fitz.Point(margin / 2, mid_y),
                            fitz.Point(sheet_w - margin / 2, mid_y),
                        )
                    shape.finish(color=cut_color, width=0.6, dashes="[4 4] 0")
                    shape.commit()

                _emit_progress(
                    progress_cb,
                    sheet_idx + 1,
                    total_sheets,
                    f"已拼版第 {sheet_idx + 1}/{total_sheets} 张",
                )

            out_pages = len(out_doc)
            out_path = _safe_save_pdf(out_doc, output_pdf)
        finally:
            out_doc.close()

    return {
        "pages": out_pages,
        "input_pages": total_in,
        "per_sheet": per_sheet,
        "output_path": str(out_path),
        "output_bytes": out_path.stat().st_size,
    }
