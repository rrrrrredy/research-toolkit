"""Code-aware prose and exact paragraph locations shared by draft warnings and observation."""
import re

PRIVATE_CITATION = re.compile(r"\ue200(?:cite|filecite|filenavlist)\ue202[^\ue201\n]*\ue201")


def prose_lines(report: str) -> list[str]:
    """Mask code blocks while retaining original prose and line positions."""
    fence = None
    fence_indent = 0
    fence_marker = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
    item_indents = []
    paragraph = False
    prose = []
    for line in report.splitlines(keepends=True):
        expanded = line.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip(" "))
        if not line.strip():
            prose.append("\n" if fence else line)
            paragraph = False
            continue
        if fence and indent < fence_indent:
            fence = None  # A list-scoped fence ends when its containing item ends.
        if fence:
            marker = fence_marker.match(expanded[fence_indent:])
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            prose.append("\n")
            paragraph = False
            continue

        while item_indents and indent < item_indents[-1]:
            item_indents.pop()
        base = item_indents[-1] if item_indents else 0
        body = expanded[base:]
        # CommonMark measures indented code from the current item's content column.
        while item := re.match(r"^( {0,3}(?:[-+*]|\d{1,9}[.)]))( +|(?=\r?$))", body):
            if re.fullmatch(r" {0,3}([-*_])(?: *\1){2,} *", body.rstrip("\r\n")):
                break  # A thematic break takes precedence over list markers.
            padding = len(item[2])
            base += len(item[1]) + (padding if 1 <= padding <= 4 else 1)
            item_indents.append(base)
            body = expanded[base:]
            paragraph = False
        marker = fence_marker.match(body)
        if marker and (marker[1][0] != "`" or "`" not in marker[2]):
            fence = marker[1]
            fence_indent = base
            prose.append("\n")
            paragraph = False
        elif body.startswith("    ") and not paragraph:
            # Indented code starts at a block boundary, not midway through a paragraph.
            prose.append("\n")
        else:
            prose.append(line)
            paragraph = bool(body.strip()) and not re.match(r"^ {0,3}(?:#{1,6}(?:\s|$)|(?:[-*_]\s*){3,}$)", body)
    return prose


_SPAN = re.compile(r"(?<!`)(`+)(?!`)([\s\S]*?)(?<!`)\1(?!`)")


def without_inline_code(lines):
    """A code span can join soft breaks, never separate blocks."""
    def mask(block):
        return _SPAN.sub(lambda m: "".join(re.findall(r"\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]", m[0])), block)

    if not any("`" in line for line in lines):
        return "".join(lines)
    result, paragraph = [], []
    for line in lines:
        if (not line.strip() or "|" in line or re.match(
                r"^ {0,3}(?:#{1,6}(?:\s|$)|>|(?:[-+*]|\d+[.)])(?:\s|$)|(?:[-*_]\s*){3,}$|[=-]+\s*$)", line)):
            if paragraph:
                result.append(mask("".join(paragraph)))
                paragraph.clear()
            result.append(mask(line))
        else:
            paragraph.append(line)
    return "".join(result) + mask("".join(paragraph))


def repeated_paragraphs(lines):
    from record_changes import paragraph_span, repeated_text_positions

    blocks, locations = [], []
    heading = "(before first heading)"
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("#"):
            heading = line.lstrip("# ")
            index += 1
        elif not line.strip():
            index += 1
        else:
            start, end = paragraph_span(lines, index)
            block = lines[start:end + 1]
            # Tables, lists, block quotes and reference definitions are not prose paragraphs.
            if not any("|" in row or re.match(
                    r"^\s*(?:>|[-+*]\s|\d+[.)]\s|\[[^\]]+\]:|(?:[-*_]\s*){3,}$|=+\s*$)", row)
                    for row in block):
                blocks.append("\n".join(block))
                locations.append((heading, start + 1, end + 1))
            index = end + 1
    for text, indices in repeated_text_positions(blocks).items():
        yield text, [locations[i] for i in indices]
