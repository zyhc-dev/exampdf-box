"""卷小助 ExamPDF 现代浅色高质感商务风 Qt6 样式表（QSS）。

主色：清爽靛蓝 (#2563EB / #4F46E5) + 翠绿 (#059669)
底色：极浅灰蓝 (#F4F6FA) + 纯白卡片 (#FFFFFF)
"""

APP_STYLESHEET = """
QMainWindow, QDialog, QWidget {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 13px;
    color: #0F172A;
}

QMainWindow, QDialog {
    background-color: #F4F6FA;
}

QScrollArea {
    background-color: transparent;
    border: none;
}

QScrollArea > QWidget > QWidget {
    background-color: transparent;
}

/* ==================== 顶部品牌栏 ==================== */
QFrame#HeaderBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
}

QLabel#BrandBadge {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 #2563EB, stop:1 #4F46E5);
    color: #FFFFFF;
    border-radius: 10px;
    font-size: 18px;
    font-weight: 800;
}

QLabel#AppTitle {
    font-size: 19px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#AppSubtitle {
    font-size: 12px;
    color: #64748B;
}

QLabel#OfflineBadge {
    background-color: #ECFDF5;
    color: #047857;
    border: 1px solid #A7F3D0;
    border-radius: 14px;
    padding: 5px 14px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#BackHomeBtn {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    border-radius: 8px;
    padding: 6px 14px;
    font-size: 13px;
    font-weight: 600;
    min-height: 20px;
}

QPushButton#BackHomeBtn:hover {
    background-color: #DBEAFE;
    border-color: #93C5FD;
}

/* ==================== 首屏六宫格导航 ==================== */
QLabel#HomeHeroTitle {
    font-size: 26px;
    font-weight: 800;
    color: #0F172A;
}

QLabel#HomeHeroSub {
    font-size: 14px;
    color: #475569;
}

QFrame#FeatureCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
}

QFrame#FeatureCard:hover {
    background-color: #F8FAFF;
    border: 2px solid #2563EB;
}

QLabel#CardTitle {
    font-size: 17px;
    font-weight: 700;
    color: #0F172A;
    background: transparent;
}

QLabel#CardDesc {
    font-size: 13px;
    color: #475569;
    background: transparent;
}

QLabel#CardActionHint {
    font-size: 12px;
    font-weight: 700;
    color: #2563EB;
    background: transparent;
}

QLabel#FeatureTag {
    background-color: #F1F5F9;
    color: #334155;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#FeatureTagBlue {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #DBEAFE;
    border-radius: 10px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#FeatureTagGreen {
    background-color: #ECFDF5;
    color: #047857;
    border: 1px solid #D1FAE5;
    border-radius: 10px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}

QFrame#FooterTrustBar {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

/* ==================== 左侧紧凑导航栏 ==================== */
QFrame#SideNavPanel {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}

QLabel#SideNavGroupLabel {
    font-size: 11px;
    font-weight: 700;
    color: #94A3B8;
    padding-left: 8px;
}

QPushButton#SideNavBtn {
    background-color: transparent;
    color: #334155;
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 10px 12px;
    text-align: left;
    font-size: 13px;
    font-weight: 600;
    min-height: 22px;
}

QPushButton#SideNavBtn:hover {
    background-color: #F1F5F9;
    color: #0F172A;
}

QPushButton#SideNavBtn[active="true"] {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    font-weight: 700;
}

/* ==================== 通用卡片与排版 ==================== */
QFrame#PanelCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}

QFrame#SubCard {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

QFrame#ResultCard {
    background-color: #ECFDF5;
    border: 1px solid #A7F3D0;
    border-radius: 12px;
}

QFrame#InfoBanner {
    background-color: #EFF6FF;
    border: 1px solid #BFDBFE;
    border-radius: 10px;
}

QLabel#ViewTitle {
    font-size: 18px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#ViewSubtitle {
    font-size: 12px;
    color: #64748B;
}

QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#FieldLabel {
    font-size: 13px;
    font-weight: 600;
    color: #334155;
}

QLabel#HintLabel {
    font-size: 12px;
    color: #64748B;
}

QLabel#MetricLabel {
    font-size: 12px;
    color: #64748B;
    font-weight: 600;
}

QLabel#MetricValue {
    font-size: 22px;
    font-weight: 800;
    color: #0F172A;
}

QLabel#MetricValueBlue {
    font-size: 22px;
    font-weight: 800;
    color: #2563EB;
}

QLabel#MetricValueGreen {
    font-size: 24px;
    font-weight: 800;
    color: #059669;
}

/* 状态胶囊 */
QLabel#StatusPillBlue {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#StatusPillGreen {
    background-color: #ECFDF5;
    color: #047857;
    border: 1px solid #A7F3D0;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#StatusPillAmber {
    background-color: #FFFBEB;
    color: #B45309;
    border: 1px solid #FDE68A;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#StatusPillRed {
    background-color: #FEF2F2;
    color: #B91C1C;
    border: 1px solid #FECACA;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

/* ==================== 拖拽文件区 ==================== */
QFrame#DropZone {
    background-color: #F8FAFF;
    border: 2px dashed #93C5FD;
    border-radius: 12px;
}

QFrame#DropZone:hover {
    background-color: #EFF6FF;
    border-color: #2563EB;
}

QFrame#DropZone[dragging="true"] {
    background-color: #DBEAFE;
    border: 2px dashed #1D4ED8;
}

QLabel#DropZoneTitle {
    font-size: 14px;
    font-weight: 700;
    color: #1E3A8A;
    background: transparent;
}

QLabel#DropZoneSub {
    font-size: 12px;
    color: #64748B;
    background: transparent;
}

/* ==================== 按钮体系 ==================== */
QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 7px 15px;
    font-weight: 600;
    font-size: 13px;
    min-height: 20px;
}

QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
}

QPushButton:pressed {
    background-color: #E2E8F0;
}

QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #2563EB, stop:1 #4F46E5);
    color: #FFFFFF;
    border: 1px solid #2563EB;
    padding: 8px 18px;
    font-weight: 700;
}

QPushButton#PrimaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #1D4ED8, stop:1 #4338CA);
    border-color: #1D4ED8;
}

QPushButton#PrimaryBtn:pressed {
    background-color: #1E40AF;
}

QPushButton#PrimaryBtn:disabled {
    background: #CBD5E1;
    color: #FFFFFF;
    border-color: #CBD5E1;
}

QPushButton#SuccessBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: 1px solid #059669;
    padding: 8px 18px;
    font-weight: 700;
}

QPushButton#SuccessBtn:hover {
    background-color: #047857;
    border-color: #047857;
}

QPushButton#SuccessBtn:disabled {
    background-color: #CBD5E1;
    color: #FFFFFF;
    border-color: #CBD5E1;
}

QPushButton#DangerGhostBtn {
    background-color: #FFFFFF;
    color: #DC2626;
    border: 1px solid #FECACA;
}

QPushButton#DangerGhostBtn:hover {
    background-color: #FEF2F2;
    border-color: #FCA5A5;
}

QPushButton#ChipBtn {
    background-color: #F8FAFC;
    color: #334155;
    border: 1px solid #CBD5E1;
    border-radius: 14px;
    padding: 4px 13px;
    font-size: 12px;
    font-weight: 600;
    min-height: 18px;
}

QPushButton#ChipBtn:hover {
    background-color: #EFF6FF;
    border-color: #93C5FD;
    color: #1D4ED8;
}

QPushButton#ChipBtn:checked {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #2563EB;
}

QPushButton#ModeBtn {
    background-color: #F8FAFC;
    color: #334155;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
    min-height: 20px;
}

QPushButton#ModeBtn:hover {
    background-color: #EFF6FF;
    border-color: #93C5FD;
    color: #1D4ED8;
}

QPushButton#ModeBtn:checked {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #2563EB;
    font-weight: 700;
}

/* ==================== 输入与选择控件 ==================== */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 6px 10px;
    color: #0F172A;
    min-height: 20px;
    selection-background-color: #BFDBFE;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #2563EB;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    selection-background-color: #EFF6FF;
    selection-color: #1D4ED8;
    padding: 4px;
}

QCheckBox, QRadioButton {
    spacing: 7px;
    color: #334155;
    font-weight: 500;
}

/* 滑块 */
QSlider::groove:horizontal {
    border: none;
    height: 6px;
    background: #E2E8F0;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #2563EB;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #FFFFFF;
    border: 2px solid #2563EB;
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 9px;
}

QSlider::handle:horizontal:hover {
    background: #EFF6FF;
}

/* ==================== 选项卡 ==================== */
QTabWidget::pane {
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    background-color: #FFFFFF;
    top: -1px;
}

QTabBar::tab {
    background-color: #E2E8F0;
    color: #475569;
    border: 1px solid #CBD5E1;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 18px;
    margin-right: 4px;
    font-weight: 600;
    font-size: 13px;
    min-height: 18px;
}

QTabBar::tab:hover {
    background-color: #F1F5F9;
    color: #0F172A;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #2563EB;
    border-color: #E2E8F0;
    font-weight: 700;
}

/* ==================== 列表、表格与预览画布 ==================== */
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 6px;
    outline: 0;
}

QListWidget::item {
    border-radius: 6px;
    padding: 6px;
}

QListWidget::item:selected {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #93C5FD;
}

QTextEdit, QPlainTextEdit {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 8px;
    color: #334155;
    font-size: 12px;
}

QLabel#PreviewCanvas {
    background-color: #F1F5F9;
    border: 1px solid #CBD5E1;
    border-radius: 10px;
    color: #64748B;
}

/* ==================== 进度条 ==================== */
QProgressBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 6px;
    height: 12px;
    text-align: center;
    font-size: 11px;
    font-weight: 700;
    color: #0F172A;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #2563EB, stop:1 #059669);
    border-radius: 6px;
}

/* ==================== 状态栏 ==================== */
QStatusBar {
    background-color: #FFFFFF;
    border-top: 1px solid #E2E8F0;
    color: #475569;
    font-size: 12px;
    padding: 2px 8px;
}

QSplitter::handle {
    background-color: #E2E8F0;
    width: 4px;
    border-radius: 2px;
}

QSplitter::handle:hover {
    background-color: #93C5FD;
}
"""
