"""自动化实景截屏与真实样张效果素材生成脚本（卷小助 ExamPDF）。

运行环境：C:\\Users\\黄淦鸿\\Desktop\\antigravity-self\\exampdf-box\\.venv\\Scripts\\python.exe
生成：
1. docs/assets/gui_home_preview.png          — 首屏六宫格功能导航页
2. docs/assets/gui_cleaner_compare.png       — 试卷擦手写左右分屏实时对比实景（含框选涂白）
3. docs/assets/gui_compress_preview.png      — 极限瘦身压缩对比实景
4. docs/assets/demo_assets/*.png             — 真实核心引擎处理前后的高清对比图（供封面与视频使用）
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pymupdf as fitz
from PIL import Image
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from exampdf_box import __app_name__, __version__
from exampdf_box.cleaner import CleanOptions, WhiteoutBox, clean_image, load_page_image
from exampdf_box.compressor import compress_pdf
from exampdf_box.pages import impose_a4, split_a3_to_a4
from gui.main_window import MainWindow
from gui.styles import APP_STYLESHEET
from tests.sample_generator import generate_all_samples


BRAIN_DIR = Path(
    r"C:\Users\黄淦鸿\.gemini\antigravity\brain\15a827eb-e1cc-4f18-9b00-a380753b99cc"
)


def _render_pdf_page(pdf_path: Path, page_idx: int = 0, dpi: int = 180) -> Image.Image:
    zoom = dpi / 72.0
    with fitz.open(str(pdf_path)) as doc:
        pix = doc[page_idx].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def generate_engine_demo_assets(samples_dir: Path, demo_assets_dir: Path) -> dict:
    """运行真实核心处理引擎，产出封面和视频所用的 100% 真实前后对比高清图。"""
    demo_assets_dir.mkdir(parents=True, exist_ok=True)

    exam_pdf = samples_dir / "01_期末数学模拟卷_带红蓝手写与灰底.pdf"
    seal_png = samples_dir / "02_手机拍扫描证明_灰底带红章.png"
    a3_pdf = samples_dir / "03_A3双栏期末真题卷.pdf"
    big_pdf = samples_dir / "04_待瘦身大图资料包.pdf"

    # 1. 试卷擦红蓝手写 + 姓名栏框选涂白（高清 200 DPI）
    raw_exam = load_page_image([str(exam_pdf)], 0, dpi=200)
    raw_exam.save(str(demo_assets_dir / "exam_raw.png"), "PNG", optimize=True)

    clean_opts = CleanOptions(
        mode="erase_handwriting",
        sensitivity=58,
        brightness=58,
        dpi=200,
        whiteout_boxes=[WhiteoutBox(page_index=0, x0=0.056, y0=0.025, x1=0.944, y1=0.064)],
    )
    clean_exam = clean_image(raw_exam, clean_opts, page_index=0)
    clean_exam.save(str(demo_assets_dir / "exam_clean.png"), "PNG", optimize=True)

    # 2. 手机拍扫描证明：去灰底完整保留红章
    raw_seal = Image.open(seal_png).convert("RGB")
    raw_seal.save(str(demo_assets_dir / "seal_raw.png"), "PNG", optimize=True)
    seal_opts = CleanOptions(mode="bleach_keep_red_seal", sensitivity=55, brightness=60, dpi=200)
    clean_seal = clean_image(raw_seal, seal_opts, page_index=0)
    clean_seal.save(str(demo_assets_dir / "seal_clean.png"), "PNG", optimize=True)

    # 3. A3 双栏切 A4 + A4 二合一缩印拼版
    raw_a3 = _render_pdf_page(a3_pdf, 0, dpi=150)
    raw_a3.save(str(demo_assets_dir / "a3_raw.png"), "PNG", optimize=True)

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        a4_split_pdf = td_path / "a4_split.pdf"
        split_a3_to_a4(str(a3_pdf), str(a4_split_pdf))
        _render_pdf_page(a4_split_pdf, 0, dpi=160).save(
            str(demo_assets_dir / "a4_split_p1.png"), "PNG", optimize=True
        )
        _render_pdf_page(a4_split_pdf, 1, dpi=160).save(
            str(demo_assets_dir / "a4_split_p2.png"), "PNG", optimize=True
        )

        a4_imp_pdf = td_path / "a4_impose.pdf"
        impose_a4(str(a4_split_pdf), str(a4_imp_pdf), per_sheet=2, draw_cut_lines=True)
        _render_pdf_page(a4_imp_pdf, 0, dpi=160).save(
            str(demo_assets_dir / "a4_impose_2in1.png"), "PNG", optimize=True
        )

        # 4. 真实压缩 04_待瘦身大图资料包.pdf（目标红线 <= 1.0 MB，真实展示大幅瘦身）
        compressed_pdf = td_path / "compressed.pdf"
        cmp_res = compress_pdf(
            str(big_pdf), str(compressed_pdf), preset="balanced", target_mb=1.0
        )

    print(
        f"[OK] 核心引擎真实对比素材已生成至: {demo_assets_dir} | "
        f"压缩实测: {cmp_res['input_bytes']/1048576:.2f}MB -> {cmp_res['output_bytes']/1048576:.2f}MB "
        f"(节省 {cmp_res['saved_percent']:.1f}%)"
    )
    return cmp_res


def main() -> int:
    assets_dir = ROOT / "docs" / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    demo_assets_dir = assets_dir / "demo_assets"

    samples_dir = ROOT / "tests" / "demo_samples"
    if not (samples_dir / "01_期末数学模拟卷_带红蓝手写与灰底.pdf").exists():
        generate_all_samples(samples_dir)

    cmp_res = generate_engine_demo_assets(samples_dir, demo_assets_dir)

    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(APP_STYLESHEET)

    win = MainWindow()
    win.resize(1340, 840)
    # 遵循 Windows Qt6 规范：使用 WA_DontShowOnScreen 保留系统微软雅黑清晰渲染且不弹窗干扰桌面
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.show()
    app.processEvents()

    exam_pdf = str(samples_dir / "01_期末数学模拟卷_带红蓝手写与灰底.pdf")
    big_pdf = str(samples_dir / "04_待瘦身大图资料包.pdf")

    def step1_home() -> None:
        win.switch_view("home")
        app.processEvents()
        out_home = assets_dir / "gui_home_preview.png"
        win.grab().save(str(out_home), "PNG")
        print(f"[OK] 首屏六宫格截图已保存: {out_home}")
        QTimer.singleShot(180, step2_cleaner)

    def step2_cleaner() -> None:
        win.switch_view("cleaner")
        app.processEvents()
        win.cleaner_view.load_files([exam_pdf])
        # 添加顶部姓名栏涂白框，真实展示「自动擦红蓝手写 + 手动框选涂白」双重震撼效果
        win.cleaner_view.add_whiteout_box(0.056, 0.025, 0.944, 0.064, apply_all=False)
        app.processEvents()

        def grab_cleaner() -> None:
            out_cleaner = assets_dir / "gui_cleaner_compare.png"
            win.grab().save(str(out_cleaner), "PNG")
            print(f"[OK] 试卷擦手写分屏对比截图已保存: {out_cleaner}")
            QTimer.singleShot(180, step3_compress)

        QTimer.singleShot(300, grab_cleaner)

    def step3_compress() -> None:
        win.switch_view("compress")
        app.processEvents()
        win.compress_view.load_file(big_pdf)
        win.compress_view.set_target_mb(1.0)
        win.compress_view.display_result(cmp_res)
        app.processEvents()

        def grab_compress() -> None:
            out_cmp = assets_dir / "gui_compress_preview.png"
            win.grab().save(str(out_cmp), "PNG")
            print(f"[OK] 极限瘦身压缩对比截图已保存: {out_cmp}")

            # 同步复制两张核心高清全窗口截图至 conversation brain 目录供 Swarm UI 展示
            if BRAIN_DIR.exists():
                shutil.copy2(assets_dir / "gui_home_preview.png", BRAIN_DIR / "gui_home_preview.png")
                shutil.copy2(assets_dir / "gui_cleaner_compare.png", BRAIN_DIR / "gui_cleaner_compare.png")
                print(f"[OK] 已复制高清全窗口截图到 brain 目录: {BRAIN_DIR}")

            win.close()
            app.quit()

        QTimer.singleShot(250, grab_compress)

    QTimer.singleShot(250, step1_home)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
