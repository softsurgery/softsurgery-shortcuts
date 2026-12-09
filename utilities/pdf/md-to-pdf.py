#!/usr/bin/env python3
"""Convert Markdown files to PDF using Python-Markdown and wkhtmltopdf."""

from __future__ import annotations

import argparse
import html
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

DEFAULT_CSS = """
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    font-size: 11pt;
    line-height: 1.6;
    color: #222;
    max-width: 100%;
    margin: 0;
    padding: 0;
}
h1, h2, h3, h4, h5, h6 {
    color: #111;
    margin-top: 1.4em;
    margin-bottom: 0.5em;
    line-height: 1.25;
    page-break-after: avoid;
}
h1 { font-size: 2em; border-bottom: 1px solid #ddd; padding-bottom: 0.25em; }
h2 { font-size: 1.5em; border-bottom: 1px solid #eee; padding-bottom: 0.2em; }
h3 { font-size: 1.25em; }
p { margin: 0 0 0.9em 0; }
a { color: #0969da; text-decoration: none; }
code {
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
    font-size: 0.9em;
    background-color: #f6f8fa;
    padding: 0.15em 0.35em;
    border-radius: 3px;
}
pre {
    background-color: #f6f8fa;
    border: 1px solid #e1e4e8;
    border-radius: 4px;
    padding: 10px 12px;
    overflow-x: auto;
    page-break-inside: avoid;
}
pre code {
    background: none;
    padding: 0;
    font-size: 0.88em;
}
blockquote {
    margin: 0 0 1em 0;
    padding: 0.4em 1em;
    color: #555;
    border-left: 4px solid #d0d7de;
    background-color: #fafafa;
}
table {
    border-collapse: collapse;
    width: 100%;
    margin-bottom: 1em;
    page-break-inside: avoid;
}
th, td {
    border: 1px solid #d0d7de;
    padding: 6px 10px;
    text-align: left;
}
th {
    background-color: #f6f8fa;
    font-weight: 600;
}
img {
    max-width: 100%;
    height: auto;
}
hr {
    border: none;
    border-top: 1px solid #d0d7de;
    margin: 1.5em 0;
}
ul, ol {
    margin: 0 0 0.9em 0;
    padding-left: 1.6em;
}
"""


def collect_markdown_files(paths: list[Path], recursive: bool) -> list[Path]:
    """Resolve input file and directory paths into a deduplicated list of Markdown files."""
    files: list[Path] = []
    seen: set[Path] = set()

    for raw_path in paths:
        path = raw_path.expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"Input path does not exist: {raw_path}")

        if path.is_file():
            if path not in seen:
                seen.add(path)
                files.append(path)
        elif path.is_dir():
            pattern = "**/*.md" if recursive else "*.md"
            matched = sorted(p for p in path.glob(pattern) if p.is_file())
            for match in matched:
                resolved = match.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    files.append(resolved)
        else:
            raise ValueError(f"Unsupported path type: {raw_path}")

    return files


def resolve_output_path(input_file: Path, output_arg: Path | None, multi_input: bool) -> Path:
    """Determine the target PDF path for a given input Markdown file."""
    if output_arg is None:
        return input_file.with_suffix(".pdf")

    output_path = output_arg.expanduser()
    treat_as_dir = multi_input or output_path.is_dir() or str(output_arg).endswith(("/", "\\"))
    if treat_as_dir:
        if output_path.exists() and not output_path.is_dir():
            raise ValueError(
                f"Output path '{output_arg}' is a file, but multiple inputs require a directory."
            )
        output_path.mkdir(parents=True, exist_ok=True)
        return (output_path / input_file.with_suffix(".pdf").name).resolve()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    return output_path.resolve()


def render_html(md_text: str, title: str, base_dir: Path, css: str) -> str:
    """Convert Markdown text to a complete HTML5 document."""
    body_html = markdown.markdown(
        md_text,
        extensions=["extra", "toc", "sane_lists"],
        output_format="html5",
    )
    base_uri = base_dir.resolve().as_uri().rstrip("/") + "/"
    escaped_title = html.escape(title)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        f"  <title>{escaped_title}</title>\n"
        f'  <base href="{html.escape(base_uri)}">\n'
        f"  <style>\n{css}\n  </style>\n"
        "</head>\n"
        "<body>\n"
        f"{body_html}\n"
        "</body>\n"
        "</html>\n"
    )


def convert_file(
    input_file: Path,
    output_file: Path,
    wkhtmltopdf_bin: str,
    css: str,
    page_size: str,
    margin: str,
    title: str | None,
    encoding: str,
) -> None:
    """Convert a single Markdown file to PDF."""
    md_text = input_file.read_text(encoding=encoding)
    doc_title = title or input_file.stem
    html_doc = render_html(md_text, doc_title, input_file.parent, css)

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".html",
        delete=True,
    ) as tmp_html:
        tmp_html.write(html_doc)
        tmp_html.flush()

        cmd = [
            wkhtmltopdf_bin,
            "--quiet",
            "--encoding",
            "utf-8",
            "--enable-local-file-access",
            "--page-size",
            page_size,
            "--margin-top",
            margin,
            "--margin-bottom",
            margin,
            "--margin-left",
            margin,
            "--margin-right",
            margin,
            tmp_html.name,
            str(output_file),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            stderr = result.stderr.strip() or "Unknown wkhtmltopdf error"
            raise RuntimeError(f"wkhtmltopdf failed for '{input_file}': {stderr}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Convert one or more Markdown files (or directories) to PDF.",
    )
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="Input Markdown file path(s) or directory path(s).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output PDF file path (single input) or output directory (multiple inputs).",
    )
    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Recursively search directories for .md files.",
    )
    parser.add_argument(
        "--css",
        type=Path,
        default=None,
        help="Optional custom CSS file to append/override default styles.",
    )
    parser.add_argument(
        "--page-size",
        default="A4",
        help="PDF page size passed to wkhtmltopdf (default: A4).",
    )
    parser.add_argument(
        "--margin",
        default="15mm",
        help="Page margin on all sides (default: 15mm).",
    )
    parser.add_argument(
        "--title",
        default=None,
        help="Document title (only recommended for single-file conversion).",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8",
        help="Input Markdown file encoding (default: utf-8).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    wkhtmltopdf_bin = shutil.which("wkhtmltopdf")
    if not wkhtmltopdf_bin:
        print("Error: 'wkhtmltopdf' was not found in PATH.", file=sys.stderr)
        return 1

    css = DEFAULT_CSS
    if args.css is not None:
        css_path = args.css.expanduser().resolve()
        if not css_path.is_file():
            print(f"Error: CSS file not found: {args.css}", file=sys.stderr)
            return 1
        css = f"{DEFAULT_CSS}\n{css_path.read_text(encoding=args.encoding)}"

    try:
        input_files = collect_markdown_files(args.paths, recursive=args.recursive)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not input_files:
        print("Error: No Markdown files found for the given path(s).", file=sys.stderr)
        return 1

    multi_input = len(input_files) > 1
    exit_code = 0

    for input_file in input_files:
        try:
            output_file = resolve_output_path(input_file, args.output, multi_input=multi_input)
            convert_file(
                input_file=input_file,
                output_file=output_file,
                wkhtmltopdf_bin=wkhtmltopdf_bin,
                css=css,
                page_size=args.page_size,
                margin=args.margin,
                title=args.title,
                encoding=args.encoding,
            )
            print(f"Converted: {input_file} -> {output_file}")
        except Exception as exc:
            print(f"Error converting '{input_file}': {exc}", file=sys.stderr)
            exit_code = 1

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
