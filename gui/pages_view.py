"""卷小助 ExamPDF — 页面工坊 & 考试打印工作台。

包含 3 个子 Tab：
1. 合并与可视化删页旋转
2. 智能拆分 PDF（按区间 / 每 N 页）
3. A3 双栏切 A4 & A4 缩印省纸拼版
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QTransform
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from exampdf_box.pages import (
    edit_pdf_pages,
    get_pdf_page_count,
    get_pdf_page_thumbnails,
    impose_a4,
    merge_pdfs,
    parse_page_ranges,
    split_a3_to_a4,
    split_pdf_by_ranges,
    split_pdf_every_n,
)

from .widgets import (
    DropZoneWidget,
    WorkerThread,
    format_bytes,
    open_in_explorer,
    pil_to_qpixmap,
)


class PagesView(QWidget):
    """页面工坊 & 考试打印工作台。"""

    status_message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._merge_files: list[str] = []
        self._edit_pdf_path: str = ""
        # [(orig_index, rotation_deg, pil_image)]
        self._edit_pages: list[tuple[int, int, Image.Image]] = []
        self._edit_initial_pages: list[tuple[int, int, Image.Image]] = []

        self._split_pdf_path: str = ""
        self._split_total_pages: int = 0

        self._a3_pdf_path: str = ""
        self._impose_pdf_path: str = ""

        self._worker: WorkerThread | None = None
        self._last_output: str = ""

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)

        t_lbl = QLabel("页面工坊 & 考试打印")
        t_lbl.setObjectName("ViewTitle")
        s_lbl = QLabel("支持 PDF 合并、可视化删页旋转、按区间/等分拆分，以及 A3 试卷无损切 A4 与二/四合一省纸拼版")
        s_lbl.setObjectName("ViewSubtitle")
        root.addWidget(t_lbl)
        root.addWidget(s_lbl)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_merge_edit_tab(), "① 合并与删页旋转")
        self.tabs.addTab(self._build_split_tab(), "② 智能拆分 PDF")
        self.tabs.addTab(self._build_exam_print_tab(), "③ A3 双栏切 A4 && 缩印省纸")
        root.addWidget(self.tabs, 1)

        # 公共底部进度反馈栏
        footer = QFrame()
        footer.setObjectName("PanelCard")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(14, 8, 14, 8)
        fl.setSpacing(12)
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedWidth(220)
        self.result_lbl = QLabel("就绪：所有页面操作均在本地无损处理")
        self.result_lbl.setObjectName("HintLabel")
        self.open_btn = QPushButton("打开输出位置")
        self.open_btn.setVisible(False)
        self.open_btn.clicked.connect(lambda: open_in_explorer(self._last_output))
        fl.addWidget(self.progress_bar)
        fl.addWidget(self.result_lbl, 1)
        fl.addWidget(self.open_btn)
        root.addWidget(footer)

    # ==================== Tab 1: 合并与删页旋转 ====================

    def _build_merge_edit_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)

        # 左侧：多 PDF 合并
        left_card = QFrame()
        left_card.setObjectName("SubCard")
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.setSpacing(10)

        lt = QLabel("多 PDF 顺序合并")
        lt.setObjectName("SectionTitle")
        ll.addWidget(lt)

        self.merge_drop = DropZoneWidget(
            title="拖入多个 PDF 文件合并",
            subtitle="按列表顺序无损合并",
            extensions=(".pdf",),
            multiple=True,
            file_filter="PDF 文件 (*.pdf)",
            compact=True,
        )
        self.merge_drop.files_selected.connect(self._add_merge_files)
        ll.addWidget(self.merge_drop)

        self.merge_list = QListWidget()
        ll.addWidget(self.merge_list, 1)

        m_btns = QHBoxLayout()
        m_btns.setSpacing(6)
        up_btn = QPushButton("↑ 上移")
        up_btn.clicked.connect(lambda: self._move_merge_item(-1))
        dn_btn = QPushButton("↓ 下移")
        dn_btn.clicked.connect(lambda: self._move_merge_item(1))
        rm_btn = QPushButton("移除")
        rm_btn.clicked.connect(self._remove_merge_item)
        clr_btn = QPushButton("清空")
        clr_btn.setObjectName("DangerGhostBtn")
        clr_btn.clicked.connect(self._clear_merge_items)
        m_btns.addWidget(up_btn)
        m_btns.addWidget(dn_btn)
        m_btns.addWidget(rm_btn)
        m_btns.addWidget(clr_btn)
        ll.addLayout(m_btns)

        self.merge_run_btn = QPushButton("合并并导出 PDF")
        self.merge_run_btn.setObjectName("PrimaryBtn")
        self.merge_run_btn.setEnabled(False)
        self.merge_run_btn.clicked.connect(self._run_merge)
        ll.addWidget(self.merge_run_btn)

        # 右侧：单 PDF 可视化删页旋转
        right_card = QFrame()
        right_card.setObjectName("SubCard")
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(14, 12, 14, 12)
        rl.setSpacing(10)

        rt = QLabel("单 PDF 可视化删页、排序与旋转")
        rt.setObjectName("SectionTitle")
        rl.addWidget(rt)

        self.edit_drop = DropZoneWidget(
            title="拖入单个 PDF 加载页面缩略图",
            subtitle="支持选中页面旋转 90°、调序、删除后重新保存",
            extensions=(".pdf",),
            multiple=False,
            file_filter="PDF 文件 (*.pdf)",
            compact=True,
        )
        self.edit_drop.files_selected.connect(self._load_edit_pdf)
        rl.addWidget(self.edit_drop)

        self.thumb_list = QListWidget()
        self.thumb_list.setViewMode(QListWidget.IconMode)
        self.thumb_list.setIconSize(QSize(110, 150))
        self.thumb_list.setGridSize(QSize(134, 188))
        self.thumb_list.setResizeMode(QListWidget.Adjust)
        self.thumb_list.setMovement(QListWidget.Static)
        self.thumb_list.setSelectionMode(QListWidget.ExtendedSelection)
        rl.addWidget(self.thumb_list, 1)

        e_btns = QHBoxLayout()
        e_btns.setSpacing(6)
        rot_btn = QPushButton("↻ 顺时针旋转 90°")
        rot_btn.clicked.connect(self._rotate_selected_pages)
        left_btn = QPushButton("← 前移")
        left_btn.clicked.connect(lambda: self._shift_selected_page(-1))
        right_btn = QPushButton("后移 →")
        right_btn.clicked.connect(lambda: self._shift_selected_page(1))
        del_btn = QPushButton("删除选中页")
        del_btn.setObjectName("DangerGhostBtn")
        del_btn.clicked.connect(self._delete_selected_pages)
        reset_btn = QPushButton("还原全部")
        reset_btn.clicked.connect(self._reset_edit_pages)
        e_btns.addWidget(rot_btn)
        e_btns.addWidget(left_btn)
        e_btns.addWidget(right_btn)
        e_btns.addWidget(del_btn)
        e_btns.addWidget(reset_btn)
        rl.addLayout(e_btns)

        self.edit_save_btn = QPushButton("保存调整后的 PDF")
        self.edit_save_btn.setObjectName("SuccessBtn")
        self.edit_save_btn.setEnabled(False)
        self.edit_save_btn.clicked.connect(self._run_edit_save)
        rl.addWidget(self.edit_save_btn)

        splitter.addWidget(left_card)
        splitter.addWidget(right_card)
        splitter.setSizes([380, 620])
        layout.addWidget(splitter, 1)
        return page

    # ==================== Tab 2: 智能拆分 ====================

    def _build_split_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        self.split_drop = DropZoneWidget(
            title="拖拽需要拆分的 PDF 文件到这里，或点击选择",
            subtitle="支持按自定义页码区间提取，或按固定页数自动批量切分",
            extensions=(".pdf",),
            multiple=False,
            file_filter="PDF 文件 (*.pdf)",
        )
        self.split_drop.files_selected.connect(self._load_split_pdf)
        layout.addWidget(self.split_drop)

        opt_card = QFrame()
        opt_card.setObjectName("SubCard")
        ol = QVBoxLayout(opt_card)
        ol.setContentsMargins(18, 16, 18, 16)
        ol.setSpacing(14)

        self.split_mode_group = QButtonGroup(self)

        # 模式 A：按页码范围
        row_a = QHBoxLayout()
        row_a.setSpacing(10)
        self.rb_split_ranges = QRadioButton("按页码区间拆分为多份：")
        self.rb_split_ranges.setChecked(True)
        self.split_mode_group.addButton(self.rb_split_ranges)
        self.ranges_input = QLineEdit("1-3, 4-6")
        self.ranges_input.setPlaceholderText("例如：1-3, 5, 8-10（英文逗号分隔每份输出）")
        self.ranges_input.textChanged.connect(self._validate_ranges_preview)
        row_a.addWidget(self.rb_split_ranges)
        row_a.addWidget(self.ranges_input, 1)
        ol.addLayout(row_a)

        self.ranges_hint = QLabel("提示：每一段区间将导出为一个独立的 PDF 文件")
        self.ranges_hint.setObjectName("HintLabel")
        ol.addWidget(self.ranges_hint)

        # 模式 B：每 N 页拆分
        row_b = QHBoxLayout()
        row_b.setSpacing(10)
        self.rb_split_every = QRadioButton("固定页数等分拆分：每")
        self.split_mode_group.addButton(self.rb_split_every)
        self.every_n_spin = QSpinBox()
        self.every_n_spin.setRange(1, 500)
        self.every_n_spin.setValue(2)
        self.every_n_spin.setFixedWidth(90)
        row_b.addWidget(self.rb_split_every)
        row_b.addWidget(self.every_n_spin)
        row_b.addWidget(QLabel("页自动拆分为一个 PDF 文件"))
        row_b.addStretch(1)
        ol.addLayout(row_b)

        layout.addWidget(opt_card)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.split_run_btn = QPushButton("选择输出目录并开始拆分")
        self.split_run_btn.setObjectName("PrimaryBtn")
        self.split_run_btn.setEnabled(False)
        self.split_run_btn.clicked.connect(self._run_split)
        btn_row.addWidget(self.split_run_btn)
        layout.addLayout(btn_row)
        layout.addStretch(1)
        return page

    # ==================== Tab 3: A3 切 A4 & 缩印省纸 ====================

    def _build_exam_print_tab(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        # 左卡：A3 双栏切 A4
        a3_card = QFrame()
        a3_card.setObjectName("SubCard")
        al = QVBoxLayout(a3_card)
        al.setContentsMargins(18, 16, 18, 16)
        al.setSpacing(12)

        a3_badge = QLabel("考试试卷神器")
        a3_badge.setObjectName("StatusPillBlue")
        a3_badge.setFixedWidth(100)
        a3_badge.setAlignment(Qt.AlignCenter)
        al.addWidget(a3_badge)

        a3_title = QLabel("A3 横向双栏试卷 → 标准 A4 竖页")
        a3_title.setObjectName("SectionTitle")
        a3_desc = QLabel(
            "自动识别宽度 > 高度的 A3 双栏扫描卷，矢量无损居中竖切为两张标准 A4 竖页，"
            "普通竖页保持原样，彻底告别家用 A4 打印机字小看不清！"
        )
        a3_desc.setObjectName("HintLabel")
        a3_desc.setWordWrap(True)
        al.addWidget(a3_title)
        al.addWidget(a3_desc)

        self.a3_drop = DropZoneWidget(
            title="拖入 A3 双栏试卷 PDF",
            subtitle="无损矢量裁切，不降低清晰度",
            extensions=(".pdf",),
            multiple=False,
            file_filter="PDF 文件 (*.pdf)",
            compact=True,
        )
        self.a3_drop.files_selected.connect(self._load_a3_pdf)
        al.addWidget(self.a3_drop)

        self.a3_rtl_chk = QCheckBox("从右到左排序（先导出右半页，再导出左半页）")
        al.addWidget(self.a3_rtl_chk)
        al.addStretch(1)

        self.a3_run_btn = QPushButton("✂ 一键切分为 A4 竖页 PDF")
        self.a3_run_btn.setObjectName("PrimaryBtn")
        self.a3_run_btn.setEnabled(False)
        self.a3_run_btn.clicked.connect(self._run_a3_split)
        al.addWidget(self.a3_run_btn)

        # 右卡：A4 缩印省纸拼版
        imp_card = QFrame()
        imp_card.setObjectName("SubCard")
        il = QVBoxLayout(imp_card)
        il.setContentsMargins(18, 16, 18, 16)
        il.setSpacing(12)

        imp_badge = QLabel("打印省纸 50%~75%")
        imp_badge.setObjectName("StatusPillGreen")
        imp_badge.setFixedWidth(130)
        imp_badge.setAlignment(Qt.AlignCenter)
        il.addWidget(imp_badge)

        imp_title = QLabel("A4 缩印拼版（二合一 / 四合一）")
        imp_title.setObjectName("SectionTitle")
        imp_desc = QLabel(
            "将多页 PPT 讲义、错题集或复习提纲无损缩放排布到单张 A4 纸上，"
            "复习打印大幅省纸省钱，可选浅灰裁切参考线方便剪裁装订。"
        )
        imp_desc.setObjectName("HintLabel")
        imp_desc.setWordWrap(True)
        il.addWidget(imp_title)
        il.addWidget(imp_desc)

        self.impose_drop = DropZoneWidget(
            title="拖入待缩印的 PDF 讲义或试卷",
            subtitle="支持任意页数无损拼版",
            extensions=(".pdf",),
            multiple=False,
            file_filter="PDF 文件 (*.pdf)",
            compact=True,
        )
        self.impose_drop.files_selected.connect(self._load_impose_pdf)
        il.addWidget(self.impose_drop)

        self.impose_group = QButtonGroup(self)
        self.rb_2up = QRadioButton("二合一（横向 A4 左右排 2 页 · 省纸 50%）")
        self.rb_2up.setChecked(True)
        self.rb_4up = QRadioButton("四合一（竖向 A4 2×2 排 4 页 · 省纸 75%）")
        self.impose_group.addButton(self.rb_2up)
        self.impose_group.addButton(self.rb_4up)
        il.addWidget(self.rb_2up)
        il.addWidget(self.rb_4up)

        self.cut_lines_chk = QCheckBox("绘制浅灰虚线裁切参考线")
        self.cut_lines_chk.setChecked(True)
        il.addWidget(self.cut_lines_chk)
        il.addStretch(1)

        self.impose_run_btn = QPushButton("🖨 一键生成缩印省纸 PDF")
        self.impose_run_btn.setObjectName("SuccessBtn")
        self.impose_run_btn.setEnabled(False)
        self.impose_run_btn.clicked.connect(self._run_impose)
        il.addWidget(self.impose_run_btn)

        layout.addWidget(a3_card, 1)
        layout.addWidget(imp_card, 1)
        return page

    # ==================== 合并逻辑 ====================

    def _add_merge_files(self, paths: list[str]) -> None:
        for p in paths:
            try:
                cnt = get_pdf_page_count(p)
            except Exception as exc:
                QMessageBox.warning(self, "跳过无效文件", f"{Path(p).name} 读取失败：{exc}")
                continue
            self._merge_files.append(p)
            item = QListWidgetItem(f"{Path(p).name}  （{cnt} 页）")
            item.setData(Qt.UserRole, p)
            self.merge_list.addItem(item)
        self.merge_run_btn.setEnabled(len(self._merge_files) >= 2)

    def _move_merge_item(self, delta: int) -> None:
        row = self.merge_list.currentRow()
        if row < 0:
            return
        new_row = row + delta
        if 0 <= new_row < self.merge_list.count():
            item = self.merge_list.takeItem(row)
            self.merge_list.insertItem(new_row, item)
            self.merge_list.setCurrentRow(new_row)
            path = self._merge_files.pop(row)
            self._merge_files.insert(new_row, path)

    def _remove_merge_item(self) -> None:
        row = self.merge_list.currentRow()
        if row >= 0:
            self.merge_list.takeItem(row)
            self._merge_files.pop(row)
        self.merge_run_btn.setEnabled(len(self._merge_files) >= 2)

    def _clear_merge_items(self) -> None:
        self.merge_list.clear()
        self._merge_files.clear()
        self.merge_run_btn.setEnabled(False)

    def _run_merge(self) -> None:
        if len(self._merge_files) < 2:
            return
        first = Path(self._merge_files[0])
        out_path, _ = QFileDialog.getSaveFileName(
            self, "导出合并后的 PDF", str(first.with_name(f"{first.stem}_合并.pdf")), "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return
        self._start_worker(merge_pdfs, list(self._merge_files), out_path, task_name="PDF 合并")

    # ==================== 可视化删页旋转逻辑 ====================

    def _load_edit_pdf(self, paths: list[str]) -> None:
        if not paths:
            return
        pdf_path = paths[0]
        self._edit_pdf_path = pdf_path
        self.edit_drop.set_selected_summary(f"正在加载缩略图：{Path(pdf_path).name}...")
        self.edit_save_btn.setEnabled(False)
        self.thumb_list.clear()

        self._worker = WorkerThread(get_pdf_page_thumbnails, pdf_path, 150, inject_progress=False, parent=self)
        self._worker.finished_result.connect(self._on_thumbs_loaded)
        self._worker.failed.connect(lambda err: QMessageBox.warning(self, "加载失败", f"无法生成缩略图：\n{err}"))
        self._worker.start()

    def _on_thumbs_loaded(self, thumbs: Any) -> None:
        imgs: list[Image.Image] = list(thumbs or [])
        self._edit_pages = [(idx, 0, im) for idx, im in enumerate(imgs)]
        self._edit_initial_pages = list(self._edit_pages)
        self.edit_drop.set_selected_summary(
            f"已载入：{Path(self._edit_pdf_path).name}（共 {len(imgs)} 页）",
            "选中一页或多页后，可旋转、调整前后顺序或删除",
        )
        self._rebuild_thumb_list()
        self.edit_save_btn.setEnabled(len(self._edit_pages) > 0)

    def _rebuild_thumb_list(self) -> None:
        self.thumb_list.clear()
        for pos, (orig_idx, rot, pil_img) in enumerate(self._edit_pages, start=1):
            pix = pil_to_qpixmap(pil_img)
            if rot % 360 != 0:
                pix = pix.transformed(QTransform().rotate(rot), Qt.SmoothTransformation)
            suffix = f" ({rot}°)" if rot % 360 != 0 else ""
            item = QListWidgetItem(QIcon(pix), f"第 {pos} 页 (原P{orig_idx + 1}){suffix}")
            item.setTextAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            self.thumb_list.addItem(item)
        self.edit_save_btn.setEnabled(len(self._edit_pages) > 0)

    def _rotate_selected_pages(self) -> None:
        rows = sorted(idx.row() for idx in self.thumb_list.selectedIndexes())
        if not rows:
            return
        for r in rows:
            orig_idx, rot, img = self._edit_pages[r]
            self._edit_pages[r] = (orig_idx, (rot + 90) % 360, img)
        self._rebuild_thumb_list()
        for r in rows:
            if r < self.thumb_list.count():
                self.thumb_list.item(r).setSelected(True)

    def _shift_selected_page(self, delta: int) -> None:
        rows = sorted(idx.row() for idx in self.thumb_list.selectedIndexes())
        if len(rows) != 1:
            return
        r = rows[0]
        nr = r + delta
        if 0 <= nr < len(self._edit_pages):
            item = self._edit_pages.pop(r)
            self._edit_pages.insert(nr, item)
            self._rebuild_thumb_list()
            self.thumb_list.setCurrentRow(nr)

    def _delete_selected_pages(self) -> None:
        rows = sorted({idx.row() for idx in self.thumb_list.selectedIndexes()}, reverse=True)
        if not rows:
            return
        if len(rows) >= len(self._edit_pages):
            QMessageBox.information(self, "保留至少一页", "无法删除所有页面，请至少保留 1 页。")
            return
        for r in rows:
            self._edit_pages.pop(r)
        self._rebuild_thumb_list()

    def _reset_edit_pages(self) -> None:
        if not self._edit_initial_pages:
            return
        self._edit_pages = list(self._edit_initial_pages)
        self._rebuild_thumb_list()

    def _run_edit_save(self) -> None:
        if not self._edit_pdf_path or not self._edit_pages:
            return
        p = Path(self._edit_pdf_path)
        out_path, _ = QFileDialog.getSaveFileName(
            self, "保存修改后的 PDF", str(p.with_name(f"{p.stem}_重排.pdf")), "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return
        specs = [(orig_idx, rot) for orig_idx, rot, _ in self._edit_pages]
        self._start_worker(edit_pdf_pages, self._edit_pdf_path, out_path, specs, task_name="页面重排保存")

    # ==================== 拆分逻辑 ====================

    def _load_split_pdf(self, paths: list[str]) -> None:
        if not paths:
            return
        p = paths[0]
        try:
            cnt = get_pdf_page_count(p)
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"无法打开 PDF：\n{exc}")
            return
        self._split_pdf_path = p
        self._split_total_pages = cnt
        self.split_drop.set_selected_summary(f"已载入：{Path(p).name}（共 {cnt} 页）", "请设置拆分方式后点击开始拆分")
        if cnt >= 2:
            mid = max(1, cnt // 2)
            self.ranges_input.setText(f"1-{mid}, {mid + 1}-{cnt}")
        else:
            self.ranges_input.setText("1")
        self.split_run_btn.setEnabled(True)
        self._validate_ranges_preview()

    def _validate_ranges_preview(self) -> None:
        if self._split_total_pages <= 0:
            return
        expr = self.ranges_input.text().strip()
        if not expr:
            self.ranges_hint.setText("请输入页码区间，例如 1-3, 5")
            return
        try:
            groups = parse_page_ranges(expr, self._split_total_pages)
            self.ranges_hint.setText(f"✓ 区间有效：将拆分为 {len(groups)} 份独立 PDF 文件")
        except Exception as exc:
            self.ranges_hint.setText(f"⚠ 区间格式有误：{exc}")

    def _run_split(self) -> None:
        if not self._split_pdf_path:
            return
        out_dir = QFileDialog.getExistingDirectory(self, "选择拆分后的保存文件夹", str(Path(self._split_pdf_path).parent))
        if not out_dir:
            return
        if self.rb_split_ranges.isChecked():
            expr = self.ranges_input.text().strip()
            try:
                parse_page_ranges(expr, self._split_total_pages)
            except Exception as exc:
                QMessageBox.warning(self, "页码区间无效", str(exc))
                return
            self._start_worker(split_pdf_by_ranges, self._split_pdf_path, out_dir, expr, task_name="按区间拆分")
        else:
            n = self.every_n_spin.value()
            self._start_worker(split_pdf_every_n, self._split_pdf_path, out_dir, n, task_name=f"每 {n} 页拆分")

    # ==================== A3 切 A4 & 缩印逻辑 ====================

    def _load_a3_pdf(self, paths: list[str]) -> None:
        if not paths:
            return
        p = paths[0]
        try:
            cnt = get_pdf_page_count(p)
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"无法打开 PDF：\n{exc}")
            return
        self._a3_pdf_path = p
        self.a3_drop.set_selected_summary(f"已载入：{Path(p).name}（{cnt} 页）", "横向双栏页将自动居中无损切为 2 张 A4 竖页")
        self.a3_run_btn.setEnabled(True)

    def _run_a3_split(self) -> None:
        if not self._a3_pdf_path:
            return
        p = Path(self._a3_pdf_path)
        out_path, _ = QFileDialog.getSaveFileName(
            self, "保存切分后的 A4 试卷", str(p.with_name(f"{p.stem}_A4竖页.pdf")), "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return
        self._start_worker(
            split_a3_to_a4,
            self._a3_pdf_path,
            out_path,
            self.a3_rtl_chk.isChecked(),
            task_name="A3 切 A4",
        )

    def _load_impose_pdf(self, paths: list[str]) -> None:
        if not paths:
            return
        p = paths[0]
        try:
            cnt = get_pdf_page_count(p)
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"无法打开 PDF：\n{exc}")
            return
        self._impose_pdf_path = p
        self.impose_drop.set_selected_summary(f"已载入：{Path(p).name}（{cnt} 页）", "请选择二合一或四合一缩印模式")
        self.impose_run_btn.setEnabled(True)

    def _run_impose(self) -> None:
        if not self._impose_pdf_path:
            return
        per_sheet = 2 if self.rb_2up.isChecked() else 4
        p = Path(self._impose_pdf_path)
        out_path, _ = QFileDialog.getSaveFileName(
            self, "保存缩印省纸 PDF", str(p.with_name(f"{p.stem}_{per_sheet}合1省纸.pdf")), "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return
        self._start_worker(
            impose_a4,
            self._impose_pdf_path,
            out_path,
            per_sheet,
            self.cut_lines_chk.isChecked(),
            task_name=f"A4 {per_sheet}合1缩印",
        )

    # ==================== 通用后台执行 ====================

    def _start_worker(self, fn, *args, task_name: str = "处理") -> None:
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.open_btn.setVisible(False)
        self.result_lbl.setText(f"正在执行 {task_name}...")

        self._worker = WorkerThread(fn, *args, parent=self)
        self._worker.progress.connect(lambda pct, msg: (self.progress_bar.setValue(pct), self.result_lbl.setText(msg or f"正在执行 {task_name}...")))
        self._worker.finished_result.connect(lambda res: self._on_task_done(res, task_name))
        self._worker.failed.connect(lambda err: self._on_task_failed(err, task_name))
        self._worker.start()

    def _on_task_done(self, res: Any, task_name: str) -> None:
        self.progress_bar.setValue(100)
        if isinstance(res, dict):
            self._last_output = str(res.get("output_path", ""))
            pages = res.get("pages", 0)
            out_bytes = res.get("output_bytes", 0)
            msg = f"✓ {task_name}完成：共 {pages} 页，输出体积 {format_bytes(out_bytes)}"
        elif isinstance(res, list) and res:
            self._last_output = str(Path(res[0]).parent)
            msg = f"✓ {task_name}完成：共生成 {len(res)} 个 PDF 文件"
        else:
            msg = f"✓ {task_name}完成"
        self.result_lbl.setText(msg)
        self.open_btn.setVisible(bool(self._last_output))
        self.status_message.emit(msg)

    def _on_task_failed(self, err: str, task_name: str) -> None:
        self.progress_bar.setVisible(False)
        self.result_lbl.setText(f"{task_name}失败")
        QMessageBox.critical(self, f"{task_name}失败", f"执行过程中出现错误：\n{err}")
