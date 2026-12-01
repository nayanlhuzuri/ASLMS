"""Design `api-reference`, decision 8: the HTML reference opens offline (no external script, style, font or spec
URL; everything inlined) and carries the current `docs/api/openapi.json`; the Word copy builds from the same document
when Node.js and the pinned packages are installed (`npm ci` in `docs/api`)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
DOCS_API = ROOT / "docs" / "api"
HTML = DOCS_API / "ASLMS_API_Reference.html"
EXTERNAL = [
    re.compile(r"<script\b[^>]*\bsrc\s*=", re.IGNORECASE),
    re.compile(r"<link\b[^>]*\bhref\s*=\s*[\"']?(https?:)?//", re.IGNORECASE),
    re.compile(r"<(img|iframe|source|video|audio)\b[^>]*\bsrc\s*=\s*[\"']?(https?:)?//", re.IGNORECASE),
    re.compile(r"@import\s+(url\()?[\"']?(https?:)?//", re.IGNORECASE),
    re.compile(r"@font-face[^}]*url\(\s*[\"']?(https?:)?//", re.IGNORECASE),
    re.compile(r"fonts\.(googleapis|gstatic)\.com", re.IGNORECASE),
    re.compile(r"Redoc\.init\(\s*[\"']", re.IGNORECASE),  # a spec URL instead of the inlined document
]


def test_html_reference_makes_no_external_request():
    text = HTML.read_text("utf-8")
    for pattern in EXTERNAL:
        found = pattern.search(text)
        assert found is None, (pattern.pattern, found.group(0) if found else None)
    assert "Redoc.init(spec," in text


def test_html_reference_carries_the_current_document():
    text = HTML.read_text("utf-8")
    start = text.index("var spec = ") + len("var spec = ")
    end = text.index(";\nRedoc.init(", start)
    embedded = json.loads(text[start:end].replace("<\\/", "</").replace("<\\!--", "<!--"))
    published = json.loads((DOCS_API / "openapi.json").read_text("utf-8"))
    assert embedded == published, (
        "the HTML reference is stale: run backend/tools/export_openapi.py (npm ci in docs/api)"
    )


def test_generators_are_pinned_exactly():
    deps = json.loads((DOCS_API / "package.json").read_text("utf-8"))["dependencies"]
    for name in ("redoc", "docx"):
        assert re.fullmatch(r"\d+\.\d+\.\d+", deps[name]), (name, deps[name])
    assert (DOCS_API / "package-lock.json").is_file()


def test_word_build_runs(tmp_path):
    node = shutil.which("node")
    if node is None or not (DOCS_API / "node_modules" / "docx").is_dir():
        pytest.skip("Node.js or docs/api/node_modules missing (npm ci in docs/api)")
    out = tmp_path / "reference.docx"
    subprocess.run(
        [node, "build-docx.js", str(out)], cwd=DOCS_API, check=True, capture_output=True, timeout=300
    )
    with zipfile.ZipFile(out) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    assert "API Reference" in xml and "Who may call it" in xml and "POST /auth/login" in xml
    assert (ROOT / "docs" / "ASLMS_API_Reference.docx").is_file()
