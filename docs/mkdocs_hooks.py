"""MkDocs hooks that build the documentation site from the Markdown as it is read on GitHub.

The repository's Markdown is written for GitHub: README.md links to docs/..., pages in docs/
link back to ../CONTRIBUTING.md and to source files such as ../src/eeglayoutlab/core/metrics/metrics.py.
These hooks let MkDocs read the same files unchanged (mkdocs.yml loads them):

- Every page keeps its repository path as its source path, so relative links resolve as on
  GitHub. docs/ is left out of the published address: docs/architecture.md is /architecture/.
- Markdown files outside docs/ that the navigation names (README.md as the home page,
  CONTRIBUTING.md, ...) become pages.
- A link to any other repository file or directory points to it on GitHub, at the commit or
  branch in DOCS_SOURCE_REF (default: main). A directory link goes to the directory's
  README.md instead when that README is a page.
- Two GitHub list rules that Python-Markdown lacks: a list may start directly below a
  paragraph line, and items indented by two or three spaces nest under the item above.
- The English build also builds the Chinese site under zh-CN/. Each build includes
  only its own pages and figures, so MkDocs navigation and search stay in one language.

A link whose target exists neither in the site nor in the repository is left alone, so strict
mode still reports it.
"""

from __future__ import annotations

import os
import posixpath
import re
import subprocess
import sys
from copy import copy
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from markdown import Extension
from markdown.preprocessors import Preprocessor
from markdown.treeprocessors import Treeprocessor
from mkdocs.exceptions import PluginError
from mkdocs.structure.files import File, Files

_state: dict = {}

_CHINESE_HOME = "getting-started.zh-CN.md"
_PAIRED_PAGES = ("installation", "source-installation", "user-manual", "stability")


def _is_chinese(config) -> bool:
    return config.theme["language"] == "zh"


def on_config(config):
    if not config.repo_url:
        raise PluginError("mkdocs_hooks.py needs repo_url to link repository files on GitHub.")
    _state["root"] = Path(config.config_file_path).resolve().parent
    _state["docs_dir"] = Path(config.docs_dir).resolve()
    _state["source_base"] = config.repo_url.rstrip("/")
    _state["source_ref"] = os.environ.get("DOCS_SOURCE_REF") or "main"
    config.markdown_extensions.append(_RepositoryMarkdown())
    return config


def on_files(files: Files, config) -> Files:
    root, docs_dir = _state["root"], _state["docs_dir"]
    prefix = docs_dir.relative_to(root).as_posix() + "/"
    rooted = []
    for file in files:
        if file.src_dir is None or Path(file.src_dir).resolve() != docs_dir:
            rooted.append(file)  # theme assets
            continue
        if (file.is_documentation_page() or file.src_uri.startswith("images/")) and (
            (".zh-CN." in file.src_uri) != _is_chinese(config)
        ):
            continue
        page = File(
            prefix + file.src_uri,
            str(root),
            config.site_dir,
            config.use_directory_urls,
            inclusion=file.inclusion,
        )
        page.dest_uri = "index.html" if file.src_uri == _CHINESE_HOME else page.dest_uri.removeprefix(prefix)
        rooted.append(page)
    for src_uri in dict.fromkeys(_nav_paths(config.nav or [])):
        if not src_uri.startswith(prefix) and (root / src_uri).is_file():
            rooted.append(File(src_uri, str(root), config.site_dir, config.use_directory_urls))
    return Files(rooted)


def _strip_chinese_readme_links(markdown: str) -> str:
    """Removes .zh-CN.md pointers from README.md on the English MkDocs home page (where the header language menu
    switches to /docs/zh-CN/), while keeping GitHub's README bilingual links intact."""
    cleaned: list[str] = []
    for line in markdown.split("\n"):
        if ".zh-CN.md)" not in line:
            cleaned.append(line)
            continue
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [c.strip() for c in stripped[1:-1].split("|")]
            updated_cells = [
                " · ".join(part for part in cell.split(" · ") if ".zh-CN.md)" not in part).strip()
                for cell in cells
            ]
            if any(not new_c and old_c for new_c, old_c in zip(updated_cells, cells)):
                continue
            cleaned.append("| " + " | ".join(updated_cells) + " |")
        elif " · " in line:
            cleaned.append(" · ".join(part for part in line.split(" · ") if ".zh-CN.md)" not in part))
        else:
            cleaned.append(line)
    return "\n".join(cleaned)


def on_page_markdown(markdown, page, config, files):
    _state["page"], _state["files"] = page.file, files
    if page.file.src_uri == "README.md":
        return _strip_chinese_readme_links(markdown)
    return markdown


def on_page_context(context, page, config, nav):
    chinese = _is_chinese(config)
    name = Path(page.file.src_uri).stem.removesuffix(".zh-CN")
    if name not in _PAIRED_PAGES:
        return context
    links = [
        {**config.extra["alternate"][0], "link": f"{'../' if chinese else ''}{name}/"},
        {**config.extra["alternate"][1], "link": f"{'' if chinese else 'zh-CN/'}{name}.zh-CN/"},
    ]
    page_config = copy(config)
    page_config.extra = {**config.extra, "alternate": links}
    context["config"] = page_config
    return context


def on_post_build(config):
    if _is_chinese(config):
        return
    root = _state["root"]
    site = Path(config.site_dir)
    env = {**os.environ, "DOCS_SITE_URL": f"{config.site_url.rstrip('/')}/zh-CN/" if config.site_url else ""}
    try:
        subprocess.run(
            [sys.executable, "-m", "mkdocs", "build", "--config-file", "mkdocs.zh-CN.yml",
             "--site-dir", str(site / "zh-CN"), "--strict"],
            cwd=root, env=env, check=True,
        )
    except subprocess.CalledProcessError as error:
        raise PluginError("The Chinese documentation build failed.") from error

    # Keep previously shared Chinese chapter links and section fragments working.
    for name in ("getting-started", *_PAIRED_PAGES):
        previous = site / f"{name}.zh-CN"
        previous.mkdir(exist_ok=True)
        target = "../zh-CN/" if name == "getting-started" else f"../zh-CN/{name}.zh-CN/"
        (previous / "index.html").write_text(
            '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="robots" content="noindex"><title>简体中文文档</title>'
            f'<a id="destination" href="{target}">打开简体中文文档</a>'
            '<script>location.replace(document.getElementById("destination").href'
            ' + location.search + location.hash)</script></html>',
            encoding="utf-8",
        )


def _nav_paths(items):
    for item in items:
        if isinstance(item, dict):
            yield from _nav_paths(item.values())
        elif isinstance(item, list):
            yield from _nav_paths(item)
        elif isinstance(item, str) and item.endswith(".md") and "://" not in item:
            yield item


class _RepositoryMarkdown(Extension):
    def extendMarkdown(self, md):
        # After fenced code is stashed (25) and raw HTML (20); before the block parser.
        md.preprocessors.register(_GitHubLists(md), "github_lists", 15)
        # After links are built (inline, 20); before MkDocs resolves them (relpath, 0).
        md.treeprocessors.register(_RepositoryLinks(md), "repository_links", 3)


_ITEM = re.compile(r"^(?P<indent> {0,3})(?:[-*+]|\d{1,9}[.)])(?: |$)")


class _GitHubLists(Preprocessor):
    def run(self, lines):
        out, in_list, after_blank = [], False, True
        for line in lines:
            if not line.strip():
                after_blank = True
                out.append(line)
                continue
            item = _ITEM.match(line)
            top_item = bool(item) and not item.group("indent")
            if after_blank:
                if top_item:
                    in_list = True
                elif not line.startswith(" "):
                    in_list = False
            elif top_item and not in_list:
                out.append("")  # A list directly below a paragraph line starts its own block.
                in_list = True
            if item and item.group("indent") and in_list:
                line = "    " + line.lstrip(" ")  # Python-Markdown nests at four spaces.
            after_blank = False
            out.append(line)
        return out


class _RepositoryLinks(Treeprocessor):
    def run(self, root):
        page, files = _state["page"], _state["files"]
        for element in root.iter():
            key = {"a": "href", "img": "src"}.get(element.tag)
            url = element.get(key) if key else None
            if url:
                element.set(key, self._resolve(url, page, files))

    @staticmethod
    def _resolve(url, page, files):
        scheme, netloc, path, query, fragment = urlsplit(url)
        if scheme or netloc or not path or url.startswith(("/", "\\")):
            return url
        target = posixpath.normpath(posixpath.join(posixpath.dirname(page.src_uri), unquote(path)))
        if target.startswith("../") or files.get_file_from_path(target):
            return url
        on_disk = _state["root"] / target
        if on_disk.is_dir():
            for name in ("README.md", "index.md"):
                if files.get_file_from_path(posixpath.join(target, name)):
                    return posixpath.join(path.rstrip("/"), name) + (f"#{fragment}" if fragment else "")
        elif not on_disk.is_file():
            return url
        kind = "tree" if on_disk.is_dir() else "blob"
        source = f"{_state['source_base']}/{kind}/{_state['source_ref']}/{quote(target)}"
        return source + (f"?{query}" if query else "") + (f"#{fragment}" if fragment else "")
