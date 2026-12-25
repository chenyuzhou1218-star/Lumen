"""Pictures of a page at a few widths, with the browser engine inside Qt (pageshot.py): nothing has to be installed."""
from __future__ import annotations

from pathlib import Path

from pageshot import Page


def shots(html_path: Path, pictures: list) -> dict:
    """pictures: (file, width, height). Returns {'errors': [...]} or raises RuntimeError in words."""
    errors: list = []
    first = pictures[0]
    with Page(first[1], first[2]) as page:
        for path, width, height in pictures:
            page.size(width, height)
            page.goto(html_path)
            if page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 1'):
                errors.append(f'宽度 {width} 时页面左右超出屏幕')
            page.screenshot(path, full_page=True)
        errors = page.errors + errors
    return {'errors': list(dict.fromkeys(errors))[:20]}
