"""Headless tests for Yanky. Run everything:  python tests/test_pool.py   (or: python tests/run.py)
One area:  python tests/test_pool.py update parser     Uses tests/fake_ytdlp.py instead of yt-dlp: no network, no real downloads."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
import test_downloads, test_review, test_updates, test_state, test_parser

ALL = test_downloads.TESTS + test_review.TESTS + test_updates.TESTS + test_state.TESTS + test_parser.TESTS


def main(only=()):
    for fn in ALL:
        if only and fn.__name__[2:] not in only:
            continue
        try:
            fn()
        except Exception as e:
            import traceback
            traceback.print_exc()
            common.results.append((False, f"{fn.__name__} crashed: {e}"))
    bad = [m for ok, m in common.results if not ok]
    print(f"\n{len(common.results) - len(bad)}/{len(common.results)} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
