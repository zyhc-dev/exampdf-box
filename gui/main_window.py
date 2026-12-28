"""卷小助 ExamPDF 主窗口与桌面应用启动入口。"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from exampdf_box import __app_name__, __version__

from .cleaner_view import CleanerView
from .compress_view import CompressView
from .convert_view import ConvertView
from .home_view import HomeView
from .pages_view import PagesView
from .security_view import SecurityView
from .styles import APP_STYLESHEET
from .watermark_view import WatermarkView

NAV_ITEMS: list[tuple[str, str, str]] = [
    ("cleaner", "✨  试卷擦手写 && 漂白", "还原空白卷、去红蓝笔迹、框选涂白"),
    ("pages", "📑  页面工坊 && 打印", "合并拆分、删页旋转、A3切A4、缩印省纸"),
    ("compress", "⚡  极限瘦身压缩", "指定 ≤5/10/20MB 体积红线"),
    ("convert", "🖼  PDF 与图片互转", "高清转图、无缝长图、多图合 A4"),
    ("watermark", "🛡  防盗水印 && 页码", "斜向平铺水印与规范页脚页码"),
    ("security", "🔓  解除限制 && 脱敏", "去打印复制锁、已知密码解密、清元数据"),
]


class MainWindow(QMainWindow):
    """《卷小助 ExamPDF》主窗口。"""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} — 离线试卷擦手写与 6 合 1 PDF 急救箱")
        self.setMinimumSize(1180, 760)
        self.resize(1280, 820)

        self._nav_buttons: dict[str, QPushButton] = {}
        self._views: dict[str, QWidget] = {}
        self._current_view: str = "home"

        self._build_ui()
        self.switch_view("home")

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ==================== 顶部统一品牌栏 ====================
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(64)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 8, 20, 8)
        hl.setSpacing(12)

        brand_badge = QLabel("卷")
        brand_badge.setObjectName("BrandBadge")
        brand_badge.setFixedSize(40, 40)
        brand_badge.setAlignment(Qt.AlignCenter)
        hl.addWidget(brand_badge)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        app_title = QLabel(__app_name__)
        app_title.setObjectName("AppTitle")
        app_sub = QLabel("试卷擦手写 · 扫描去灰底 · 6 合 1 纯本地 PDF 急救箱")
        app_sub.setObjectName("AppSubtitle")
        title_col.addWidget(app_title)
        title_col.addWidget(app_sub)
        hl.addLayout(title_col)

        hl.addStretch(1)

        self.back_home_btn = QPushButton("← 返回功能首页")
        self.back_home_btn.setObjectName("BackHomeBtn")
        self.back_home_btn.setCursor(Qt.PointingHandCursor)
        self.back_home_btn.clicked.connect(lambda: self.switch_view("home"))
        self.back_home_btn.setVisible(False)
        hl.addWidget(self.back_home_btn)

        offline_badge = QLabel("🔒 100% 本地离线 · 永久免费开源")
        offline_badge.setObjectName("OfflineBadge")
        hl.addWidget(offline_badge)

        root.addWidget(header)

        # ==================== 中央页面栈（首页 vs 工作台） ====================
        self.root_stack = QStackedWidget()
        root.addWidget(self.root_stack, 1)

        # Index 0: 首屏六宫格功能导航页
        self.home_view = HomeView()
        self.home_view.navigate_to.connect(self.switch_view)
        self.root_stack.addWidget(self.home_view)

        # Index 1: 带左侧紧凑导航栏的工作台容器
        workbench = QWidget()
        wb_layout = QHBoxLayout(workbench)
        wb_layout.setContentsMargins(0, 0, 0, 0)
        wb_layout.setSpacing(0)

        # 左侧紧凑导航栏
        side_nav = QFrame()
        side_nav.setObjectName("SideNavPanel")
        side_nav.setFixedWidth(218)
        sn_layout = QVBoxLayout(side_nav)
        sn_layout.setContentsMargins(12, 16, 12, 14)
        sn_layout.setSpacing(6)

        grp_lbl = QLabel("功能工作台")
        grp_lbl.setObjectName("SideNavGroupLabel")
        sn_layout.addWidget(grp_lbl)
        sn_layout.addSpacing(4)

        for key, label, tip in NAV_ITEMS:
            btn = QPushButton(label)
            btn.setObjectName("SideNavBtn")
            btn.setToolTip(tip)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setProperty("active", "false")
            btn.clicked.connect(lambda _c=False, k=key: self.switch_view(k))
            self._nav_buttons[key] = btn
            sn_layout.addWidget(btn)

        sn_layout.addStretch(1)

        side_home_btn = QPushButton("⌂  返回六宫格首页")
        side_home_btn.setObjectName("SideNavBtn")
        side_home_btn.setCursor(Qt.PointingHandCursor)
        side_home_btn.clicked.connect(lambda: self.switch_view("home"))
        sn_layout.addWidget(side_home_btn)

        wb_layout.addWidget(side_nav)

        # 右侧 6 个工作台页面栈
        self.work_stack = QStackedWidget()
        self.cleaner_view = CleanerView()
        self.pages_view = PagesView()
        self.compress_view = CompressView()
        self.convert_view = ConvertView()
        self.watermark_view = WatermarkView()
        self.security_view = SecurityView()

        view_list: list[tuple[str, QWidget]] = [
            ("cleaner", self.cleaner_view),
            ("pages", self.pages_view),
            ("compress", self.compress_view),
            ("convert", self.convert_view),
            ("watermark", self.watermark_view),
            ("security", self.security_view),
        ]
        for key, widget in view_list:
            self._views[key] = widget
            self.work_stack.addWidget(widget)
            if hasattr(widget, "status_message"):
                widget.status_message.connect(self._show_status)  # type: ignore[attr-defined]

        wb_layout.addWidget(self.work_stack, 1)
        self.root_stack.addWidget(workbench)

        # ==================== 底部状态栏 ====================
        status_bar = QStatusBar()
        self.setStatusBar(status_bar)
        status_bar.showMessage("纯本地离线引擎就绪 · 零上传、零付费墙、永久免费开源")

        link_style = (
            "QPushButton { border: none; background: transparent; color: #2563EB; "
            "font-size: 12px; font-weight: 600; padding: 2px 8px; } "
            "QPushButton:hover { color: #1D4ED8; text-decoration: underline; }"
        )
        btn_site = QPushButton("🌐 更多免费工具与模板(官网) ↗")
        btn_site.setCursor(Qt.PointingHandCursor)
        btn_site.setStyleSheet(link_style)
        btn_site.setToolTip("访问轻效工具箱官网获取更新与全部免费学习/求职模板")
        btn_site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://zyhc-dev.github.io/")))

        btn_bili = QPushButton("📺 作者 B 站教程 ↗")
        btn_bili.setCursor(Qt.PointingHandCursor)
        btn_bili.setStyleSheet(link_style)
        btn_bili.setToolTip("前往 B 站查看使用视频与新工具上新通知")
        btn_bili.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://space.bilibili.com/357812388")))

        status_bar.addPermanentWidget(btn_site)
        status_bar.addPermanentWidget(btn_bili)

    def _show_status(self, message: str) -> None:
        self.statusBar().showMessage(message, 8000)

    def switch_view(self, name: str) -> None:
        """切换到指定视图：home / cleaner / pages / compress / convert / watermark / security。"""
        target = (name or "home").strip().lower()
        if target == "home" or target not in self._views:
            self._current_view = "home"
            self.root_stack.setCurrentIndex(0)
            self.back_home_btn.setVisible(False)
            self._update_nav_highlight("")
            return

        self._current_view = target
        self.root_stack.setCurrentIndex(1)
        self.work_stack.setCurrentWidget(self._views[target])
        self.back_home_btn.setVisible(True)
        self._update_nav_highlight(target)

    def _update_nav_highlight(self, active_key: str) -> None:
        for key, btn in self._nav_buttons.items():
            btn.setProperty("active", "true" if key == active_key else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)


def run_app() -> int:
    """启动《卷小助 ExamPDF》桌面应用。"""
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(APP_STYLESHEET)

    window = MainWindow()
    window.show()
    return app.exec()
