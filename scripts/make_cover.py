"""生成《卷小助 ExamPDF》1920x1080 (16:9) B 站高点击商业级封面图。

设计要点：
- 1920x1080 严格 16:9，微软雅黑 (msyhbd.ttc / msyh.ttc) + 纯矢量绘制，零豆腐块
- 延续“轻效工具箱”家族深海蓝科技渐变视觉体系
- 右侧真实引擎处理的「左脏手写卷 vs 右净空白卷」震撼并排对比（含清晰前后标签与转化箭头）
- 左侧大字直击核心词：「试卷擦手写 · 扫描去灰底 · 6合1离线PDF」「100%永久免费 · 告别VIP」
- 严禁出现“夸克网盘”字样
"""

from __future__ import annotations

import os
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "assets"
DEMO_ASSETS = ASSETS / "demo_assets"

W, H = 1920, 1080


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"]
        if bold
        else [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"]
    )
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    raise RuntimeError("未找到系统中文字体（微软雅黑）")


def draw_check(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int = 16, bg=(16, 185, 129)) -> None:
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg)
    draw.line(
        [(cx - int(r * 0.44), cy + 1), (cx - int(r * 0.1), cy + int(r * 0.36)), (cx + int(r * 0.46), cy - int(r * 0.34))],
        fill=(255, 255, 255),
        width=max(3, r // 4),
    )


def draw_pill(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    bg: tuple[int, ...],
    fg: tuple[int, ...] = (255, 255, 255),
    pad_x: int = 24,
    pad_y: int = 11,
    outline: tuple[int, ...] | None = None,
    outline_w: int = 2,
) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=font)
    tw, th = x1 - x0, y1 - y0
    bw, bh = tw + pad_x * 2, th + pad_y * 2
    rect = (x, y, x + bw, y + bh)
    draw.rounded_rectangle(rect, radius=bh // 2, fill=bg, outline=outline, width=outline_w if outline else 0)
    draw.text((x + pad_x - x0, y + pad_y - y0), text, font=font, fill=fg)
    return rect


def build_background() -> Image.Image:
    y = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    r = 12 + 18 * y + 8 * x
    g = 20 + 34 * y + 10 * (1 - x)
    b = 42 + 68 * y + 18 * x
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    arr[:, :, 0] = np.clip(r, 0, 255).astype(np.uint8)
    arr[:, :, 1] = np.clip(g, 0, 255).astype(np.uint8)
    arr[:, :, 2] = np.clip(b, 0, 255).astype(np.uint8)
    arr[:, :, 3] = 255
    bg = Image.fromarray(arr, mode="RGBA")

    # 科技柔光光晕
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-240, -200, 740, 620), fill=(37, 99, 235, 72))
    gd.ellipse((1160, 180, 2120, 1120), fill=(16, 185, 129, 54))
    gd.ellipse((680, 560, 1480, 1260), fill=(79, 70, 229, 44))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=100))
    bg.alpha_composite(glow)

    # 细微科技点阵
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(grid)
    for gx in range(44, W, 60):
        for gy in range(44, H, 60):
            dr.rectangle((gx, gy, gx + 2, gy + 2), fill=(148, 163, 184, 24))
    bg.alpha_composite(grid)
    return bg


def round_image(img: Image.Image, radius: int) -> Image.Image:
    rgba = img.convert("RGBA")
    mask = Image.new("L", rgba.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, rgba.width, rgba.height), radius=radius, fill=255)
    rgba.putalpha(mask)
    return rgba


def main() -> int:
    raw_path = DEMO_ASSETS / "exam_raw.png"
    clean_path = DEMO_ASSETS / "exam_clean.png"
    if not raw_path.exists() or not clean_path.exists():
        print("[ERR] 请先运行 scripts/capture_demo.py 生成 demo_assets 素材")
        return 1

    canvas = build_background()
    d = ImageDraw.Draw(canvas)

    # ==================== 左侧核心文案冲击区 (x: 72 ~ 900) ====================
    # 顶部强免费徽章
    draw_pill(
        d, 72, 68,
        "100% 永久免费 · 告别 VIP · 断网可用",
        load_font(29, bold=True),
        bg=(16, 185, 129, 255),
        fg=(255, 255, 255),
        pad_x=28,
        pad_y=13,
    )

    # 品牌大标题
    f_title = load_font(84, bold=True)
    d.text((74, 160), "卷小助 ExamPDF", font=f_title, fill=(0, 0, 0, 140))
    d.text((70, 156), "卷小助 ExamPDF", font=f_title, fill=(255, 255, 255))

    # 亮金色高辨识核心副标（分成两行超大号，手机端缩略图也一眼看清！）
    f_sub1 = load_font(44, bold=True)
    d.text((72, 278), "试卷擦手写 · 扫描去灰底", font=f_sub1, fill=(251, 191, 36))
    d.text((72, 340), "6合1 离线 PDF 急救箱", font=load_font(44, bold=True), fill=(147, 197, 253))

    # 4 大王牌能力清单
    bullets = [
        "一键擦红蓝手写还原空白卷 · 支持框选涂白",
        "手机拍证明去灰底漂白 · 完整保留红色公章",
        "A3 双栏无损切 A4 · 二合一缩印省一半纸",
        "极限瘦身压进 ≤5/10/20MB · 报名标书专用",
    ]
    f_item = load_font(30, bold=True)
    by = 442
    for text in bullets:
        draw_check(d, 90, by + 20, r=16, bg=(16, 185, 129))
        d.text((122, by), text, font=f_item, fill=(241, 245, 249))
        by += 74

    # 左下角超醒目行动条
    cta_bg = (37, 99, 235, 255)
    draw_pill(
        d, 72, 774,
        "100% 永久免费 · 告别 98元/年 VIP",
        load_font(34, bold=True),
        bg=cta_bg,
        fg=(255, 255, 255),
        pad_x=34,
        pad_y=18,
        outline=(147, 197, 253, 220),
        outline_w=3,
    )

    # 底部开源与绿色免安装注脚（严禁出现夸克网盘字样）
    d.text(
        (76, 892),
        "Win 免安装绿色版 · 网盘合集免费自取",
        font=load_font(28, bold=True),
        fill=(167, 243, 208),
    )
    d.text(
        (76, 944),
        "纯本地零上传 · 核心代码 MIT 开源可审计 (zyhc-dev/exampdf-box)",
        font=load_font(23, bold=False),
        fill=(148, 163, 184),
    )

    # ==================== 右侧震撼视觉对比区 (x: 925 ~ 1865) ====================
    # 外层玻璃态对比大面板
    px0, py0, px1, py1 = 918, 68, 1860, 1006
    d.rounded_rectangle(
        (px0, py0, px1, py1),
        radius=30,
        fill=(15, 23, 42, 200),
        outline=(96, 165, 250, 180),
        width=3,
    )

    # 面板顶部标题条
    f_panel_head = load_font(30, bold=True)
    head_txt = "真实算法实测：满屏红蓝手写脏卷 → 3秒还原净白卷"
    hx0, hy0, hx1, hy1 = d.textbbox((0, 0), head_txt, font=f_panel_head)
    d.text(((px0 + px1) // 2 - (hx1 - hx0) // 2, py0 + 24), head_txt, font=f_panel_head, fill=(255, 255, 255))

    # 加载真实对比图并缩放到高清晰卡片尺寸
    raw_img = Image.open(raw_path).convert("RGB")
    clean_img = Image.open(clean_path).convert("RGB")

    # 为了让上半部关键内容（红字86分、蓝笔选项、红勾叉、几何题）在封面上足够大，轻微裁去底部空白页脚
    crop_h = int(raw_img.height * 0.87)
    raw_crop = raw_img.crop((0, 0, raw_img.width, crop_h))
    clean_crop = clean_img.crop((0, 0, clean_img.width, crop_h))

    card_w = 402
    card_h = int(card_w * crop_h / raw_img.width)  # ~ 495px
    raw_resized = round_image(raw_crop.resize((card_w, card_h), Image.Resampling.LANCZOS), radius=14)
    clean_resized = round_image(clean_crop.resize((card_w, card_h), Image.Resampling.LANCZOS), radius=14)

    left_x = px0 + 26
    right_x = px1 - 26 - card_w
    img_y = py0 + 150

    # 左卡：处理前（红框警示）
    draw_pill(
        d, left_x + 56, py0 + 82,
        "处理前：灰底 + 红蓝手写",
        load_font(23, bold=True),
        bg=(220, 38, 38, 255),
        pad_x=20,
        pad_y=8,
    )
    d.rounded_rectangle(
        (left_x - 5, img_y - 5, left_x + card_w + 5, img_y + card_h + 5),
        radius=18,
        fill=(255, 255, 255, 240),
        outline=(239, 68, 68, 255),
        width=4,
    )
    canvas.alpha_composite(raw_resized, (left_x, img_y))

    # 在左卡顶部姓名栏画一个醒目的红色虚线框示“框选涂白”
    wb_x0 = left_x + int(card_w * 0.056)
    wb_y0 = img_y + int(card_h * (0.025 / 0.87))
    wb_x1 = left_x + int(card_w * 0.944)
    wb_y1 = img_y + int(card_h * (0.064 / 0.87))
    d.rectangle((wb_x0, wb_y0, wb_x1, wb_y1), outline=(239, 68, 68, 255), width=3)

    # 右卡：处理后（翠绿发光高亮）
    draw_pill(
        d, right_x + 54, py0 + 82,
        "处理后：纯白印刷空白卷",
        load_font(23, bold=True),
        bg=(5, 150, 105, 255),
        pad_x=20,
        pad_y=8,
    )
    d.rounded_rectangle(
        (right_x - 6, img_y - 6, right_x + card_w + 6, img_y + card_h + 6),
        radius=18,
        fill=(255, 255, 255, 255),
        outline=(16, 185, 129, 255),
        width=5,
    )
    canvas.alpha_composite(clean_resized, (right_x, img_y))

    # 中央圆形翠绿转化大箭头（稳居两卷中缝空白处，绝不遮挡任何试卷文字）
    mid_x = (left_x + card_w + right_x) // 2
    mid_y = img_y + card_h // 2
    ar = 34
    d.ellipse((mid_x - ar - 4, mid_y - ar - 4, mid_x + ar + 4, mid_y + ar + 4), fill=(15, 23, 42, 240))
    d.ellipse((mid_x - ar, mid_y - ar, mid_x + ar, mid_y + ar), fill=(16, 185, 129, 255), outline=(255, 255, 255, 255), width=4)
    # 矢量向右箭头
    d.line([(mid_x - 16, mid_y), (mid_x + 12, mid_y)], fill=(255, 255, 255), width=6)
    d.polygon([(mid_x + 5, mid_y - 13), (mid_x + 21, mid_y), (mid_x + 5, mid_y + 13)], fill=(255, 255, 255))

    # 右下 6 合 1 其余高频功能胶囊条（紧凑整齐排两行）
    tag_y1 = img_y + card_h + 44
    row1_tags = [
        ("去灰保红章", (220, 38, 38, 220)),
        ("A3 切 A4", (37, 99, 235, 225)),
        ("缩印省纸", (79, 70, 229, 225)),
        ("压进 10MB 红线", (5, 150, 105, 230)),
    ]
    f_tag = load_font(24, bold=True)
    # 居中排布第一行胶囊
    total_w1 = sum((d.textbbox((0, 0), t, font=f_tag)[2] - d.textbbox((0, 0), t, font=f_tag)[0] + 40) for t, _ in row1_tags) + 18 * (len(row1_tags) - 1)
    tx = (px0 + px1 - total_w1) // 2
    for t, col in row1_tags:
        rect = draw_pill(d, tx, tag_y1, t, f_tag, bg=col, pad_x=20, pad_y=10)
        tx = rect[2] + 18

    row2_tags = [
        ("PDF 转无缝长图", (30, 64, 175, 220)),
        ("防盗水印 + 页码", (51, 65, 85, 230)),
        ("解除打印复制锁 + 清元数据", (180, 83, 9, 225)),
    ]
    total_w2 = sum((d.textbbox((0, 0), t, font=f_tag)[2] - d.textbbox((0, 0), t, font=f_tag)[0] + 40) for t, _ in row2_tags) + 18 * (len(row2_tags) - 1)
    tx = (px0 + px1 - total_w2) // 2
    tag_y2 = tag_y1 + 66
    for t, col in row2_tags:
        rect = draw_pill(d, tx, tag_y2, t, f_tag, bg=col, pad_x=20, pad_y=10, outline=(148, 163, 184, 130), outline_w=1)
        tx = rect[2] + 18

    out_path = ASSETS / "cover_16x9.png"
    canvas.convert("RGB").save(str(out_path), "PNG", optimize=True)
    print(f"[OK] 1920x1080 B 站高点击封面已生成: {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
