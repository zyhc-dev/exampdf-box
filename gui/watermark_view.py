"""卷小助 ExamPDF — 防盗水印 & 统一页码工作台（带实时预览）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from exampdf_box.pages import get_pdf_page_count
from exampdf_box.watermark import (
    WatermarkOptions,
    apply_watermark,
    preview_watermark_page,
)

from .widgets import (
    DropZoneWidget,
    InteractivePreviewLabel,
    WorkerThread,
    format_bytes,
    open_in_explorer,
)

COLOR_PRESETS: list[tuple[str, tuple[int, int, int], str]] = [
    ("商务灰", (120, 120, 120), "#64748B"),
    ("警示红", (215, 55, 55), "#DC2626"),
    ("靛蓝色", (37, 99, 235), "#2563EB"),
    ("翠绿色", (5, 150, 105), "#059669"),
]


class WatermarkView(QWidget):
    """防盗文字水印 & 统一页码工作台。"""

    status_message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pdf_path: str = ""
        self._total_pages: int = 0
        self._current_page: int = 0
        self._color: tuple[int, int, int] = (120, 120, 120)
        self._last_output: str = ""
        self._worker: WorkerThread | None = None

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(180)
        self._preview_timer.timeout.connect(self._render_preview)

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)

        t_lbl = QLabel("防盗水印 & 统一页码")
        t_lbl.setObjectName("ViewTitle")
        s_lbl = QLabel("斜向平铺中文防盗文字水印 + 统一规范页脚页码，右侧实时高清预览效果")
        s_lbl.setObjectName("ViewSubtitle")
        root.addWidget(t_lbl)
        root.addWidget(s_lbl)

        body = QHBoxLayout()
        body.setSpacing(14)

        # 左侧参数面板（可滚动防小屏遮挡）
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFixedWidth(400)
        left_scroll.setFrameShape(QFrame.NoFrame)

        left_panel = QWidget()
        ll = QVBoxLayout(left_panel)
        ll.setContentsMargins(0, 0, 6, 0)
        ll.setSpacing(12)

        self.drop_zone = DropZoneWidget(
            title="拖入需要加水印/页码的 PDF",
            subtitle="支持中文水印无乱码，自动字体子集化控体积",
            extensions=(".pdf",),
            multiple=False,
            file_filter="PDF 文件 (*.pdf)",
            compact=True,
        )
        self.drop_zone.files_selected.connect(self._on_files_selected)
        ll.addWidget(self.drop_zone)

        # 水印参数卡片
        wm_card = QFrame()
        wm_card.setObjectName("PanelCard")
        wl = QVBoxLayout(wm_card)
        wl.setContentsMargins(16, 14, 16, 14)
        wl.setSpacing(10)

        w_title = QLabel("平铺防盗水印设置")
        w_title.setObjectName("SectionTitle")
        wl.addWidget(w_title)

        wl.addWidget(QLabel("水印文字（留空则仅添加页码）："))
        self.text_input = QLineEdit("内部资料 严禁外传")
        self.text_input.setPlaceholderText("输入防盗文字，如：仅限报考使用 / 某某教研组")
        self.text_input.textChanged.connect(self._schedule_preview)
        wl.addWidget(self.text_input)

        # 字号与角度
        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("字体大小："))
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(12, 96)
        self.font_size_spin.setValue(32)
        self.font_size_spin.setSuffix(" pt")
        self.font_size_spin.valueChanged.connect(self._schedule_preview)
        size_row.addWidget(self.font_size_spin)
        size_row.addStretch(1)
        wl.addLayout(size_row)

        ang_row = QHBoxLayout()
        ang_row.addWidget(QLabel("倾斜角度："))
        self.angle_slider = QSlider(Qt.Horizontal)
        self.angle_slider.setRange(-60, 60)
        self.angle_slider.setValue(35)
        self.angle_val_lbl = QLabel("35°")
        self.angle_val_lbl.setFixedWidth(40)
        self.angle_val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.angle_slider.valueChanged.connect(self._on_slider_changed)
        ang_row.addWidget(self.angle_slider, 1)
        ang_row.addWidget(self.angle_val_lbl)
        wl.addLayout(ang_row)

        opa_row = QHBoxLayout()
        opa_row.addWidget(QLabel("不透明度："))
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(5, 65)
        self.opacity_slider.setValue(18)
        self.opacity_val_lbl = QLabel("18%")
        self.opacity_val_lbl.setFixedWidth(40)
        self.opacity_val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.opacity_slider.valueChanged.connect(self._on_slider_changed)
        opa_row.addWidget(self.opacity_slider, 1)
        opa_row.addWidget(self.opacity_val_lbl)
        wl.addLayout(opa_row)

        # 颜色预设
        col_row = QHBoxLayout()
        col_row.setSpacing(6)
        col_row.addWidget(QLabel("颜色："))
        self._color_group = QButtonGroup(self)
        self._color_group.setExclusive(True)
        for idx, (cname, rgb, hex_c) in enumerate(COLOR_PRESETS):
            btn = QPushButton(cname)
            btn.setObjectName("ChipBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda _c=False, c=rgb: self._set_color(c))
            self._color_group.addButton(btn)
            col_row.addWidget(btn)
        wl.addLayout(col_row)
        ll.addWidget(wm_card)

        # 统一页码卡片
        pn_card = QFrame()
        pn_card.setObjectName("PanelCard")
        pl = QVBoxLayout(pn_card)
        pl.setContentsMargins(16, 14, 16, 14)
        pl.setSpacing(10)

        self.page_num_chk = QCheckBox("开启统一页脚页码")
        self.page_num_chk.setStyleSheet("font-size: 14px; font-weight: 700; color: #0F172A;")
        self.page_num_chk.setChecked(True)
        self.page_num_chk.toggled.connect(self._schedule_preview)
        pl.addWidget(self.page_num_chk)

        pl.addWidget(QLabel("页码格式（支持 {page} 当前页、{total} 总页数）："))
        self.pn_fmt_combo = QComboBox()
        self.pn_fmt_combo.setEditable(True)
        self.pn_fmt_combo.addItems([
            "第 {page} 页 / 共 {total} 页",
            "- {page} -",
            "{page} / {total}",
            "Page {page} of {total}",
        ])
        self.pn_fmt_combo.currentTextChanged.connect(self._schedule_preview)
        pl.addWidget(self.pn_fmt_combo)

        pos_row = QHBoxLayout()
        pos_row.addWidget(QLabel("页码位置："))
        self.pn_pos_combo = QComboBox()
        self.pn_pos_combo.addItem("底部居中", "bottom_center")
        self.pn_pos_combo.addItem("底部右侧", "bottom_right")
        self.pn_pos_combo.addItem("底部左侧", "bottom_left")
        self.pn_pos_combo.currentIndexChanged.connect(self._schedule_preview)
        pos_row.addWidget(self.pn_pos_combo, 1)
        pl.addLayout(pos_row)
        ll.addWidget(pn_card)

        # 导出按钮与状态
        self.export_btn = QPushButton("🛡 生成带水印 / 页码的 PDF")
        self.export_btn.setObjectName("PrimaryBtn")
        self.export_btn.setEnabled(False)
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.clicked.connect(self._export_pdf)
        ll.addWidget(self.export_btn)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        ll.addWidget(self.progress_bar)

        out_row = QHBoxLayout()
        self.status_lbl = QLabel("请先拖入 PDF 文件进行预览")
        self.status_lbl.setObjectName("HintLabel")
        self.status_lbl.setWordWrap(True)
        self.open_btn = QPushButton("打开位置")
        self.open_btn.setVisible(False)
        self.open_btn.clicked.connect(lambda: open_in_explorer(self._last_output))
        out_row.addWidget(self.status_lbl, 1)
        out_row.addWidget(self.open_btn)
        ll.addLayout(out_row)

        ll.addStretch(1)
        left_scroll.setWidget(left_panel)

        # 右侧实时单页预览卡片
        right_card = QFrame()
        right_card.setObjectName("PanelCard")
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(14, 12, 14, 12)
        rl.setSpacing(10)

        r_bar = QHBoxLayout()
        r_title = QLabel("单页效果实时预览")
        r_title.setObjectName("SectionTitle")
        r_bar.addWidget(r_title)
        r_bar.addStretch(1)

        self.prev_btn = QPushButton("← 上一页")
        self.prev_btn.setEnabled(False)
        self.prev_btn.clicked.connect(self._prev_page)
        self.page_lbl = QLabel("0 / 0")
        self.page_lbl.setMinimumWidth(80)
        self.page_lbl.setAlignment(Qt.AlignCenter)
        self.next_btn = QPushButton("下一页 →")
        self.next_btn.setEnabled(False)
        self.next_btn.clicked.connect(self._next_page)

        r_bar.addWidget(self.prev_btn)
        r_bar.addWidget(self.page_lbl)
        r_bar.addWidget(self.next_btn)
        rl.addLayout(r_bar)

        self.preview_canvas = InteractivePreviewLabel(
            placeholder="拖入 PDF 后，此处将实时渲染斜向平铺水印与页码效果",
            interactive=False,
        )
        rl.addWidget(self.preview_canvas, 1)

        body.addWidget(left_scroll)
        body.addWidget(right_card, 1)
        root.addLayout(body, 1)

    # ==================== 交互与预览 ====================

    def build_options(self) -> WatermarkOptions:
        return WatermarkOptions(
            text=self.text_input.text().strip(),
            font_size=self.font_size_spin.value(),
            angle=float(self.angle_slider.value()),
            opacity=self.opacity_slider.value() / 100.0,
            color=self._color,
            add_page_number=self.page_num_chk.isChecked(),
            page_num_format=self.pn_fmt_combo.currentText() or "第 {page} 页 / 共 {total} 页",
            page_num_pos=str(self.pn_pos_combo.currentData()),
        )

    def _on_files_selected(self, paths: list[str]) -> None:
        if not paths:
            return
        p = paths[0]
        try:
            cnt = get_pdf_page_count(p)
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"无法打开 PDF：\n{exc}")
            return
        self._pdf_path = p
        self._total_pages = cnt
        self._current_page = 0
        self.drop_zone.set_selected_summary(f"已载入：{Path(p).name}（{cnt} 页）", "调整下方参数右侧即时更新")
        self.status_lbl.setText(f"预览就绪：共 {cnt} 页，调整左侧参数可实时查看")
        self.export_btn.setEnabled(True)
        self.open_btn.setVisible(False)
        self._sync_nav()
        self._render_preview()

    def _on_slider_changed(self) -> None:
        self.angle_val_lbl.setText(f"{self.angle_slider.value()}°")
        self.opacity_val_lbl.setText(f"{self.opacity_slider.value()}%")
        self._schedule_preview()

    def _set_color(self, rgb: tuple[int, int, int]) -> None:
        self._color = rgb
        self._schedule_preview()

    def _schedule_preview(self) -> None:
        if self._pdf_path:
            self._preview_timer.start()

    def _sync_nav(self) -> None:
        if self._total_pages <= 0:
            self.page_lbl.setText("0 / 0")
            self.prev_btn.setEnabled(False)
            self.next_btn.setEnabled(False)
            return
        self.page_lbl.setText(f"{self._current_page + 1} / {self._total_pages}")
        self.prev_btn.setEnabled(self._current_page > 0)
        self.next_btn.setEnabled(self._current_page < self._total_pages - 1)

    def _prev_page(self) -> None:
        if self._current_page > 0:
            self._current_page -= 1
            self._sync_nav()
            self._render_preview()

    def _next_page(self) -> None:
        if self._current_page < self._total_pages - 1:
            self._current_page += 1
            self._sync_nav()
            self._render_preview()

    def _render_preview(self) -> None:
        if not self._pdf_path:
            return
        try:
            img = preview_watermark_page(self._pdf_path, self._current_page, self.build_options(), dpi=130)
            self.preview_canvas.set_pil_image(img)
        except Exception as exc:
            self.status_lbl.setText(f"预览渲染异常：{exc}")

    def _export_pdf(self) -> None:
        if not self._pdf_path:
            return
        p = Path(self._pdf_path)
        out_path, _ = QFileDialog.getSaveFileName(
            self, "导出带水印/页码的 PDF", str(p.with_name(f"{p.stem}_水印.pdf")), "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return

        self.export_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.open_btn.setVisible(False)
        self.status_lbl.setText("正在逐页绘制水印与页码...")

        self._worker = WorkerThread(
            apply_watermark,
            self._pdf_path,
            out_path,
            self.build_options(),
            parent=self,
        )
        self._worker.progress.connect(lambda pct, msg: (self.progress_bar.setValue(pct), self.status_lbl.setText(msg or "正在生成...")))
        self._worker.finished_result.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_done(self, result: Any) -> None:
        self.export_btn.setEnabled(True)
        self.progress_bar.setValue(100)
        if isinstance(result, dict):
            self._last_output = str(result.get("output_path", ""))
            msg = f"✓ 导出成功：{result.get('pages', self._total_pages)} 页，体积 {format_bytes(result.get('output_bytes', 0))}"
        else:
            msg = "✓ 导出完成"
        self.status_lbl.setText(msg)
        self.open_btn.setVisible(bool(self._last_output))
        self.status_message.emit(msg)

    def _on_failed(self, err: str) -> None:
        self.export_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.status_lbl.setText("导出失败")
        QMessageBox.critical(self, "导出失败", f"添加水印或页码时出错：\n{err}")
