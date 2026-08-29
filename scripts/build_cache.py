"""
Build the pre-cleaned data cache.

Run once at Docker image build time (or locally) so the service starts in under
a second instead of re-cleaning the CSV on every cold start.

    python scripts/build_cache.py
"""

import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.config import settings  # noqa: E402
from backend.pipeline import build  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s | %(message)s")


def main() -> int:
    cache_path = settings.data_cache_path
    if cache_path is None:
        print("DATA_CACHE_PATH is disabled; nothing to build.")
        return 0
    if not settings.data_path.is_file():
        print(f"error: source data not found at {settings.data_path}")
        return 1

    start = time.perf_counter()
    data = build(
        settings.data_path,
        encoding=settings.data_encoding,
        cache_path=cache_path,
        force_fresh=True,
    )
    print(
        f"cache written to {cache_path} in {time.perf_counter() - start:.1f}s "
        f"({len(data.lines):,} product lines, "
        f"{cache_path.stat().st_size / 1e6:.1f} MB)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
