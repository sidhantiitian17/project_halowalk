#!/usr/bin/env python3
"""Check local Markdown, HTML and SVG link destinations in the submission."""
import argparse
from collections import Counter
from html import unescape
from html.parser import HTMLParser
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {'.agents', '.aws', '.codex', '.git', '.hypothesis', '.pytest_cache', '.venv',
             '.w29', '__pycache__', 'dist', 'node_modules'}
MARKDOWN = {'.md', '.markdown'}
HTML = {'.html', '.htm', '.svg'}
INLINE = re.compile(r'!?\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\(\s*(?P<target><[^>\n]+>|(?:[^\s()<>]|\([^()\n]*\))+)(?:[ \t]+(?:"[^"\n]*"|\x27[^\x27\n]*\x27))?[ \t]*\)')
DEFINITION = re.compile(r'^[ ]{0,3}\[[^\]\n]+\]:[ \t]*(?P<target><[^>\n]+>|\S+)', re.M)
FENCED = re.compile(r'^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[`~]*[^\S\n]*(?:\n|$)', re.M | re.S)
CODE = re.compile(r'(`+)[^`\n]+\1')
COMMENT = re.compile(r'<!--.*?-->', re.S)
HEADING = re.compile(r'^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$', re.M)
SETEXT = re.compile(r'^ {0,3}(\S[^\n]*)\n {0,3}(?:={2,}|-{2,})[ \t]*$', re.M)


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = []
        self.anchors = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if not value:
                continue
            if name in {'href', 'src', 'poster', 'xlink:href'}:
                self.targets.append((self.getpos()[0], value))
            if name == 'id' or (tag == 'a' and name == 'name'):
                self.anchors.add(value)


def mask(pattern, content):
    return pattern.sub(lambda match: re.sub(r'[^\n]', ' ', match[0]), content)


def markdown_body(content):
    return mask(COMMENT, mask(FENCED, content))


def markdown_matches(content):
    body = mask(CODE, markdown_body(content))
    yield from INLINE.finditer(body)
    yield from DEFINITION.finditer(body)


def slug(text):
    text = re.sub(r'<[^>]*>', '', unescape(text))
    text = INLINE.sub(lambda m: m[0].split('](', 1)[0].lstrip('!['), text)
    return re.sub(r'[^\w\- ]', '', text.lower(), flags=re.UNICODE).replace(' ', '-')


def read_page(path):
    content = path.read_text(encoding='utf-8')
    body = markdown_body(content) if path.suffix.lower() in MARKDOWN else content
    markup = Markup()
    markup.feed(body)
    targets = markup.targets
    if path.suffix.lower() in MARKDOWN:
        targets.extend((content.count('\n', 0, m.start()) + 1, m['target'].strip('<>'))
                       for m in markdown_matches(content))
        headings = sorted((m.start(), slug(m[1])) for pattern in (HEADING, SETEXT) for m in pattern.finditer(body))
        used = Counter()
        for _, anchor in headings:
            index = used[anchor]
            candidate = f'{anchor}-{index}' if index else anchor
            while candidate in markup.anchors:
                index += 1
                candidate = f'{anchor}-{index}'
            used[anchor] = index + 1
            markup.anchors.add(candidate)
    return targets, markup.anchors


def inspect(root):
    pages = {}
    # Walk explicitly so ignored directories are never traversed.
    pending = [root]
    while pending:
        folder = pending.pop()
        for path in sorted(folder.iterdir()):
            if path.is_dir() and not path.is_symlink() and path.name not in SKIP_DIRS:
                pending.append(path)
            elif path.is_file() and path.suffix.lower() in MARKDOWN | HTML:
                pages[path] = read_page(path)
    failures = []
    checked = 0
    for page, (targets, _) in sorted(pages.items()):
        for line, original in targets:
            target = urlsplit(original)
            if target.scheme or target.netloc:
                continue
            checked += 1
            relative = unquote(target.path)
            file = ((root / relative.lstrip('/')) if relative.startswith('/') else (page.parent / relative)) if relative else page
            file = Path(os.path.abspath(file))
            if not file.resolve().is_relative_to(root.resolve()) or not file.exists():
                failures.append((page, line, original, 'missing target'))
                continue
            if target.fragment and file.suffix.lower() in MARKDOWN | HTML:
                actual = file.resolve()
                anchors = pages[actual][1] if actual in pages else read_page(actual)[1]
                if unquote(target.fragment) not in anchors:
                    failures.append((page, line, original, 'missing anchor'))
    return len(pages), checked, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    root = args.root.resolve()
    pages, checked, failures = inspect(root)
    for file, line, target, reason in failures:
        print(f'{file.relative_to(root)}:{line}: {reason}: {target}')
    print(f'{checked} local links checked across {pages} pages, {len(failures)} broken')
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
