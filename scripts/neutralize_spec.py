"""Take the platform's own name out of the vendored API description.

The upstream description is written for one provider's documentation, and
a few of its sentences name the platform behind it. This package is
grey-label: nothing it ships may name that platform, and the sdist ships
`spec/openapi.yaml`. So `scripts/generate.sh`, which the spec sync runs
right after it vendors the file, rewrites those words first. The rewrite
touches prose and example values only, never a schema, so the generated
types do not change. tests/test_grey_label.py holds the result.

The names are rot13-encoded, so this public file does not spell them.
Usage: python3 scripts/neutralize_spec.py spec/openapi.yaml
"""

from __future__ import annotations

import codecs
import re
import sys
from pathlib import Path

_WORDS = [codecs.decode(name, "rot13") for name in ("gryvzngvp", "gryanzvp")]
_NAMES = "|".join(_WORDS)
_CAPITALIZED = "|".join(word.capitalize() for word in _WORDS)

# Most specific first. A reserved header prefix is named by its role; a
# capitalized name in prose becomes "the platform"; any other spelling (an
# example value) becomes "platform".
_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(rf"starting(\s+)`X-(?:{_NAMES})`", re.IGNORECASE),
        r"starting\1with your provider's reserved prefix",
    ),
    (re.compile(rf"`X-(?:{_NAMES})-\*`", re.IGNORECASE), "a header with that prefix"),
    (re.compile(rf"`X-(?:{_NAMES})`", re.IGNORECASE), "your provider's reserved prefix"),
    (re.compile(rf"\b(?:{_NAMES}) support\b", re.IGNORECASE), "your provider's support"),
    (re.compile(rf"\b([Tt]he) (?:{_CAPITALIZED})\b"), r"\1 platform"),
    (re.compile(rf"\b(?:{_CAPITALIZED})\b"), "the platform"),
    (re.compile(rf"(?:{_NAMES})", re.IGNORECASE), "platform"),
)


def neutralize(text: str) -> str:
    """`text` with every rule applied in order. Running it twice changes nothing."""
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: neutralize_spec.py <spec/openapi.yaml>", file=sys.stderr)
        return 2
    path = Path(argv[1])
    text = path.read_text(encoding="utf-8")
    path.write_text(neutralize(text), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
