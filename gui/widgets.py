"""卷小助 ExamPDF 公共 GUI 组件。

包含：
- pil_to_qpixmap: Pillow 图像无拷贝野指针隐患转 QPixmap
- format_bytes / open_in_explorer: 体积格式化与资源管理器定位
- WorkerThread: 通用后台 QThread，防界面卡顿，内置 progress_cb 适配
- DropZoneWidget: 支持拖放文件与点击选择的高颜值虚线拖拽框
- InteractivePreviewLabel: 支持高清等比缩放预览、鼠标拖拽画归一化涂白框与红色虚线框叠加显示
"""

from __future__ import annotations

import inspect
import os
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt, QThread, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def pil_to_qpixmap(img: Image.Image) -> QPixmap:
    """将 Pillow Image 安全转换为 QPixmap。"""
    if img.mode != "RGBA":
        rgba = img.convert("RGBA")
    else:
        rgba = img
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format_RGBA8888)
    # copy() 确保底层像素缓冲区脱离临时 Python bytes 生命周期
    return QPixmap.fromImage(qimg.copy())


def format_bytes(num_bytes: int | float) -> str:
    """将字节数格式化为易读字符串。"""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} GB"


def open_in_explorer(path: str) -> None:
    """在系统文件管理器中定位文件或打开文件夹。"""
    p = Path(path)
    if not p.exists():
        return
    if sys.platform == "win32":
        if p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            os.startfile(str(p))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(p)] if p.is_file() else ["open", str(p)])
    else:
        target = str(p.parent if p.is_file() else p)
        subprocess.Popen(["xdg-open", target])


class WorkerThread(QThread):
    """通用后台任务线程，避免长耗时图像处理或 PDF 压缩阻塞 UI。"""

    progress = Signal(int, str)
    finished_result = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        inject_progress: bool = True,
        parent: QWidget | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = dict(kwargs)
        self._inject_progress = inject_progress

    def _emit_progress(self, *cb_args: Any) -> None:
        """兼容多种 progress_cb 调用约定：
        - progress_cb(current, total)
        - progress_cb(current, total, message)
        - progress_cb(percent_float_or_int, message)
        """
        pct = 0
        msg = ""
        if len(cb_args) == 1:
            val = cb_args[0]
            if isinstance(val, (int, float)):
                pct = int(val * 100) if 0.0 <= float(val) <= 1.0 and isinstance(val, float) else int(val)
            else:
                msg = str(val)
        elif len(cb_args) == 2:
            a, b = cb_args
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b > 0:
                pct = int(round((float(a) / float(b)) * 100))
                msg = f"正在处理 {int(a)} / {int(b)}..."
            elif isinstance(a, (int, float)):
                pct = int(a)
                msg = str(b)
        elif len(cb_args) >= 3:
            a, b, c = cb_args[0], cb_args[1], cb_args[2]
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b > 0:
                pct = int(round((float(a) / float(b)) * 100))
            elif isinstance(a, (int, float)):
                pct = int(a)
            msg = str(c)
        pct = max(0, min(100, pct))
        self.progress.emit(pct, msg)

    def run(self) -> None:
        try:
            kwargs = dict(self._kwargs)
            if self._inject_progress and "progress_cb" not in kwargs:
                try:
                    sig = inspect.signature(self._fn)
                    if "progress_cb" in sig.parameters:
                        kwargs["progress_cb"] = self._emit_progress
                except (ValueError, TypeError):
                    pass
            result = self._fn(*self._args, **kwargs)
            self.finished_result.emit(result)
        except Exception as exc:
            detail = f"{exc}"
            if not detail.strip():
                detail = traceback.format_exc(limit=3)
            self.failed.emit(detail)


class DropZoneWidget(QFrame):
    """支持拖拽导入和点击浏览的现代虚线文件投递框。"""

    files_selected = Signal(list)

    def __init__(
        self,
        title: str = "拖拽 PDF 或图片文件到这里，或点击右侧按钮选择",
        subtitle: str = "100% 本地离线处理，支持直接拖入文件",
        extensions: tuple[str, ...] = (".pdf",),
        multiple: bool = False,
        file_filter: str = "PDF 文件 (*.pdf)",
        compact: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)

        self._extensions = tuple(ext.lower() for ext in extensions)
        self._multiple = multiple
        self._file_filter = file_filter
        self._default_title = title
        self._default_subtitle = subtitle

        layout = QHBoxLayout(self)
        if compact:
            layout.setContentsMargins(16, 10, 16, 10)
            layout.setSpacing(12)
        else:
            layout.setContentsMargins(20, 16, 20, 16)
            layout.setSpacing(14)

        icon_lbl = QLabel("📂")
        icon_lbl.setStyleSheet(
            "font-size: 24px; background: #DBEAFE; color: #1D4ED8; "
            "border-radius: 10px; padding: 6px 10px;"
        )
        icon_lbl.setFixedSize(46, 44)
        icon_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon_lbl)

        text_box = QVBoxLayout()
        text_box.setSpacing(3)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("DropZoneTitle")
        self.title_lbl.setWordWrap(True)
        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setObjectName("DropZoneSub")
        self.sub_lbl.setWordWrap(True)
        text_box.addWidget(self.title_lbl)
        text_box.addWidget(self.sub_lbl)
        layout.addLayout(text_box, 1)

        self.pick_btn = QPushButton("选择文件" if not multiple else "添加文件")
        self.pick_btn.setObjectName("PrimaryBtn")
        self.pick_btn.setCursor(Qt.PointingHandCursor)
        self.pick_btn.clicked.connect(self._open_dialog)
        layout.addWidget(self.pick_btn)

    def set_selected_summary(self, title: str, subtitle: str = "") -> None:
        self.title_lbl.setText(title)
        if subtitle:
            self.sub_lbl.setText(subtitle)

    def reset_prompt(self) -> None:
        self.title_lbl.setText(self._default_title)
        self.sub_lbl.setText(self._default_subtitle)

    def _set_dragging(self, dragging: bool) -> None:
        self.setProperty("dragging", "true" if dragging else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def _filter_paths(self, raw_paths: list[str]) -> list[str]:
        matched: list[str] = []
        for raw in raw_paths:
            p = Path(raw)
            if p.is_file() and (not self._extensions or p.suffix.lower() in self._extensions):
                matched.append(str(p))
        if not self._multiple and matched:
            return [matched[0]]
        return matched

    def _open_dialog(self) -> None:
        if self._multiple:
            paths, _ = QFileDialog.getOpenFileNames(self, "选择文件", "", self._file_filter)
        else:
            path, _ = QFileDialog.getOpenFileName(self, "选择文件", "", self._file_filter)
            paths = [path] if path else []
        valid = self._filter_paths(paths)
        if valid:
            self.files_selected.emit(valid)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._open_dialog()
        super().mousePressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            raw = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if self._filter_paths(raw):
                self._set_dragging(True)
                event.acceptProposedAction()
                return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:  # type: ignore[override]
        self._set_dragging(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_dragging(False)
        raw = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        valid = self._filter_paths(raw)
        if valid:
            self.files_selected.emit(valid)
            event.acceptProposedAction()
        else:
            event.ignore()


class InteractivePreviewLabel(QLabel):
    """高清等比预览画布，支持在图片区域内鼠标拖拽框选归一化白色遮罩框。

    Signals:
        box_added(x0, y0, x1, y1): 释放鼠标后发出的归一化坐标 (0.0~1.0)
    """

    box_added = Signal(float, float, float, float)

    def __init__(
        self,
        placeholder: str = "请先导入 PDF 或试卷照片查看预览",
        interactive: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PreviewCanvas")
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(280, 320)

        self._placeholder = placeholder
        self._interactive = interactive
        self._source_pixmap: QPixmap | None = None
        self._scaled_pixmap: QPixmap | None = None
        self._image_rect = QRect()
        self._overlay_boxes: list[tuple[float, float, float, float]] = []

        self._dragging = False
        self._drag_start = QPoint()
        self._drag_current = QPoint()

        if interactive:
            self.setCursor(Qt.CrossCursor)

    def set_interactive(self, enabled: bool) -> None:
        self._interactive = enabled
        self.setCursor(Qt.CrossCursor if enabled else Qt.ArrowCursor)

    def set_pil_image(self, img: Image.Image | None) -> None:
        if img is None:
            self.clear_image()
            return
        self.set_pixmap_image(pil_to_qpixmap(img))

    def set_pixmap_image(self, pixmap: QPixmap | None) -> None:
        self._source_pixmap = pixmap
        self._update_scaled_pixmap()
        self.update()

    def clear_image(self, placeholder: str | None = None) -> None:
        if placeholder is not None:
            self._placeholder = placeholder
        self._source_pixmap = None
        self._scaled_pixmap = None
        self._image_rect = QRect()
        self._overlay_boxes = []
        self._dragging = False
        self.update()

    def set_overlay_boxes(self, boxes: list[tuple[float, float, float, float]]) -> None:
        """设置要在画布上用红色虚线提示的已添加涂白框列表（归一化 0.0~1.0）。"""
        self._overlay_boxes = list(boxes)
        self.update()

    def _update_scaled_pixmap(self) -> None:
        if self._source_pixmap is None or self._source_pixmap.isNull():
            self._scaled_pixmap = None
            self._image_rect = QRect()
            return
        margin = 12
        avail_w = max(20, self.width() - margin * 2)
        avail_h = max(20, self.height() - margin * 2)
        scaled = self._source_pixmap.scaled(
            avail_w,
            avail_h,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        self._scaled_pixmap = scaled
        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        self._image_rect = QRect(x, y, scaled.width(), scaled.height())

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._update_scaled_pixmap()

    def _clamp_to_image(self, pt: QPoint) -> QPoint:
        if self._image_rect.isEmpty():
            return pt
        x = max(self._image_rect.left(), min(pt.x(), self._image_rect.right()))
        y = max(self._image_rect.top(), min(pt.y(), self._image_rect.bottom()))
        return QPoint(x, y)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (
            self._interactive
            and event.button() == Qt.LeftButton
            and not self._image_rect.isEmpty()
            and self._image_rect.contains(event.position().toPoint())
        ):
            pt = self._clamp_to_image(event.position().toPoint())
            self._dragging = True
            self._drag_start = pt
            self._drag_current = pt
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self._drag_current = self._clamp_to_image(event.position().toPoint())
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.LeftButton:
            self._dragging = False
            self._drag_current = self._clamp_to_image(event.position().toPoint())
            rect = QRect(self._drag_start, self._drag_current).normalized()
            if (
                not self._image_rect.isEmpty()
                and rect.width() >= 8
                and rect.height() >= 8
            ):
                iw = float(self._image_rect.width())
                ih = float(self._image_rect.height())
                x0 = max(0.0, min(1.0, (rect.left() - self._image_rect.left()) / iw))
                y0 = max(0.0, min(1.0, (rect.top() - self._image_rect.top()) / ih))
                x1 = max(0.0, min(1.0, (rect.right() - self._image_rect.left()) / iw))
                y1 = max(0.0, min(1.0, (rect.bottom() - self._image_rect.top()) / ih))
                if x1 - x0 > 0.005 and y1 - y0 > 0.005:
                    self.box_added.emit(x0, y0, x1, y1)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        if self._scaled_pixmap is None or self._image_rect.isEmpty():
            painter.setPen(QColor("#64748B"))
            font = QFont("Microsoft YaHei UI", 10)
            painter.setFont(font)
            painter.drawText(self.rect().adjusted(16, 16, -16, -16), Qt.AlignCenter | Qt.TextWordWrap, self._placeholder)
            painter.end()
            return

        # 轻微纸张阴影底衬
        shadow_rect = self._image_rect.adjusted(2, 3, 2, 3)
        painter.fillRect(shadow_rect, QColor(15, 23, 42, 24))
        painter.drawPixmap(self._image_rect, self._scaled_pixmap)
        painter.setPen(QPen(QColor("#CBD5E1"), 1))
        painter.drawRect(self._image_rect)

        # 绘制已添加的涂白选框（红色虚线 + 序号）
        if self._overlay_boxes:
            pen = QPen(QColor("#EF4444"), 2, Qt.DashLine)
            fill = QColor(239, 68, 68, 36)
            badge_font = QFont("Microsoft YaHei UI", 8, QFont.Bold)
            painter.setFont(badge_font)
            iw = self._image_rect.width()
            ih = self._image_rect.height()
            ox = self._image_rect.left()
            oy = self._image_rect.top()
            for idx, (x0, y0, x1, y1) in enumerate(self._overlay_boxes, start=1):
                rx0 = ox + int(round(x0 * iw))
                ry0 = oy + int(round(y0 * ih))
                rx1 = ox + int(round(x1 * iw))
                ry1 = oy + int(round(y1 * ih))
                box_rect = QRect(rx0, ry0, max(2, rx1 - rx0), max(2, ry1 - ry0))
                painter.fillRect(box_rect, fill)
                painter.setPen(pen)
                painter.drawRect(box_rect)
                # 序号小标签
                tag_rect = QRect(rx0, max(oy, ry0 - 18), 46, 18)
                painter.fillRect(tag_rect, QColor("#EF4444"))
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(tag_rect, Qt.AlignCenter, f"涂白{idx}")

        # 绘制正在拖拽的选框
        if self._dragging:
            drag_rect = QRect(self._drag_start, self._drag_current).normalized()
            painter.fillRect(drag_rect, QColor(239, 68, 68, 48))
            painter.setPen(QPen(QColor("#DC2626"), 2, Qt.DashLine))
            painter.drawRect(drag_rect)

        painter.end()
