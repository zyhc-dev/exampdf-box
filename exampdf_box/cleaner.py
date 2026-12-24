"""试卷擦手写、扫描件漂白与框选涂白核心引擎（纯 Pillow + numpy，毫秒级本地离线处理）。"""

from __future__ import annotations

import inspect
import io
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

import numpy as np
import pymupdf
from PIL import Image, ImageFilter, ImageOps

CleanMode = Literal[
    "erase_handwriting",
    "erase_red_only",
    "bleach_gray",
    "bleach_keep_red_seal",
]

_VALID_MODES: set[str] = {
    "erase_handwriting",
    "erase_red_only",
    "bleach_gray",
    "bleach_keep_red_seal",
}

_IMAGE_EXTS: set[str] = {
    ".jpg",
    ".jpeg",
    ".png",
    ".bmp",
    ".webp",
    ".tif",
    ".tiff",
}

# 标准 A4 尺寸（单位：pt）
_A4_WIDTH_PT = 595.28
_A4_HEIGHT_PT = 841.89


@dataclass
class WhiteoutBox:
    """归一化矩形涂白区域（0.0~1.0），page_index=None 表示作用于全部页。"""

    page_index: int | None
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class CleanOptions:
    """试卷清洗与漂白参数配置。"""

    mode: CleanMode = "erase_handwriting"
    sensitivity: int = 50
    brightness: int = 50
    dpi: int = 200
    whiteout_boxes: list[WhiteoutBox] = field(default_factory=list)


def _report_progress(
    progress_cb: Callable | None,
    current: int,
    total: int,
    message: str = "",
) -> None:
    """安全触发进度回调，兼容 (current, total) 与 (current, total, message) 签名。"""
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
            pct = int(round(current * 100 / max(total, 1)))
            progress_cb(pct)
        else:
            progress_cb()
    except (ValueError, TypeError):
        progress_cb(current, total)


def _is_pdf(path: str | os.PathLike[str]) -> bool:
    return Path(path).suffix.lower() == ".pdf"


def _ensure_rgb(img: Image.Image) -> Image.Image:
    """将任意模式图像安全转为白底 RGB，避免透明通道转黑。"""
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


def _open_image_rgb(path: str | os.PathLike[str]) -> Image.Image:
    """读取单张图片并自动处理 EXIF 方向，返回白底 RGB Image 副本。"""
    with Image.open(path) as raw:
        transposed = ImageOps.exif_transpose(raw)
        return _ensure_rgb(transposed).copy()


def _pixmap_to_rgb_image(pix: pymupdf.Pixmap) -> Image.Image:
    """将 PyMuPDF Pixmap 转为标准 RGB Pillow Image。"""
    if pix.n - pix.alpha != 3 or pix.alpha:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        if pix.alpha:
            pix = pymupdf.Pixmap(pix, 0)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _validate_input_path(path: str) -> Path:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"输入文件不存在：{path}")
    ext = p.suffix.lower()
    if ext != ".pdf" and ext not in _IMAGE_EXTS:
        raise ValueError(f"不支持的文件格式（仅支持 PDF 与常见图片）：{path}")
    return p


def get_input_page_count(paths: list[str]) -> int:
    """统计多 PDF 与图片混合输入的总页数。"""
    total = 0
    for path in paths:
        p = _validate_input_path(path)
        if _is_pdf(p):
            with pymupdf.open(p) as doc:
                total += len(doc)
        else:
            total += 1
    return total


def load_page_image(
    paths: list[str], page_index: int, dpi: int = 150
) -> Image.Image:
    """按全局 0 基页码加载混合输入中的指定页面图像。"""
    if not paths:
        raise ValueError("输入文件列表不能为空。")
    if page_index < 0:
        raise IndexError(f"页码不能为负数：{page_index}")

    dpi = max(36, min(int(dpi), 600))
    offset = 0
    for path in paths:
        p = _validate_input_path(path)
        if _is_pdf(p):
            with pymupdf.open(p) as doc:
                n_pages = len(doc)
                if page_index < offset + n_pages:
                    local_idx = page_index - offset
                    pix = doc[local_idx].get_pixmap(dpi=dpi, alpha=False)
                    return _pixmap_to_rgb_image(pix)
                offset += n_pages
        else:
            if page_index == offset:
                return _open_image_rgb(p)
            offset += 1

    raise IndexError(f"页码越界：{page_index}（总页数 {offset}）")


def _estimate_background(rgb_img: Image.Image) -> np.ndarray:
    """
    基于降采样 + MaxFilter 形态学去字 + BoxBlur 局部背景光照估计。
    兼顾毫秒级速度与纸张阴影渐变贴合度，避免在黑字周围形成灰晕。
    """
    w, h = rgb_img.size
    max_side = max(w, h)
    # 降采样至长边约 320px，保持速度在毫秒级
    target_long = 320
    if max_side > target_long:
        scale = target_long / max_side
        sw = max(16, int(round(w * scale)))
        sh = max(16, int(round(h * scale)))
        small = rgb_img.resize((sw, sh), Image.Resampling.BILINEAR)
    else:
        small = rgb_img

    # MaxFilter(5) 在 320px 尺度上滤除细小印刷文字与手写笔迹，仅留纸张背景底色
    bg_small = small.filter(ImageFilter.MaxFilter(size=5))
    blur_radius = max(4, min(18, int(round(max(bg_small.size) * 0.04))))
    bg_small = bg_small.filter(ImageFilter.BoxBlur(radius=blur_radius))

    if bg_small.size != (w, h):
        bg_full = bg_small.resize((w, h), Image.Resampling.BILINEAR)
    else:
        bg_full = bg_small

    bg_arr = np.asarray(bg_full, dtype=np.float32)
    # 避免极暗大色块被当成背景过度提亮
    return np.maximum(bg_arr, 55.0)


def _rgb_to_hsv_chroma(
    arr_255: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """向量化计算 RGB(0..255) -> (H[0..360], S[0..1], V[0..1], Chroma[0..1])。"""
    rgb = arr_255 * (1.0 / 255.0)
    r = rgb[..., 0]
    g = rgb[..., 1]
    b = rgb[..., 2]

    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    s = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    v = cmax

    safe_delta = np.where(delta > 1e-6, delta, 1.0)
    h = np.zeros_like(cmax, dtype=np.float32)

    mask_r = (delta > 1e-6) & (cmax == r)
    mask_g = (delta > 1e-6) & (cmax == g) & (~mask_r)
    mask_b = (delta > 1e-6) & (~mask_r) & (~mask_g)

    h[mask_r] = (60.0 * (((g[mask_r] - b[mask_r]) / safe_delta[mask_r]) % 6.0))
    h[mask_g] = 60.0 * (((b[mask_g] - r[mask_g]) / safe_delta[mask_g]) + 2.0)
    h[mask_b] = 60.0 * (((r[mask_b] - g[mask_b]) / safe_delta[mask_b]) + 4.0)
    h = np.mod(h, 360.0)

    return h, s, v, delta


def _dilate_mask(mask: np.ndarray, size: int = 3) -> np.ndarray:
    """利用 Pillow MaxFilter 实现布尔掩码轻量形态学膨胀。"""
    u8 = (mask.astype(np.uint8)) * 255
    dilated = Image.fromarray(u8, mode="L").filter(ImageFilter.MaxFilter(size=size))
    return np.asarray(dilated, dtype=np.uint8) > 0


def _bleach_stretch(arr: np.ndarray, bright: float) -> np.ndarray:
    """
    基于亮度参数 bright(0..1) 的白点/黑点对比度拉伸，
    将光照均衡后的浅灰纸张底噪彻底压白至 255，同时加深黑字对比度。
    """
    white_point = 248.0 - 52.0 * bright  # bright=0.5 -> 222.0
    black_point = 8.0 + 28.0 * bright    # bright=0.5 -> 22.0
    span = max(white_point - black_point, 20.0)
    stretched = (arr - black_point) * (255.0 / span)
    return np.clip(stretched, 0.0, 255.0)


def _apply_whiteout_boxes(
    arr: np.ndarray, boxes: list[WhiteoutBox], page_index: int
) -> None:
    """将匹配当前页（或全部页）的归一化矩形区域就地涂为纯白 (255, 255, 255)。"""
    if not boxes:
        return
    h, w = arr.shape[:2]
    for box in boxes:
        if box.page_index is not None and box.page_index != page_index:
            continue
        nx0 = max(0.0, min(1.0, min(float(box.x0), float(box.x1))))
        nx1 = max(0.0, min(1.0, max(float(box.x0), float(box.x1))))
        ny0 = max(0.0, min(1.0, min(float(box.y0), float(box.y1))))
        ny1 = max(0.0, min(1.0, max(float(box.y0), float(box.y1))))
        ix0 = int(round(nx0 * w))
        ix1 = int(round(nx1 * w))
        iy0 = int(round(ny0 * h))
        iy1 = int(round(ny1 * h))
        if ix1 > ix0 and iy1 > iy0:
            arr[iy0:iy1, ix0:ix1] = 255.0


def clean_image(
    img: Image.Image, options: CleanOptions, page_index: int = 0
) -> Image.Image:
    """
    对单页试卷/扫描图像执行核心清洗与漂白，返回干净的 RGB Image。
    支持模式：
    - bleach_gray: 局部光照去灰底漂白，输出纯白底清晰黑字
    - erase_handwriting: 擦除红笔批改 + 蓝/蓝黑手写笔迹，保留黑色印刷题干并漂白
    - erase_red_only: 仅擦除红笔批注/勾叉/分数，保留蓝黑作答笔迹并漂白灰底
    - bleach_keep_red_seal: 漂白灰底阴影并锁定保留高饱和红色公章
    """
    if options.mode not in _VALID_MODES:
        raise ValueError(f"不支持的清洗模式：{options.mode}")

    rgb_img = _ensure_rgb(img)
    arr = np.asarray(rgb_img, dtype=np.float32)

    sens = float(np.clip(options.sensitivity, 0, 100)) / 100.0
    bright = float(np.clip(options.brightness, 0, 100)) / 100.0

    # 1. 局部背景光照估计与除法归一化（消除手机拍照阴影、灰黄底色）
    bg = _estimate_background(rgb_img)
    norm = np.clip((arr / bg) * 255.0, 0.0, 255.0)

    if options.mode == "bleach_gray":
        gray = (
            0.299 * norm[..., 0]
            + 0.587 * norm[..., 1]
            + 0.114 * norm[..., 2]
        )
        bleached = _bleach_stretch(gray, bright)
        out = np.repeat(bleached[..., None], 3, axis=2)

    else:
        # 2. 在光照均衡图上执行向量化 RGB->HSV，确保暗影下的彩色笔迹依然高准确率识别
        h, s, v, chroma = _rgb_to_hsv_chroma(norm)
        r = norm[..., 0] * (1.0 / 255.0)
        g = norm[..., 1] * (1.0 / 255.0)
        b = norm[..., 2] * (1.0 / 255.0)

        # 红笔掩码（朱红/大红/暗红/粉红/洋红批改）
        red_hue_hi = 22.0 + 12.0 * sens
        red_hue_lo = 332.0 - 14.0 * sens
        red_hue = (h <= red_hue_hi) | (h >= red_hue_lo)
        s_red_th = 0.24 - 0.14 * sens
        c_red_th = 0.12 - 0.06 * sens
        rg_diff_th = 0.06 - 0.03 * sens
        is_red = (
            red_hue
            & (s >= s_red_th)
            & (chroma >= c_red_th)
            & ((r - g) >= rg_diff_th)
        )

        # 蓝笔 / 蓝黑钢笔 / 青蓝中性笔掩码
        blue_hue_lo = 175.0 - 15.0 * sens
        blue_hue_hi = 275.0 + 15.0 * sens
        blue_hue = (h >= blue_hue_lo) & (h <= blue_hue_hi)
        s_blue_th = 0.20 - 0.12 * sens
        c_blue_th = 0.09 - 0.05 * sens
        br_diff_th = 0.07 - 0.035 * sens
        is_blue = (
            blue_hue & (s >= s_blue_th) & (chroma >= c_blue_th)
        ) | (
            ((b - r) >= br_diff_th)
            & (s >= (0.14 - 0.07 * sens))
            & (b >= g - 0.03)
        )

        if options.mode == "erase_handwriting":
            color_mask = is_red | is_blue
            # 轻度膨胀 1px 清除彩色笔迹抗锯齿边缘鬼影，但保护深黑印刷文字核心 (v <= 0.36)
            dilated = _dilate_mask(color_mask, size=3)
            halo = dilated & (~color_mask) & ((v > 0.36) | (chroma > 0.04))
            erase_mask = color_mask | halo

            # 转灰度并强力漂白，印刷黑字锐利、底色纯白
            gray = (
                0.299 * norm[..., 0]
                + 0.587 * norm[..., 1]
                + 0.114 * norm[..., 2]
            )
            bleached = _bleach_stretch(gray, bright)
            bleached[erase_mask] = 255.0
            out = np.repeat(bleached[..., None], 3, axis=2)

        elif options.mode == "erase_red_only":
            # 仅擦除红笔，保留蓝/黑作答笔迹；膨胀边缘保护深黑和蓝笔像素
            dilated_red = _dilate_mask(is_red, size=3)
            halo_red = (
                dilated_red
                & (~is_red)
                & (~is_blue)
                & ((v > 0.36) | ((r - g) > 0.025))
            )
            erase_mask = is_red | halo_red

            # 彩色通道一致拉伸：去灰底变纯白，同时完整保留蓝色笔迹本色
            out = _bleach_stretch(norm, bright)
            out[erase_mask] = 255.0

        else:  # bleach_keep_red_seal
            # 锁定高饱和红色公章像素（H 近红、S 高、R 显著高于 G/B）
            seal_hue = (h <= (20.0 + 8.0 * sens)) | (h >= (336.0 - 10.0 * sens))
            seal_s_th = 0.28 - 0.12 * sens
            seal_c_th = 0.14 - 0.06 * sens
            is_seal = (
                seal_hue
                & (s >= seal_s_th)
                & (chroma >= seal_c_th)
                & ((r - g) >= 0.07)
                & ((r - b) >= 0.07)
            )
            # 公章外围 1px 淡红边缘采用柔和融合，避免红章锯齿或灰边
            dilated_seal = _dilate_mask(is_seal, size=3)
            seal_edge = dilated_seal & (~is_seal) & ((r - g) > 0.03) & (r > b)

            gray = (
                0.299 * norm[..., 0]
                + 0.587 * norm[..., 1]
                + 0.114 * norm[..., 2]
            )
            bleached_gray = _bleach_stretch(gray, bright)
            out = np.repeat(bleached_gray[..., None], 3, axis=2)

            # 对保留的红章轻度做背景提亮以去灰底，保留鲜艳红色
            seal_rgb = _bleach_stretch(norm, bright * 0.45)
            out[is_seal] = seal_rgb[is_seal]
            out[seal_edge] = 0.65 * seal_rgb[seal_edge] + 0.35 * out[seal_edge]

    # 3. 应用框选涂白区域
    _apply_whiteout_boxes(out, options.whiteout_boxes, page_index=page_index)

    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGB")


def render_preview_pair(
    paths: list[str],
    page_index: int,
    options: CleanOptions,
    preview_dpi: int = 140,
) -> tuple[Image.Image, Image.Image]:
    """
    渲染指定页的「原图 vs 清洗后效果」对比图对。
    超高分辨率照片会同步等比缩放至预览友好尺寸，保证左右坐标一一对应且交互流畅。
    """
    orig = load_page_image(paths, page_index, dpi=preview_dpi)
    max_preview_side = max(1600, int(preview_dpi * 12))
    w, h = orig.size
    if max(w, h) > max_preview_side:
        scale = max_preview_side / max(w, h)
        orig = orig.resize(
            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            Image.Resampling.LANCZOS,
        )
    cleaned = clean_image(orig, options, page_index=page_index)
    return orig, cleaned


def _encode_cleaned_image(img: Image.Image, mode: CleanMode) -> bytes:
    """将清洗后的页面图像编码为高清且体积紧凑的 JPEG 字节流。"""
    buf = io.BytesIO()
    if mode in ("bleach_gray", "erase_handwriting"):
        # 纯黑白灰阶试卷用灰度 JPEG 压缩，文字极清晰且体积大幅缩小
        gray_img = img.convert("L")
        gray_img.save(buf, format="JPEG", quality=88, optimize=True)
    else:
        # 保留红章/蓝笔的彩色页面关闭色度子采样，防止红章和蓝字边缘发糊
        img.save(buf, format="JPEG", quality=90, optimize=True, subsampling=0)
    return buf.getvalue()


def _calc_image_page_size_pt(width_px: int, height_px: int, dpi: int) -> tuple[float, float]:
    """将单张输入照片换算为适合打印的 PDF 页面尺寸（pt），保持原始宽高比。"""
    safe_dpi = max(72, int(dpi))
    w_pt = width_px * 72.0 / safe_dpi
    h_pt = height_px * 72.0 / safe_dpi
    # 若照片像素极大导致物理尺寸超出 A4 长边，则等比缩放到 A4 长边内便于直接打印
    max_pt = max(w_pt, h_pt)
    if max_pt > _A4_HEIGHT_PT:
        scale = _A4_HEIGHT_PT / max_pt
        w_pt *= scale
        h_pt *= scale
    return max(36.0, w_pt), max(36.0, h_pt)


def clean_to_pdf(
    paths: list[str],
    output_pdf: str,
    options: CleanOptions,
    progress_cb: Callable | None = None,
) -> dict:
    """
    批量逐页清洗（兼容多 PDF 与图片混合输入）并封装输出干净 PDF。
    返回 {"pages", "output_path", "output_bytes"}。
    """
    if not paths:
        raise ValueError("输入文件列表不能为空。")
    if options.mode not in _VALID_MODES:
        raise ValueError(f"不支持的清洗模式：{options.mode}")

    total_pages = get_input_page_count(paths)
    if total_pages == 0:
        raise ValueError("输入文件中不包含任何页面。")

    out_path = Path(output_pdf)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    dpi = max(72, min(int(options.dpi), 400))
    out_doc = pymupdf.open()
    global_idx = 0

    try:
        for path in paths:
            p = _validate_input_path(path)
            if _is_pdf(p):
                with pymupdf.open(p) as src_doc:
                    for src_page in src_doc:
                        pix = src_page.get_pixmap(dpi=dpi, alpha=False)
                        orig_img = _pixmap_to_rgb_image(pix)
                        cleaned_img = clean_image(
                            orig_img, options, page_index=global_idx
                        )
                        img_bytes = _encode_cleaned_image(
                            cleaned_img, options.mode
                        )
                        new_page = out_doc.new_page(
                            width=src_page.rect.width,
                            height=src_page.rect.height,
                        )
                        new_page.insert_image(new_page.rect, stream=img_bytes)
                        global_idx += 1
                        _report_progress(
                            progress_cb,
                            global_idx,
                            total_pages,
                            f"已清洗第 {global_idx}/{total_pages} 页",
                        )
            else:
                orig_img = _open_image_rgb(p)
                cleaned_img = clean_image(
                    orig_img, options, page_index=global_idx
                )
                img_bytes = _encode_cleaned_image(cleaned_img, options.mode)
                w_pt, h_pt = _calc_image_page_size_pt(
                    cleaned_img.width, cleaned_img.height, dpi
                )
                new_page = out_doc.new_page(width=w_pt, height=h_pt)
                new_page.insert_image(new_page.rect, stream=img_bytes)
                global_idx += 1
                _report_progress(
                    progress_cb,
                    global_idx,
                    total_pages,
                    f"已清洗第 {global_idx}/{total_pages} 页",
                )

        out_doc.save(str(out_path), garbage=4, deflate=True)
    finally:
        out_doc.close()

    resolved = str(out_path.resolve())
    return {
        "pages": global_idx,
        "output_path": resolved,
        "output_bytes": os.path.getsize(resolved),
    }
