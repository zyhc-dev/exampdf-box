"""卷小助 ExamPDF — PDF 解除权限限制与隐私元数据脱敏引擎。"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pymupdf as fitz


def _parse_permissions(perm_flags: int) -> dict:
    """将 PyMuPDF 权限位掩码解析为可读字典。"""
    return {
        "raw": perm_flags,
        "print": bool(perm_flags & fitz.PDF_PERM_PRINT),
        "modify": bool(perm_flags & fitz.PDF_PERM_MODIFY),
        "copy": bool(perm_flags & fitz.PDF_PERM_COPY),
        "annotate": bool(perm_flags & fitz.PDF_PERM_ANNOTATE),
        "form": bool(perm_flags & fitz.PDF_PERM_FORM),
        "accessibility": bool(perm_flags & fitz.PDF_PERM_ACCESSIBILITY),
        "assemble": bool(perm_flags & fitz.PDF_PERM_ASSEMBLE),
        "print_hq": bool(perm_flags & fitz.PDF_PERM_PRINT_HQ),
    }


def inspect_pdf_security(pdf_path: str) -> dict:
    """检测 PDF 的加密状态、打开密码需求、权限限制、元数据与页数。"""
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    with fitz.open(str(path)) as doc:
        needs_pass = bool(doc.needs_pass)
        raw_meta = dict(doc.metadata or {})
        # 当 PDF 仅设了 owner 权限锁（无打开密码）时，PyMuPDF 自动以空用户密码打开，
        # doc.is_encrypted 可能为 False，但 metadata["encryption"] 会标明加密方案。
        is_encrypted = bool(doc.is_encrypted) or bool(raw_meta.get("encryption"))
        permissions = _parse_permissions(int(doc.permissions))

        if needs_pass:
            try:
                page_count = len(doc)
            except Exception:
                page_count = 0
        else:
            page_count = len(doc)

        clean_meta = {
            k: ("" if v is None else str(v))
            for k, v in raw_meta.items()
        }

    return {
        "needs_pass": needs_pass,
        "is_encrypted": is_encrypted,
        "permissions": permissions,
        "metadata": clean_meta,
        "page_count": page_count,
    }


def unlock_and_sanitize_pdf(
    pdf_path: str,
    output_pdf: str,
    password: str = "",
    strip_metadata: bool = True,
) -> dict:
    """解除 PDF 打印/复制权限限制、已知密码解密，并可选清空隐私元数据与 XML XMP。

    Args:
        pdf_path: 源 PDF 路径。
        output_pdf: 输出 PDF 路径。
        password: 打开密码（若无打开密码仅含权限锁，留空即可）。
        strip_metadata: 是否清空 Info 字典元数据与 XML XMP 元数据。

    Returns:
        {"output_path", "output_bytes", "unlocked", "metadata_cleared"}
    """
    src_path = Path(pdf_path).expanduser().resolve()
    if not src_path.is_file():
        raise FileNotFoundError(f"找不到 PDF 文件：{pdf_path}")

    out_path = Path(output_pdf).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    metadata_cleared = False

    with fitz.open(str(src_path)) as doc:
        if doc.needs_pass:
            if not password:
                raise ValueError("该 PDF 已设置打开密码，请输入正确密码后再解密。")
            auth_ok = doc.authenticate(password)
            if not auth_ok:
                raise ValueError("打开密码错误，无法解密该 PDF 文档。")
        elif password:
            # 若用户提供了 owner 密码，顺便尝试认证
            try:
                doc.authenticate(password)
            except Exception:
                pass

        if strip_metadata:
            doc.set_metadata({})
            try:
                doc.del_xml_metadata()
            except Exception:
                pass
            metadata_cleared = True

        try:
            doc.subset_fonts()
        except Exception:
            pass

        fd, tmp_name = tempfile.mkstemp(
            prefix=".exampdf_sec_", suffix=".pdf", dir=str(out_path.parent)
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            doc.save(
                str(tmp_path),
                encryption=fitz.PDF_ENCRYPT_NONE,
                garbage=4,
                deflate=True,
            )
            os.replace(str(tmp_path), str(out_path))
        except Exception:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise

    return {
        "output_path": str(out_path),
        "output_bytes": out_path.stat().st_size,
        "unlocked": True,
        "metadata_cleared": metadata_cleared,
    }
