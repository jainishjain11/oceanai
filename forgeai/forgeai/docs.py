"""Document loading and chunking (txt/md/pdf/csv)."""
from __future__ import annotations
import csv, io, os, re, subprocess
from dataclasses import dataclass
from .textutil import sentences


@dataclass
class Document:
    name: str
    text: str
    kind: str   # "text" | "csv"
    path: str


@dataclass
class Chunk:
    id: str
    doc: str
    text: str
    kind: str


def _unwrap(text: str) -> str:
    """PDF extraction hard-wraps lines; re-join lines that do not end a sentence/heading so sentences stay whole."""
    out: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            out.append("")
        elif out and out[-1] and not re.search(r"[.:;!?]\s*$", out[-1]):
            out[-1] += " " + line
        else:
            out.append(line)
    return "\n".join(out)


def _read_pdf(path: str) -> str:
    return _unwrap(_read_pdf_raw(path))


def _read_pdf_raw(path: str) -> str:
    try:
        from pypdf import PdfReader
        return "\n\n".join((p.extract_text() or "") for p in PdfReader(path).pages)
    except ImportError:
        try:
            return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True,
                                  text=True, check=True).stdout
        except Exception as e:
            raise RuntimeError(f"Cannot read {path}: install pypdf or poppler-utils") from e


def load_folder(folder: str) -> list[Document]:
    docs = []
    for name in sorted(os.listdir(folder)):
        p = os.path.join(folder, name)
        if not os.path.isfile(p) or name.startswith("."):
            continue
        ext = os.path.splitext(name)[1].lower()
        if ext in (".txt", ".md"):
            docs.append(Document(name, open(p, encoding="utf-8", errors="replace").read(), "text", p))
        elif ext == ".pdf":
            docs.append(Document(name, _read_pdf(p), "text", p))
        elif ext == ".csv":
            docs.append(Document(name, open(p, encoding="utf-8", errors="replace").read(), "csv", p))
    docs = [d for d in docs if d.text.strip()]
    if not docs:
        raise ValueError(f"No readable .txt/.md/.pdf/.csv documents in {folder}")
    return docs


def summarize(docs: list[Document], head_chars=400) -> str:
    out = []
    for d in docs:
        head = re.sub(r"\s+", " ", d.text[:head_chars]).strip()
        out.append(f"- {d.name} ({d.kind}, {len(d.text.split())} words): {head}")
    return "\n".join(out)


def chunk_documents(docs: list[Document], chunk_words=150, overlap=30) -> list[Chunk]:
    chunks: list[Chunk] = []
    for d in docs:
        if d.kind == "csv":
            for i, r in enumerate(csv.DictReader(io.StringIO(d.text))):
                text = " | ".join(f"{k}: {v}" for k, v in r.items())
                chunks.append(Chunk(f"{d.name}#r{i}", d.name, text, "csv"))
            continue
        cur, n, idx = [], 0, 0
        for s in sentences(d.text):
            w = len(s.split())
            if cur and n + w > chunk_words:
                chunks.append(Chunk(f"{d.name}#{idx}", d.name, " ".join(cur), "text"))
                idx += 1
                keep, kn = [], 0
                for prev in reversed(cur):          # sentence-aligned overlap
                    kn += len(prev.split())
                    if kn > overlap:
                        break
                    keep.insert(0, prev)
                cur, n = keep, sum(len(x.split()) for x in keep)
            cur.append(s)
            n += w
        if cur:
            chunks.append(Chunk(f"{d.name}#{idx}", d.name, " ".join(cur), "text"))
    return chunks
