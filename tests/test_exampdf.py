"""《卷小助 ExamPDF》全模块验收测试套件（核心算法 + CLI + GUI 离屏冒烟）。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw

from tests.sample_generator import (
    A3_LANDSCAPE_H_PT,
    A3_LANDSCAPE_W_PT,
    A4_HEIGHT_PT,
    A4_WIDTH_PT,
    create_password_protected_pdf,
    generate_all_samples,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def samples(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """生成全套隔离的测试样张供会话级复用。"""
    sample_dir = tmp_path_factory.mktemp("demo_samples")
    return generate_all_samples(sample_dir)


def _make_synthetic_exam_image() -> Image.Image:
    """构造带精确已知坐标色块的灰底试卷测试图，用于像素级定量验证。

    区域规划 (600x400):
      - 背景：中灰带渐变 (约 175~195)
      - 黑色印刷区：x=[40, 140], y=[120, 220], RGB=(20, 20, 20)
      - 蓝色手写区：x=[200, 300], y=[120, 220], RGB=(24, 80, 220)
      - 红色批改/印章区：x=[360, 460], y=[120, 220], RGB=(222, 24, 28)
      - 空白灰底采样区：x=[490, 570], y=[260, 360]
      - 顶部姓名待涂白区：x=[40, 260], y=[20, 70] (黑色文字块)
    """
    w, h = 600, 400
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    bg = np.clip(196.0 - 24.0 * (xx / w) - 14.0 * (yy / h), 155, 205).astype(np.uint8)
    arr = np.stack([bg, bg, bg], axis=-1)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)

    # 顶部姓名区黑色文字条（用于验证框选涂白）
    draw.rectangle([40, 20, 260, 70], fill=(22, 22, 24))
    # 黑色印刷字块（画多条粗线模拟印刷体，避免大实心块被背景大核模糊吸收）
    for sy in range(125, 215, 16):
        draw.line([(45, sy), (135, sy)], fill=(20, 20, 22), width=6)
    # 蓝色手写笔迹线条
    for sy in range(125, 215, 16):
        draw.line([(205, sy), (295, sy)], fill=(22, 82, 222), width=6)
    # 红色批改/公章线条
    for sy in range(125, 215, 16):
        draw.line([(365, sy), (455, sy)], fill=(224, 24, 30), width=6)
    return img


def _region_rgb(img: Image.Image, box: tuple[int, int, int, int]) -> np.ndarray:
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    x0, y0, x1, y1 = box
    return arr[y0:y1, x0:x1]


# ---------------------------------------------------------------------------
# 1. 样张生成与防字体膨胀校验
# ---------------------------------------------------------------------------
class TestSampleGenerator:
    def test_all_five_samples_exist_and_valid(self, samples: dict[str, Path]) -> None:
        assert len(samples) == 5
        for p in samples.values():
            assert p.exists() and p.stat().st_size > 10_000

        # 样张 01：2 页，体积远小于 19MB（防字体膨胀）
        with fitz.open(str(samples["exam_pdf"])) as doc:
            assert len(doc) == 2
        assert samples["exam_pdf"].stat().st_size < 3 * 1024 * 1024

        # 样张 02：有效 PNG
        with Image.open(samples["seal_png"]) as img:
            assert img.width > 800 and img.height > 1000

        # 样张 03：2 页横向 A3
        with fitz.open(str(samples["a3_pdf"])) as doc:
            assert len(doc) == 2
            for page in doc:
                assert abs(page.rect.width - A3_LANDSCAPE_W_PT) < 2.0
                assert abs(page.rect.height - A3_LANDSCAPE_H_PT) < 2.0
        assert samples["a3_pdf"].stat().st_size < 1 * 1024 * 1024

        # 样张 04：3 页大图，约 3~5MB
        with fitz.open(str(samples["large_pdf"])) as doc:
            assert len(doc) == 3
        size_mb = samples["large_pdf"].stat().st_size / (1024 * 1024)
        assert 2.5 <= size_mb <= 6.0

        # 样张 05：无打开密码、含权限锁与元数据
        with fitz.open(str(samples["restricted_pdf"])) as doc:
            assert not doc.needs_pass
            assert not (doc.permissions & fitz.PDF_PERM_PRINT)
            assert not (doc.permissions & fitz.PDF_PERM_COPY)
            assert doc.metadata.get("author")
        assert samples["restricted_pdf"].stat().st_size < 1 * 1024 * 1024


# ---------------------------------------------------------------------------
# 2. cleaner 模块（4 种模式像素级定量断言 + 框选涂白 + 混合输入导出）
# ---------------------------------------------------------------------------
class TestCleaner:
    def test_four_modes_pixel_quantitative(self, samples: dict[str, Path]) -> None:
        from exampdf_box.cleaner import CleanOptions, clean_image

        src = _make_synthetic_exam_image()

        # 区域坐标
        bg_box = (490, 260, 570, 360)
        # 取线条中心像素区域检测
        black_y = [125, 141, 157, 173, 189, 205]

        def stroke_luma(img: Image.Image, x0: int, x1: int) -> float:
            arr = np.asarray(img.convert("RGB"), dtype=np.float32)
            pts = np.concatenate([arr[y - 1 : y + 2, x0 + 5 : x1 - 5].reshape(-1, 3) for y in black_y], axis=0)
            return float(pts.mean())

        def stroke_rgb(img: Image.Image, x0: int, x1: int) -> np.ndarray:
            arr = np.asarray(img.convert("RGB"), dtype=np.float32)
            return np.concatenate([arr[y - 1 : y + 2, x0 + 5 : x1 - 5].reshape(-1, 3) for y in black_y], axis=0)

        # 原图背景确实是灰暗的 (< 200)
        assert _region_rgb(src, bg_box).mean() < 200.0

        # 模式 1: erase_handwriting — 灰底变纯白(>240)、红蓝笔迹被擦除(>225)、黑字印刷保留(<90)
        out_erase = clean_image(src, CleanOptions(mode="erase_handwriting", sensitivity=55, brightness=55))
        assert _region_rgb(out_erase, bg_box).mean() > 240.0
        assert stroke_luma(out_erase, 205, 295) > 225.0, "蓝色手写笔迹未被有效擦除"
        assert stroke_luma(out_erase, 365, 455) > 225.0, "红色批改笔迹未被有效擦除"
        assert stroke_luma(out_erase, 45, 135) < 90.0, "黑色印刷题干被误擦除"

        # 模式 2: erase_red_only — 灰底变白(>240)、红笔擦除(>225)、蓝笔保留、黑字保留
        out_red = clean_image(src, CleanOptions(mode="erase_red_only", sensitivity=55, brightness=55))
        assert _region_rgb(out_red, bg_box).mean() > 240.0
        assert stroke_luma(out_red, 365, 455) > 225.0, "仅去红笔模式未能清除红色批注"
        blue_pixels = stroke_rgb(out_red, 205, 295)
        assert blue_pixels[:, 2].mean() - blue_pixels[:, 0].mean() > 40.0 or blue_pixels.mean() < 185.0, (
            "仅去红笔模式误擦除了蓝色作答笔迹"
        )
        assert stroke_luma(out_red, 45, 135) < 90.0

        # 模式 3: bleach_gray — 灰底变纯白(>240)、黑字保留(<90)
        out_bleach = clean_image(src, CleanOptions(mode="bleach_gray", sensitivity=50, brightness=55))
        assert _region_rgb(out_bleach, bg_box).mean() > 240.0
        assert stroke_luma(out_bleach, 45, 135) < 90.0

        # 模式 4: bleach_keep_red_seal — 合成图 + 真实红章证明图双重验证
        out_seal_syn = clean_image(src, CleanOptions(mode="bleach_keep_red_seal", sensitivity=50, brightness=55))
        assert _region_rgb(out_seal_syn, bg_box).mean() > 240.0
        red_pixels = stroke_rgb(out_seal_syn, 365, 455)
        assert (red_pixels[:, 0] - np.maximum(red_pixels[:, 1], red_pixels[:, 2])).mean() > 80.0, (
            "保红章模式丢失了高饱和红色印章像素"
        )
        assert stroke_luma(out_seal_syn, 45, 135) < 90.0

        # 真实样张 02（灰黄阴影带圆形红章）定量验证
        with Image.open(samples["seal_png"]) as seal_img:
            seal_src = seal_img.convert("RGB")
        src_arr = np.asarray(seal_src, dtype=np.float32)
        src_bg_luma = src_arr[60:180, 950:1150].mean()
        src_red_mask = (src_arr[:, :, 0] > 140) & ((src_arr[:, :, 0] - np.maximum(src_arr[:, :, 1], src_arr[:, :, 2])) > 70)
        src_red_count = int(src_red_mask.sum())
        assert src_bg_luma < 220.0
        assert src_red_count > 3000

        seal_cleaned = clean_image(seal_src, CleanOptions(mode="bleach_keep_red_seal", sensitivity=50, brightness=55))
        dst_arr = np.asarray(seal_cleaned.convert("RGB"), dtype=np.float32)
        dst_bg_luma = dst_arr[60:180, 950:1150].mean()
        dst_red_mask = (dst_arr[:, :, 0] > 140) & ((dst_arr[:, :, 0] - np.maximum(dst_arr[:, :, 1], dst_arr[:, :, 2])) > 70)
        dst_red_count = int(dst_red_mask.sum())
        assert dst_bg_luma > 240.0, f"真实证明图灰底漂白不足，背景均值={dst_bg_luma:.1f}"
        assert dst_red_count >= src_red_count * 0.6, (
            f"真实红章像素留存不足：{dst_red_count} vs 原始 {src_red_count}"
        )

    def test_whiteout_boxes_and_mixed_pdf_export(self, samples: dict[str, Path], tmp_path: Path) -> None:
        from exampdf_box.cleaner import (
            CleanOptions,
            WhiteoutBox,
            clean_image,
            clean_to_pdf,
            get_input_page_count,
            load_page_image,
            render_preview_pair,
        )

        src = _make_synthetic_exam_image()
        # 框选涂白顶部姓名栏 (x=[40,260], y=[20,70] -> 归一化 x=[0.06, 0.45], y=[0.04, 0.19])
        box_p0 = WhiteoutBox(page_index=0, x0=0.05, y0=0.04, x1=0.45, y1=0.19)
        opts_p0 = CleanOptions(mode="bleach_gray", whiteout_boxes=[box_p0])

        out_p0 = clean_image(src, opts_p0, page_index=0)
        out_p1 = clean_image(src, opts_p0, page_index=1)
        # 第 0 页被精准涂纯白
        assert _region_rgb(out_p0, (45, 25, 255, 65)).min() >= 250.0
        # 第 1 页不受 page_index=0 限制的涂白框影响
        assert _region_rgb(out_p1, (45, 25, 255, 65)).mean() < 80.0

        # page_index=None 应用全部页
        box_all = WhiteoutBox(page_index=None, x0=0.05, y0=0.04, x1=0.45, y1=0.19)
        out_all_p1 = clean_image(src, CleanOptions(mode="bleach_gray", whiteout_boxes=[box_all]), page_index=1)
        assert _region_rgb(out_all_p1, (45, 25, 255, 65)).min() >= 250.0

        # 多图 + PDF 混合输入导出验证
        mixed_inputs = [str(samples["exam_pdf"]), str(samples["seal_png"])]
        assert get_input_page_count(mixed_inputs) == 3

        loaded = load_page_image(mixed_inputs, page_index=2, dpi=120)
        assert loaded.mode == "RGB" and loaded.width > 100

        before_img, after_img = render_preview_pair(
            mixed_inputs,
            page_index=0,
            options=CleanOptions(mode="erase_handwriting", whiteout_boxes=[box_all]),
            preview_dpi=100,
        )
        assert before_img.size == after_img.size

        out_pdf = tmp_path / "cleaned_mixed.pdf"
        progress_hits: list[int] = []
        res = clean_to_pdf(
            mixed_inputs,
            str(out_pdf),
            CleanOptions(mode="erase_handwriting", dpi=130, whiteout_boxes=[box_all]),
            progress_cb=lambda *a: progress_hits.append(1),
        )
        assert out_pdf.exists()
        assert res["pages"] == 3
        assert res["output_bytes"] == out_pdf.stat().st_size > 10_000
        assert len(progress_hits) > 0
        with fitz.open(str(out_pdf)) as doc:
            assert len(doc) == 3


# ---------------------------------------------------------------------------
# 3. pages 模块（合并/拆分/删页旋转/A3切A4/A4二合一与四合一）
# ---------------------------------------------------------------------------
class TestPages:
    def test_parse_ranges_merge_split_edit(self, samples: dict[str, Path], tmp_path: Path) -> None:
        from exampdf_box.pages import (
            edit_pdf_pages,
            get_pdf_page_count,
            get_pdf_page_thumbnails,
            merge_pdfs,
            parse_page_ranges,
            split_pdf_by_ranges,
            split_pdf_every_n,
        )

        assert parse_page_ranges("1-2, 4, 3-3", 5) == [[0, 1], [3], [2]]
        with pytest.raises(ValueError):
            parse_page_ranges("1-9", 5)

        assert get_pdf_page_count(str(samples["exam_pdf"])) == 2
        thumbs = get_pdf_page_thumbnails(str(samples["exam_pdf"]), max_width=120)
        assert len(thumbs) == 2 and all(t.width <= 122 for t in thumbs)

        # 合并 2 页 + 3 页 = 5 页
        merged = tmp_path / "merged.pdf"
        res_m = merge_pdfs([str(samples["exam_pdf"]), str(samples["large_pdf"])], str(merged))
        assert res_m["pages"] == 5 and get_pdf_page_count(str(merged)) == 5

        # 按区间拆分
        range_dir = tmp_path / "split_ranges"
        range_files = split_pdf_by_ranges(str(merged), str(range_dir), "1-2, 4-5")
        assert len(range_files) == 2
        assert get_pdf_page_count(range_files[0]) == 2
        assert get_pdf_page_count(range_files[1]) == 2

        # 每 N 页拆分（5 页每 2 页 -> 2, 2, 1 共 3 份）
        every_dir = tmp_path / "split_every"
        every_files = split_pdf_every_n(str(merged), str(every_dir), 2)
        assert [get_pdf_page_count(f) for f in every_files] == [2, 2, 1]

        # 删页 + 重排 + 顺时针旋转 90°
        edited = tmp_path / "edited.pdf"
        res_e = edit_pdf_pages(str(merged), str(edited), [(2, 90), (0, 180)])
        assert res_e["pages"] == 2
        with fitz.open(str(edited)) as doc:
            assert len(doc) == 2
            # 第 0 页旋转 90° 后横向变宽（width > height）
            assert doc[0].rect.width > doc[0].rect.height

    def test_a3_split_and_a4_impose(self, samples: dict[str, Path], tmp_path: Path) -> None:
        from exampdf_box.pages import get_pdf_page_count, impose_a4, split_a3_to_a4

        # A3 双栏切 A4：2 页横向 A3 -> 4 页标准 A4 竖页
        a4_out = tmp_path / "a3_to_a4.pdf"
        res_a3 = split_a3_to_a4(str(samples["a3_pdf"]), str(a4_out), right_to_left=False)
        assert res_a3["pages"] == 4
        with fitz.open(str(a4_out)) as doc:
            assert len(doc) == 4
            for page in doc:
                assert abs(page.rect.width - A4_WIDTH_PT) < 2.5
                assert abs(page.rect.height - A4_HEIGHT_PT) < 2.5

        # 先右后左切分也正常输出 4 页
        a4_rtl = tmp_path / "a3_to_a4_rtl.pdf"
        res_rtl = split_a3_to_a4(str(samples["a3_pdf"]), str(a4_rtl), right_to_left=True)
        assert res_rtl["pages"] == 4

        # A4 二合一（4 页 -> 2 页横向 A4）
        imp2 = tmp_path / "impose_2up.pdf"
        res_2 = impose_a4(str(a4_out), str(imp2), per_sheet=2, draw_cut_lines=True)
        assert res_2["pages"] == 2 and get_pdf_page_count(str(imp2)) == 2
        with fitz.open(str(imp2)) as doc:
            assert doc[0].rect.width > doc[0].rect.height

        # A4 四合一（4 页 -> 1 页竖向 A4）
        imp4 = tmp_path / "impose_4up.pdf"
        res_4 = impose_a4(str(a4_out), str(imp4), per_sheet=4, draw_cut_lines=True)
        assert res_4["pages"] == 1 and get_pdf_page_count(str(imp4)) == 1
        with fitz.open(str(imp4)) as doc:
            assert doc[0].rect.height > doc[0].rect.width


# ---------------------------------------------------------------------------
# 4. compressor 模块（3 档预设与 target_mb 红线达标）
# ---------------------------------------------------------------------------
class TestCompressor:
    def test_three_presets_and_target_mb(self, samples: dict[str, Path], tmp_path: Path) -> None:
        from exampdf_box.compressor import compress_pdf

        src_pdf = str(samples["large_pdf"])
        src_size = samples["large_pdf"].stat().st_size

        sizes: dict[str, int] = {}
        for preset in ("high", "balanced", "extreme"):
            out = tmp_path / f"cmp_{preset}.pdf"
            res = compress_pdf(src_pdf, str(out), preset=preset)
            assert out.exists()
            assert res["input_bytes"] == src_size
            assert res["output_bytes"] == out.stat().st_size
            assert res["output_bytes"] < src_size
            assert res["saved_percent"] > 20.0
            sizes[preset] = res["output_bytes"]
            with fitz.open(str(out)) as doc:
                assert len(doc) == 3

        assert sizes["extreme"] <= sizes["high"]

        # 指定目标红线 target_mb = 1.0 MB，验证必须精准压至 ≤ 1.0 MB
        target_out = tmp_path / "cmp_target_1mb.pdf"
        res_t = compress_pdf(src_pdf, str(target_out), preset="balanced", target_mb=1.0)
        assert res_t["reached_target"] is True
        assert res_t["output_bytes"] <= 1.0 * 1024 * 1024
        assert res_t["saved_percent"] >= 70.0


# ---------------------------------------------------------------------------
# 5. converter 模块（PDF 转图 / 无缝长图 / 多图合 A4 PDF）
# ---------------------------------------------------------------------------
class TestConverter:
    def test_pdf_to_images_and_images_to_pdf(self, samples: dict[str, Path], tmp_path: Path) -> None:
        from exampdf_box.converter import images_to_pdf, pdf_to_images

        # 逐页转 PNG
        img_dir = tmp_path / "pages_png"
        pngs = pdf_to_images(str(samples["exam_pdf"]), str(img_dir), fmt="png", dpi=110, merge_long=False)
        assert len(pngs) == 2
        with Image.open(pngs[0]) as p0:
            single_h = p0.height

        # 无缝长图
        long_dir = tmp_path / "long_img"
        longs = pdf_to_images(str(samples["exam_pdf"]), str(long_dir), fmt="jpg", dpi=110, merge_long=True)
        assert len(longs) == 1
        with Image.open(longs[0]) as long_img:
            assert long_img.height >= int(single_h * 1.9)

        # 多图合 PDF（测试 a4_fit / a4_fill / original）
        for mode in ("a4_fit", "a4_fill", "original"):
            out_pdf = tmp_path / f"from_imgs_{mode}.pdf"
            res = images_to_pdf(pngs, str(out_pdf), page_size=mode)
            assert res["pages"] == 2 and out_pdf.exists()
            with fitz.open(str(out_pdf)) as doc:
                assert len(doc) == 2
                if mode in ("a4_fit", "a4_fill"):
                    assert abs(doc[0].rect.width - A4_WIDTH_PT) < 2.5
                    assert abs(doc[0].rect.height - A4_HEIGHT_PT) < 2.5


# ---------------------------------------------------------------------------
# 6. watermark 模块（文字水印 + 页码 + 防字体膨胀）
# ---------------------------------------------------------------------------
class TestWatermark:
    def test_watermark_preview_and_apply_no_font_bloat(self, samples: dict[str, Path], tmp_path: Path) -> None:
        from exampdf_box.watermark import WatermarkOptions, apply_watermark, preview_watermark_page

        opts = WatermarkOptions(
            text="内部教研资料 严禁外传",
            font_size=30,
            angle=35.0,
            opacity=0.22,
            color=(120, 120, 120),
            add_page_number=True,
            page_num_format="第 {page} 页 / 共 {total} 页",
            page_num_pos="bottom_center",
        )

        prev = preview_watermark_page(str(samples["a3_pdf"]), 0, opts, dpi=100)
        assert isinstance(prev, Image.Image) and prev.width > 300

        out_pdf = tmp_path / "watermarked.pdf"
        res = apply_watermark(str(samples["a3_pdf"]), str(out_pdf), opts)
        assert out_pdf.exists()
        assert res["output_bytes"] == out_pdf.stat().st_size
        # 严格校验防字体膨胀：绝不能变成十几 MB 的大文件
        assert out_pdf.stat().st_size < 2.5 * 1024 * 1024, (
            f"加水印后体积异常膨胀至 {out_pdf.stat().st_size / 1024 / 1024:.2f} MB！"
        )

        with fitz.open(str(samples["a3_pdf"])) as orig_doc, fitz.open(str(out_pdf)) as wm_doc:
            assert len(wm_doc) == len(orig_doc)
            # 验证画面确实有可见水印叠加差异
            p_orig = np.frombuffer(orig_doc[0].get_pixmap(dpi=72, alpha=False).samples, dtype=np.uint8)
            p_wm = np.frombuffer(wm_doc[0].get_pixmap(dpi=72, alpha=False).samples, dtype=np.uint8)
            assert p_orig.shape == p_wm.shape
            assert float(np.abs(p_orig.astype(np.int16) - p_wm.astype(np.int16)).mean()) > 0.5


# ---------------------------------------------------------------------------
# 7. security 模块（去权限锁 + 已知密码解密 + 清空元数据）
# ---------------------------------------------------------------------------
class TestSecurity:
    def test_unlock_permissions_and_strip_metadata(self, samples: dict[str, Path], tmp_path: Path) -> None:
        from exampdf_box.security import inspect_pdf_security, unlock_and_sanitize_pdf

        info = inspect_pdf_security(str(samples["restricted_pdf"]))
        assert info["needs_pass"] is False
        assert info["is_encrypted"] is True
        assert info["permissions"]["print"] is False
        assert info["permissions"]["copy"] is False
        assert info["metadata"].get("author")

        unlocked_pdf = tmp_path / "unlocked.pdf"
        res = unlock_and_sanitize_pdf(str(samples["restricted_pdf"]), str(unlocked_pdf), strip_metadata=True)
        assert res["unlocked"] is True and res["metadata_cleared"] is True

        info_after = inspect_pdf_security(str(unlocked_pdf))
        assert info_after["needs_pass"] is False
        assert info_after["is_encrypted"] is False
        assert info_after["permissions"]["print"] is True
        assert info_after["permissions"]["copy"] is True
        assert not info_after["metadata"].get("author")
        assert not info_after["metadata"].get("keywords")

    def test_decrypt_with_known_password(self, tmp_path: Path) -> None:
        from exampdf_box.security import inspect_pdf_security, unlock_and_sanitize_pdf

        enc_pdf = create_password_protected_pdf(tmp_path / "pw_1234.pdf", password="1234")
        info = inspect_pdf_security(str(enc_pdf))
        assert info["needs_pass"] is True

        # 错误密码应拒绝
        with pytest.raises(ValueError):
            unlock_and_sanitize_pdf(str(enc_pdf), str(tmp_path / "fail.pdf"), password="wrong")

        # 正确密码 1234 解密成功
        ok_pdf = tmp_path / "decrypted.pdf"
        res = unlock_and_sanitize_pdf(str(enc_pdf), str(ok_pdf), password="1234", strip_metadata=True)
        assert res["unlocked"] is True and ok_pdf.exists()

        after = inspect_pdf_security(str(ok_pdf))
        assert after["needs_pass"] is False
        assert after["is_encrypted"] is False
        assert after["page_count"] == 1
        assert not after["metadata"].get("author")


# ---------------------------------------------------------------------------
# 8. CLI 核心子命令端到端跑通
# ---------------------------------------------------------------------------
class TestCLI:
    def test_cli_subcommands(self, samples: dict[str, Path], tmp_path: Path) -> None:
        from exampdf_box.cli import main as cli_main

        # --help 正常退出 0
        proc_help = subprocess.run(
            [sys.executable, "-m", "exampdf_box", "--help"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc_help.returncode == 0
        assert "clean" in proc_help.stdout and "a3split" in proc_help.stdout

        # 1. clean
        clean_out = tmp_path / "cli_clean.pdf"
        assert (
            cli_main(
                [
                    "clean",
                    str(samples["exam_pdf"]),
                    "-o",
                    str(clean_out),
                    "--mode",
                    "erase_handwriting",
                    "--dpi",
                    "120",
                    "--whiteout",
                    "0:0.05,0.02,0.95,0.08",
                ]
            )
            == 0
        )
        assert clean_out.exists()

        # 2. a3split
        a3_out = tmp_path / "cli_a4.pdf"
        assert cli_main(["a3split", str(samples["a3_pdf"]), "-o", str(a3_out)]) == 0
        assert a3_out.exists()

        # 3. impose
        imp_out = tmp_path / "cli_impose.pdf"
        assert cli_main(["impose", str(a3_out), "-o", str(imp_out), "--per-sheet", "2"]) == 0
        assert imp_out.exists()

        # 4. merge
        merge_out = tmp_path / "cli_merge.pdf"
        assert cli_main(["merge", str(samples["exam_pdf"]), str(samples["restricted_pdf"]), "-o", str(merge_out)]) == 0
        assert merge_out.exists()

        # 5. split
        split_dir = tmp_path / "cli_split"
        assert cli_main(["split", str(a3_out), "-o", str(split_dir), "--every", "2"]) == 0
        assert len(list(split_dir.glob("*.pdf"))) == 2

        # 6. compress
        cmp_out = tmp_path / "cli_cmp.pdf"
        assert cli_main(["compress", str(samples["large_pdf"]), "-o", str(cmp_out), "--target-mb", "1.2"]) == 0
        assert cmp_out.exists() and cmp_out.stat().st_size <= 1.2 * 1024 * 1024

        # 7. pdf2img + 8. img2pdf
        img_dir = tmp_path / "cli_imgs"
        assert cli_main(["pdf2img", str(samples["exam_pdf"]), "-o", str(img_dir), "--dpi", "100"]) == 0
        imgs = sorted(str(p) for p in img_dir.glob("*.png"))
        assert len(imgs) == 2

        img_pdf = tmp_path / "cli_img2pdf.pdf"
        assert cli_main(["img2pdf", *imgs, "-o", str(img_pdf), "--page-size", "a4_fit"]) == 0
        assert img_pdf.exists()

        # 9. watermark
        wm_out = tmp_path / "cli_wm.pdf"
        assert cli_main(["watermark", str(a3_out), "-o", str(wm_out), "--text", "CLI水印测试", "--page-number"]) == 0
        assert wm_out.exists()

        # 10. unlock (--inspect + unlock)
        assert cli_main(["unlock", str(samples["restricted_pdf"]), "--inspect"]) == 0
        unlock_out = tmp_path / "cli_unlock.pdf"
        assert cli_main(["unlock", str(samples["restricted_pdf"]), "-o", str(unlock_out)]) == 0
        assert unlock_out.exists()


# ---------------------------------------------------------------------------
# 9. GUI 离屏冒烟测试（实例化 MainWindow 并遍历首页与 6 个工作台）
# ---------------------------------------------------------------------------
class TestGUISmoke:
    def test_main_window_offscreen_navigation(self) -> None:
        smoke_code = r"""
import sys
from PySide6.QtWidgets import QApplication
from gui.main_window import MainWindow

app = QApplication(sys.argv)
win = MainWindow()
win.show()
app.processEvents()

views = ["home", "cleaner", "pages", "compress", "convert", "watermark", "security", "home"]
for name in views:
    win.switch_view(name)
    app.processEvents()

win.close()
app.quit()
print("GUI_SMOKE_OK")
"""
        env = os.environ.copy()
        env["QT_QPA_PLATFORM"] = "offscreen"
        proc = subprocess.run(
            [sys.executable, "-c", smoke_code],
            cwd=str(PROJECT_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, f"GUI 离屏冒烟失败:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        assert "GUI_SMOKE_OK" in proc.stdout
