"""卷小助 ExamPDF — 解除限制 & 隐私脱敏工作台。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from exampdf_box.security import inspect_pdf_security, unlock_and_sanitize_pdf

from .widgets import (
    DropZoneWidget,
    WorkerThread,
    format_bytes,
    open_in_explorer,
)


class SecurityView(QWidget):
    """解除打印复制限制、已知密码解密与隐私元数据脱敏工作台。"""

    status_message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pdf_path: str = ""
        self._needs_pass: bool = False
        self._last_output: str = ""
        self._worker: WorkerThread | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        t_lbl = QLabel("解除限制 & 隐私脱敏")
        t_lbl.setObjectName("ViewTitle")
        s_lbl = QLabel("检测 PDF 加密锁与作者隐私痕迹，一键解除打印/复制限制、已知密码解密并彻底清空元数据")
        s_lbl.setObjectName("ViewSubtitle")
        root.addWidget(t_lbl)
        root.addWidget(s_lbl)

        self.drop_zone = DropZoneWidget(
            title="拖拽需要检测、解除权限锁或清空元数据的 PDF 文件到这里",
            subtitle="拖入后立即展示加密状态、打印/复制权限详情与现有隐私元数据",
            extensions=(".pdf",),
            multiple=False,
            file_filter="PDF 文件 (*.pdf)",
        )
        self.drop_zone.files_selected.connect(self._on_files_selected)
        root.addWidget(self.drop_zone)

        # 中央双栏：左诊断信息，右操作选项
        mid = QHBoxLayout()
        mid.setSpacing(14)

        # 左卡：安全与元数据诊断
        diag_card = QFrame()
        diag_card.setObjectName("PanelCard")
        dl = QVBoxLayout(diag_card)
        dl.setContentsMargins(16, 14, 16, 14)
        dl.setSpacing(10)

        d_head = QHBoxLayout()
        d_title = QLabel("PDF 权限与元数据诊断")
        d_title.setObjectName("SectionTitle")
        self.enc_pill = QLabel("等待拖入文件")
        self.enc_pill.setObjectName("StatusPillBlue")
        d_head.addWidget(d_title)
        d_head.addStretch(1)
        d_head.addWidget(self.enc_pill)
        dl.addLayout(d_head)

        self.perm_summary = QLabel("权限详情：--")
        self.perm_summary.setObjectName("FieldLabel")
        self.perm_summary.setWordWrap(True)
        dl.addWidget(self.perm_summary)

        meta_lbl = QLabel("检测到的现有元数据（发给外人前建议脱敏清空）：")
        meta_lbl.setObjectName("HintLabel")
        dl.addWidget(meta_lbl)

        self.meta_box = QPlainTextEdit()
        self.meta_box.setReadOnly(True)
        self.meta_box.setPlaceholderText("拖入 PDF 后，此处将展示作者、创建软件、制作工具、创建时间、关键词等隐藏元数据...")
        dl.addWidget(self.meta_box, 1)

        # 右卡：解密与脱敏执行
        act_card = QFrame()
        act_card.setObjectName("PanelCard")
        al = QVBoxLayout(act_card)
        al.setContentsMargins(16, 14, 16, 14)
        al.setSpacing(12)

        a_title = QLabel("脱敏与解除限制设置")
        a_title.setObjectName("SectionTitle")
        al.addWidget(a_title)

        pwd_lbl = QLabel("文档打开密码（如无打开密码可留空）：")
        pwd_lbl.setObjectName("FieldLabel")
        al.addWidget(pwd_lbl)

        pwd_row = QHBoxLayout()
        self.pwd_input = QLineEdit()
        self.pwd_input.setEchoMode(QLineEdit.Password)
        self.pwd_input.setPlaceholderText("仅在文档加密需口令打开时填写已知密码")
        self.show_pwd_chk = QCheckBox("显示")
        self.show_pwd_chk.toggled.connect(
            lambda checked: self.pwd_input.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        )
        pwd_row.addWidget(self.pwd_input, 1)
        pwd_row.addWidget(self.show_pwd_chk)
        al.addLayout(pwd_row)

        self.strip_meta_chk = QCheckBox("彻底清空所有隐私元数据（作者、编辑软件、创建时间、XMP 标签）")
        self.strip_meta_chk.setChecked(True)
        al.addWidget(self.strip_meta_chk)

        notice = QFrame()
        notice.setObjectName("InfoBanner")
        nl = QVBoxLayout(notice)
        nl.setContentsMargins(12, 10, 12, 10)
        n_lbl = QLabel(
            "说明：针对仅设置「禁止打印 / 禁止复制」所有者权限锁的文档，无需输入密码即可直接解除；"
            "若文档设置了打开密码，请输入您合法拥有的密码进行本地解密导出。"
        )
        n_lbl.setStyleSheet("font-size: 12px; color: #1E40AF; background: transparent;")
        n_lbl.setWordWrap(True)
        nl.addWidget(n_lbl)
        al.addWidget(notice)

        al.addStretch(1)

        self.run_btn = QPushButton("🔓 一键解除限制并导出干净 PDF")
        self.run_btn.setObjectName("SuccessBtn")
        self.run_btn.setEnabled(False)
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self._run_unlock)
        al.addWidget(self.run_btn)

        mid.addWidget(diag_card, 1)
        mid.addWidget(act_card, 1)
        root.addLayout(mid, 1)

        # 结果提示条
        self.result_card = QFrame()
        self.result_card.setObjectName("ResultCard")
        self.result_card.setVisible(False)
        rl = QHBoxLayout(self.result_card)
        rl.setContentsMargins(16, 12, 16, 12)
        rl.setSpacing(12)
        self.result_lbl = QLabel("")
        self.result_lbl.setStyleSheet("font-weight: 700; color: #047857; background: transparent;")
        self.open_btn = QPushButton("打开输出位置")
        self.open_btn.clicked.connect(lambda: open_in_explorer(self._last_output))
        rl.addWidget(self.result_lbl, 1)
        rl.addWidget(self.open_btn)
        root.addWidget(self.result_card)

    # ==================== 检测与执行 ====================

    def _on_files_selected(self, paths: list[str]) -> None:
        if not paths:
            return
        self.load_file(paths[0])

    def load_file(self, path: str) -> None:
        p = Path(path)
        if not p.is_file():
            return
        try:
            info = inspect_pdf_security(str(p))
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"无法分析该 PDF：\n{exc}")
            return

        self._pdf_path = str(p)
        self._needs_pass = bool(info.get("needs_pass", False))
        is_enc = bool(info.get("is_encrypted", False))
        page_cnt = info.get("page_count", 0)
        perms = info.get("permissions", {}) or {}
        meta = info.get("metadata", {}) or {}

        self.drop_zone.set_selected_summary(
            f"已载入：{p.name}（{format_bytes(p.stat().st_size)} · {page_cnt} 页）",
            "下方已列出加密状态、权限详情与现有元数据",
        )

        if self._needs_pass:
            self.enc_pill.setObjectName("StatusPillRed")
            self.enc_pill.setText("🔒 需要打开密码")
        elif is_enc:
            self.enc_pill.setObjectName("StatusPillAmber")
            self.enc_pill.setText("⚠ 含权限限制锁（可直接解除）")
        else:
            self.enc_pill.setObjectName("StatusPillGreen")
            self.enc_pill.setText("✓ 未加密（可直接脱敏）")
        self.enc_pill.style().unpolish(self.enc_pill)
        self.enc_pill.style().polish(self.enc_pill)

        # 格式化权限字典
        if isinstance(perms, dict) and perms:
            name_map = {
                "print": "打印",
                "print_hq": "高清打印",
                "copy": "复制文字",
                "modify": "修改编辑",
                "annotate": "添加批注",
                "assemble": "重排页面",
                "form": "填写表单",
            }
            parts = []
            for k in ("print", "copy", "modify", "annotate", "assemble", "form"):
                if k in perms:
                    parts.append(f"{name_map[k]}: {'允许' if perms[k] else '禁止'}")
            self.perm_summary.setText("权限详情：" + ("  |  ".join(parts) if parts else "全部权限开放"))
        else:
            self.perm_summary.setText("权限详情：需输入打开密码后查看" if self._needs_pass else "权限详情：全部权限开放")

        # 格式化元数据
        if isinstance(meta, dict):
            non_empty = [(k, str(v).strip()) for k, v in meta.items() if str(v or "").strip()]
            if non_empty:
                lines = [f"{k}: {v}" for k, v in non_empty]
                self.meta_box.setPlainText("\n".join(lines))
            else:
                self.meta_box.setPlainText("（未检测到非空文档元数据）")
        else:
            self.meta_box.setPlainText(str(meta))

        self.run_btn.setEnabled(True)
        self.result_card.setVisible(False)
        self.status_message.emit(f"已完成 {p.name} 权限与隐私元数据扫描")

    def _run_unlock(self) -> None:
        if not self._pdf_path:
            return
        pwd = self.pwd_input.text()
        if self._needs_pass and not pwd:
            QMessageBox.information(self, "需要打开密码", "该文档设置了打开口令，请先在输入框中填入已知密码。")
            self.pwd_input.setFocus()
            return

        p = Path(self._pdf_path)
        out_path, _ = QFileDialog.getSaveFileName(
            self, "导出干净无限制 PDF", str(p.with_name(f"{p.stem}_无限制脱敏.pdf")), "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return

        self.run_btn.setEnabled(False)
        self._worker = WorkerThread(
            unlock_and_sanitize_pdf,
            self._pdf_path,
            out_path,
            password=pwd,
            strip_metadata=self.strip_meta_chk.isChecked(),
            inject_progress=False,
            parent=self,
        )
        self._worker.finished_result.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_done(self, result: Any) -> None:
        self.run_btn.setEnabled(True)
        if isinstance(result, dict):
            self._last_output = str(result.get("output_path", ""))
            out_b = result.get("output_bytes", 0)
            cleared = "元数据已彻底清空" if result.get("metadata_cleared") else "保留原元数据"
            msg = f"✓ 处理成功：已导出无权限限制 PDF（{format_bytes(out_b)} · {cleared}）"
        else:
            msg = "✓ 已导出无限制脱敏 PDF"
        self.result_lbl.setText(msg)
        self.result_card.setVisible(True)
        self.status_message.emit(msg)

    def _on_failed(self, err: str) -> None:
        self.run_btn.setEnabled(True)
        QMessageBox.critical(self, "处理失败", f"解除限制或脱敏失败：\n{err}")
