"""Export local PDF chunks with citations."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from ingest.chunk import chunk_blocks
from ingest.extract import extract_pdf


def export(path, folder, metadata):
    target = folder / (path.name + ".json")
    key = dict(
        metadata,
        source_file=path.name,
        version=1,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    try:
        previous = json.loads(target.read_text(encoding="utf8"))
    except (FileNotFoundError, ValueError):
        previous = None
    if isinstance(previous, dict) and previous.get("metadata") == key:
        chunks = previous.get("chunks")
        if previous.get("status") == "needs_ocr" and chunks == []:
            return "skipped_unchanged"
        if (
            previous.get("status") == "ready"
            and isinstance(chunks, list)
            and chunks
            and all(
                isinstance(c, dict)
                and c.get("content")
                and c.get("page_start")
                and c.get("embedding_input")
                for c in chunks
            )
        ):
            return "skipped_unchanged"

    result = extract_pdf(path)
    chunks = []
    for block in chunk_blocks(result.blocks):
        prefix = " | ".join(
            [
                metadata["lender"],
                metadata["product"],
                metadata["doc_type"],
                block.section_path,
                metadata["effective_date"],
            ]
        )
        chunks.append(dict(asdict(block), embedding_input=prefix + "\n" + block.content))
    if result.status == "ready" and not chunks:
        raise ValueError("No extractable chunks")
    data = dict(
        metadata=key,
        status=result.status,
        text_ratio=float(result.text_ratio),
        page_count=result.page_count,
        chunks=chunks,
    )
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=folder, mode="w", encoding="utf8", delete_on_close=False) as temp:
        json.dump(data, temp, ensure_ascii=False, indent=2)
        temp.close()
        Path(temp.name).replace(target)
    return "processed" if chunks else "needs_ocr"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Use one set of metadata for all input PDFs.")
    parser.add_argument("path", type=Path)
    for flag in ["--lender", "--product", "--doc-type", "--source-url"]:
        parser.add_argument(flag, required=True)
    parser.add_argument("--effective", type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    parts = [args.lender, args.product, args.doc_type]
    if any(not s.strip() or s in {".", ".."} or "/" in s for s in parts):
        parser.error("Expected single directory names")
    files = sorted(args.path.iterdir()) if args.path.is_dir() else [args.path]
    files = [p for p in files if p.is_file() and p.suffix.lower() == ".pdf"]
    if not files:
        parser.error("No PDFs found")
    metadata = dict(
        lender=args.lender,
        product=args.product,
        doc_type=args.doc_type,
        effective_date=args.effective.isoformat(),
        source_url=args.source_url,
    )
    counts = Counter(processed=0, skipped_unchanged=0, needs_ocr=0, failed=0)
    for path in files:
        try:
            status = export(path, Path("out", *parts), metadata)
        except Exception as exc:
            status = "failed"
            print(path.name, exc, file=sys.stderr)
        counts[status] += 1
        print(path.name, status)
    print(json.dumps(dict(counts)))
    return int(bool(counts["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
