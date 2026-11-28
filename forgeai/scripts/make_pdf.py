"""Minimal stdlib PDF writer (Helvetica text only) so the demo supplier documents are REAL PDFs without extra deps."""
import textwrap


def _esc(s: str) -> str:
    s = s.encode("ascii", "replace").decode().replace("?", "-") if any(ord(c) > 127 for c in s) else s
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path: str, text: str, width: int = 92, lines_per_page: int = 52):
    lines = []
    for para in text.strip().split("\n"):
        lines += textwrap.wrap(para, width) or [""]
    pages = [lines[i:i + lines_per_page] for i in range(0, len(lines), lines_per_page)] or [[""]]
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for pg in pages:
        stream = "BT /F1 10 Tf 14 TL 50 790 Td\n" + "\n".join(f"({_esc(l)}) '" for l in pg) + "\nET"
        c = len(objs) + 2
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {c} 0 R >>")
        objs.append(f"<< /Length {len(stream.encode())} >>\nstream\n{stream}\nendstream")
        kids.append(f"{len(objs) - 1} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offs).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    open(path, "wb").write(out)
