"""Extract PDF pages in a separate process with a bounded output size."""

import json
import sys
from io import BytesIO

from pypdf import PdfReader

MAX_TEXT_BYTES = 8 * 1024 * 1024


def main() -> None:
    reader = PdfReader(BytesIO(sys.stdin.buffer.read()), strict=True)
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF")

    pages = []
    text_bytes = 0
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text().replace("\x00", "").strip().encode("utf-8", errors="replace")
        if text:
            text_bytes += len(text)
            if text_bytes > MAX_TEXT_BYTES:
                raise ValueError("Extracted text exceeds the storage limit")
            pages.append((number, text.decode("utf-8")))

    sys.stdout.buffer.write(json.dumps(pages, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
