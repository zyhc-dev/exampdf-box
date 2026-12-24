"""卷小助 ExamPDF — 极限瘦身压缩工作台（支持指定 ≤5/10/20MB 体积红线）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from exampdf_box.compressor import compress_pdf
from exampdf_box.pages import get_pdf_page_count

from .widgets import (
    DropZoneWidget,
    WorkerThread,
    format_bytes,
    open_in_explorer,
)


class CompressView(QWidget):
    """极限瘦身压缩工作台。"""

    status_message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pdf_path: str = ""
        self._input_bytes: int = 0
        self._page_count: int = 0
        self._last_output_path: str = ""
        self._worker: WorkerThread | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        t_lbl = QLabel("极限瘦身压缩（专治报名与标书体积超标）")
        t_lbl.setObjectName("ViewTitle")
        s_lbl = QLabel("支持三档清晰度预设，或直接设定目标体积红线（≤5 / 10 / 20 MB），智能平衡画质与体积")
        s_lbl.setObjectName("ViewSubtitle")
        root.addWidget(t_lbl)
        root.addWidget(s_lbl)

        # 拖拽选择区
        self.drop_zone = DropZoneWidget(
            title="拖拽需要瘦身压缩的 PDF 文件到这里，或点击选择",
            subtitle="支持大体积扫描件、试卷集、考试报名材料、招投标文件",
            extensions=(".pdf",),
            multiple=False,
            file_filter="PDF 文件 (*.pdf)",
        )
        self.drop_zone.files_selected.connect(self._on_files_selected)
        root.addWidget(self.drop_zone)

        # 策略配置双栏卡片
        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(14)

        # 左卡：三档预设
        preset_card = QFrame()
        preset_card.setObjectName("PanelCard")
        pl = QVBoxLayout(preset_card)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.setSpacing(10)

        p_title = QLabel("清晰度与压缩档位")
        p_title.setObjectName("SectionTitle")
        pl.addWidget(p_title)

        self.preset_group = QButtonGroup(self)
        self.rb_extreme = QRadioButton("极限瘦身（extreme）— 最小体积，适合极严苛上传限制")
        self.rb_balanced = QRadioButton("均衡打印（balanced）— 推荐，兼顾清晰阅读与显著瘦身")
        self.rb_high = QRadioButton("高清保真（high）— 无损清理字体冗余，轻度压缩大图")
        self.rb_balanced.setChecked(True)
        for rb in (self.rb_extreme, self.rb_balanced, self.rb_high):
            self.preset_group.addButton(rb)
            pl.addWidget(rb)
        pl.addStretch(1)

        # 右卡：指定目标体积红线
        target_card = QFrame()
        target_card.setObjectName("PanelCard")
        tl = QVBoxLayout(target_card)
        tl.setContentsMargins(18, 16, 18, 16)
        tl.setSpacing(10)

        t_head = QHBoxLayout()
        self.target_chk = QCheckBox("开启「指定目标体积红线」自动搜索")
        self.target_chk.setStyleSheet("font-size: 14px; font-weight: 700; color: #0F172A;")
        self.target_chk.toggled.connect(self._on_target_toggled)
        t_head.addWidget(self.target_chk)
        t_head.addStretch(1)
        tl.addLayout(t_head)

        t_hint = QLabel("勾选后将自动多轮调节分辨率与画质，尽力在不糊字的前提下把 PDF 压到目标红线以下：")
        t_hint.setObjectName("HintLabel")
        t_hint.setWordWrap(True)
        tl.addWidget(t_hint)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        self._chip_group = QButtonGroup(self)
        self._chip_group.setExclusive(True)
        self._chips: dict[float, QPushButton] = {}
        for mb in (5.0, 10.0, 20.0):
            chip = QPushButton(f"≤ {int(mb)} MB")
            chip.setObjectName("ChipBtn")
            chip.setCheckable(True)
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, v=mb: self._pick_target_chip(v))
            self._chip_group.addButton(chip)
            self._chips[mb] = chip
            chips_row.addWidget(chip)
        chips_row.addStretch(1)
        tl.addLayout(chips_row)

        custom_row = QHBoxLayout()
        custom_row.setSpacing(8)
        custom_row.addWidget(QLabel("自定义红线："))
        self.target_spin = QDoubleSpinBox()
        self.target_spin.setRange(0.2, 500.0)
        self.target_spin.setSingleStep(1.0)
        self.target_spin.setDecimals(1)
        self.target_spin.setValue(10.0)
        self.target_spin.setSuffix(" MB")
        self.target_spin.setFixedWidth(120)
        custom_row.addWidget(self.target_spin)
        custom_row.addStretch(1)
        tl.addLayout(custom_row)
        tl.addStretch(1)

        cfg_row.addWidget(preset_card, 1)
        cfg_row.addWidget(target_card, 1)
        root.addLayout(cfg_row)

        self._on_target_toggled(False)

        # 操作行
        action_bar = QFrame()
        action_bar.setObjectName("PanelCard")
        al = QHBoxLayout(action_bar)
        al.setContentsMargins(16, 12, 16, 12)
        al.setSpacing(14)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMinimumWidth(220)

        self.run_status_lbl = QLabel("请先拖入需要压缩的 PDF 文件")
        self.run_status_lbl.setObjectName("HintLabel")

        self.compress_btn = QPushButton("⚡ 开始极限瘦身压缩")
        self.compress_btn.setObjectName("PrimaryBtn")
        self.compress_btn.setEnabled(False)
        self.compress_btn.setCursor(Qt.PointingHandCursor)
        self.compress_btn.clicked.connect(self._start_compress)

        al.addWidget(self.progress_bar)
        al.addWidget(self.run_status_lbl, 1)
        al.addWidget(self.compress_btn)
        root.addWidget(action_bar)

        # 醒目结果对比卡片（默认隐藏，压缩后展示）
        self.result_card = QFrame()
        self.result_card.setObjectName("ResultCard")
        self.result_card.setVisible(False)
        rl = QVBoxLayout(self.result_card)
        rl.setContentsMargins(20, 16, 20, 16)
        rl.setSpacing(12)

        res_head = QHBoxLayout()
        res_title = QLabel("压缩瘦身对比报告")
        res_title.setObjectName("SectionTitle")
        self.target_badge = QLabel("✓ 压缩成功")
        self.target_badge.setObjectName("StatusPillGreen")
        res_head.addWidget(res_title)
        res_head.addWidget(self.target_badge)
        res_head.addStretch(1)
        self.open_out_btn = QPushButton("打开输出位置")
        self.open_out_btn.clicked.connect(lambda: open_in_explorer(self._last_output_path))
        res_head.addWidget(self.open_out_btn)
        rl.addLayout(res_head)

        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(24)

        col1 = QVBoxLayout()
        l1 = QLabel("原始文件体积")
        l1.setObjectName("MetricLabel")
        self.orig_size_val = QLabel("--")
        self.orig_size_val.setObjectName("MetricValue")
        col1.addWidget(l1)
        col1.addWidget(self.orig_size_val)

        arrow_lbl = QLabel("→")
        arrow_lbl.setStyleSheet("font-size: 26px; font-weight: 800; color: #059669;")
        arrow_lbl.setAlignment(Qt.AlignCenter)

        col2 = QVBoxLayout()
        l2 = QLabel("压缩后体积")
        l2.setObjectName("MetricLabel")
        self.new_size_val = QLabel("--")
        self.new_size_val.setObjectName("MetricValueGreen")
        col2.addWidget(l2)
        col2.addWidget(self.new_size_val)

        col3 = QVBoxLayout()
        l3 = QLabel("空间节省比例")
        l3.setObjectName("MetricLabel")
        self.saved_pct_val = QLabel("--")
        self.saved_pct_val.setObjectName("MetricValueBlue")
        col3.addWidget(l3)
        col3.addWidget(self.saved_pct_val)

        col4 = QVBoxLayout()
        l4 = QLabel("输出参数详情")
        l4.setObjectName("MetricLabel")
        self.detail_val = QLabel("--")
        self.detail_val.setObjectName("FieldLabel")
        col4.addWidget(l4)
        col4.addWidget(self.detail_val)

        metrics_row.addLayout(col1)
        metrics_row.addWidget(arrow_lbl)
        metrics_row.addLayout(col2)
        metrics_row.addSpacing(20)
        metrics_row.addLayout(col3)
        metrics_row.addSpacing(20)
        metrics_row.addLayout(col4, 1)
        rl.addLayout(metrics_row)

        root.addWidget(self.result_card)
        root.addStretch(1)

    # ==================== 交互方法 ====================

    def load_file(self, path: str) -> None:
        p = Path(path)
        if not p.is_file():
            return
        try:
            cnt = get_pdf_page_count(str(p))
            size = p.stat().st_size
        except Exception as exc:
            QMessageBox.warning(self, "无法读取", f"PDF 读取失败：\n{exc}")
            return
        self._pdf_path = str(p)
        self._input_bytes = size
        self._page_count = cnt
        self.drop_zone.set_selected_summary(
            f"已载入：{p.name}（{cnt} 页 · 原始体积 {format_bytes(size)}）",
            "可选择清晰度档位或勾选目标体积红线后开始压缩",
        )
        self.compress_btn.setEnabled(True)
        self.run_status_lbl.setText(f"准备就绪：原文件 {format_bytes(size)}，共 {cnt} 页")
        self.result_card.setVisible(False)
        self.status_message.emit(f"压缩工作台已载入 {p.name}（{format_bytes(size)}）")

    def set_target_mb(self, target_mb: float | None) -> None:
        if target_mb is None:
            self.target_chk.setChecked(False)
        else:
            self.target_chk.setChecked(True)
            self.target_spin.setValue(float(target_mb))
            if float(target_mb) in self._chips:
                self._chips[float(target_mb)].setChecked(True)

    def display_result(self, result: dict[str, Any]) -> None:
        in_b = int(result.get("input_bytes", self._input_bytes))
        out_b = int(result.get("output_bytes", 0))
        saved = float(result.get("saved_percent", 0.0))
        dpi = result.get("final_dpi", "-")
        qual = result.get("final_quality", "-")
        reached = result.get("reached_target", True)
        self._last_output_path = str(result.get("output_path", ""))

        self.orig_size_val.setText(format_bytes(in_b))
        self.new_size_val.setText(format_bytes(out_b))
        self.saved_pct_val.setText(f"节省 {saved:.1f}%")
        self.detail_val.setText(f"分辨率 {dpi} DPI · 画质 {qual}")

        if self.target_chk.isChecked():
            t_mb = self.target_spin.value()
            if reached:
                self.target_badge.setObjectName("StatusPillGreen")
                self.target_badge.setText(f"✓ 已压至 ≤ {t_mb:.1f} MB 红线以下")
            else:
                self.target_badge.setObjectName("StatusPillAmber")
                self.target_badge.setText(f"已尽力压缩至最低（目标 {t_mb:.1f} MB）")
            self.target_badge.style().unpolish(self.target_badge)
            self.target_badge.style().polish(self.target_badge)
        else:
            self.target_badge.setObjectName("StatusPillGreen")
            self.target_badge.setText("✓ 瘦身压缩完成")
            self.target_badge.style().unpolish(self.target_badge)
            self.target_badge.style().polish(self.target_badge)

        self.result_card.setVisible(True)
        self.open_out_btn.setVisible(bool(self._last_output_path))

    def _on_files_selected(self, paths: list[str]) -> None:
        if paths:
            self.load_file(paths[0])

    def _on_target_toggled(self, checked: bool) -> None:
        for chip in self._chips.values():
            chip.setEnabled(checked)
        self.target_spin.setEnabled(checked)
        if checked and not any(c.isChecked() for c in self._chips.values()):
            self._chips[10.0].setChecked(True)
            self.target_spin.setValue(10.0)

    def _pick_target_chip(self, mb: float) -> None:
        self.target_spin.setValue(mb)

    def _selected_preset(self) -> str:
        if self.rb_extreme.isChecked():
            return "extreme"
        if self.rb_high.isChecked():
            return "high"
        return "balanced"

    def _start_compress(self) -> None:
        if not self._pdf_path:
            return
        p = Path(self._pdf_path)
        out_path, _ = QFileDialog.getSaveFileName(
            self, "导出压缩后的 PDF", str(p.with_name(f"{p.stem}_压缩.pdf")), "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return
        self.run_compress_to(out_path)

    def run_compress_to(self, out_path: str) -> None:
        if not self._pdf_path:
            return
        preset = self._selected_preset()
        target_mb = self.target_spin.value() if self.target_chk.isChecked() else None

        self.compress_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.run_status_lbl.setText("正在智能压缩图像流与精简字体...")

        self._worker = WorkerThread(
            compress_pdf,
            self._pdf_path,
            out_path,
            preset=preset,
            target_mb=target_mb,
            parent=self,
        )
        self._worker.progress.connect(
            lambda pct, msg: (
                self.progress_bar.setValue(pct),
                self.run_status_lbl.setText(msg or "正在压缩..."),
            )
        )
        self._worker.finished_result.connect(self._on_compress_done)
        self._worker.failed.connect(self._on_compress_failed)
        self._worker.start()

    def _on_compress_done(self, result: Any) -> None:
        self.compress_btn.setEnabled(True)
        self.progress_bar.setValue(100)
        if isinstance(result, dict):
            self.display_result(result)
            msg = (
                f"✓ 瘦身完成：{format_bytes(result.get('input_bytes', 0))} → "
                f"{format_bytes(result.get('output_bytes', 0))}（节省 {result.get('saved_percent', 0):.1f}%）"
            )
            self.run_status_lbl.setText(msg)
            self.status_message.emit(msg)

    def _on_compress_failed(self, err: str) -> None:
        self.compress_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.run_status_lbl.setText("压缩失败")
        QMessageBox.critical(self, "压缩失败", f"PDF 压缩过程出现错误：\n{err}")
