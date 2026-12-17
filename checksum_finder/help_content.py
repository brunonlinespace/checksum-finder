"""Bundled offline help and public application identity."""
from pathlib import Path
import re
import textwrap
from typing import NamedTuple
from . import VERSION

DOCS = Path(__file__).resolve().parent / 'docs'

def about():
    return (f'Checksum Finder {VERSION}\n'
            'Offline MD5, SHA-1, SHA-256 and SHA-512 file discovery.\n'
            'Author / Publisher: brunonlinespace\n'
            'Repository: https://github.com/brunonlinespace/checksum-finder\n'
            'Visual reference: LinSpectacles TUI (independent implementation).')

def guide():
    return (DOCS / 'User-Guide.md').read_text(encoding='utf-8')

class HelpLine(NamedTuple):
    text: str
    role: str = 'body'


def sections():
    """Chapter labels have no numbering; the viewer owns numbering."""
    parts = re.split(r'^## (.+)$', guide(), flags=re.MULTILINE)
    return [(re.sub(r'^\d+\.\s+', '', title), body.strip())
            for title, body in zip(parts[1::2], parts[2::2])]


def plain(text):
    return re.sub(r'`([^`]+)`', r'\1', text).replace('**', '')


def render_chapter(body, width):
    """Render the guide's Markdown subset without losing table cell context.

    Tables are displayed as labelled records, so even narrow terminals remain
    readable. Code is kept literal and long paths/digests can wrap.
    """
    width = max(12, width)
    output = []

    def gap():
        if output and output[-1].text:
            output.append(HelpLine(''))

    def wrapped(value, role='body', initial='', subsequent=''):
        output.extend(HelpLine(line, role) for line in textwrap.wrap(
            value, width, initial_indent=initial, subsequent_indent=subsequent,
            break_on_hyphens=False) or [''])

    def table(rows):
        headers, *records = rows
        for cells in records:
            if all(re.fullmatch(r'[:\- ]+', v or '-') for v in cells):
                continue
            gap()
            wrapped(plain(cells[0]), 'table_key')
            for n, value in enumerate(cells[1:], 1):
                label = plain(headers[n]) if n < len(headers) else ''
                wrapped((label + ': ' if label else '') + plain(value),
                        initial='  ', subsequent='  ')
        gap()

    lines = body.splitlines()
    i = 0
    in_code = False
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.startswith('```'):
            gap()
            in_code = not in_code
            continue
        if in_code:
            if not line:
                gap()
            else:
                # Slice instead of word-wrapping: preserve literal command spacing.
                output.extend(HelpLine('  ' + line[j:j+width-2], 'code')
                              for j in range(0, len(line), width-2))
        elif line.startswith('|'):
            rows = [[v.strip() for v in line.strip('|').split('|')]]
            while i < len(lines) and lines[i].startswith('|'):
                rows.append([v.strip() for v in lines[i].strip('|').split('|')])
                i += 1
            table(rows)
        elif not line.strip():
            gap()
        elif line.startswith('#'):
            gap()
            wrapped(plain(re.sub(r'^#{1,6}\s+', '', line)), 'heading')
            gap()
        elif re.match(r'^\s*(?:\d+\.|[-*])\s+', line):
            match = re.match(r'^(\s*(?:\d+\.|[-*])\s+)(.*)$', line)
            prefix, value = match.groups()
            wrapped(plain(value), 'step', initial=prefix, subsequent=' '*len(prefix))
        elif line.startswith('**'):
            wrapped(plain(line), 'emphasis')
        else:
            wrapped(plain(line))
    while output and not output[-1].text:
        output.pop()
    return output


def chapters():
    """Plain-text chapter view for the numbered-menu fallback."""
    return [(title, [line.text for line in render_chapter(body, 88)])
            for title, body in sections()]
