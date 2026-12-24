"""``scripts/docs_links.py``: the addresses without a version that forward to the documentation, and the check of
the site's links to ``/docs/``."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil

import docs_links
import pytest

ROOT = Path(__file__).resolve().parents[1]
RELEASED = ('index.html', '404.html', 'installation/index.html', 'user-manual/index.html',
            'design/0003-identity-at-1.0/index.html', 'zh-CN/index.html', 'zh-CN/404.html',
            'zh-CN/installation.zh-CN/index.html')
MAIN = ('index.html', '404.html', 'installation/index.html', 'command-line/index.html',
        'design/0008-later/index.html')


def page(path: Path, text: str = '') -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def versioned(site: Path, link: bool) -> Path:
    """``site`` as ``pages.yml`` has it after a release: one version, ``latest`` (mike's link, or a copy), the
    documentation of main, and the two files mike keeps beside them."""
    docs = site / 'docs'
    for name in RELEASED:
        page(docs / '1.0' / name, f'released {name}')
    if link:
        (docs / 'latest').symlink_to('1.0')
    else:
        shutil.copytree(docs / '1.0', docs / 'latest')
    for name in MAIN:
        page(docs / 'dev' / name, f'main {name}')
    page(docs / 'index.html', 'forwards to latest')
    page(docs / 'versions.json', '[]')
    return docs


def tree(top: Path) -> dict[str, str]:
    return {path.relative_to(top).as_posix(): path.read_text(encoding='utf-8')
            for path in sorted(top.rglob('*')) if path.is_file()}


@pytest.mark.parametrize('link', [True, False])
def test_every_page_gets_an_address_without_a_version_and_nothing_that_exists_is_replaced(tmp_path, link):
    docs = versioned(tmp_path, link)
    before = {name: tree(docs / name) for name in ('1.0', 'latest', 'dev')}

    assert docs_links.forward(tmp_path) == {'latest': 5, 'dev': 2}

    def leads(place: str) -> str:
        text = (docs / place).read_text(encoding='utf-8')
        (address,) = set(re.findall(r'(?:href|url)="?([^">]+)"', text))
        assert f'{json.dumps(address)} + window.location.search + window.location.hash' in text
        return address

    # A release's page before main's; main's for a page that no release has yet.
    assert leads('installation/index.html') == '../latest/installation/'
    assert leads('user-manual/index.html') == '../latest/user-manual/'
    assert leads('design/0003-identity-at-1.0/index.html') == '../../latest/design/0003-identity-at-1.0/'
    assert leads('zh-CN/index.html') == '../latest/zh-CN/'
    assert leads('zh-CN/installation.zh-CN/index.html') == '../../latest/zh-CN/installation.zh-CN/'
    assert leads('command-line/index.html') == '../dev/command-line/'
    assert leads('design/0008-later/index.html') == '../../dev/design/0008-later/'
    # Every address leads to a page that is there.
    for place in ('installation', 'zh-CN/installation.zh-CN', 'command-line', 'design/0008-later'):
        assert (docs / place / leads(f'{place}/index.html') / 'index.html').is_file()
    # mike's page at the root stays, no 404 page is forwarded, and the trees of the documentation are untouched.
    assert (docs / 'index.html').read_text(encoding='utf-8') == 'forwards to latest'
    assert not (docs / '404.html').exists() and not (docs / 'zh-CN/404.html').exists()
    assert {name: tree(docs / name) for name in before} == before
    assert sorted(entry.name for entry in docs.iterdir()) == [
        '1.0', 'command-line', 'design', 'dev', 'index.html', 'installation', 'latest', 'user-manual',
        'versions.json', 'zh-CN']

    after = tree(docs)
    assert docs_links.forward(tmp_path) == {'latest': 0, 'dev': 0} and tree(docs) == after


def test_a_page_named_like_what_docs_holds_is_not_written_into_it(tmp_path):
    docs = versioned(tmp_path, link=True)
    page(docs / '1.0/dev/notes/index.html', 'a released page under a name the site uses')
    assert docs_links.forward(tmp_path) == {'latest': 5, 'dev': 2}
    assert not (docs / 'dev/notes').exists()


def test_documentation_without_versions_is_left_as_it_is(tmp_path):
    page(tmp_path / 'docs/installation/index.html', 'the page itself')
    page(tmp_path / 'index.html', '<a href="/docs/installation/">Install</a>')
    before = tree(tmp_path)
    assert docs_links.forward(tmp_path) == {}
    assert tree(tmp_path) == before and docs_links.check(tmp_path) == (1, {})


def test_the_check_names_each_link_to_the_documentation_that_leads_nowhere(tmp_path):
    docs = versioned(tmp_path, link=True)
    page(tmp_path / 'index.html', '''<html><body>
        <a href="/docs/installation/">Install</a> <a href="/docs/user-manual/#3-layouts">Manual</a>
        <a href='/docs/zh-CN/installation.zh-CN/'>安装</a> <a href="/docs/installation/?a=1&amp;b=2#top">Again</a>
        <a href="/docs/">Documentation</a> <a href="/docs/latest/installation/">Released</a>
        <a href="https://example.org/docs/elsewhere/">Elsewhere</a> <a href="/guide?ar=90">Guide</a>
        <script>const text = '<a href="/docs/in-a-script/">';</script></body></html>''')
    page(tmp_path / 'guide.html', '<a href="/docs/command-line">Commands</a> <a href="/docs/gone/">Gone</a> '
                                  '<a href="/docs/../LICENSE.txt">Out</a> <a href="/docs/gone/">Gone again</a>')
    page(tmp_path / 'LICENSE.txt', 'text')
    page(docs / 'dev/index.html', '<a href="/docs/not-read/">The documentation checks its own links</a>')

    # Before the forwarding pages: what the public site answered once the documentation had versions.
    links, lost = docs_links.check(tmp_path)
    assert links == 10 and lost == {
        '/docs/installation/': ['index.html'], '/docs/user-manual/#3-layouts': ['index.html'],
        '/docs/zh-CN/installation.zh-CN/': ['index.html'], '/docs/installation/?a=1&b=2#top': ['index.html'],
        '/docs/command-line': ['guide.html'], '/docs/gone/': ['guide.html'], '/docs/../LICENSE.txt': ['guide.html']}

    docs_links.forward(tmp_path)
    assert docs_links.check(tmp_path) == (10, {'/docs/gone/': ['guide.html'], '/docs/../LICENSE.txt': ['guide.html']})


@pytest.mark.parametrize('address, answered', [
    ('/docs/installation/', True), ('/docs/installation', True), ('/docs/installation/index.html', True),
    ('/docs/installation/#a?b', True), ('/docs/installation/?a=b', True), ('/docs/page', True),
    ('/docs/page.html', True), ('/docs/page/', False), ('/docs/', False), ('/docs/none/', False),
    ('/docs/%E5%AE%89%E8%A3%85/', True), ('/docs/installation/../installation/', False),
])
def test_an_address_is_answered_as_github_pages_answers_it(tmp_path, address, answered):
    page(tmp_path / 'docs/installation/index.html')
    page(tmp_path / 'docs/page.html')
    page(tmp_path / 'docs/安装/index.html')
    assert docs_links.served(tmp_path, address) is answered


def test_the_command_forwards_then_checks_and_fails_with_the_links_it_lost(tmp_path, capsys):
    versioned(tmp_path, link=True)
    page(tmp_path / 'index.html', '<a href="/docs/installation/">Install</a>')
    assert docs_links.main(['--site', str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        'Addresses without a version: 5 forward to docs/latest/, 2 forward to docs/dev/',
        '1 links to /docs/ outside it; 0 lead nowhere']

    page(tmp_path / 'results.html', '<a href="/docs/renamed/">Renamed</a>')
    assert docs_links.main(['--site', str(tmp_path)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        'Addresses without a version: 0 forward to docs/latest/, 0 forward to docs/dev/',
        '::error::/docs/renamed/ leads nowhere; it is linked from results.html',
        '2 links to /docs/ outside it; 1 lead nowhere']

    with pytest.raises(SystemExit, match='has no docs/'):
        docs_links.main(['--site', str(tmp_path / 'docs/1.0/installation')])


def test_the_website_workflow_runs_it_between_the_documentation_and_the_upload():
    text = (ROOT / '.github/workflows/pages.yml').read_text(encoding='utf-8')
    built = text.index('mkdocs build --strict --site-dir webapp/showcase-dist/docs/dev')
    checked = text.index('run: python3 scripts/docs_links.py --site webapp/showcase-dist\n')
    uploaded = text.index('actions/upload-pages-artifact')
    assert built < checked < uploaded


def test_the_showcase_links_to_pages_the_documentation_has():
    """The addresses the showcase names (``webapp/lib/showcase.ts``, and ``guideManualHrefs`` in
    ``webapp/lib/usage-guide.ts``) are pages of the two documentation sites, so a page that is renamed fails here
    and not when the website is deployed."""
    english = (ROOT / 'mkdocs.yml').read_text(encoding='utf-8')
    chinese = (ROOT / 'mkdocs.zh-CN.yml').read_text(encoding='utf-8')

    def is_a_page(name: str) -> bool:
        navigation = chinese if name.endswith('.zh-CN') else english
        return (ROOT / f'docs/{name}.md').is_file() and f'docs/{name}.md\n' in navigation

    showcase = (ROOT / 'webapp/lib/showcase.ts').read_text(encoding='utf-8')
    addresses = re.findall(r"'(/docs/[^']*)'", showcase)
    assert '/docs/installation/' in addresses and '/docs/zh-CN/installation.zh-CN/' in addresses
    for address in addresses:
        assert re.fullmatch(r'/docs/(zh-CN/)?[\w.-]+/', address) and is_a_page(address.split('/')[-2]), address
    guide = (ROOT / 'webapp/lib/usage-guide.ts').read_text(encoding='utf-8')
    both = re.findall(r"docsHref\('([a-z][\w.-]*)' \+ suffix", guide)  # the page of the reader's language
    one = re.findall(r"'([a-z][\w.-]*)/(?:#[^']*)?'", guide)
    assert set(both) == {'user-manual', 'installation', 'source-installation'}
    assert set(one) == {'command-line', 'user-manual.zh-CN'}
    for name in [*both, *(name + '.zh-CN' for name in both), *one]:
        assert is_a_page(name), name
