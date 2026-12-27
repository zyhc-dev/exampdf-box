"""卷小助 ExamPDF — PDF 极限瘦身压缩引擎（含目标体积红线二分搜索）。

核心策略：
1. 优先保留矢量文字：字体子集化 (`subset_fonts`) + 结构垃圾回收 (`garbage=4, deflate=True`)
   + 内嵌大图像流重采样重编码 (`page.replace_image`)；
2. 若图像流压缩仍未满足目标体积或面对重型扫描件，自动启用智能渲染重封装兜底；
3. 指定 `target_mb` 时，通过有序档位二分搜索，在保持最高清晰度的前提下精准压到红线以下。
"""

from __future__ import annotations

import inspect
import io
import os
import tempfile
from pathlib import Path
from typing import Callable

import pymupdf as fitz
from PIL import Image

ProgressCallback = Callable[..., None] | None

# 三档预设参数：(目标 DPI, JPEG 质量)
PRESET_PARAMS: dict[str, tuple[int, int]] = {
    "high": (200, 85),
    "balanced": (144, 72),
    "extreme": (96, 50),
}

# 图像流重压缩梯队（保留矢量文字，按清晰度从高到低排列）
_STREAM_LADDER: list[tuple[int, int]] = [
    (200, 85),
    (170, 78),
    (144, 72),
    (120, 62),
    (100, 52),
    (84, 42),
    (72, 34),
]

# 智能渲染重封装兜底梯队（按清晰度从高到低排列，用于二分搜索）
_RASTER_LADDER: list[tuple[int, int]] = [
    (200, 85),
    (175, 80),
    (150, 74),
    (135, 68),
    (120, 62),
    (108, 56),
    (96, 50),
    (84, 44),
    (72, 38),
    (64, 32),
    (54, 26),
    (44, 20),
]


def _emit_progress(
    progress_cb: ProgressCallback,
    current: int,
    total: int,
    message: str = "",
) -> None:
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


def _lossless_optimize(src_path: Path, dst_path: Path) -> int:
    """纯无损结构优化：字体子集化 + garbage=4 + deflate。"""
    with fitz.open(str(src_path)) as doc:
        try:
            doc.subset_fonts()
        except Exception:
            pass
        doc.save(str(dst_path), garbage=4, deflate=True)
    return dst_path.stat().st_size


def _recompress_image_streams(
    src_path: Path, dst_path: Path, target_dpi: int, jpeg_quality: int
) -> tuple[int, int]:
    """保留矢量文字，遍历并重采样压缩 PDF 内嵌图像流。返回 (输出字节数, 替换图片数量)。"""
    replaced = 0
    with fitz.open(str(src_path)) as doc:
        # 收集每个 xref 在页面上出现的最大显示尺寸（pt），并记住一个所属页码用于 replace_image
        xref_max_rect: dict[int, tuple[float, float]] = {}
        xref_page_idx: dict[int, int] = {}
        xref_has_smask: dict[int, bool] = {}

        for pno, page in enumerate(doc):
            images = page.get_images(full=True)
            for info in images:
                xref = info[0]
                smask = info[1]
                if smask:
                    xref_has_smask[xref] = True
                if xref not in xref_page_idx:
                    xref_page_idx[xref] = pno

                try:
                    rects = page.get_image_rects(xref)
                except Exception:
                    rects = []
                if rects:
                    max_w = max(r.width for r in rects)
                    max_h = max(r.height for r in rects)
                else:
                    max_w = page.rect.width
                    max_h = page.rect.height

                prev = xref_max_rect.get(xref)
                if prev is None:
                    xref_max_rect[xref] = (max_w, max_h)
                else:
                    xref_max_rect[xref] = (max(prev[0], max_w), max(prev[1], max_h))

        # 逐个唯一图像 xref 重采样编码
        for xref, pno in xref_page_idx.items():
            # 带独立软遮罩(smask)的透明图片跳过直接转 JPEG，避免透明区域发黑
            if xref_has_smask.get(xref, False):
                continue
            try:
                extracted = doc.extract_image(xref)
            except Exception:
                continue
            if not extracted or not extracted.get("image"):
                continue

            orig_bytes = extracted["image"]
            # 极小图标（< 8 KB）收益微弱，直接跳过
            if len(orig_bytes) < 8 * 1024:
                continue

            try:
                with Image.open(io.BytesIO(orig_bytes)) as img:
                    # 跳过带透明通道的图
                    if img.mode in ("RGBA", "LA") or (
                        img.mode == "P" and "transparency" in img.info
                    ):
                        continue

                    orig_w, orig_h = img.size
                    disp_w_pt, disp_h_pt = xref_max_rect.get(xref, (595.28, 841.89))
                    # 依据显示尺寸和 target_dpi 计算目标像素上限
                    max_px_w = max(64, int(round(disp_w_pt / 72.0 * target_dpi)))
                    max_px_h = max(64, int(round(disp_h_pt / 72.0 * target_dpi)))

                    scale = min(1.0, max_px_w / max(orig_w, 1), max_px_h / max(orig_h, 1))
                    new_w = max(1, int(round(orig_w * scale)))
                    new_h = max(1, int(round(orig_h * scale)))

                    work_img = img
                    if work_img.mode not in ("RGB", "L"):
                        work_img = work_img.convert("RGB")
                    if new_w < orig_w or new_h < orig_h:
                        work_img = work_img.resize(
                            (new_w, new_h), Image.Resampling.LANCZOS
                        )

                    buf = io.BytesIO()
                    work_img.save(
                        buf,
                        format="JPEG",
                        quality=jpeg_quality,
                        optimize=True,
                        subsampling="4:2:0" if work_img.mode == "RGB" else 0,
                    )
                    new_bytes = buf.getvalue()
            except Exception:
                continue

            # 仅当新体积更小时替换，防止越压越大
            if len(new_bytes) < len(orig_bytes) * 0.95:
                try:
                    doc[pno].replace_image(xref, stream=new_bytes)
                    replaced += 1
                except Exception:
                    continue

        try:
            doc.subset_fonts()
        except Exception:
            pass
        doc.save(str(dst_path), garbage=4, deflate=True)

    return dst_path.stat().st_size, replaced


def _rasterize_repack(
    src_path: Path, dst_path: Path, dpi: int, jpeg_quality: int
) -> int:
    """将每页按指定 DPI 与 JPEG 质量渲染重封装为紧凑 PDF（兜底方案）。"""
    scale = dpi / 72.0
    matrix = fitz.Matrix(scale, scale)

    with fitz.open(str(src_path)) as src_doc:
        out_doc = fitz.open()
        try:
            for page in src_doc:
                rect = page.rect
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                buf = io.BytesIO()
                img.save(
                    buf,
                    format="JPEG",
                    quality=jpeg_quality,
                    optimize=True,
                    subsampling="4:2:0",
                )
                dst_page = out_doc.new_page(width=rect.width, height=rect.height)
                dst_page.insert_image(
                    fitz.Rect(0, 0, rect.width, rect.height),
                    stream=buf.getvalue(),
                )

            try:
                out_doc.subset_fonts()
            except Exception:
                pass
            out_doc.save(str(dst_path), garbage=4, deflate=True)
        finally:
            out_doc.close()

    return dst_path.stat().st_size


def compress_pdf(
    pdf_path: str,
    output_pdf: str,
    preset: str = "balanced",
    target_mb: float | None = None,
    progress_cb: ProgressCallback = None,
) -> dict:
    """极限瘦身压缩 PDF，可选指定目标体积红线 (target_mb)。

    Args:
        pdf_path: 源 PDF 路径。
        output_pdf: 输出 PDF 路径。
        preset: 预设档位，"extreme" / "balanced" / "high"。
        target_mb: 目标体积上限（MB，例如 5.0 / 10.0 / 20.0），None 表示按预设压缩。
        progress_cb: 可选进度回调。

    Returns:
        包含 input_bytes, output_bytes, saved_percent, final_dpi,
        final_quality, reached_target, output_path 的字典。
    """
    if preset not in PRESET_PARAMS:
        raise ValueError(
            f"不支持的压缩预设：'{preset}'，可选值为 {list(PRESET_PARAMS.keys())}。"
        )
    if target_mb is not None and target_mb <= 0:
        raise ValueError("目标体积 target_mb 必须大于 0。")

    src_path = Path(pdf_path).expanduser().resolve()
    if not src_path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    out_path = Path(output_pdf).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    input_bytes = src_path.stat().st_size
    base_dpi, base_quality = PRESET_PARAMS[preset]
    target_bytes = int(target_mb * 1024 * 1024) if target_mb is not None else None

    with tempfile.TemporaryDirectory(prefix="exampdf_cmp_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        best_file: Path | None = None
        best_size: int = input_bytes + 1
        final_dpi: int = base_dpi
        final_quality: int = base_quality
        reached_target: bool = True

        def _update_best(candidate: Path, size: int, dpi: int, quality: int) -> None:
            nonlocal best_file, best_size, final_dpi, final_quality
            if best_file is None or size < best_size:
                keep = tmp_dir / "best.pdf"
                os.replace(str(candidate), str(keep))
                best_file = keep
                best_size = size
                final_dpi = dpi
                final_quality = quality

        # 步骤 1：先尝试无损结构优化
        _emit_progress(progress_cb, 1, 10, "正在执行无损结构与字体优化...")
        lossless_path = tmp_dir / "lossless.pdf"
        lossless_size = _lossless_optimize(src_path, lossless_path)
        _update_best(lossless_path, lossless_size, base_dpi, base_quality)

        if target_bytes is not None and best_size <= target_bytes:
            # 无损优化已满足目标红线，直接采用最高保真版本
            reached_target = True
            _emit_progress(progress_cb, 10, 10, "无损优化已达目标体积")
        elif target_bytes is None:
            # 非目标体积模式：按预设执行图像流重压缩
            _emit_progress(progress_cb, 4, 10, f"正在按 {preset} 预设压缩图像流...")
            stream_path = tmp_dir / "stream.pdf"
            stream_size, replaced = _recompress_image_streams(
                src_path, stream_path, base_dpi, base_quality
            )
            if stream_size < best_size:
                _update_best(stream_path, stream_size, base_dpi, base_quality)

            # 如果是 extreme 预设，或图像流几乎没替换到且压缩率较低，尝试渲染重封装对比
            should_try_raster = (preset == "extreme") or (
                replaced == 0 and best_size > input_bytes * 0.85 and input_bytes > 200 * 1024
            )
            if should_try_raster:
                _emit_progress(progress_cb, 7, 10, "正在执行深度渲染重封装...")
                raster_path = tmp_dir / "raster.pdf"
                raster_size = _rasterize_repack(
                    src_path, raster_path, base_dpi, base_quality
                )
                if raster_size < best_size:
                    _update_best(raster_path, raster_size, base_dpi, base_quality)

            reached_target = True
            _emit_progress(progress_cb, 10, 10, "压缩完成")
        else:
            # 指定了 target_mb 目标体积红线：先在图像流重压缩梯队二分搜索（优先保留矢量文字）
            _emit_progress(progress_cb, 2, 10, "正在搜索保留矢量文字的最佳压缩档位...")
            found_valid = False
            valid_file = tmp_dir / "valid_target.pdf"
            valid_size = 0
            valid_dpi = base_dpi
            valid_quality = base_quality

            # 先探测图像流最低档能否压进目标红线
            min_s_dpi, min_s_q = _STREAM_LADDER[-1]
            probe_path = tmp_dir / "stream_probe.pdf"
            probe_size, _ = _recompress_image_streams(
                src_path, probe_path, min_s_dpi, min_s_q
            )
            if probe_size < best_size:
                # 复制一份以防 _update_best 移动后无法使用
                backup_probe = tmp_dir / "stream_probe_copy.pdf"
                backup_probe.write_bytes(probe_path.read_bytes())
                _update_best(backup_probe, probe_size, min_s_dpi, min_s_q)

            if probe_size <= target_bytes:
                # 图像流重压缩足够达标！在 _STREAM_LADDER 中二分找到满足 <= target_bytes 的最清晰档位（索引最小）
                os.replace(str(probe_path), str(valid_file))
                valid_size = probe_size
                valid_dpi = min_s_dpi
                valid_quality = min_s_q
                found_valid = True

                lo, hi = 0, len(_STREAM_LADDER) - 2
                step = 3
                while lo <= hi:
                    mid = (lo + hi) // 2
                    c_dpi, c_q = _STREAM_LADDER[mid]
                    _emit_progress(
                        progress_cb,
                        min(step, 9),
                        10,
                        f"试探图像流清晰度 {c_dpi} DPI / Q{c_q}...",
                    )
                    step += 1
                    cand = tmp_dir / f"stream_{mid}.pdf"
                    c_size, _ = _recompress_image_streams(src_path, cand, c_dpi, c_q)
                    if c_size <= target_bytes:
                        os.replace(str(cand), str(valid_file))
                        valid_size = c_size
                        valid_dpi = c_dpi
                        valid_quality = c_q
                        hi = mid - 1  # 尝试更清晰
                    else:
                        lo = mid + 1  # 需要更小体积
            else:
                # 图像流重压缩最低档仍超红线 -> 启用智能渲染重封装二分搜索
                _emit_progress(
                    progress_cb, 4, 10, "启用智能渲染重封装，精准匹配目标体积..."
                )
                lo, hi = 0, len(_RASTER_LADDER) - 1
                step = 5
                while lo <= hi:
                    mid = (lo + hi) // 2
                    c_dpi, c_q = _RASTER_LADDER[mid]
                    _emit_progress(
                        progress_cb,
                        min(step, 9),
                        10,
                        f"试探渲染重封装 {c_dpi} DPI / Q{c_q}...",
                    )
                    step += 1
                    cand = tmp_dir / f"raster_{mid}.pdf"
                    c_size = _rasterize_repack(src_path, cand, c_dpi, c_q)

                    if c_size < best_size:
                        best_copy = tmp_dir / f"best_copy_{mid}.pdf"
                        best_copy.write_bytes(cand.read_bytes())
                        _update_best(best_copy, c_size, c_dpi, c_q)

                    if c_size <= target_bytes:
                        os.replace(str(cand), str(valid_file))
                        valid_size = c_size
                        valid_dpi = c_dpi
                        valid_quality = c_q
                        found_valid = True
                        hi = mid - 1  # 继续寻求更清晰且仍达标的档位
                    else:
                        lo = mid + 1  # 继续降低 DPI/质量

            if found_valid:
                best_file = valid_file
                best_size = valid_size
                final_dpi = valid_dpi
                final_quality = valid_quality
                reached_target = True
            else:
                reached_target = best_size <= target_bytes

            _emit_progress(progress_cb, 10, 10, "压缩完成")

        # 原子写入最终目标路径
        assert best_file is not None
        fd, final_tmp = tempfile.mkstemp(
            prefix=".exampdf_out_", suffix=".pdf", dir=str(out_path.parent)
        )
        os.close(fd)
        final_tmp_path = Path(final_tmp)
        try:
            final_tmp_path.write_bytes(best_file.read_bytes())
            os.replace(str(final_tmp_path), str(out_path))
        except Exception:
            if final_tmp_path.exists():
                try:
                    final_tmp_path.unlink()
                except OSError:
                    pass
            raise

    output_bytes = out_path.stat().st_size
    saved_percent = (
        round((1.0 - output_bytes / input_bytes) * 100.0, 2)
        if input_bytes > 0
        else 0.0
    )

    return {
        "input_bytes": input_bytes,
        "output_bytes": output_bytes,
        "saved_percent": saved_percent,
        "final_dpi": final_dpi,
        "final_quality": final_quality,
        "reached_target": reached_target,
        "output_path": str(out_path),
    }
