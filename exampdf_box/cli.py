"""卷小助 ExamPDF — 完整命令行入口 (CLI)。

支持子命令：
  clean, merge, split, a3split, impose, compress, pdf2img, img2pdf, watermark, unlock
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __app_name__, __version__


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _parse_rgb_color(color_str: str) -> tuple[int, int, int]:
    parts = [p.strip() for p in color_str.split(",")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("颜色格式需为 'R,G,B'，例如 '120,120,120'。")
    try:
        vals = tuple(int(p) for p in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("颜色通道值必须为 0~255 的整数。") from exc
    if any(v < 0 or v > 255 for v in vals):
        raise argparse.ArgumentTypeError("颜色通道值必须在 0~255 之间。")
    return vals  # type: ignore[return-value]


def _parse_whiteout_boxes(raw_items: list[str] | None):
    from .cleaner import WhiteoutBox

    if not raw_items:
        return []
    boxes = []
    for item in raw_items:
        page_index: int | None = None
        coords_str = item.strip()
        if ":" in coords_str:
            p_str, coords_str = coords_str.split(":", 1)
            p_str = p_str.strip()
            if p_str and p_str.lower() != "all":
                page_index = int(p_str)
        parts = [float(x.strip()) for x in coords_str.split(",")]
        if len(parts) != 4:
            raise ValueError(
                f"涂白框参数格式错误：'{item}'，应为 'x0,y0,x1,y1' 或 '页码:x0,y0,x1,y1'"
            )
        boxes.append(
            WhiteoutBox(
                page_index=page_index,
                x0=parts[0],
                y0=parts[1],
                x1=parts[2],
                y1=parts[3],
            )
        )
    return boxes


def _cmd_clean(args: argparse.Namespace) -> int:
    from .cleaner import CleanOptions, clean_to_pdf

    boxes = _parse_whiteout_boxes(args.whiteout)
    options = CleanOptions(
        mode=args.mode,
        sensitivity=args.sensitivity,
        brightness=args.brightness,
        dpi=args.dpi,
        whiteout_boxes=boxes,
    )
    res = clean_to_pdf(args.inputs, args.output, options)
    print(
        f"[完成] 已清洗 {res['pages']} 页 -> {res['output_path']} "
        f"({_format_size(res['output_bytes'])})"
    )
    return 0


def _cmd_merge(args: argparse.Namespace) -> int:
    from .pages import merge_pdfs

    res = merge_pdfs(args.inputs, args.output)
    print(
        f"[完成] 已合并 {len(args.inputs)} 份文件，共 {res['pages']} 页 -> "
        f"{res['output_path']} ({_format_size(res['output_bytes'])})"
    )
    return 0


def _cmd_split(args: argparse.Namespace) -> int:
    from .pages import split_pdf_by_ranges, split_pdf_every_n

    if args.ranges:
        files = split_pdf_by_ranges(args.input, args.output_dir, args.ranges)
    else:
        files = split_pdf_every_n(args.input, args.output_dir, args.every)
    print(f"[完成] 共拆分为 {len(files)} 个文件，输出目录：{args.output_dir}")
    for f in files:
        print(f"  - {f}")
    return 0


def _cmd_a3split(args: argparse.Namespace) -> int:
    from .pages import split_a3_to_a4

    res = split_a3_to_a4(args.input, args.output, right_to_left=args.right_to_left)
    print(
        f"[完成] A3 切 A4：输入 {res['input_pages']} 页 -> 输出 {res['pages']} 页 "
        f"({res['output_path']}, {_format_size(res['output_bytes'])})"
    )
    return 0


def _cmd_impose(args: argparse.Namespace) -> int:
    from .pages import impose_a4

    res = impose_a4(
        args.input,
        args.output,
        per_sheet=args.per_sheet,
        draw_cut_lines=not args.no_cut_lines,
    )
    print(
        f"[完成] A4 {args.per_sheet} 合 1 拼版：输入 {res['input_pages']} 页 -> "
        f"输出 {res['pages']} 张 ({res['output_path']}, {_format_size(res['output_bytes'])})"
    )
    return 0


def _cmd_compress(args: argparse.Namespace) -> int:
    from .compressor import compress_pdf

    res = compress_pdf(
        args.input,
        args.output,
        preset=args.preset,
        target_mb=args.target_mb,
    )
    status = "已达标" if res["reached_target"] else "已尽最大努力压缩（未完全降至红线）"
    print(
        f"[完成] {status}：{_format_size(res['input_bytes'])} -> "
        f"{_format_size(res['output_bytes'])}（节省 {res['saved_percent']:.1f}%，"
        f"最终 {res['final_dpi']} DPI / Q{res['final_quality']}）\n"
        f"输出路径：{res['output_path']}"
    )
    return 0


def _cmd_pdf2img(args: argparse.Namespace) -> int:
    from .converter import pdf_to_images

    files = pdf_to_images(
        args.input,
        args.output_dir,
        fmt=args.fmt,
        dpi=args.dpi,
        merge_long=args.merge_long,
    )
    print(f"[完成] 共导出 {len(files)} 张图片：")
    for f in files:
        print(f"  - {f}")
    return 0


def _cmd_img2pdf(args: argparse.Namespace) -> int:
    from .converter import images_to_pdf

    res = images_to_pdf(args.inputs, args.output, page_size=args.page_size)
    print(
        f"[完成] 已合成 {res['pages']} 页 PDF -> {res['output_path']} "
        f"({_format_size(res['output_bytes'])})"
    )
    return 0


def _cmd_watermark(args: argparse.Namespace) -> int:
    from .watermark import WatermarkOptions, apply_watermark

    options = WatermarkOptions(
        text=args.text,
        font_size=args.font_size,
        angle=args.angle,
        opacity=args.opacity,
        color=args.color,
        add_page_number=args.page_number,
        page_num_format=args.page_num_format,
        page_num_pos=args.page_num_pos,
    )
    res = apply_watermark(args.input, args.output, options)
    print(
        f"[完成] 已添加水印（共 {res.get('pages', '?')} 页）-> {res['output_path']} "
        f"({_format_size(res['output_bytes'])})"
    )
    return 0


def _cmd_unlock(args: argparse.Namespace) -> int:
    from .security import inspect_pdf_security, unlock_and_sanitize_pdf

    if args.inspect:
        info = inspect_pdf_security(args.input)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    if not args.output:
        raise ValueError("非 --inspect 模式下必须通过 -o/--output 指定输出 PDF 路径。")

    res = unlock_and_sanitize_pdf(
        args.input,
        args.output,
        password=args.password,
        strip_metadata=not args.keep_metadata,
    )
    meta_note = "已清空隐私元数据" if res["metadata_cleared"] else "保留原元数据"
    print(
        f"[完成] 已解除加密/权限限制（{meta_note}）-> {res['output_path']} "
        f"({_format_size(res['output_bytes'])})"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="exampdf",
        description=f"{__app_name__} v{__version__} — 纯本地离线试卷擦手写与 6 合 1 PDF 急救箱",
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"{__app_name__} {__version__}"
    )

    subparsers = parser.add_subparsers(
        title="可用子命令", dest="command", metavar="<command>"
    )
    subparsers.required = True

    # 1. clean
    p_clean = subparsers.add_parser(
        "clean", help="试卷擦手写 / 扫描漂白 / 去灰底保红章"
    )
    p_clean.add_argument("inputs", nargs="+", help="输入 PDF 或图片文件路径（支持混合多文件）")
    p_clean.add_argument("-o", "--output", required=True, help="输出空白卷 PDF 路径")
    p_clean.add_argument(
        "--mode",
        choices=[
            "erase_handwriting",
            "erase_red_only",
            "bleach_gray",
            "bleach_keep_red_seal",
        ],
        default="erase_handwriting",
        help="清洗模式（默认：erase_handwriting）",
    )
    p_clean.add_argument(
        "--sensitivity", type=int, default=50, help="笔迹擦除灵敏度 0~100（默认 50）"
    )
    p_clean.add_argument(
        "--brightness", type=int, default=50, help="背景漂白亮度 0~100（默认 50）"
    )
    p_clean.add_argument("--dpi", type=int, default=200, help="输出渲染 DPI（默认 200）")
    p_clean.add_argument(
        "--whiteout",
        action="append",
        help="归一化涂白框，格式 'x0,y0,x1,y1' 或 '页码:x0,y0,x1,y1'（可重复指定）",
    )
    p_clean.set_defaults(func=_cmd_clean)

    # 2. merge
    p_merge = subparsers.add_parser("merge", help="按顺序合并多个 PDF 文件")
    p_merge.add_argument("inputs", nargs="+", help="待合并的多个 PDF 文件")
    p_merge.add_argument("-o", "--output", required=True, help="合并输出 PDF 路径")
    p_merge.set_defaults(func=_cmd_merge)

    # 3. split
    p_split = subparsers.add_parser("split", help="按页码区间或每 N 页拆分 PDF")
    p_split.add_argument("input", help="输入 PDF 文件")
    p_split.add_argument("-o", "--output-dir", required=True, help="拆分输出目录")
    split_mode = p_split.add_mutually_exclusive_group(required=True)
    split_mode.add_argument(
        "--ranges", help="页码区间表达式，如 '1-3, 5, 8-10'"
    )
    split_mode.add_argument(
        "--every", type=int, help="每隔 N 页拆分为一份独立 PDF"
    )
    p_split.set_defaults(func=_cmd_split)

    # 4. a3split
    p_a3 = subparsers.add_parser(
        "a3split", help="A3 横向双栏试卷矢量无损竖切为标准 A4 竖页"
    )
    p_a3.add_argument("input", help="输入 PDF 文件")
    p_a3.add_argument("-o", "--output", required=True, help="输出 A4 PDF 路径")
    p_a3.add_argument(
        "--rtl",
        "--right-to-left",
        dest="right_to_left",
        action="store_true",
        help="按先右后左顺序切分（默认先左后右）",
    )
    p_a3.set_defaults(func=_cmd_a3split)

    # 5. impose
    p_impose = subparsers.add_parser(
        "impose", help="A4 二合一/四合一省纸无损拼版"
    )
    p_impose.add_argument("input", help="输入 PDF 文件")
    p_impose.add_argument("-o", "--output", required=True, help="输出拼版 PDF 路径")
    p_impose.add_argument(
        "--per-sheet",
        type=int,
        choices=[2, 4],
        default=2,
        help="每张 A4 排布页数：2（二合一）或 4（四合一），默认 2",
    )
    p_impose.add_argument(
        "--no-cut-lines",
        action="store_true",
        help="不绘制淡灰裁切虚线（默认绘制）",
    )
    p_impose.set_defaults(func=_cmd_impose)

    # 6. compress
    p_cmp = subparsers.add_parser(
        "compress", help="PDF 极限瘦身压缩（支持指定目标体积红线 MB）"
    )
    p_cmp.add_argument("input", help="输入 PDF 文件")
    p_cmp.add_argument("-o", "--output", required=True, help="压缩输出 PDF 路径")
    p_cmp.add_argument(
        "--preset",
        choices=["extreme", "balanced", "high"],
        default="balanced",
        help="压缩预设：extreme / balanced / high（默认 balanced）",
    )
    p_cmp.add_argument(
        "--target-mb",
        type=float,
        default=None,
        help="目标体积红线（单位 MB，如 5 / 10 / 20）",
    )
    p_cmp.set_defaults(func=_cmd_compress)

    # 7. pdf2img
    p_p2i = subparsers.add_parser(
        "pdf2img", help="PDF 逐页转高清图片或拼接无缝长图"
    )
    p_p2i.add_argument("input", help="输入 PDF 文件")
    p_p2i.add_argument("-o", "--output-dir", required=True, help="图片输出目录")
    p_p2i.add_argument(
        "--fmt",
        choices=["png", "jpg", "jpeg"],
        default="png",
        help="图片格式（默认 png）",
    )
    p_p2i.add_argument("--dpi", type=int, default=200, help="渲染 DPI（默认 200）")
    p_p2i.add_argument(
        "--merge-long",
        action="store_true",
        help="将全部页面纵向拼接为单张高清长图",
    )
    p_p2i.set_defaults(func=_cmd_pdf2img)

    # 8. img2pdf
    p_i2p = subparsers.add_parser("img2pdf", help="多张图片合并为 A4 或原尺寸 PDF")
    p_i2p.add_argument("inputs", nargs="+", help="按顺序输入的图片文件")
    p_i2p.add_argument("-o", "--output", required=True, help="输出 PDF 路径")
    p_i2p.add_argument(
        "--page-size",
        choices=["a4_fit", "a4_fill", "original"],
        default="a4_fit",
        help="页面适配模式：a4_fit / a4_fill / original（默认 a4_fit）",
    )
    p_i2p.set_defaults(func=_cmd_img2pdf)

    # 9. watermark
    p_wm = subparsers.add_parser("watermark", help="添加平铺斜向防盗文字水印与统一页码")
    p_wm.add_argument("input", help="输入 PDF 文件")
    p_wm.add_argument("-o", "--output", required=True, help="输出 PDF 路径")
    p_wm.add_argument("--text", default="内部资料 严禁外传", help="水印文字内容")
    p_wm.add_argument("--font-size", type=int, default=32, help="水印字号（默认 32）")
    p_wm.add_argument("--angle", type=float, default=35.0, help="旋转角度（默认 35.0）")
    p_wm.add_argument(
        "--opacity", type=float, default=0.18, help="不透明度 0.0~1.0（默认 0.18）"
    )
    p_wm.add_argument(
        "--color",
        type=_parse_rgb_color,
        default=(120, 120, 120),
        help="水印 RGB 颜色，格式 'R,G,B'（默认 '120,120,120'）",
    )
    p_wm.add_argument(
        "--page-number",
        action="store_true",
        help="同时添加统一页脚/页眉页码",
    )
    p_wm.add_argument(
        "--page-num-format",
        default="第 {page} 页 / 共 {total} 页",
        help="页码格式模板",
    )
    p_wm.add_argument(
        "--page-num-pos",
        default="bottom_center",
        help="页码位置（如 bottom_center / bottom_right）",
    )
    p_wm.set_defaults(func=_cmd_watermark)

    # 10. unlock
    p_unlock = subparsers.add_parser(
        "unlock", help="解除打印/复制权限限制、已知密码解密与隐私元数据脱敏"
    )
    p_unlock.add_argument("input", help="输入 PDF 文件")
    p_unlock.add_argument("-o", "--output", help="输出 PDF 路径（--inspect 模式可省略）")
    p_unlock.add_argument("-p", "--password", default="", help="已知打开密码（可选）")
    p_unlock.add_argument(
        "--keep-metadata",
        action="store_true",
        help="保留原有文档元数据（默认彻底清空）",
    )
    p_unlock.add_argument(
        "--inspect",
        action="store_true",
        help="仅查看 PDF 加密状态、权限与元数据信息，不输出文件",
    )
    p_unlock.set_defaults(func=_cmd_unlock)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
