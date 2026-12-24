"""卷小助 ExamPDF 首屏「六宫格功能导航页」。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True)
class ModuleCardMeta:
    key: str
    icon: str
    accent_bg: str
    accent_fg: str
    badge_text: str
    title: str
    subtitle: str
    tags: tuple[str, ...]
    tag_style: str = "FeatureTag"


MODULE_CARDS: tuple[ModuleCardMeta, ...] = (
    ModuleCardMeta(
        key="cleaner",
        icon="✨",
        accent_bg="#EFF6FF",
        accent_fg="#2563EB",
        badge_text="核心王牌",
        title="试卷擦手写 & 扫描漂白",
        subtitle="智能去除红蓝手写笔迹与灰暗阴影，还原净白打印版试卷，支持框选涂白与保留红公章。",
        tags=("还原空白卷", "去红蓝笔迹", "保红章/涂白"),
        tag_style="FeatureTagBlue",
    ),
    ModuleCardMeta(
        key="pages",
        icon="📑",
        accent_bg="#EEF2FF",
        accent_fg="#4F46E5",
        badge_text="考试打印",
        title="页面工坊 & 考试打印",
        subtitle="PDF 合并拆分、可视化删页旋转；A3 双栏试卷无损切 A4，二合一 / 四合一缩印省纸。",
        tags=("合并拆分", "A3 切 A4", "缩印省纸"),
        tag_style="FeatureTag",
    ),
    ModuleCardMeta(
        key="compress",
        icon="⚡",
        accent_bg="#ECFDF5",
        accent_fg="#059669",
        badge_text="报名必备",
        title="极限瘦身压缩",
        subtitle="支持三档清晰度或指定目标体积红线（≤5 / 10 / 20MB），专治报名系统与标书超重。",
        tags=("≤5/10/20MB", "报名标书专用", "智能瘦身"),
        tag_style="FeatureTagGreen",
    ),
    ModuleCardMeta(
        key="convert",
        icon="🖼",
        accent_bg="#F0F9FF",
        accent_fg="#0284C7",
        badge_text="高清互转",
        title="PDF 与图片互转",
        subtitle="PDF 批量转高清 PNG / JPG 或一键纵向拼接无缝长图；多张错题拍照秒合标准 A4 PDF。",
        tags=("高清转图", "无缝长图", "多图合 A4 PDF"),
        tag_style="FeatureTag",
    ),
    ModuleCardMeta(
        key="watermark",
        icon="🛡",
        accent_bg="#F5F3FF",
        accent_fg="#6D28D9",
        badge_text="版权规范",
        title="防盗水印 & 统一页码",
        subtitle="自定义斜向平铺防盗文字水印与透明度，批量加规范页脚页码，右侧实时高清预览。",
        tags=("平铺斜向水印", "规范页码", "实时预览"),
        tag_style="FeatureTag",
    ),
    ModuleCardMeta(
        key="security",
        icon="🔓",
        accent_bg="#FFFBEB",
        accent_fg="#D97706",
        badge_text="隐私脱敏",
        title="解除限制 & 隐私脱敏",
        subtitle="一键去除打印复制权限锁、已知密码解密文档，并彻底清空作者与编辑软件隐私元数据。",
        tags=("去打印复制锁", "已知密码解密", "清空元数据"),
        tag_style="FeatureTag",
    ),
)


class FeatureCard(QFrame):
    """可点击的高质感功能导航大卡片。"""

    clicked = Signal(str)

    def __init__(self, meta: ModuleCardMeta, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._key = meta.key
        self.setObjectName("FeatureCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(210)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)

        # 顶行：图标徽章 + 角标
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        icon_box = QLabel(meta.icon)
        icon_box.setAlignment(Qt.AlignCenter)
        icon_box.setFixedSize(46, 46)
        icon_box.setStyleSheet(
            f"background-color: {meta.accent_bg}; color: {meta.accent_fg}; "
            f"border-radius: 12px; font-size: 22px;"
        )
        top_row.addWidget(icon_box)

        top_row.addStretch(1)

        badge = QLabel(meta.badge_text)
        badge.setStyleSheet(
            f"background-color: {meta.accent_bg}; color: {meta.accent_fg}; "
            f"border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 700;"
        )
        top_row.addWidget(badge, 0, Qt.AlignTop)
        layout.addLayout(top_row)

        # 标题与痛点副标题
        title_lbl = QLabel(meta.title)
        title_lbl.setObjectName("CardTitle")
        layout.addWidget(title_lbl)

        desc_lbl = QLabel(meta.subtitle)
        desc_lbl.setObjectName("CardDesc")
        desc_lbl.setWordWrap(True)
        layout.addWidget(desc_lbl)

        layout.addStretch(1)

        # 高频标签行
        tags_row = QHBoxLayout()
        tags_row.setSpacing(6)
        for tag in meta.tags:
            tag_lbl = QLabel(tag)
            tag_lbl.setObjectName(meta.tag_style)
            tags_row.addWidget(tag_lbl)
        tags_row.addStretch(1)
        layout.addLayout(tags_row)

        # 底部操作引导
        bottom_row = QHBoxLayout()
        bottom_row.addStretch(1)
        action_lbl = QLabel("点击进入工作台 →")
        action_lbl.setObjectName("CardActionHint")
        bottom_row.addWidget(action_lbl)
        layout.addLayout(bottom_row)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._key)
            event.accept()
            return
        super().mousePressEvent(event)


class HomeView(QWidget):
    """首屏六宫格功能导航页（3 列 x 2 行平权展示）。"""

    navigate_to = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cards: dict[str, FeatureCard] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)

        container = QWidget()
        scroll.setWidget(container)

        root = QVBoxLayout(container)
        root.setContentsMargins(32, 22, 32, 22)
        root.setSpacing(18)

        # Hero 引导区
        hero_box = QVBoxLayout()
        hero_box.setSpacing(6)
        hero_title = QLabel("一盒搞定试卷复原与高频 PDF 难题")
        hero_title.setObjectName("HomeHeroTitle")
        hero_sub = QLabel(
            "100% 纯本地离线计算 · 永久免费开源 · 零上传、零付费墙、零广告，选择下方任意模块立即开始"
        )
        hero_sub.setObjectName("HomeHeroSub")
        hero_box.addWidget(hero_title)
        hero_box.addWidget(hero_sub)
        root.addLayout(hero_box)

        # 3 列 x 2 行 六宫格卡片网格
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(18)
        for idx, meta in enumerate(MODULE_CARDS):
            card = FeatureCard(meta)
            card.clicked.connect(self.navigate_to.emit)
            self._cards[meta.key] = card
            row = idx // 3
            col = idx % 3
            grid.addWidget(card, row, col)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        for r in range(2):
            grid.setRowStretch(r, 1)
        root.addLayout(grid, 1)

        # 底部本地离线隐私保障条（3 列均分，绝不撑爆宽度）
        trust_bar = QFrame()
        trust_bar.setObjectName("FooterTrustBar")
        trust_layout = QHBoxLayout(trust_bar)
        trust_layout.setContentsMargins(18, 10, 18, 10)
        trust_layout.setSpacing(16)

        items = [
            ("🛡", "绝对离线隐私", "本机内存毫秒处理，断网可用"),
            ("⚡", "免 VIP 无限制", "不限页数与体积，无付费墙"),
            ("🖨", "打印级品质", "专为试卷与标书优化，清晰省纸"),
        ]
        for icon, title, desc in items:
            item_box = QWidget()
            item_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            item_row = QHBoxLayout(item_box)
            item_row.setContentsMargins(0, 0, 0, 0)
            item_row.setSpacing(8)
            i_lbl = QLabel(icon)
            i_lbl.setStyleSheet("font-size: 16px;")
            t_lbl = QLabel(f"<b>{title}</b>  <span style='color:#64748B;'>{desc}</span>")
            t_lbl.setStyleSheet("font-size: 12px;")
            t_lbl.setWordWrap(True)
            item_row.addWidget(i_lbl)
            item_row.addWidget(t_lbl, 1)
            trust_layout.addWidget(item_box, 1)

        root.addWidget(trust_bar)
