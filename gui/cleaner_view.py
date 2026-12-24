"""卷小助 ExamPDF — 试卷擦手写 & 扫描漂白工作台。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from exampdf_box.cleaner import (
    CleanMode,
    CleanOptions,
    WhiteoutBox,
    clean_image,
    clean_to_pdf,
    get_input_page_count,
    load_page_image,
)

from .widgets import (
    DropZoneWidget,
    InteractivePreviewLabel,
    WorkerThread,
    format_bytes,
    open_in_explorer,
)

MODE_ITEMS: list[tuple[CleanMode, str, str]] = [
    ("erase_handwriting", "擦红蓝手写（还原空白卷）", "去红蓝笔迹 + 纸面漂白"),
    ("erase_red_only", "仅去红笔批改", "消除红勾红叉与分数，保留黑/蓝作答"),
    ("bleach_gray", "扫描件去灰底漂白", "消除拍照阴影灰底，保留清晰黑字"),
    ("bleach_keep_red_seal", "漂白并保留红公章", "去灰底同时完整锁定红色印章"),
]


class CleanerView(QWidget):
    """试卷擦手写 & 扫描件漂白工作台（左右分屏实时高清对比 + 鼠标框选涂白）。"""

    status_message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._input_paths: list[str] = []
        self._total_pages: int = 0
        self._current_page: int = 0
        self._mode: CleanMode = "erase_handwriting"
        self._whiteout_boxes: list[WhiteoutBox] = []
        self._cached_raw_page: int = -1
        self._cached_raw_image: Image.Image | None = None
        self._last_output_path: str = ""
        self._worker: WorkerThread | None = None

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self._refresh_preview_now)

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)

        # 顶栏标题 + 文件导入区
        header_row = QHBoxLayout()
        header_row.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_lbl = QLabel("试卷擦手写 & 扫描漂白工作台")
        t_lbl.setObjectName("ViewTitle")
        s_lbl = QLabel("支持拖入 PDF 或多张试卷照片，左侧鼠标框选涂白，右侧实时预览还原效果")
        s_lbl.setObjectName("ViewSubtitle")
        title_col.addWidget(t_lbl)
        title_col.addWidget(s_lbl)
        header_row.addLayout(title_col, 1)

        self.clear_files_btn = QPushButton("清空重选")
        self.clear_files_btn.setObjectName("DangerGhostBtn")
        self.clear_files_btn.setEnabled(False)
        self.clear_files_btn.clicked.connect(self._clear_files)
        header_row.addWidget(self.clear_files_btn)
        root.addLayout(header_row)

        # 拖拽文件条
        self.drop_zone = DropZoneWidget(
            title="拖拽试卷 PDF 或多张 JPG / PNG 照片到这里，或点击添加文件",
            subtitle="支持 PDF 与照片混合导入 · 100% 本地毫秒级图像处理",
            extensions=(".pdf", ".jpg", ".jpeg", ".png", ".bmp", ".webp"),
            multiple=True,
            file_filter="试卷文件 (*.pdf *.jpg *.jpeg *.png *.bmp *.webp);;PDF 文件 (*.pdf);;图片文件 (*.jpg *.jpeg *.png *.bmp)",
            compact=True,
        )
        self.drop_zone.files_selected.connect(self.load_files)
        root.addWidget(self.drop_zone)

        # 参数控制卡片
        ctrl_card = QFrame()
        ctrl_card.setObjectName("PanelCard")
        ctrl_layout = QVBoxLayout(ctrl_card)
        ctrl_layout.setContentsMargins(16, 12, 16, 12)
        ctrl_layout.setSpacing(10)

        # 第一行：4 种清洗模式按钮组
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        mode_lbl = QLabel("清洗模式：")
        mode_lbl.setObjectName("FieldLabel")
        mode_row.addWidget(mode_lbl)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_buttons: dict[str, QPushButton] = {}
        for mode_key, label, tooltip in MODE_ITEMS:
            btn = QPushButton(label)
            btn.setObjectName("ModeBtn")
            btn.setCheckable(True)
            btn.setToolTip(tooltip)
            btn.setCursor(Qt.PointingHandCursor)
            if mode_key == self._mode:
                btn.setChecked(True)
            btn.clicked.connect(lambda _checked=False, mk=mode_key: self.set_mode(mk))
            self._mode_group.addButton(btn)
            self._mode_buttons[mode_key] = btn
            mode_row.addWidget(btn)
        mode_row.addStretch(1)
        ctrl_layout.addLayout(mode_row)

        # 第二行：灵敏度滑块 + 漂白亮度滑块 + 输出 DPI
        slider_row = QHBoxLayout()
        slider_row.setSpacing(16)

        sens_lbl = QLabel("笔迹擦除灵敏度：")
        sens_lbl.setObjectName("FieldLabel")
        self.sens_slider = QSlider(Qt.Horizontal)
        self.sens_slider.setRange(0, 100)
        self.sens_slider.setValue(55)
        self.sens_slider.setMinimumWidth(140)
        self.sens_val_lbl = QLabel("55")
        self.sens_val_lbl.setObjectName("StatusPillBlue")
        self.sens_val_lbl.setFixedWidth(42)
        self.sens_val_lbl.setAlignment(Qt.AlignCenter)
        self.sens_slider.valueChanged.connect(self._on_param_changed)

        bright_lbl = QLabel("纸面漂白亮度：")
        bright_lbl.setObjectName("FieldLabel")
        self.bright_slider = QSlider(Qt.Horizontal)
        self.bright_slider.setRange(0, 100)
        self.bright_slider.setValue(55)
        self.bright_slider.setMinimumWidth(140)
        self.bright_val_lbl = QLabel("55")
        self.bright_val_lbl.setObjectName("StatusPillBlue")
        self.bright_val_lbl.setFixedWidth(42)
        self.bright_val_lbl.setAlignment(Qt.AlignCenter)
        self.bright_slider.valueChanged.connect(self._on_param_changed)

        dpi_lbl = QLabel("导出清晰度：")
        dpi_lbl.setObjectName("FieldLabel")
        self.dpi_combo = QComboBox()
        self.dpi_combo.addItem("150 DPI（轻巧省体积）", 150)
        self.dpi_combo.addItem("200 DPI（推荐打印清晰）", 200)
        self.dpi_combo.addItem("300 DPI（极致高清）", 300)
        self.dpi_combo.setCurrentIndex(1)

        slider_row.addWidget(sens_lbl)
        slider_row.addWidget(self.sens_slider, 1)
        slider_row.addWidget(self.sens_val_lbl)
        slider_row.addSpacing(10)
        slider_row.addWidget(bright_lbl)
        slider_row.addWidget(self.bright_slider, 1)
        slider_row.addWidget(self.bright_val_lbl)
        slider_row.addSpacing(10)
        slider_row.addWidget(dpi_lbl)
        slider_row.addWidget(self.dpi_combo)
        ctrl_layout.addLayout(slider_row)
        root.addWidget(ctrl_card)

        # 中央左右分屏实时对比区
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)

        # 左侧原图 + 框选涂白控制条
        left_card = QFrame()
        left_card.setObjectName("PanelCard")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(12, 10, 12, 12)
        left_layout.setSpacing(8)

        left_bar = QHBoxLayout()
        left_bar.setSpacing(6)
        left_title = QLabel("原件（拖拽框选涂白）")
        left_title.setObjectName("SectionTitle")
        left_bar.addWidget(left_title)

        self.box_count_pill = QLabel("涂白: 0")
        self.box_count_pill.setObjectName("StatusPillAmber")
        left_bar.addWidget(self.box_count_pill)
        left_bar.addStretch(1)

        self.apply_all_chk = QCheckBox("应用全部页")
        self.apply_all_chk.setToolTip("勾选后，新画的涂白框将同时遮盖所有页面的相同位置（适合去统一页眉/学号栏）")
        left_bar.addWidget(self.apply_all_chk)

        self.undo_box_btn = QPushButton("撤销")
        self.undo_box_btn.setEnabled(False)
        self.undo_box_btn.clicked.connect(self._undo_last_box)
        left_bar.addWidget(self.undo_box_btn)

        self.clear_box_btn = QPushButton("清空")
        self.clear_box_btn.setObjectName("DangerGhostBtn")
        self.clear_box_btn.setEnabled(False)
        self.clear_box_btn.clicked.connect(self._clear_boxes)
        left_bar.addWidget(self.clear_box_btn)

        left_layout.addLayout(left_bar)

        self.orig_preview = InteractivePreviewLabel(
            placeholder="拖入试卷 PDF 或照片后，\n可在此处按住鼠标左键框选任意区域涂白",
            interactive=True,
        )
        self.orig_preview.box_added.connect(self._on_box_added)
        left_layout.addWidget(self.orig_preview, 1)

        # 右侧清洗结果实时预览
        right_card = QFrame()
        right_card.setObjectName("PanelCard")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(12, 10, 12, 12)
        right_layout.setSpacing(8)

        right_bar = QHBoxLayout()
        right_bar.setSpacing(8)
        right_title = QLabel("清洗与涂白实时效果")
        right_title.setObjectName("SectionTitle")
        right_bar.addWidget(right_title)
        right_bar.addStretch(1)
        self.mode_badge = QLabel("✓ 擦红蓝手写（还原空白卷）")
        self.mode_badge.setObjectName("StatusPillGreen")
        right_bar.addWidget(self.mode_badge)
        right_layout.addLayout(right_bar)

        self.clean_preview = InteractivePreviewLabel(
            placeholder="右侧将实时呈现去除手写、去灰底漂白与框选涂白后的净白试卷",
            interactive=False,
        )
        right_layout.addWidget(self.clean_preview, 1)

        splitter.addWidget(left_card)
        splitter.addWidget(right_card)
        splitter.setSizes([500, 500])
        root.addWidget(splitter, 1)

        # 底部操作条：页码切换 + 进度条 + 导出按钮
        footer = QFrame()
        footer.setObjectName("PanelCard")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(14, 10, 14, 10)
        footer_layout.setSpacing(12)

        self.prev_btn = QPushButton("← 上一页")
        self.prev_btn.setEnabled(False)
        self.prev_btn.clicked.connect(self._prev_page)

        self.page_lbl = QLabel("未加载文件")
        self.page_lbl.setObjectName("FieldLabel")
        self.page_lbl.setAlignment(Qt.AlignCenter)
        self.page_lbl.setMinimumWidth(110)

        self.next_btn = QPushButton("下一页 →")
        self.next_btn.setEnabled(False)
        self.next_btn.clicked.connect(self._next_page)

        footer_layout.addWidget(self.prev_btn)
        footer_layout.addWidget(self.page_lbl)
        footer_layout.addWidget(self.next_btn)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMinimumWidth(180)
        footer_layout.addWidget(self.progress_bar, 1)

        self.export_status_lbl = QLabel("")
        self.export_status_lbl.setObjectName("HintLabel")
        footer_layout.addWidget(self.export_status_lbl)

        self.open_out_btn = QPushButton("打开输出位置")
        self.open_out_btn.setVisible(False)
        self.open_out_btn.clicked.connect(lambda: open_in_explorer(self._last_output_path))
        footer_layout.addWidget(self.open_out_btn)

        self.export_btn = QPushButton("✨ 一键导出空白卷 PDF")
        self.export_btn.setObjectName("SuccessBtn")
        self.export_btn.setEnabled(False)
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.clicked.connect(self._export_pdf)
        footer_layout.addWidget(self.export_btn)

        root.addWidget(footer)

    # ==================== 对外与内部状态逻辑 ====================

    def build_options(self, for_export: bool = False) -> CleanOptions:
        return CleanOptions(
            mode=self._mode,
            sensitivity=self.sens_slider.value(),
            brightness=self.bright_slider.value(),
            dpi=int(self.dpi_combo.currentData()) if for_export else 140,
            whiteout_boxes=list(self._whiteout_boxes),
        )

    def set_mode(self, mode: CleanMode) -> None:
        self._mode = mode
        if mode in self._mode_buttons:
            self._mode_buttons[mode].setChecked(True)
        for mk, label, _ in MODE_ITEMS:
            if mk == mode:
                self.mode_badge.setText(f"✓ {label}")
                break
        self._schedule_preview()

    def load_files(self, paths: list[str]) -> None:
        valid = [str(Path(p)) for p in paths if Path(p).is_file()]
        if not valid:
            return
        try:
            total = get_input_page_count(valid)
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"无法解析所选文件：\n{exc}")
            return
        if total <= 0:
            QMessageBox.warning(self, "无有效页面", "所选文件中未检测到有效页面。")
            return

        self._input_paths = valid
        self._total_pages = total
        self._current_page = 0
        self._whiteout_boxes.clear()
        self._cached_raw_page = -1
        self._cached_raw_image = None
        self._last_output_path = ""
        self.open_out_btn.setVisible(False)
        self.export_status_lbl.setText("")

        first_name = Path(valid[0]).name
        if len(valid) == 1:
            summary = f"已载入：{first_name}（共 {total} 页）"
        else:
            summary = f"已载入 {len(valid)} 个文件（首个：{first_name}，合计 {total} 页）"
        self.drop_zone.set_selected_summary(summary, "可继续拖拽新文件替换，或在左侧原件上框选涂白")
        self.clear_files_btn.setEnabled(True)
        self.export_btn.setEnabled(True)
        self._update_nav_controls()
        self._update_box_controls()
        self._refresh_preview_now()
        self.status_message.emit(f"试卷清洗已载入 {total} 页，可实时对比预览与框选涂白")

    def add_whiteout_box(
        self, x0: float, y0: float, x1: float, y1: float, apply_all: bool = False
    ) -> None:
        page_idx = None if apply_all else self._current_page
        self._whiteout_boxes.append(WhiteoutBox(page_index=page_idx, x0=x0, y0=y0, x1=x1, y1=y1))
        self._update_box_controls()
        self._refresh_preview_now()

    def _clear_files(self) -> None:
        self._input_paths.clear()
        self._total_pages = 0
        self._current_page = 0
        self._whiteout_boxes.clear()
        self._cached_raw_page = -1
        self._cached_raw_image = None
        self.drop_zone.reset_prompt()
        self.orig_preview.clear_image()
        self.clean_preview.clear_image()
        self.clear_files_btn.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.open_out_btn.setVisible(False)
        self.export_status_lbl.setText("")
        self._update_nav_controls()
        self._update_box_controls()

    def _on_param_changed(self) -> None:
        self.sens_val_lbl.setText(str(self.sens_slider.value()))
        self.bright_val_lbl.setText(str(self.bright_slider.value()))
        self._schedule_preview()

    def _on_box_added(self, x0: float, y0: float, x1: float, y1: float) -> None:
        if not self._input_paths:
            return
        self.add_whiteout_box(x0, y0, x1, y1, apply_all=self.apply_all_chk.isChecked())
        scope = "全部页" if self.apply_all_chk.isChecked() else f"第 {self._current_page + 1} 页"
        self.status_message.emit(f"已添加涂白遮罩（作用于{scope}），右侧效果已实时更新")

    def _undo_last_box(self) -> None:
        if not self._whiteout_boxes:
            return
        self._whiteout_boxes.pop()
        self._update_box_controls()
        self._refresh_preview_now()

    def _clear_boxes(self) -> None:
        if not self._whiteout_boxes:
            return
        # 优先清除当前页与全局框选
        self._whiteout_boxes = [
            b
            for b in self._whiteout_boxes
            if b.page_index is not None and b.page_index != self._current_page
        ]
        self._update_box_controls()
        self._refresh_preview_now()

    def _active_page_boxes(self) -> list[tuple[float, float, float, float]]:
        return [
            (b.x0, b.y0, b.x1, b.y1)
            for b in self._whiteout_boxes
            if b.page_index is None or b.page_index == self._current_page
        ]

    def _update_box_controls(self) -> None:
        active = self._active_page_boxes()
        total = len(self._whiteout_boxes)
        self.box_count_pill.setText(f"本页涂白框: {len(active)}" + (f" / 总{total}" if total > len(active) else ""))
        self.undo_box_btn.setEnabled(total > 0)
        self.clear_box_btn.setEnabled(len(active) > 0)
        self.orig_preview.set_overlay_boxes(active)

    def _update_nav_controls(self) -> None:
        if self._total_pages <= 0:
            self.page_lbl.setText("未加载文件")
            self.prev_btn.setEnabled(False)
            self.next_btn.setEnabled(False)
            return
        self.page_lbl.setText(f"第 {self._current_page + 1} / {self._total_pages} 页")
        self.prev_btn.setEnabled(self._current_page > 0)
        self.next_btn.setEnabled(self._current_page < self._total_pages - 1)

    def _prev_page(self) -> None:
        if self._current_page > 0:
            self._current_page -= 1
            self._update_nav_controls()
            self._update_box_controls()
            self._refresh_preview_now()

    def _next_page(self) -> None:
        if self._current_page < self._total_pages - 1:
            self._current_page += 1
            self._update_nav_controls()
            self._update_box_controls()
            self._refresh_preview_now()

    def _schedule_preview(self) -> None:
        if self._input_paths:
            self._preview_timer.start()

    def _refresh_preview_now(self) -> None:
        if not self._input_paths:
            return
        try:
            if self._cached_raw_page != self._current_page or self._cached_raw_image is None:
                self._cached_raw_image = load_page_image(
                    self._input_paths, self._current_page, dpi=140
                )
                self._cached_raw_page = self._current_page
                self.orig_preview.set_pil_image(self._cached_raw_image)

            opts = self.build_options(for_export=False)
            cleaned = clean_image(self._cached_raw_image, opts, page_index=self._current_page)
            self.clean_preview.set_pil_image(cleaned)
            self.orig_preview.set_overlay_boxes(self._active_page_boxes())
        except Exception as exc:
            self.status_message.emit(f"预览渲染异常：{exc}")

    def _export_pdf(self) -> None:
        if not self._input_paths:
            return
        first = Path(self._input_paths[0])
        default_out = str(first.with_name(f"{first.stem}_空白还原.pdf"))
        out_path, _ = QFileDialog.getSaveFileName(
            self, "导出还原空白卷 PDF", default_out, "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return

        opts = self.build_options(for_export=True)
        self.export_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.export_status_lbl.setText("正在逐页清洗与封装 PDF...")
        self.open_out_btn.setVisible(False)

        self._worker = WorkerThread(
            clean_to_pdf,
            list(self._input_paths),
            out_path,
            opts,
            parent=self,
        )
        self._worker.progress.connect(self._on_export_progress)
        self._worker.finished_result.connect(self._on_export_done)
        self._worker.failed.connect(self._on_export_failed)
        self._worker.start()

    def _on_export_progress(self, pct: int, msg: str) -> None:
        self.progress_bar.setValue(pct)
        if msg:
            self.export_status_lbl.setText(msg)

    def _on_export_done(self, result: Any) -> None:
        self.export_btn.setEnabled(True)
        self.progress_bar.setValue(100)
        if isinstance(result, dict):
            self._last_output_path = str(result.get("output_path", ""))
            pages = result.get("pages", self._total_pages)
            out_bytes = result.get("output_bytes", 0)
            msg = f"✓ 导出成功：{pages} 页，体积 {format_bytes(out_bytes)}"
        else:
            msg = "✓ 导出完成"
        self.export_status_lbl.setText(msg)
        self.open_out_btn.setVisible(bool(self._last_output_path))
        self.status_message.emit(msg)

    def _on_export_failed(self, err: str) -> None:
        self.export_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.export_status_lbl.setText("导出失败")
        QMessageBox.critical(self, "导出失败", f"清洗导出 PDF 时出错：\n{err}")
