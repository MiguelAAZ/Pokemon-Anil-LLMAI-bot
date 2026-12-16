from __future__ import annotations

import argparse
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _default_guides_dir() -> Path:
    env_dir = os.environ.get("ANIL_GUIDES_DIR")
    if env_dir:
        return Path(env_dir)
    return _default_repo_root().parent / "POKEMON AÑIL"


def _default_extracted_dir() -> Path:
    env_dir = os.environ.get("ANIL_EXTRACTED_DIR")
    if env_dir:
        return Path(env_dir)
    return _default_repo_root() / "knowledge" / "extracted"


def normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    without_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_marks).strip().lower()


@dataclass
class GuidePage:
    source: str
    page: int
    text: str
    norm_text: str


def extract_pdf_to_pages(pdf_path: Path, source_name: str) -> list[dict[str, Any]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "pypdf is required to extract PDF guides. Install with: pip install pypdf"
        ) from exc

    reader = PdfReader(str(pdf_path))
    pages: list[dict[str, Any]] = []
    for idx, page in enumerate(reader.pages, start=1):
        raw = page.extract_text() or ""
        cleaned = "\n".join(line.rstrip() for line in raw.splitlines()).strip()
        pages.append({"source": source_name, "page": idx, "text": cleaned})
    return pages


def extract_all_guides(
    guides_dir: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, Path]:
    g_dir = guides_dir or _default_guides_dir()
    out_dir = output_dir or _default_extracted_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    targets = [
        ("modo_completo", g_dir / "GUIA MODO COMPLETO.pdf"),
        ("preguntas", g_dir / "PREGUNTAS.pdf"),
    ]

    written: dict[str, Path] = {}
    for slug, pdf_path in targets:
        if not pdf_path.exists():
            raise FileNotFoundError(f"Guide PDF not found: {pdf_path}")
        pages = extract_pdf_to_pages(pdf_path, slug)
        json_path = out_dir / f"{slug}.json"
        md_path = out_dir / f"{slug}.md"

        json_path.write_text(
            json.dumps(pages, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        md_parts = [f"# {slug} ({pdf_path.name})\n"]
        for p in pages:
            md_parts.append(f"\n## Página {p['page']}\n\n{p['text']}\n")
        md_path.write_text("".join(md_parts), encoding="utf-8")
        written[slug] = json_path

    return written


class GuideSearch:
    """Accent-insensitive keyword search over extracted Pokémon Añil guides."""

    def __init__(self, pages: list[dict[str, Any]] | None = None, extracted_dir: Path | None = None) -> None:
        self._pages: list[GuidePage] = []
        if pages is not None:
            for item in pages:
                txt = str(item.get("text", ""))
                self._pages.append(
                    GuidePage(
                        source=str(item.get("source", "guide")),
                        page=int(item.get("page", 0)),
                        text=txt,
                        norm_text=normalize_text(txt),
                    )
                )
        else:
            self.load_from_dir(extracted_dir or _default_extracted_dir())

    def load_from_dir(self, extracted_dir: Path) -> None:
        self._pages.clear()
        if not extracted_dir.exists():
            return
        for json_file in sorted(extracted_dir.glob("*.json")):
            try:
                items = json.loads(json_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for item in items:
                txt = str(item.get("text", ""))
                if not txt.strip():
                    continue
                self._pages.append(
                    GuidePage(
                        source=str(item.get("source", json_file.stem)),
                        page=int(item.get("page", 0)),
                        text=txt,
                        norm_text=normalize_text(txt),
                    )
                )

    @property
    def page_count(self) -> int:
        return len(self._pages)

    def search(self, query: str, limit: int = 5, snippet_chars: int = 600) -> list[dict[str, Any]]:
        norm_q = normalize_text(query)
        if not norm_q or not self._pages:
            return []

        terms = [t for t in norm_q.split(" ") if len(t) >= 2]
        if not terms:
            terms = [norm_q]

        scored: list[tuple[int, GuidePage, int]] = []
        for page in self._pages:
            score = 0
            first_pos = -1
            if norm_q in page.norm_text:
                score += 10
                first_pos = page.norm_text.find(norm_q)
            for term in terms:
                cnt = page.norm_text.count(term)
                if cnt > 0:
                    score += min(cnt, 5) * 2
                    pos = page.norm_text.find(term)
                    if first_pos == -1 or (pos != -1 and pos < first_pos):
                        first_pos = pos
            if score > 0:
                scored.append((score, page, max(0, first_pos)))

        scored.sort(key=lambda item: (-item[0], item[1].source, item[1].page))

        results: list[dict[str, Any]] = []
        for score, page, pos in scored[:limit]:
            # Map approximate position in raw text
            raw = page.text
            if len(raw) <= snippet_chars:
                snippet = raw
            else:
                ratio = pos / max(1, len(page.norm_text))
                approx = int(ratio * len(raw))
                start = max(0, approx - snippet_chars // 3)
                end = min(len(raw), start + snippet_chars)
                snippet = raw[start:end].strip()
                if start > 0:
                    snippet = "..." + snippet
                if end < len(raw):
                    snippet = snippet + "..."
            results.append(
                {
                    "source": page.source,
                    "page": page.page,
                    "score": score,
                    "snippet": snippet,
                }
            )
        return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract Pokémon Añil Modo Completo & Preguntas PDFs into searchable JSON/Markdown."
    )
    parser.add_argument("--guides-dir", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args()

    written = extract_all_guides(guides_dir=args.guides_dir, output_dir=args.output_dir)
    for slug, path in written.items():
        data = json.loads(path.read_text(encoding="utf-8"))
        non_empty = sum(1 for p in data if p.get("text", "").strip())
        print(f"Extracted {slug}: {len(data)} pages ({non_empty} with text) -> {path}")


if __name__ == "__main__":
    main()
