"""PDF 与高清图片互转核心引擎（支持无缝拼接长图与多图合 A4/原尺寸 PDF）。"""

from __future__ import annotations

import inspect
import io
import math
import os
from pathlib import Path
from typing import Callable

import pymupdf
from PIL import Image, ImageOps

# 标准 A4 尺寸（单位：pt）
_A4_WIDTH_PT = 595.28
_A4_HEIGHT_PT = 841.89

# 长图拼接安全内存上限，防止超多页高清渲染引发 OOM 或超出 JPEG 65535px 规范限制
_LONG_IMAGE_MAX_HEIGHT = 60000
_LONG_IMAGE_MAX_PIXELS = 120_000_000

_FORMAT_MAP: dict[str, tuple[str, str]] = {
    "png": ("PNG", ".png"),
    "jpg": ("JPEG", ".jpg"),
    "jpeg": ("JPEG", ".jpg"),
    "webp": ("WEBP", ".webp"),
    "bmp": ("BMP", ".bmp"),
}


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


def _pixmap_to_rgb_image(pix: pymupdf.Pixmap) -> Image.Image:
    if pix.n - pix.alpha != 3 or pix.alpha:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        if pix.alpha:
            pix = pymupdf.Pixmap(pix, 0)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _ensure_rgb(img: Image.Image) -> Image.Image:
    if img.mode == "RGB":
        return img
    if img.mode in ("RGBA", "LA") or (
        img.mode == "P" and "transparency" in img.info
    ):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        return bg
    return img.convert("RGB")


def _save_pil_image(img: Image.Image, target_path: Path, pil_fmt: str) -> None:
    if pil_fmt == "JPEG":
        img.save(target_path, format="JPEG", quality=92, optimize=True)
    elif pil_fmt == "PNG":
        img.save(target_path, format="PNG", optimize=True)
    elif pil_fmt == "WEBP":
        img.save(target_path, format="WEBP", quality=90)
    else:
        img.save(target_path, format=pil_fmt)


def pdf_to_images(
    pdf_path: str,
    output_dir: str,
    fmt: str = "png",
    dpi: int = 200,
    merge_long: bool = False,
    progress_cb: Callable | None = None,
) -> list[str]:
    """
    将 PDF 渲染为逐页图片或纵向无缝拼接的单张高清长图。
    返回生成的图片文件绝对路径列表。
    """
    src = Path(pdf_path)
    if not src.is_file():
        raise FileNotFoundError(f"PDF 文件不存在：{pdf_path}")

    fmt_key = fmt.strip().lower().lstrip(".")
    if fmt_key not in _FORMAT_MAP:
        raise ValueError(f"不支持的输出图片格式：{fmt}（支持 png/jpg/webp/bmp）")
    pil_fmt, ext = _FORMAT_MAP[fmt_key]

    req_dpi = max(36, min(int(dpi), 600))
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = src.stem

    with pymupdf.open(src) as doc:
        total = len(doc)
        if total == 0:
            raise ValueError("PDF 不包含任何页面。")

        if not merge_long:
            results: list[str] = []
            pad = max(3, len(str(total)))
            for idx, page in enumerate(doc):
                pix = page.get_pixmap(dpi=req_dpi, alpha=False)
                img = _pixmap_to_rgb_image(pix)
                out_file = out_dir / f"{stem}_page_{idx + 1:0{pad}d}{ext}"
                _save_pil_image(img, out_file, pil_fmt)
                img.close()
                results.append(str(out_file.resolve()))
                _report_progress(
                    progress_cb,
                    idx + 1,
                    total,
                    f"已导出第 {idx + 1}/{total} 页图片",
                )
            return results

        # 长图模式：预先计算在目标 DPI 下的画布尺寸，若超出安全内存/格式上限则自动按比例降 DPI
        scale_factor = req_dpi / 72.0
        est_widths = [max(1, int(round(p.rect.width * scale_factor))) for p in doc]
        est_heights = [max(1, int(round(p.rect.height * scale_factor))) for p in doc]
        max_w = max(est_widths)
        total_h = sum(est_heights)

        ratio = 1.0
        if total_h > _LONG_IMAGE_MAX_HEIGHT:
            ratio = min(ratio, _LONG_IMAGE_MAX_HEIGHT / total_h)
        if max_w * total_h > _LONG_IMAGE_MAX_PIXELS:
            ratio = min(ratio, math.sqrt(_LONG_IMAGE_MAX_PIXELS / (max_w * total_h)))

        eff_dpi = max(36, int(math.floor(req_dpi * ratio)))
        eff_scale = eff_dpi / 72.0

        # 精确预计算最终画布尺寸，逐页流式贴图降低峰值内存
        page_sizes: list[tuple[int, int]] = []
        for page in doc:
            pw = max(1, int(round(page.rect.width * eff_scale)))
            ph = max(1, int(round(page.rect.height * eff_scale)))
            page_sizes.append((pw, ph))

        canvas_w = max(w for w, _ in page_sizes)
        canvas_h = sum(h for _, h in page_sizes)
        canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))

        y_cursor = 0
        for idx, page in enumerate(doc):
            pix = page.get_pixmap(dpi=eff_dpi, alpha=False)
            page_img = _pixmap_to_rgb_image(pix)
            target_w, target_h = page_sizes[idx]
            if page_img.size != (target_w, target_h):
                page_img = page_img.resize(
                    (target_w, target_h), Image.Resampling.LANCZOS
                )
            x_offset = (canvas_w - target_w) // 2
            canvas.paste(page_img, (x_offset, y_cursor))
            y_cursor += target_h
            page_img.close()
            _report_progress(
                progress_cb,
                idx + 1,
                total,
                f"正在拼接第 {idx + 1}/{total} 页",
            )

        out_file = out_dir / f"{stem}_long{ext}"
        _save_pil_image(canvas, out_file, pil_fmt)
        canvas.close()
        return [str(out_file.resolve())]


def _center_crop_to_aspect(img: Image.Image, target_aspect: float) -> Image.Image:
    """按目标宽高比居中裁剪图像，用于 a4_fill 铺满无留白模式。"""
    w, h = img.size
    if w <= 0 or h <= 0:
        return img
    curr_aspect = w / h
    if abs(curr_aspect - target_aspect) < 1e-4:
        return img
    if curr_aspect > target_aspect:
        # 图片偏宽，裁左右
        new_w = max(1, int(round(h * target_aspect)))
        left = (w - new_w) // 2
        return img.crop((left, 0, left + new_w, h))
    # 图片偏高，裁上下
    new_h = max(1, int(round(w / target_aspect)))
    top = (h - new_h) // 2
    return img.crop((0, top, w, top + new_h))


def images_to_pdf(
    image_paths: list[str],
    output_pdf: str,
    page_size: str = "a4_fit",
    progress_cb: Callable | None = None,
) -> dict:
    """
    将多张图片合成为 PDF，自动处理 EXIF 方向。
    page_size 支持：
    - "a4_fit": 标准竖向 A4，等比完整缩放居中留白
    - "a4_fill": 标准竖向 A4，等比铺满并居中裁剪
    - "original": 按原图尺寸与宽高比生成页面
    返回 {"pages", "output_path", "output_bytes"}。
    """
    if not image_paths:
        raise ValueError("图片列表不能为空。")

    mode = page_size.strip().lower()
    if mode not in ("a4_fit", "a4_fill", "original"):
        raise ValueError(
            f"不支持的页面适配模式：{page_size}（支持 a4_fit / a4_fill / original）"
        )

    out_path = Path(output_pdf)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    total = len(image_paths)
    a4_aspect = _A4_WIDTH_PT / _A4_HEIGHT_PT
    out_doc = pymupdf.open()

    try:
        for idx, img_path in enumerate(image_paths):
            p = Path(img_path)
            if not p.is_file():
                raise FileNotFoundError(f"图片文件不存在：{img_path}")

            with Image.open(p) as raw:
                dpi_info = raw.info.get("dpi")
                transposed = ImageOps.exif_transpose(raw)
                rgb = _ensure_rgb(transposed)

                if mode == "a4_fit":
                    page = out_doc.new_page(
                        width=_A4_WIDTH_PT, height=_A4_HEIGHT_PT
                    )
                    scale = min(
                        _A4_WIDTH_PT / rgb.width, _A4_HEIGHT_PT / rgb.height
                    )
                    draw_w = rgb.width * scale
                    draw_h = rgb.height * scale
                    x0 = (_A4_WIDTH_PT - draw_w) / 2.0
                    y0 = (_A4_HEIGHT_PT - draw_h) / 2.0
                    rect = pymupdf.Rect(x0, y0, x0 + draw_w, y0 + draw_h)
                    embed_img = rgb
                elif mode == "a4_fill":
                    page = out_doc.new_page(
                        width=_A4_WIDTH_PT, height=_A4_HEIGHT_PT
                    )
                    embed_img = _center_crop_to_aspect(rgb, a4_aspect)
                    rect = page.rect
                else:  # original
                    dpi_x, dpi_y = 96.0, 96.0
                    if (
                        isinstance(dpi_info, (tuple, list))
                        and len(dpi_info) >= 2
                        and dpi_info[0]
                        and dpi_info[1]
                    ):
                        dx, dy = float(dpi_info[0]), float(dpi_info[1])
                        if 36.0 <= dx <= 1200.0 and 36.0 <= dy <= 1200.0:
                            dpi_x, dpi_y = dx, dy
                    w_pt = max(36.0, rgb.width * 72.0 / dpi_x)
                    h_pt = max(36.0, rgb.height * 72.0 / dpi_y)
                    page = out_doc.new_page(width=w_pt, height=h_pt)
                    rect = page.rect
                    embed_img = rgb

                buf = io.BytesIO()
                embed_img.save(buf, format="JPEG", quality=92, optimize=True)
                page.insert_image(rect, stream=buf.getvalue())

            _report_progress(
                progress_cb,
                idx + 1,
                total,
                f"已合并第 {idx + 1}/{total} 张图片",
            )

        out_doc.save(str(out_path), garbage=4, deflate=True)
    finally:
        out_doc.close()

    resolved = str(out_path.resolve())
    return {
        "pages": total,
        "output_path": resolved,
        "output_bytes": os.path.getsize(resolved),
    }
