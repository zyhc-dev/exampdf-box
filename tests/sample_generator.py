"""《卷小助 ExamPDF》高仿真脱敏演示与测试样张生成器。

提供 `generate_all_samples(out_dir)` 函数，自动生成 5 个覆盖全部核心功能的测试样张：
1. 01_期末数学模拟卷_带红蓝手写与灰底.pdf
2. 02_手机拍扫描证明_灰底带红章.png
3. 03_A3双栏期末真题卷.pdf
4. 04_待瘦身大图资料包.pdf
5. 05_受限打印与含元数据资料.pdf
"""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Dict

import pymupdf as fitz  # PyMuPDF
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# 标准页面尺寸（单位：pt）
A4_WIDTH_PT = 595.28
A4_HEIGHT_PT = 841.89
A3_LANDSCAPE_W_PT = 1190.0
A3_LANDSCAPE_H_PT = 842.0

DEFAULT_SAMPLES_DIR = Path(__file__).resolve().parent / "demo_samples"


def _find_font_path(candidates: list[str]) -> str | None:
    """查找系统可用的中文字体路径。"""
    for p in candidates:
        if Path(p).exists():
            return p
    return None


def _get_print_font_path() -> str:
    path = _find_font_path(
        [
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\simsun.ttc",
        ]
    )
    if not path:
        raise FileNotFoundError("未找到可用的中文字体（微软雅黑/黑体/宋体）")
    return path


def _get_bold_font_path() -> str:
    path = _find_font_path(
        [
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\msyh.ttc",
        ]
    )
    if not path:
        raise FileNotFoundError("未找到可用的粗体中文字体")
    return path


def _get_handwriting_font_path() -> str:
    path = _find_font_path(
        [
            r"C:\Windows\Fonts\simkai.ttf",
            r"C:\Windows\Fonts\STKAITI.TTF",
            r"C:\Windows\Fonts\STFANGSO.TTF",
            r"C:\Windows\Fonts\msyh.ttc",
        ]
    )
    if not path:
        raise FileNotFoundError("未找到可用的手写风格中文字体")
    return path


def _load_pil_font(font_path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(font_path, size=size)


def _create_shadowed_paper(
    width: int,
    height: int,
    warm_tint: bool = False,
    seed: int = 42,
) -> Image.Image:
    """生成带渐变光照阴影、边角暗角与微弱纸纹的仿真手机拍/扫描纸底。"""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = xx / max(width - 1, 1)
    ny = yy / max(height - 1, 1)

    # 模拟斜向台灯/手机遮挡光照渐变：左上稍亮，右下和底部偏灰暗
    diag_grad = 1.0 - 0.24 * (0.58 * nx + 0.42 * ny)
    # 模拟手机/手部在左下及右缘造成的柔和暗影
    shadow_blob = 0.08 * np.exp(-((nx - 0.82) ** 2 / 0.14 + (ny - 0.72) ** 2 / 0.18))
    top_edge_shade = 0.06 * np.exp(-(ny**2) / 0.012)
    vignette = 0.07 * ((nx - 0.5) ** 2 + (ny - 0.5) ** 2) * 2.4

    illum = np.clip(diag_grad - shadow_blob - top_edge_shade - vignette, 0.58, 1.0)

    # 微弱高频纸张纤维纹理
    noise_sigma = 1.4 if warm_tint else 2.6
    noise = rng.normal(0.0, noise_sigma, size=(height, width)).astype(np.float32)

    if warm_tint:
        # 手机在室内暖光下拍摄的偏灰黄底色（便于突出去灰底保红章）
        base_r, base_g, base_b = 224.0, 214.0, 194.0
    else:
        # 老扫描仪 / 阴天手机拍摄的冷灰纸底（整体亮度 ~165-215）
        base_r, base_g, base_b = 216.0, 218.0, 220.0

    r = np.clip(base_r * illum + noise, 0, 255).astype(np.uint8)
    g = np.clip(base_g * illum + noise, 0, 255).astype(np.uint8)
    b = np.clip(base_b * illum + noise, 0, 255).astype(np.uint8)
    arr = np.stack([r, g, b], axis=-1)
    return Image.fromarray(arr, mode="RGB")


def _draw_rotated_text(
    base: Image.Image,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    color: tuple[int, int, int],
    angle: float = 0.0,
) -> None:
    """在图像上绘制带轻微手写倾角的文字。"""
    bbox = font.getbbox(text)
    tw = max(bbox[2] - bbox[0] + 16, 20)
    th = max(bbox[3] - bbox[1] + 16, 20)
    layer = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((8 - bbox[0], 8 - bbox[1]), text, font=font, fill=(*color, 245))
    if abs(angle) > 0.1:
        layer = layer.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    base.paste(layer, pos, layer)


def _draw_red_check(draw: ImageDraw.ImageDraw, x: int, y: int, scale: float = 1.0) -> None:
    """绘制手写感红色对勾 ✓。"""
    red = (224, 24, 30)
    w = max(4, int(6 * scale))
    pts = [
        (x, y + int(18 * scale)),
        (x + int(14 * scale), y + int(34 * scale)),
        (x + int(46 * scale), y - int(6 * scale)),
    ]
    draw.line(pts, fill=red, width=w, joint="curve")


def _draw_red_cross(draw: ImageDraw.ImageDraw, x: int, y: int, scale: float = 1.0) -> None:
    """绘制手写感红色叉号 ✗。"""
    red = (224, 24, 30)
    w = max(4, int(6 * scale))
    s = int(28 * scale)
    draw.line([(x, y), (x + s, y + s)], fill=red, width=w)
    draw.line([(x + s, y + 2), (x + 2, y + s)], fill=red, width=w)


def _draw_blue_circle(draw: ImageDraw.ImageDraw, cx: int, cy: int, rx: int, ry: int) -> None:
    """绘制手写感蓝色圈选（模拟学生在选项上画圈）。"""
    blue = (22, 78, 215)
    pts = []
    for i in range(42):
        theta = i / 41.0 * 2.0 * math.pi + 0.15
        wobble = 1.0 + 0.06 * math.sin(theta * 3.0)
        px = cx + rx * wobble * math.cos(theta)
        py = cy + ry * wobble * math.sin(theta)
        pts.append((px, py))
    draw.line(pts, fill=blue, width=4)


def _draw_exam_page_1() -> Image.Image:
    """渲染高仿真数学试卷第 1 页（灰底 + 黑色印刷题干 + 蓝色手写答题 + 红色批改与86分）。"""
    w, h = 1240, 1754  # A4 @ 150 DPI
    img = _create_shadowed_paper(w, h, warm_tint=False, seed=101)
    draw = ImageDraw.Draw(img)

    f_title = _load_pil_font(_get_bold_font_path(), 34)
    f_sub = _load_pil_font(_get_print_font_path(), 20)
    f_sec = _load_pil_font(_get_bold_font_path(), 24)
    f_body = _load_pil_font(_get_print_font_path(), 21)
    f_small = _load_pil_font(_get_print_font_path(), 18)

    hw_path = _get_handwriting_font_path()
    f_hw_blue = _load_pil_font(hw_path, 25)
    f_hw_blue_sm = _load_pil_font(hw_path, 22)
    f_hw_red = _load_pil_font(hw_path, 26)
    f_score = _load_pil_font(hw_path, 66)

    black = (24, 24, 28)
    dark_gray = (55, 55, 62)
    blue = (22, 82, 218)
    red = (225, 26, 32)

    # 顶部考生姓名信息栏（非常适合演示框选涂白功能）
    draw.rectangle([76, 48, w - 76, 108], outline=black, width=2)
    draw.text(
        (96, 66),
        "姓名：__________    班级：高二(3)班    学号：20260318    考场：05",
        font=f_sub,
        fill=black,
    )
    # 姓名栏横线上用蓝笔手写填姓名
    _draw_rotated_text(img, (164, 59), "林小助", f_hw_blue, blue, angle=-1.5)

    # 试卷主标题
    title = "2026学年第二学期期末模拟考试 · 高中数学"
    tb = draw.textbbox((0, 0), title, font=f_title)
    draw.text(((w - (tb[2] - tb[0])) // 2, 134), title, font=f_title, fill=black)

    meta = "（考试时间：120 分钟    满分：100 分    适用年级：高二年级）"
    mb = draw.textbbox((0, 0), meta, font=f_small)
    draw.text(((w - (mb[2] - mb[0])) // 2, 184), meta, font=f_small, fill=dark_gray)
    draw.line([(76, 222), (w - 76, 222)], fill=black, width=3)
    draw.line([(76, 228), (w - 76, 228)], fill=black, width=1)

    # 右上角醒目红色批改分数 86分 + 双红杠
    _draw_rotated_text(img, (935, 118), "86分", f_score, red, angle=7.5)
    draw.line([(942, 198), (1125, 184)], fill=red, width=5)
    draw.line([(950, 209), (1118, 196)], fill=red, width=4)

    # 一、选择题
    y = 252
    draw.text((80, y), "一、单项选择题（本题共 4 小题，每小题 5 分，共 20 分）", font=f_sec, fill=black)
    y += 50

    questions = [
        (
            "1. 已知集合 A = { x | x^2 - 3x - 4 ≤ 0 }，B = { x | x > 1 }，则 A ∩ B = （      ）",
            "   A. (1, 4]          B. [-1, 4]          C. (1, +∞)          D. [-1, 1)",
            "A",
            True,
            (766, 120),
        ),
        (
            "2. 若复数 z 满足 z(1 + i) = 2i（i 为虚数单位），则复数 z 的共轭复数为（      ）",
            "   A. 1 + i           B. 1 - i            C. -1 + i           D. -1 - i",
            "B",
            True,
            (766, 254),
        ),
        (
            "3. 已知函数 f(x) = ln x + 2x - 6，则 f(x) 的零点所在区间为（      ）",
            "   A. (1, 2)          B. (2, 3)           C. (3, 4)           D. (4, 5)",
            "C",
            False,
            (668, 398),
        ),
        (
            "4. 已知等差数列 {a_n} 的前 n 项和为 S_n，若 a_2 + a_8 = 12，则 S_9 = （      ）",
            "   A. 36              B. 48               C. 54               D. 72",
            "C",
            True,
            (796, 398),
        ),
    ]

    for q_text, opts, ans, is_right, (ans_x, circle_x) in questions:
        draw.text((86, y), q_text, font=f_body, fill=black)
        # 蓝色手写精准填入括号内
        _draw_rotated_text(img, (ans_x, y - 5), ans, f_hw_blue, blue, angle=-2.0)
        # 红色批改对勾或叉号
        if is_right:
            _draw_red_check(draw, 972, y - 4, scale=1.05)
        else:
            _draw_red_cross(draw, 976, y + 2, scale=0.95)
            _draw_rotated_text(img, (1020, y - 2), "应选B!", f_hw_red, red, angle=-3.0)

        y += 42
        draw.text((86, y), opts, font=f_body, fill=black)
        # 蓝色手写标注：在所选选项下方画波浪/下划线并在旁标注蓝勾（不遮盖印刷黑字，擦除后选项100%锐利）
        draw.line([(circle_x - 14, y + 32), (circle_x + 48, y + 30)], fill=blue, width=4)
        draw.line([(circle_x - 10, y + 39), (circle_x + 44, y + 37)], fill=blue, width=3)
        y += 66

    # 第 3 题右侧空白处加蓝色手写草稿演算
    _draw_rotated_text(img, (758, 558), "草稿: f(2)=ln2-2<0", f_hw_blue_sm, blue, angle=-1.8)
    _draw_rotated_text(img, (768, 586), "f(3)=ln3>0", f_hw_blue_sm, blue, angle=-1.2)

    # 二、填空题
    y += 18
    draw.text((80, y), "二、填空题（本题共 2 小题，每小题 5 分，共 10 分）", font=f_sec, fill=black)
    y += 52

    draw.text((86, y), "5. 已知向量 a = (2, -1)，b = (m, 4)，若 a ⊥ b，则实数 m = ____________ 。", font=f_body, fill=black)
    _draw_rotated_text(img, (704, y - 7), "2", f_hw_blue, blue, angle=-3.0)
    _draw_rotated_text(img, (165, y + 32), "2m - 4 = 0 => m = 2", f_hw_blue_sm, blue, angle=-1.0)
    _draw_red_check(draw, 980, y - 6, scale=1.0)
    y += 90

    draw.text((86, y), "6. 函数 y = x^2 - 4x + 5 在区间 [0, 3] 上的最大值为 ____________ 。", font=f_body, fill=black)
    _draw_rotated_text(img, (612, y - 7), "5", f_hw_blue, blue, angle=2.0)
    _draw_red_check(draw, 980, y - 6, scale=1.0)
    y += 88

    # 三、解答题（带几何示意图 + 大段蓝笔解答 + 红笔批注）
    draw.text((80, y), "三、解答题（本题共 1 小题，共 14 分，请写出必要演算步骤）", font=f_sec, fill=black)
    y += 50
    draw.text(
        (86, y),
        "7. 如图，在 △ABC 中，角 A, B, C 的对边分别为 a, b, c，已知 b = 4，c = 6，",
        font=f_body,
        fill=black,
    )
    y += 34
    draw.text(
        (114, y),
        "cos A = 1/4。（1）求边 a 的长；（2）求 △ABC 的面积 S。",
        font=f_body,
        fill=black,
    )
    y += 44

    # 印刷体黑色几何三角形示意图（右侧）
    tri_a = (955, y + 18)
    tri_b = (875, y + 188)
    tri_c = (1115, y + 188)
    draw.polygon([tri_a, tri_b, tri_c], outline=black, width=3)
    draw.text((tri_a[0] - 8, tri_a[1] - 28), "A", font=f_body, fill=black)
    draw.text((tri_b[0] - 22, tri_b[1] + 4), "B", font=f_body, fill=black)
    draw.text((tri_c[0] + 8, tri_c[1] + 4), "C", font=f_body, fill=black)
    draw.text((892, y + 92), "c=6", font=f_small, fill=black)
    draw.text((1045, y + 92), "b=4", font=f_small, fill=black)
    # 蓝色手写辅助高线
    for sy in range(y + 24, y + 186, 14):
        draw.line([(955, sy), (955, min(sy + 8, y + 186))], fill=blue, width=3)
    _draw_rotated_text(img, (962, y + 158), "H", f_hw_blue_sm, blue, angle=-2.0)

    # 左侧蓝色手写解题步骤（使用标准可渲染数学字符，杜绝缺字方框）
    sol_lines = [
        "解：(1) 由余弦定理得：",
        "    a^2 = b^2 + c^2 - 2bc·cosA",
        "        = 16 + 36 - 2×4×6×(1/4)",
        "        = 52 - 12 = 40",
        "    故 a = 2√10 。",
        "(2) 因为 A ∈ (0, π)，cosA = 1/4，",
        "    所以 sinA = √(1 - 1/16) = √15 / 4",
        "    S = (1/2) b c sinA = 3√15 。",
    ]
    sy = y + 8
    for idx, line in enumerate(sol_lines):
        _draw_rotated_text(img, (108, sy), line, f_hw_blue, blue, angle=-1.0 + (idx % 3) * 0.4)
        sy += 42

    # 红色大对勾与得分批注（避开右侧三角形）
    _draw_red_check(draw, 668, y + 70, scale=1.45)
    _draw_rotated_text(img, (646, y + 145), "+14 分 规范!", f_hw_red, red, angle=-4.5)
    # 红线划重点
    draw.line([(160, y + 54), (490, y + 51)], fill=red, width=3)

    # 页脚
    footer = "— 第 1 页（共 2 页）—"
    fb = draw.textbbox((0, 0), footer, font=f_small)
    draw.text(((w - (fb[2] - fb[0])) // 2, h - 66), footer, font=f_small, fill=dark_gray)
    return img


def _draw_exam_page_2() -> Image.Image:
    """渲染高仿真数学试卷第 2 页（导数综合大题 + 蓝笔手写 + 红色圈改批注 + 灰底）。"""
    w, h = 1240, 1754
    img = _create_shadowed_paper(w, h, warm_tint=False, seed=202)
    draw = ImageDraw.Draw(img)

    f_sec = _load_pil_font(_get_bold_font_path(), 24)
    f_body = _load_pil_font(_get_print_font_path(), 21)
    f_small = _load_pil_font(_get_print_font_path(), 18)

    hw_path = _get_handwriting_font_path()
    f_hw_blue = _load_pil_font(hw_path, 25)
    f_hw_red = _load_pil_font(hw_path, 26)

    black = (24, 24, 28)
    dark_gray = (55, 55, 62)
    blue = (20, 78, 214)
    red = (224, 25, 30)

    # 页眉提示
    draw.text((80, 60), "高二数学期末模拟卷（续）", font=f_small, fill=dark_gray)
    draw.line([(80, 92), (w - 80, 92)], fill=black, width=2)

    y = 124
    draw.text((80, y), "8.（本小题满分 16 分）已知函数 f(x) = x^3 - 3x^2 + 2。", font=f_sec, fill=black)
    y += 46
    draw.text((112, y), "（1）求曲线 y = f(x) 在点 (1, f(1)) 处的切线方程；", font=f_body, fill=black)
    y += 38
    draw.text((112, y), "（2）求函数 f(x) 在区间 [-1, 3] 上的单调区间与极值。", font=f_body, fill=black)
    y += 58

    # 蓝色手写解题过程
    sol_1 = [
        "解：(1) f'(x) = 3x^2 - 6x",
        "    当 x = 1 时，f(1) = 1 - 3 + 2 = 0，",
        "    切线斜率 k = f'(1) = 3 - 6 = -3。",
        "    故切线方程为：y - 0 = -3(x - 1)，",
        "    即 3x + y - 3 = 0。",
        "",
        "(2) 令 f'(x) = 3x(x - 2) = 0，得 x = 0 或 x = 2。",
        "    列表分析单调性如下：",
        "    在 (-1, 0) 上 f'(x) > 0，f(x) 单调递增；",
        "    在 (0, 2) 上 f'(x) < 0，f(x) 单调递减；",
        "    在 (2, 3) 上 f'(x) > 0，f(x) 单调递增。",
        "    极大值 f(0) = 2，极小值 f(2) = -2。",
    ]
    sy = y
    for i, line in enumerate(sol_1):
        if line:
            _draw_rotated_text(img, (118, sy), line, f_hw_blue, blue, angle=-0.8 + (i % 2) * 0.5)
        sy += 48

    # 红色批改：第(1)问对勾，第(2)问红圈提醒端点值 + 得分
    _draw_red_check(draw, 845, y + 60, scale=1.35)
    _draw_rotated_text(img, (910, y + 62), "+6分", f_hw_red, red, angle=-4.0)

    # 红圈与红评语
    draw.ellipse([160, y + 518, 610, y + 572], outline=red, width=4)
    _draw_rotated_text(img, (645, y + 516), "结论正确！写清闭区间端点更好", f_hw_red, red, angle=-2.5)
    _draw_red_check(draw, 860, y + 390, scale=1.3)
    _draw_rotated_text(img, (928, y + 398), "+9分", f_hw_red, red, angle=-3.5)

    # 第 9 题（压轴数列题）
    y2 = y + 650
    draw.line([(80, y2 - 20), (w - 80, y2 - 20)], fill=(120, 120, 125), width=1)
    draw.text(
        (80, y2 + 4),
        "9.（本小题满分 16 分）已知数列 {a_n} 满足 a_1 = 1，a_(n+1) = 2a_n + 1（n ∈ N*）。",
        font=f_sec,
        fill=black,
    )
    y2 += 50
    draw.text((112, y2), "（1）证明：数列 {a_n + 1} 是等比数列；", font=f_body, fill=black)
    y2 += 38
    draw.text((112, y2), "（2）求数列 {a_n} 的通项公式及前 n 项和 S_n。", font=f_body, fill=black)
    y2 += 58

    sol_2 = [
        "证明：(1) 由 a_(n+1) = 2a_n + 1，两边同时加 1 得：",
        "      a_(n+1) + 1 = 2(a_n + 1)，又 a_1 + 1 = 2 ≠ 0，",
        "      故 {a_n + 1} 是以 2 为首项，2 为公比的等比数列。",
        "解：(2) a_n + 1 = 2^n  =>  a_n = 2^n - 1。",
        "    S_n = (2^1 + 2^2 + ... + 2^n) - n = 2^(n+1) - 2 - n。",
    ]
    sy2 = y2
    for i, line in enumerate(sol_2):
        _draw_rotated_text(img, (118, sy2), line, f_hw_blue, blue, angle=-0.9 + (i % 3) * 0.4)
        sy2 += 48

    _draw_red_check(draw, 910, y2 + 78, scale=1.4)
    _draw_rotated_text(img, (978, y2 + 86), "+15分", f_hw_red, red, angle=-5.0)
    # 红色波浪下划线
    wave_pts = [(195 + k * 14, y2 + 236 + (4 if k % 2 == 0 else -4)) for k in range(36)]
    draw.line(wave_pts, fill=red, width=4)

    footer = "— 第 2 页（共 2 页）—"
    fb = draw.textbbox((0, 0), footer, font=f_small)
    draw.text(((w - (fb[2] - fb[0])) // 2, h - 66), footer, font=f_small, fill=dark_gray)
    return img


def generate_sample_01_exam_pdf(out_path: Path) -> Path:
    """生成样张 01：带红蓝手写与灰底阴影的 2 页期末数学模拟卷 PDF。"""
    pages = [_draw_exam_page_1(), _draw_exam_page_2()]
    doc = fitz.open()
    try:
        for img in pages:
            page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=88, subsampling=0)
            page.insert_image(page.rect, stream=buf.getvalue())
        doc.subset_fonts()
        doc.save(str(out_path), garbage=3, deflate=True)
    finally:
        doc.close()
    return out_path


def _draw_red_official_seal(
    base: Image.Image,
    center: tuple[int, int],
    radius: int = 105,
    top_text: str = "星辰理工大学教务处",
    bottom_text: str = "教学证明专用章",
) -> None:
    """在图像上叠加高饱和圆形红色公章（外环 + 五角星 + 环绕文字）。"""
    size = radius * 2 + 40
    seal = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(seal)
    cx = cy = size // 2
    red_ink = (218, 22, 26, 232)

    # 外圈与内细圈
    d.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=red_ink, width=7)
    d.ellipse(
        [cx - radius + 11, cy - radius + 11, cx + radius - 11, cy + radius - 11],
        outline=red_ink,
        width=2,
    )

    # 中心实心五角星
    star_r_out = int(radius * 0.34)
    star_r_in = int(star_r_out * 0.39)
    star_pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        r = star_r_out if i % 2 == 0 else star_r_in
        star_pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    d.polygon(star_pts, fill=red_ink)

    # 顶部环绕文字
    f_seal = _load_pil_font(_get_bold_font_path(), max(18, int(radius * 0.21)))
    f_bottom = _load_pil_font(_get_bold_font_path(), max(15, int(radius * 0.165)))

    text_r = radius - 26
    n = len(top_text)
    start_deg = -148.0
    end_deg = 148.0 - 180.0  # 顶部圆弧 -148° 到 +148° 换算
    # 使用标准数学极角：-150°（左下偏上）顺时针经 -90°（正上）到 -30°（右下偏上）
    angles = np.linspace(-198.0, 18.0, n)
    for ch, deg in zip(top_text, angles):
        rad = math.radians(deg)
        tx = cx + text_r * math.cos(rad)
        ty = cy + text_r * math.sin(rad)
        ch_img = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
        cd = ImageDraw.Draw(ch_img)
        bb = f_seal.getbbox(ch)
        cw = bb[2] - bb[0]
        ch_h = bb[3] - bb[1]
        cd.text(((48 - cw) // 2 - bb[0], (48 - ch_h) // 2 - bb[1]), ch, font=f_seal, fill=red_ink)
        rot_deg = -(deg + 90.0)
        ch_rot = ch_img.rotate(rot_deg, resample=Image.Resampling.BICUBIC, expand=True)
        seal.alpha_composite(ch_rot, (int(tx - ch_rot.width / 2), int(ty - ch_rot.height / 2)))

    # 底部横排印章副标题
    bb = d.textbbox((0, 0), bottom_text, font=f_bottom)
    bw = bb[2] - bb[0]
    d.text((cx - bw // 2, cy + int(radius * 0.46)), bottom_text, font=f_bottom, fill=red_ink)

    # 轻微印泥纹理（保持高饱和红色像素清晰完整）
    rng = np.random.default_rng(77)
    arr = np.array(seal)
    alpha = arr[:, :, 3]
    mask = alpha > 0
    speckle = rng.uniform(0.86, 1.0, size=alpha.shape)
    arr[:, :, 3] = np.where(mask, (alpha * speckle).astype(np.uint8), 0)
    seal = Image.fromarray(arr, mode="RGBA")

    # 叠加到原图（正片叠底感）
    base_rgba = base.convert("RGBA")
    px = center[0] - size // 2
    py = center[1] - size // 2
    base_rgba.alpha_composite(seal, (px, py))
    base.paste(base_rgba.convert("RGB"))


def generate_sample_02_seal_png(out_path: Path) -> Path:
    """生成样张 02：手机拍灰黄阴影证明文件 + 醒目圆形红色公章 PNG。"""
    w, h = 1240, 1754
    img = _create_shadowed_paper(w, h, warm_tint=True, seed=303)
    draw = ImageDraw.Draw(img)

    f_header = _load_pil_font(_get_bold_font_path(), 44)
    f_sub = _load_pil_font(_get_print_font_path(), 22)
    f_body = _load_pil_font(_get_print_font_path(), 28)
    f_table = _load_pil_font(_get_print_font_path(), 24)
    f_sign = _load_pil_font(_get_bold_font_path(), 28)

    black = (26, 26, 30)
    gray = (70, 70, 76)

    # 顶部红线/黑线公文页眉
    draw.text((110, 96), "星辰理工大学教务处文件（脱敏演示样张）", font=f_sub, fill=gray)
    draw.line([(110, 136), (w - 110, 136)], fill=black, width=3)

    # 大标题
    title = "在  读  证  明"
    tb = draw.textbbox((0, 0), title, font=f_header)
    draw.text(((w - (tb[2] - tb[0])) // 2, 220), title, font=f_header, fill=black)

    # 编号
    draw.text((110, 315), "证明编号：XCLG-2026-0615088", font=f_sub, fill=gray)

    # 正文
    paragraphs = [
        "    兹证明 张明远 同学（性别：男，学号：2026040912，",
        "证件号码：3101012005****1234）系我校信息工程学院计算机",
        "科学与技术专业 2024 级全日制普通本科在读学生，学制四年，",
        "目前在校正常修读课程，表现良好。",
        "",
        "    该证明仅用于奖学金申报、学术交流及软件离线去灰底",
        "保红章功能效果演示，无任何法律效力。",
        "",
        "    特此证明。",
    ]
    y = 395
    for line in paragraphs:
        if line:
            draw.text((110, y), line, font=f_body, fill=black)
        y += 56

    # 规范信息表格
    ty = 955
    draw.rectangle([110, ty, w - 110, ty + 220], outline=black, width=2)
    draw.line([(110, ty + 73), (w - 110, ty + 73)], fill=black, width=2)
    draw.line([(110, ty + 146), (w - 110, ty + 146)], fill=black, width=2)
    draw.line([(360, ty), (360, ty + 220)], fill=black, width=2)
    draw.line([(650, ty), (650, ty + 220)], fill=black, width=2)
    draw.line([(870, ty), (870, ty + 220)], fill=black, width=2)

    rows = [
        ("学生姓名", "张明远", "当前年级", "2024 级"),
        ("所在学院", "信息工程学院", "培养层次", "全日制本科"),
        ("预计毕业", "2028 年 06 月", "学籍状态", "在籍在读"),
    ]
    for i, (k1, v1, k2, v2) in enumerate(rows):
        ry = ty + i * 73 + 22
        draw.text((145, ry), k1, font=f_table, fill=black)
        draw.text((395, ry), v1, font=f_table, fill=black)
        draw.text((680, ry), k2, font=f_table, fill=black)
        draw.text((905, ry), v2, font=f_table, fill=black)

    # 落款
    draw.text((710, 1340), "星辰理工大学教务处", font=f_sign, fill=black)
    draw.text((765, 1396), "2026 年 06 月 15 日", font=f_body, fill=black)

    # 醒目圆形红色公章盖在落款上方
    _draw_red_official_seal(img, center=(885, 1365), radius=108)

    # 底部注释
    draw.line([(110, h - 120), (w - 110, h - 120)], fill=gray, width=1)
    draw.text(
        (110, h - 98),
        "提示：使用《卷小助 ExamPDF》“去灰底保红章”模式，一键去除灰黄阴影并保留鲜红公章。",
        font=f_sub,
        fill=gray,
    )

    img.save(str(out_path), format="PNG", optimize=True)
    return out_path


def _draw_a3_column(
    page: fitz.Page,
    x_offset: float,
    col_w: float,
    col_h: float,
    logical_page_no: int,
    font_name: str,
) -> None:
    """在 A3 横向页面的左栏或右栏绘制一页完整标准真题内容。"""
    margin_x = 46.0
    x0 = x_offset + margin_x
    x1 = x_offset + col_w - margin_x

    # 外栏淡框
    page.draw_rect(fitz.Rect(x0 - 8, 42, x1 + 8, col_h - 46), color=(0.82, 0.84, 0.88), width=0.6)

    if logical_page_no == 1:
        page.insert_text(
            (x0 + 48, 86),
            "2026年全国统一期末真题模拟卷（A3双栏版）",
            fontname=font_name,
            fontsize=17,
            color=(0.08, 0.1, 0.14),
        )
        page.insert_text(
            (x0 + 96, 112),
            "物理 · 满分 100 分 · 考试用时 90 分钟",
            fontname=font_name,
            fontsize=11,
            color=(0.35, 0.38, 0.44),
        )
        page.draw_line((x0, 126), (x1, 126), color=(0.15, 0.15, 0.18), width=1.4)
        y = 156
        blocks = [
            "一、单项选择题（每小题 4 分，共 32 分）",
            "1. 关于质点与参考系，下列说法正确的是（      ）",
            "   A. 研究地球公转时，可将地球视为质点",
            "   B. 体积很小的物体一定可以看作质点",
            "   C. 只有静止的物体才能选作参考系",
            "   D. 位移与路程在任何运动中大小都相等",
            "",
            "2. 一物体由静止开始做匀加速直线运动，第 1s 内位移为 2m，",
            "   则该物体在前 3s 内的总位移为（      ）",
            "   A. 6m      B. 12m      C. 18m      D. 24m",
            "",
            "3. 两个共点力大小分别为 6N 和 8N，其合力大小不可能为（      ）",
            "   A. 2N      B. 10N      C. 14N      D. 16N",
            "",
            "4. 下列物理量中，全部属于矢量的一组是（      ）",
            "   A. 速度、加速度、力        B. 时间、路程、质量",
            "   C. 功、功率、动能          D. 速率、温度、密度",
        ]
    elif logical_page_no == 2:
        page.insert_text((x0, 76), "物理模拟真题卷 · 第 2 栏", fontname=font_name, fontsize=12, color=(0.35, 0.38, 0.44))
        page.draw_line((x0, 90), (x1, 90), color=(0.25, 0.25, 0.3), width=0.8)
        y = 124
        blocks = [
            "二、多项选择题（每小题 5 分，共 15 分）",
            "5. 关于牛顿运动定律，以下判断正确的是（      ）",
            "   A. 惯性大小仅由物体的质量决定",
            "   B. 作用力与反作用力总是同时产生、同时消失",
            "   C. 物体加速度方向与合外力方向始终一致",
            "   D. 速度越大的物体所受合外力一定越大",
            "",
            "6. 一小球从足够高的塔顶自由下落（g = 10 m/s²），则（      ）",
            "   A. 第 2s 末的速度为 20 m/s",
            "   B. 第 2s 内的位移为 15 m",
            "   C. 前 3s 内的平均速度为 15 m/s",
            "   D. 相邻相等时间间隔内的位移差保持不变",
            "",
            "三、实验探究题（共 13 分）",
            "7. 在“探究小车速度随时间变化的规律”实验中，打点计时器",
            "   使用频率为 50Hz 的交流电源，纸带上相邻计数点间还有",
            "   4 个点未画出，则相邻计数点的时间间隔 T = _______ s。",
        ]
    elif logical_page_no == 3:
        page.insert_text((x0, 76), "物理模拟真题卷 · 第 3 栏", fontname=font_name, fontsize=12, color=(0.35, 0.38, 0.44))
        page.draw_line((x0, 90), (x1, 90), color=(0.25, 0.25, 0.3), width=0.8)
        y = 124
        blocks = [
            "四、计算解答题（共 40 分，请写出必要公式与推导过程）",
            "8.（12 分）质量 m = 2 kg 的物块置于粗糙水平面上，在",
            "   水平拉力 F = 12 N 作用下由静止开始运动。已知物块与",
            "   水平面间动摩擦因数 μ = 0.2，取 g = 10 m/s²。",
            "   （1）求物块运动的加速度大小 a；",
            "   （2）求经过 t = 4 s 时物块的速度 v 与位移 x。",
            "",
            "   [ 作答留白区 ]",
            "",
            "",
            "",
            "9.（14 分）一颗人造卫星在距地面高度为 h 的圆轨道上",
            "   绕地球做匀速圆周运动。已知地球半径为 R，地面重力",
            "   加速度为 g，忽略地球自转影响，求：",
            "   （1）卫星运行的线速度大小；",
            "   （2）卫星绕地球运行一周的周期 T。",
        ]
    else:
        page.insert_text((x0, 76), "物理模拟真题卷 · 第 4 栏", fontname=font_name, fontsize=12, color=(0.35, 0.38, 0.44))
        page.draw_line((x0, 90), (x1, 90), color=(0.25, 0.25, 0.3), width=0.8)
        y = 124
        blocks = [
            "10.（14 分）如图所示，光滑圆弧轨道与足够长的粗糙水平",
            "   轨道平滑连接。质量 m = 1 kg 的滑块从高 H = 1.8 m 处",
            "   由静止滑下，在水平轨道上滑行 s = 6 m 后停下。",
            "   取 g = 10 m/s²，求：",
            "   （1）滑块滑至圆弧底端时的速度大小；",
            "   （2）滑块与水平轨道之间的动摩擦因数 μ；",
            "   （3）若在圆弧底端给滑块施加反向水平推力使其恰好返回",
            "        原释放高度，推力至少需做多少功？",
            "",
            "   [ 作答留白区 ]",
            "",
            "",
            "   本卷结束，请仔细检查答题卡填涂情况。",
        ]

    for line in blocks:
        if line:
            is_heading = line.startswith(("一、", "二、", "三、", "四、"))
            page.insert_text(
                (x0 + 4, y),
                line,
                fontname=font_name,
                fontsize=12.5 if is_heading else 11.2,
                color=(0.08, 0.1, 0.15) if is_heading else (0.14, 0.16, 0.2),
            )
        y += 32

    # 每栏底部清晰页码
    footer = f"— 第 {logical_page_no} 页（共 4 页）—"
    page.insert_text(
        (x_offset + col_w / 2 - 58, col_h - 24),
        footer,
        fontname=font_name,
        fontsize=10.5,
        color=(0.35, 0.38, 0.42),
    )


def generate_sample_03_a3_pdf(out_path: Path) -> Path:
    """生成样张 03：2 页横向 A3（1190x842 pt）双栏真题卷（含中间装订线）。"""
    font_path = _get_print_font_path()
    doc = fitz.open()
    try:
        mid_x = A3_LANDSCAPE_W_PT / 2.0
        for sheet_idx in range(2):
            page = doc.new_page(width=A3_LANDSCAPE_W_PT, height=A3_LANDSCAPE_H_PT)
            page.insert_font(fontname="zh", fontfile=font_path)

            # 中间淡灰装订虚线
            page.draw_line(
                (mid_x, 28),
                (mid_x, A3_LANDSCAPE_H_PT - 28),
                color=(0.68, 0.7, 0.74),
                width=1.2,
                dashes="[6 4]",
            )
            # 装订线竖向文字提示
            for idx, ch in enumerate("装订线内不要答题"):
                page.insert_text(
                    (mid_x - 5.5, 280 + idx * 36),
                    ch,
                    fontname="zh",
                    fontsize=10.5,
                    color=(0.58, 0.6, 0.65),
                )

            left_no = sheet_idx * 2 + 1
            right_no = sheet_idx * 2 + 2
            _draw_a3_column(page, 0.0, mid_x, A3_LANDSCAPE_H_PT, left_no, "zh")
            _draw_a3_column(page, mid_x, mid_x, A3_LANDSCAPE_H_PT, right_no, "zh")

        doc.subset_fonts()
        doc.save(str(out_path), garbage=3, deflate=True)
    finally:
        doc.close()
    return out_path


def _make_highres_illustration(width: int, height: int, theme: int) -> bytes:
    """生成高分辨率彩色图文配图（JPEG 96 质量，单张约 1.1~1.5MB，便于演示极限压缩瘦身）。"""
    rng = np.random.default_rng(1000 + theme)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = xx / width
    ny = yy / height

    # 丰富高频纹理与色彩渐变，控制单页约 1.2~1.5MB（3 页总计 ~4.0MB，便于演示极限压缩瘦身）
    wave1 = np.sin(nx * 18.0 + theme) * np.cos(ny * 14.0 - theme * 0.7)
    wave2 = np.sin((nx * nx + ny * ny) * 32.0 + theme * 1.3)
    fine_grain = rng.normal(0.0, 12.0, size=(height, width)).astype(np.float32)

    if theme == 0:
        r = 60 + 135 * nx + 35 * wave1 + fine_grain
        g = 95 + 110 * (1.0 - ny) + 30 * wave2 + fine_grain
        b = 175 + 65 * np.sin(nx * 6.0) + fine_grain
    elif theme == 1:
        r = 165 + 70 * (1.0 - nx) + 32 * wave2 + fine_grain
        g = 115 + 95 * ny + 30 * wave1 + fine_grain
        b = 85 + 120 * nx + fine_grain
    else:
        r = 85 + 115 * ny + 30 * wave1 + fine_grain
        g = 155 + 75 * (1.0 - nx) + 28 * wave2 + fine_grain
        b = 135 + 85 * np.cos(ny * 5.0) + fine_grain

    arr = np.stack(
        [
            np.clip(r, 0, 255).astype(np.uint8),
            np.clip(g, 0, 255).astype(np.uint8),
            np.clip(b, 0, 255).astype(np.uint8),
        ],
        axis=-1,
    )
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)

    # 叠加清晰白色信息卡片与几何折线图表，视觉美观
    draw.rounded_rectangle([120, 120, width - 120, height - 120], radius=36, outline=(255, 255, 255), width=8)
    for gx in range(240, width - 200, 180):
        draw.line([(gx, 220), (gx, height - 220)], fill=(235, 240, 250), width=2)
    for gy in range(240, height - 200, 160):
        draw.line([(200, gy), (width - 200, gy)], fill=(235, 240, 250), width=2)

    pts = []
    for i in range(14):
        px = 240 + i * int((width - 480) / 13)
        py = int(height * 0.55 + math.sin(i * 0.65 + theme) * height * 0.22)
        pts.append((px, py))
    draw.line(pts, fill=(255, 250, 210), width=12)
    for px, py in pts:
        draw.ellipse([px - 14, py - 14, px + 14, py + 14], fill=(255, 255, 255), outline=(30, 64, 175), width=5)

    f_big = _load_pil_font(_get_bold_font_path(), 72)
    labels = [
        "高清复习图鉴 · 章节一（线性代数与矩阵可视化）",
        "高清复习图鉴 · 章节二（概率分布与统计模型）",
        "高清复习图鉴 · 章节三（神经网络梯度优化示意）",
    ]
    draw.text((180, 160), labels[theme % len(labels)], font=f_big, fill=(255, 255, 255))

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, subsampling=0)
    return buf.getvalue()


def generate_sample_04_large_pdf(out_path: Path) -> Path:
    """生成样张 04：3 页内嵌高分辨率彩色配图 PDF（初始体积约 3.5~4.8 MB）。"""
    font_path = _get_print_font_path()
    doc = fitz.open()
    try:
        titles = [
            "第 1 页：高等数学与矩阵变换高清图谱（原始大图未压缩）",
            "第 2 页：概率统计与回归拟合高清图谱（原始大图未压缩）",
            "第 3 页：算法复杂度与梯度曲面高清图谱（原始大图未压缩）",
        ]
        for idx in range(3):
            page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
            page.insert_font(fontname="zh", fontfile=font_path)
            page.insert_text((44, 58), "《卷小助 ExamPDF》极限压缩演示资料包", fontname="zh", fontsize=18, color=(0.12, 0.22, 0.45))
            page.insert_text((44, 86), titles[idx], fontname="zh", fontsize=12, color=(0.3, 0.34, 0.4))
            page.draw_line((44, 98), (A4_WIDTH_PT - 44, 98), color=(0.75, 0.78, 0.85), width=1.0)

            img_bytes = _make_highres_illustration(2000, 1400, theme=idx)
            page.insert_image(fitz.Rect(44, 120, A4_WIDTH_PT - 44, 520), stream=img_bytes)

            page.insert_text(
                (44, 560),
                "说明：本页内嵌 2000×1400 高分辨率大图，模拟手机拍照/导出 PPT 导致的超大体积 PDF。",
                fontname="zh",
                fontsize=11,
                color=(0.2, 0.22, 0.26),
            )
            page.insert_text(
                (44, 588),
                "适用场景：教资/考研报名附件限制 ≤5MB、标书上传限 ≤10MB、作业提交限 ≤20MB。",
                fontname="zh",
                fontsize=11,
                color=(0.2, 0.22, 0.26),
            )

        doc.subset_fonts()
        doc.save(str(out_path), garbage=3, deflate=True)
    finally:
        doc.close()
    return out_path


def generate_sample_05_restricted_pdf(out_path: Path) -> Path:
    """生成样张 05：无打开密码、但含禁止打印/复制权限锁与敏感元数据的 PDF。"""
    font_path = _get_print_font_path()
    doc = fitz.open()
    try:
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        page.insert_font(fontname="zh", fontfile=font_path)
        page.insert_text((56, 84), "内部复习资料（禁止打印与复制权限锁演示样本）", fontname="zh", fontsize=18, color=(0.1, 0.14, 0.25))
        page.draw_line((56, 102), (A4_WIDTH_PT - 56, 102), color=(0.2, 0.35, 0.7), width=1.5)

        lines = [
            "1. 本文件未设置打开密码（可直接浏览），但附加了 PDF 权限加密锁：",
            "   - 禁止打印（PDF_PERM_PRINT 关闭）",
            "   - 禁止复制文字内容（PDF_PERM_COPY 关闭）",
            "   - 禁止编辑批注（PDF_PERM_MODIFY / ANNOTATE 关闭）",
            "",
            "2. 本文件同时包含模拟隐私元数据（Author / Creator / Producer / Keywords），",
            "   可用于演示《卷小助 ExamPDF》一键解除权限限制并清空敏感元数据。",
            "",
            "3. 合规声明：本工具仅用于合法解除个人持有文档的打印/复制限制或使用已知",
            "   密码解密，严禁用于非法用途。",
        ]
        y = 148
        for line in lines:
            if line:
                page.insert_text((56, y), line, fontname="zh", fontsize=12, color=(0.16, 0.18, 0.22))
            y += 30

        doc.set_metadata(
            {
                "title": "2026内部复习讲义（受限打印版）",
                "author": "张某某（内部教研组-隐私信息）",
                "subject": "禁止打印与复制测试样本",
                "keywords": "内部机密,受限打印,隐私元数据",
                "creator": "Confidential Exam Editor Pro 9.0",
                "producer": "Internal PDF Engine Enterprise",
            }
        )
        doc.subset_fonts()
        doc.save(
            str(out_path),
            garbage=3,
            deflate=True,
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw="exampdf_owner_2026",
            user_pw="",
            permissions=0,
        )
    finally:
        doc.close()
    return out_path


def create_password_protected_pdf(out_path: str | Path, password: str = "1234") -> Path:
    """在指定路径创建带打开密码的加密测试 PDF（供单元测试临时目录使用）。"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    font_path = _get_print_font_path()
    doc = fitz.open()
    try:
        page = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
        page.insert_font(fontname="zh", fontfile=font_path)
        page.insert_text((60, 100), "已知密码解密单元测试样张（密码：1234）", fontname="zh", fontsize=16)
        doc.set_metadata({"author": "SecretAuthor", "title": "EncryptedDoc"})
        doc.subset_fonts()
        doc.save(
            str(out_path),
            garbage=3,
            deflate=True,
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw="owner_secret",
            user_pw=password,
            permissions=0,
        )
    finally:
        doc.close()
    return out_path


def generate_all_samples(out_dir: str | Path | None = None) -> Dict[str, Path]:
    """生成全部 5 个演示与测试样张并返回映射字典。"""
    target_dir = Path(out_dir) if out_dir is not None else DEFAULT_SAMPLES_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    outputs: Dict[str, Path] = {
        "exam_pdf": generate_sample_01_exam_pdf(target_dir / "01_期末数学模拟卷_带红蓝手写与灰底.pdf"),
        "seal_png": generate_sample_02_seal_png(target_dir / "02_手机拍扫描证明_灰底带红章.png"),
        "a3_pdf": generate_sample_03_a3_pdf(target_dir / "03_A3双栏期末真题卷.pdf"),
        "large_pdf": generate_sample_04_large_pdf(target_dir / "04_待瘦身大图资料包.pdf"),
        "restricted_pdf": generate_sample_05_restricted_pdf(target_dir / "05_受限打印与含元数据资料.pdf"),
    }
    return outputs


if __name__ == "__main__":
    results = generate_all_samples()
    for key, path in results.items():
        size_kb = path.stat().st_size / 1024.0
        print(f"[{key}] {path.name} -> {size_kb:.1f} KB")
