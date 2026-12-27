"""卷小助 ExamPDF — PDF 与图片互转工作台。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from exampdf_box.converter import images_to_pdf, pdf_to_images
from exampdf_box.pages import get_pdf_page_count

from .widgets import (
    DropZoneWidget,
    WorkerThread,
    format_bytes,
    open_in_explorer,
)


class ConvertView(QWidget):
    """PDF ↔ 图片互转工作台。"""

    status_message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pdf_path: str = ""
        self._image_paths: list[str] = []
        self._worker: WorkerThread | None = None
        self._last_output: str = ""
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)

        t_lbl = QLabel("PDF 与图片高清互转")
        t_lbl.setObjectName("ViewTitle")
        s_lbl = QLabel("支持 PDF 批量转 PNG/JPG 或拼接无缝长图，以及多张错题/试卷照片排序合成标准 A4 PDF")
        s_lbl.setObjectName("ViewSubtitle")
        root.addWidget(t_lbl)
        root.addWidget(s_lbl)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_pdf2img_tab(), "① PDF 转图片 / 无缝长图")
        self.tabs.addTab(self._build_img2pdf_tab(), "② 多图排序合成 PDF")
        root.addWidget(self.tabs, 1)

        footer = QFrame()
        footer.setObjectName("PanelCard")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(14, 8, 14, 8)
        fl.setSpacing(12)
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedWidth(220)
        self.result_lbl = QLabel("就绪：支持高清无损渲染与自动 EXIF 方向矫正")
        self.result_lbl.setObjectName("HintLabel")
        self.open_btn = QPushButton("打开输出位置")
        self.open_btn.setVisible(False)
        self.open_btn.clicked.connect(lambda: open_in_explorer(self._last_output))
        fl.addWidget(self.progress_bar)
        fl.addWidget(self.result_lbl, 1)
        fl.addWidget(self.open_btn)
        root.addWidget(footer)

    # ==================== Tab 1: PDF 转图片 / 长图 ====================

    def _build_pdf2img_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        self.pdf_drop = DropZoneWidget(
            title="拖拽需要转为图片的 PDF 文件到这里，或点击选择",
            subtitle="支持逐页导出高清图片，或一键纵向无缝拼接为长图",
            extensions=(".pdf",),
            multiple=False,
            file_filter="PDF 文件 (*.pdf)",
        )
        self.pdf_drop.files_selected.connect(self._load_pdf)
        layout.addWidget(self.pdf_drop)

        opt_card = QFrame()
        opt_card.setObjectName("SubCard")
        ol = QVBoxLayout(opt_card)
        ol.setContentsMargins(18, 16, 18, 16)
        ol.setSpacing(12)

        row1 = QHBoxLayout()
        row1.setSpacing(16)
        fmt_lbl = QLabel("输出格式：")
        fmt_lbl.setObjectName("FieldLabel")
        self.fmt_group = QButtonGroup(self)
        self.rb_png = QRadioButton("PNG（无损超清，推荐文字试卷）")
        self.rb_jpg = QRadioButton("JPG（体积轻巧，适合微信/手机转发）")
        self.rb_png.setChecked(True)
        self.fmt_group.addButton(self.rb_png)
        self.fmt_group.addButton(self.rb_jpg)

        dpi_lbl = QLabel("清晰度 DPI：")
        dpi_lbl.setObjectName("FieldLabel")
        self.dpi_combo = QComboBox()
        self.dpi_combo.addItem("150 DPI（标准屏幕阅读）", 150)
        self.dpi_combo.addItem("200 DPI（推荐高清）", 200)
        self.dpi_combo.addItem("300 DPI（印刷级超清）", 300)
        self.dpi_combo.setCurrentIndex(1)

        row1.addWidget(fmt_lbl)
        row1.addWidget(self.rb_png)
        row1.addWidget(self.rb_jpg)
        row1.addSpacing(16)
        row1.addWidget(dpi_lbl)
        row1.addWidget(self.dpi_combo)
        row1.addStretch(1)
        ol.addLayout(row1)

        self.merge_long_chk = QCheckBox("纵向一键拼接为单张无缝长图（适合长图文分享、手机上下滑动阅读）")
        ol.addWidget(self.merge_long_chk)
        layout.addWidget(opt_card)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.pdf2img_btn = QPushButton("🖼 选择导出目录并开始转换")
        self.pdf2img_btn.setObjectName("PrimaryBtn")
        self.pdf2img_btn.setEnabled(False)
        self.pdf2img_btn.clicked.connect(self._run_pdf2img)
        btn_row.addWidget(self.pdf2img_btn)
        layout.addLayout(btn_row)

        self.out_img_list = QListWidget()
        self.out_img_list.setMaximumHeight(160)
        self.out_img_list.setVisible(False)
        layout.addWidget(self.out_img_list)
        layout.addStretch(1)
        return page

    # ==================== Tab 2: 多图合 PDF ====================

    def _build_img2pdf_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        self.img_drop = DropZoneWidget(
            title="拖拽多张 JPG / PNG / BMP 照片到这里，或点击添加图片",
            subtitle="自动矫正手机拍照 EXIF 旋转，按下方列表顺序合成为 PDF",
            extensions=(".jpg", ".jpeg", ".png", ".bmp", ".webp"),
            multiple=True,
            file_filter="图片文件 (*.jpg *.jpeg *.png *.bmp *.webp)",
            compact=True,
        )
        self.img_drop.files_selected.connect(self._add_images)
        layout.addWidget(self.img_drop)

        body_row = QHBoxLayout()
        body_row.setSpacing(14)

        # 左侧图片列表
        left_box = QVBoxLayout()
        left_box.setSpacing(8)
        self.img_list = QListWidget()
        self.img_list.setIconSize(QSize(56, 56))
        left_box.addWidget(self.img_list, 1)

        l_btns = QHBoxLayout()
        l_btns.setSpacing(8)
        up_btn = QPushButton("↑ 上移")
        up_btn.clicked.connect(lambda: self._move_img(-1))
        dn_btn = QPushButton("↓ 下移")
        dn_btn.clicked.connect(lambda: self._move_img(1))
        rm_btn = QPushButton("移除选中")
        rm_btn.clicked.connect(self._remove_img)
        clr_btn = QPushButton("清空全部")
        clr_btn.setObjectName("DangerGhostBtn")
        clr_btn.clicked.connect(self._clear_imgs)
        l_btns.addWidget(up_btn)
        l_btns.addWidget(dn_btn)
        l_btns.addWidget(rm_btn)
        l_btns.addWidget(clr_btn)
        l_btns.addStretch(1)
        left_box.addLayout(l_btns)

        # 右侧排版选项
        right_card = QFrame()
        right_card.setObjectName("SubCard")
        right_card.setFixedWidth(310)
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(16, 16, 16, 16)
        rl.setSpacing(12)

        r_title = QLabel("页面排版尺寸")
        r_title.setObjectName("SectionTitle")
        rl.addWidget(r_title)

        self.size_group = QButtonGroup(self)
        self.rb_a4_fit = QRadioButton("标准 A4 留白居中（推荐打印）")
        self.rb_a4_fill = QRadioButton("标准 A4 铺满纸张")
        self.rb_orig = QRadioButton("保持每张图片原始尺寸")
        self.rb_a4_fit.setChecked(True)
        for rb in (self.rb_a4_fit, self.rb_a4_fill, self.rb_orig):
            self.size_group.addButton(rb)
            rl.addWidget(rb)

        rl.addStretch(1)
        self.img_count_lbl = QLabel("当前已添加 0 张图片")
        self.img_count_lbl.setObjectName("HintLabel")
        rl.addWidget(self.img_count_lbl)

        self.img2pdf_btn = QPushButton("📄 一键合成 PDF 文件")
        self.img2pdf_btn.setObjectName("SuccessBtn")
        self.img2pdf_btn.setEnabled(False)
        self.img2pdf_btn.clicked.connect(self._run_img2pdf)
        rl.addWidget(self.img2pdf_btn)

        body_row.addLayout(left_box, 1)
        body_row.addWidget(right_card)
        layout.addLayout(body_row, 1)
        return page

    # ==================== 槽函数 ====================

    def _load_pdf(self, paths: list[str]) -> None:
        if not paths:
            return
        p = paths[0]
        try:
            cnt = get_pdf_page_count(p)
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"无法打开 PDF：\n{exc}")
            return
        self._pdf_path = p
        self.pdf_drop.set_selected_summary(f"已载入：{Path(p).name}（共 {cnt} 页）", "可选择 PNG/JPG 或无缝长图导出")
        self.pdf2img_btn.setEnabled(True)

    def _run_pdf2img(self) -> None:
        if not self._pdf_path:
            return
        out_dir = QFileDialog.getExistingDirectory(self, "选择图片保存目录", str(Path(self._pdf_path).parent))
        if not out_dir:
            return
        fmt = "png" if self.rb_png.isChecked() else "jpg"
        dpi = int(self.dpi_combo.currentData())
        merge_long = self.merge_long_chk.isChecked()

        self.pdf2img_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.open_btn.setVisible(False)
        self.result_lbl.setText("正在渲染 PDF 页面为高清图片...")

        self._worker = WorkerThread(
            pdf_to_images,
            self._pdf_path,
            out_dir,
            fmt=fmt,
            dpi=dpi,
            merge_long=merge_long,
            parent=self,
        )
        self._worker.progress.connect(lambda pct, msg: (self.progress_bar.setValue(pct), self.result_lbl.setText(msg or "正在渲染...")))
        self._worker.finished_result.connect(self._on_pdf2img_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_pdf2img_done(self, paths: Any) -> None:
        self.pdf2img_btn.setEnabled(True)
        self.progress_bar.setValue(100)
        files = list(paths or [])
        self.out_img_list.clear()
        for fp in files:
            self.out_img_list.addItem(fp)
        self.out_img_list.setVisible(bool(files))
        if files:
            self._last_output = files[0] if len(files) == 1 else str(Path(files[0]).parent)
            msg = f"✓ 转换完成：共输出 {len(files)} 张图片"
        else:
            msg = "✓ 转换完成"
        self.result_lbl.setText(msg)
        self.open_btn.setVisible(bool(self._last_output))
        self.status_message.emit(msg)

    def _add_images(self, paths: list[str]) -> None:
        for p in paths:
            self._image_paths.append(p)
            pix = QPixmap(p)
            icon = QIcon(pix.scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation)) if not pix.isNull() else QIcon()
            item = QListWidgetItem(icon, f"{Path(p).name}  ({format_bytes(Path(p).stat().st_size)})")
            self.img_list.addItem(item)
        self._sync_img_state()

    def _move_img(self, delta: int) -> None:
        r = self.img_list.currentRow()
        if r < 0:
            return
        nr = r + delta
        if 0 <= nr < self.img_list.count():
            item = self.img_list.takeItem(r)
            self.img_list.insertItem(nr, item)
            self.img_list.setCurrentRow(nr)
            p = self._image_paths.pop(r)
            self._image_paths.insert(nr, p)

    def _remove_img(self) -> None:
        r = self.img_list.currentRow()
        if r >= 0:
            self.img_list.takeItem(r)
            self._image_paths.pop(r)
        self._sync_img_state()

    def _clear_imgs(self) -> None:
        self.img_list.clear()
        self._image_paths.clear()
        self._sync_img_state()

    def _sync_img_state(self) -> None:
        n = len(self._image_paths)
        self.img_count_lbl.setText(f"当前已添加 {n} 张图片")
        self.img2pdf_btn.setEnabled(n > 0)

    def _run_img2pdf(self) -> None:
        if not self._image_paths:
            return
        first = Path(self._image_paths[0])
        out_path, _ = QFileDialog.getSaveFileName(
            self, "导出合成后的 PDF", str(first.with_name(f"{first.stem}_图集.pdf")), "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return
        if self.rb_a4_fill.isChecked():
            page_size = "a4_fill"
        elif self.rb_orig.isChecked():
            page_size = "original"
        else:
            page_size = "a4_fit"

        self.img2pdf_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.open_btn.setVisible(False)
        self.result_lbl.setText("正在将多张图片合成为 PDF...")

        self._worker = WorkerThread(
            images_to_pdf,
            list(self._image_paths),
            out_path,
            page_size=page_size,
            parent=self,
        )
        self._worker.progress.connect(lambda pct, msg: (self.progress_bar.setValue(pct), self.result_lbl.setText(msg or "正在合成...")))
        self._worker.finished_result.connect(self._on_img2pdf_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_img2pdf_done(self, result: Any) -> None:
        self.img2pdf_btn.setEnabled(True)
        self.progress_bar.setValue(100)
        if isinstance(result, dict):
            self._last_output = str(result.get("output_path", ""))
            msg = f"✓ 合成成功：{result.get('pages', len(self._image_paths))} 页，体积 {format_bytes(result.get('output_bytes', 0))}"
        else:
            msg = "✓ 合成成功"
        self.result_lbl.setText(msg)
        self.open_btn.setVisible(bool(self._last_output))
        self.status_message.emit(msg)

    def _on_failed(self, err: str) -> None:
        self.pdf2img_btn.setEnabled(bool(self._pdf_path))
        self.img2pdf_btn.setEnabled(bool(self._image_paths))
        self.progress_bar.setVisible(False)
        self.result_lbl.setText("处理失败")
        QMessageBox.critical(self, "转换失败", f"执行互转时出现错误：\n{err}")
