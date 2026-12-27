"""防盗斜向平铺文字水印与统一规范页码引擎（完美支持中文且防止字体膨胀）。"""

from __future__ import annotations

import inspect
import io
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pymupdf
from PIL import Image, ImageDraw, ImageFont

_VALID_PAGE_NUM_POS: set[str] = {
    "bottom_center",
    "bottom_left",
    "bottom_right",
    "top_center",
    "top_left",
    "top_right",
}


@dataclass
class WatermarkOptions:
    """文字水印与统一页码参数配置。"""

    text: str = "内部资料 严禁外传"
    font_size: int = 32
    angle: float = 35.0
    opacity: float = 0.18
    color: tuple[int, int, int] = (120, 120, 120)
    add_page_number: bool = False
    page_num_format: str = "第 {page} 页 / 共 {total} 页"
    page_num_pos: str = "bottom_center"


def _report_progress(
    progress_cb: Callable | None,
    current: int,
    total: int,
    message: str = "",
) -> None:
    """安全触发进度回调，兼容 (current, total) 与 (current, total, message)。"""
    if progress_cb is None:
        return
    try:
        sig = inspect.signature(progress_cb)
        params = list(sig.parameters.values())
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
        positional_count = sum(
            1
            for p in params
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        )
        if has_varargs or positional_count >= 3:
            progress_cb(current, total, message)
        elif positional_count == 2:
            progress_cb(current, total)
        elif positional_count == 1:
            progress_cb(int(round(current * 100 / max(total, 1))))
        else:
            progress_cb()
    except (ValueError, TypeError):
        progress_cb(current, total)


def _find_chinese_font() -> str | None:
    """按优先级查找系统中文字体路径（优先微软雅黑，兼顾跨平台兜底）。"""
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = [
        win_fonts / "msyh.ttc",
        win_fonts / "msyh.ttf",
        win_fonts / "simhei.ttf",
        win_fonts / "simsun.ttc",
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/STHeiti Medium.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _load_pil_font(font_path: str | None, size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size_px = max(8, int(size_px))
    if font_path:
        try:
            return ImageFont.truetype(font_path, size=size_px)
        except OSError:
            pass
    return ImageFont.load_default()


def _build_tiled_watermark_png(
    page_width_pt: float,
    page_height_pt: float,
    options: WatermarkOptions,
    font_path: str | None,
    render_dpi: int = 150,
) -> bytes:
    """
    使用 Pillow 渲染单页尺寸的透明斜向平铺文字水印 PNG。
    相同尺寸页面复用同一份字节流，PyMuPDF 自动去重，体积仅数十 KB 且中文 100% 清晰无乱码。
    """
    scale = render_dpi / 72.0
    canvas_w = max(64, int(round(page_width_pt * scale)))
    canvas_h = max(64, int(round(page_height_pt * scale)))

    font_px = max(10, int(round(max(8, options.font_size) * scale)))
    font = _load_pil_font(font_path, font_px)

    r = int(max(0, min(255, options.color[0])))
    g = int(max(0, min(255, options.color[1])))
    b = int(max(0, min(255, options.color[2])))
    alpha = int(round(max(0.0, min(1.0, float(options.opacity))) * 255))

    # 测量单条水印文字尺寸
    dummy = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    dummy_draw = ImageDraw.Draw(dummy)
    bbox = dummy_draw.textbbox((0, 0), options.text, font=font)
    text_w = max(1, bbox[2] - bbox[0])
    text_h = max(1, bbox[3] - bbox[1])

    # 在足够大的正方形旋转画布上平铺（透明区域保持相同 RGB 单色，使 PDF RGB 图像流压缩率接近 100%）
    diag = int(math.ceil(math.hypot(canvas_w, canvas_h)))
    tile_canvas = Image.new("RGBA", (diag, diag), (r, g, b, 0))
    draw = ImageDraw.Draw(tile_canvas)

    step_x = max(text_w + int(font_px * 2.2), int(canvas_w * 0.34))
    step_y = max(text_h + int(font_px * 3.0), int(canvas_h * 0.19))

    row = 0
    y = -step_y
    while y < diag + step_y:
        x_shift = (step_x // 2) if (row % 2 == 1) else 0
        x = -step_x + x_shift
        while x < diag + step_x:
            draw.text(
                (x - bbox[0], y - bbox[1]),
                options.text,
                font=font,
                fill=(r, g, b, alpha),
            )
            x += step_x
        y += step_y
        row += 1

    rotated = tile_canvas.rotate(
        float(options.angle),
        resample=Image.Resampling.BICUBIC,
        expand=False,
        fillcolor=(r, g, b, 0),
    )

    left = (diag - canvas_w) // 2
    top = (diag - canvas_h) // 2
    cropped = rotated.crop((left, top, left + canvas_w, top + canvas_h))

    buf = io.BytesIO()
    cropped.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _format_page_number(fmt: str, page_num: int, total_pages: int) -> str:
    try:
        return fmt.format(page=page_num, total=total_pages)
    except (KeyError, ValueError, IndexError):
        return f"第 {page_num} 页 / 共 {total_pages} 页"


def _draw_page_number(
    page: pymupdf.Page,
    text: str,
    pos: str,
    font_obj: pymupdf.Font,
    fontsize: float = 10.5,
) -> None:
    """使用 PyMuPDF TextWriter 绘制清晰矢量页码，后续配合 doc.subset_fonts() 避免字体膨胀。"""
    rect = page.rect
    margin_x = 32.0
    margin_y = 22.0

    text_len = font_obj.text_length(text, fontsize=fontsize)
    pos_key = pos if pos in _VALID_PAGE_NUM_POS else "bottom_center"

    if pos_key.endswith("left"):
        x = margin_x
    elif pos_key.endswith("right"):
        x = max(margin_x, rect.width - margin_x - text_len)
    else:
        x = max(margin_x, (rect.width - text_len) / 2.0)

    if pos_key.startswith("top"):
        y = margin_y + fontsize
    else:
        y = max(fontsize + 8.0, rect.height - margin_y)

    tw = pymupdf.TextWriter(rect, color=(0.28, 0.28, 0.28))
    tw.append((x, y), text, font=font_obj, fontsize=fontsize)
    tw.write_text(page, overlay=True)


def _get_pymupdf_font(font_path: str | None) -> pymupdf.Font:
    if font_path:
        try:
            return pymupdf.Font(fontfile=font_path)
        except Exception:
            pass
    return pymupdf.Font("china-s")


def _apply_to_doc(
    doc: pymupdf.Document,
    options: WatermarkOptions,
    total_pages_override: int | None = None,
    page_num_offset: int = 0,
    progress_cb: Callable | None = None,
) -> bool:
    """
    为文档的每一页叠加文字水印与可选统一页码。
    返回是否插入了矢量字体（用于决定是否调用 doc.subset_fonts()）。
    """
    font_path = _find_chinese_font()
    has_text_wm = bool(options.text and options.text.strip()) and float(options.opacity) > 0.0
    wm_xref_cache: dict[tuple[int, int], int] = {}

    font_obj: pymupdf.Font | None = None
    if options.add_page_number:
        font_obj = _get_pymupdf_font(font_path)

    doc_len = len(doc)
    total_display = total_pages_override if total_pages_override is not None else doc_len

    for idx, page in enumerate(doc):
        if has_text_wm:
            size_key = (int(round(page.rect.width)), int(round(page.rect.height)))
            if size_key not in wm_xref_cache:
                wm_png = _build_tiled_watermark_png(
                    page.rect.width,
                    page.rect.height,
                    options,
                    font_path=font_path,
                    render_dpi=120,
                )
                wm_xref_cache[size_key] = page.insert_image(
                    page.rect, stream=wm_png, overlay=True
                )
            else:
                page.insert_image(
                    page.rect, xref=wm_xref_cache[size_key], overlay=True
                )

        if options.add_page_number and font_obj is not None:
            page_label = _format_page_number(
                options.page_num_format,
                page_num=page_num_offset + idx + 1,
                total_pages=total_display,
            )
            _draw_page_number(
                page,
                text=page_label,
                pos=options.page_num_pos,
                font_obj=font_obj,
            )

        _report_progress(
            progress_cb,
            idx + 1,
            doc_len,
            f"已处理第 {idx + 1}/{doc_len} 页水印",
        )

    return options.add_page_number


def preview_watermark_page(
    pdf_path: str,
    page_index: int,
    options: WatermarkOptions,
    dpi: int = 130,
) -> Image.Image:
    """
    实时预览指定页叠加水印与页码后的真实渲染效果（与最终导出 PDF 所见即所得）。
    """
    src = Path(pdf_path)
    if not src.is_file():
        raise FileNotFoundError(f"PDF 文件不存在：{pdf_path}")

    safe_dpi = max(48, min(int(dpi), 400))

    with pymupdf.open(src) as src_doc:
        total = len(src_doc)
        if page_index < 0 or page_index >= total:
            raise IndexError(f"页码越界：{page_index}（总页数 {total}）")

        tmp_doc = pymupdf.open()
        try:
            tmp_doc.insert_pdf(src_doc, from_page=page_index, to_page=page_index)
            _apply_to_doc(
                tmp_doc,
                options,
                total_pages_override=total,
                page_num_offset=page_index,
            )
            pix = tmp_doc[0].get_pixmap(dpi=safe_dpi, alpha=False)
            if pix.n - pix.alpha != 3 or pix.alpha:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                if pix.alpha:
                    pix = pymupdf.Pixmap(pix, 0)
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        finally:
            tmp_doc.close()


def apply_watermark(
    pdf_path: str,
    output_pdf: str,
    options: WatermarkOptions,
    progress_cb: Callable | None = None,
) -> dict:
    """
    为整个 PDF 添加斜向平铺防盗水印与可选统一页码，调用 subset_fonts() 避免字体膨胀。
    返回 {"pages", "output_path", "output_bytes"}。
    """
    src = Path(pdf_path)
    if not src.is_file():
        raise FileNotFoundError(f"PDF 文件不存在：{pdf_path}")

    out_path = Path(output_pdf)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with pymupdf.open(src) as doc:
        total = len(doc)
        if total == 0:
            raise ValueError("PDF 不包含任何页面。")

        used_font = _apply_to_doc(doc, options, progress_cb=progress_cb)
        if used_font:
            doc.subset_fonts()
        doc.save(str(out_path), garbage=4, deflate=True)

    resolved = str(out_path.resolve())
    return {
        "pages": total,
        "output_path": resolved,
        "output_bytes": os.path.getsize(resolved),
    }
