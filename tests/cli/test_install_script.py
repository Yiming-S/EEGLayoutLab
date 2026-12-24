"""``scripts/install.sh``, the one-line installer, with a stand-in for micromamba: no network and no packages.

The real packages are installed by ``.github/workflows/application.yml``.
"""
from __future__ import annotations

import os
from pathlib import Path
import platform
import pty
import re
import select
import subprocess
import time

import pytest

from .cli_support import ROOT

SCRIPT = ROOT / 'scripts/install.sh'
SUPPORTED = (platform.system(), platform.machine()) in {('Darwin', 'arm64'), ('Linux', 'x86_64')}
pytestmark = pytest.mark.skipif(not SUPPORTED, reason='the installer refuses this platform')

# Records its arguments and variables, then writes an environment whose program records its own arguments. The
# environment's python records its arguments too and, as an interpreter that lacks a module would, fails when the
# program it is given imports a name listed in $RECORD/missing.
FAKE_MICROMAMBA = r'''#!/bin/sh
printf '%s\n' "$@" > "$RECORD/arguments"
env > "$RECORD/variables"
while [ "$1" != -p ]; do shift; done
mkdir -p "$2/bin"
if [ -e "$RECORD/fail" ]; then echo 'could not solve' >&2; exit 1; fi
cat > "$2/bin/eeglayoutlab" <<EOF
#!/bin/sh
if [ "\$1" = --version ]; then echo "eeglayoutlab ${2##*/}"; else echo "RAN \$*"; fi
EOF
cat > "$2/bin/python" <<EOF
#!/bin/sh
printf '%s\n' "\$@" > "$RECORD/python-arguments"
test ! -e "$RECORD/unloadable" || exit 1
if [ -e "$RECORD/missing" ]; then
    while read -r name; do
        case "\$3" in *"import "*"\$name"*) echo "No module named '\$name'" >&2; exit 1 ;; esac
    done < "$RECORD/missing"
fi
EOF
chmod +x "$2/bin/eeglayoutlab" "$2/bin/python"
'''


class Machine:
    """A home folder, a channel that names its newest version, and the folder the stand-in records in."""

    def __init__(self, tmp_path: Path) -> None:
        self.home = tmp_path / 'home'
        self.record = tmp_path / 'record'
        self.channel = tmp_path / 'site/conda'
        for directory in (self.home, self.record, self.channel):
            directory.mkdir(parents=True)
        self.publish('1.0.0')
        micromamba = tmp_path / 'micromamba'
        micromamba.write_text(FAKE_MICROMAMBA, encoding='utf-8')
        micromamba.chmod(0o755)
        self.prefix = self.home / '.local/opt/eeglayoutlab'
        self.command = self.home / '.local/bin/eeglayoutlab'
        self.env = {
            'HOME': str(self.home), 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'SHELL': '/bin/zsh',
            'RECORD': str(self.record), 'EEGLAYOUTLAB_CHANNEL': self.channel.as_uri(),
            'EEGLAYOUTLAB_MICROMAMBA': str(micromamba), 'DISPLAY': ':0',
        }

    def publish(self, version: str) -> None:
        (self.channel / 'latest').write_text(f'{version}\n', encoding='utf-8')

    def run(self, *options: str, script: bytes | None = None, **env: str) -> subprocess.CompletedProcess[str]:
        """The script on standard input, as ``curl ... | sh -s -- OPTIONS`` gives it, without a terminal."""
        result = subprocess.run(['/bin/sh', '-s', '--', *options], input=script or SCRIPT.read_bytes(),
                                capture_output=True, env={**self.env, **env}, start_new_session=True, timeout=60)
        return subprocess.CompletedProcess(result.args, result.returncode, result.stdout.decode(),
                                           result.stderr.decode())

    def files(self) -> set[str]:
        return {str(path.relative_to(self.home)) for path in self.home.rglob('*') if not path.is_dir()}


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


def test_installs_the_newest_version_apart_from_any_conda(machine: Machine) -> None:
    result = machine.run(CONDA_PREFIX='/somewhere', CONDA_CHANNELS='defaults', MAMBA_ROOT_PREFIX='/elsewhere')
    assert result.returncode == 0, result.stderr
    arguments = (machine.record / 'arguments').read_text().splitlines()
    # The application and pip: micromamba, asked for the application alone, adds none, and a plugin is installed
    # with the environment's own pip. The environment counts only once its python has imported pip with the libraries.
    assert arguments[-2:] == ['eeglayoutlab==1.0.0', 'pip']
    loaded = (machine.record / 'python-arguments').read_text().splitlines()
    assert loaded[:2] == ['-I', '-c'] and 'pip' in loaded[2].replace(',', ' ').split()
    assert {'--no-rc', '--override-channels', '--strict-channel-priority'} <= set(arguments)
    channels = [value for flag, value in zip(arguments, arguments[1:]) if flag == '-c']
    assert channels == [machine.channel.as_uri(), 'conda-forge']
    variables = dict(line.split('=', 1) for line in (machine.record / 'variables').read_text().splitlines()
                     if '=' in line)
    assert not [name for name in variables if name.startswith(('CONDA_', 'MAMBA_'))]
    assert variables['HOME'] == str(machine.prefix / 'work/home')
    # Nothing beside the application's folder and the command: no shell file, no caches, no list of environments.
    assert machine.files() == {
        '.local/bin/eeglayoutlab', '.local/opt/eeglayoutlab/.eeglayoutlab-install',
        '.local/opt/eeglayoutlab/envs/1.0.0/.eeglayoutlab-complete',
        '.local/opt/eeglayoutlab/envs/1.0.0/bin/eeglayoutlab',
        '.local/opt/eeglayoutlab/envs/1.0.0/bin/python',
    }
    assert not (machine.prefix / 'work').exists()
    assert machine.command.resolve() == (machine.prefix / 'envs/1.0.0/bin/eeglayoutlab').resolve()
    # Without a terminal nothing is asked, downloaded or started; the next commands are printed.
    assert 'RAN' not in result.stdout and 'Choose' not in result.stdout
    assert f'{machine.command} quickstart' in result.stdout
    assert '>> ~/.zshrc' in result.stdout


def test_run_again_keeps_the_same_version_and_replaces_an_older_one(machine: Machine) -> None:
    assert machine.run().returncode == 0
    (machine.record / 'arguments').unlink()
    again = machine.run()
    assert again.returncode == 0 and 'already installed' in again.stdout
    assert not (machine.record / 'arguments').exists()

    machine.publish('1.1.0')
    update = machine.run()
    assert update.returncode == 0 and 'EEGLayoutLab 1.1.0 is ready.' in update.stdout
    assert [path.name for path in (machine.prefix / 'envs').iterdir()] == ['1.1.0']
    assert subprocess.check_output([machine.command, '--version'], text=True) == 'eeglayoutlab 1.1.0\n'

    earlier = machine.run('--version', 'v1.0.0')
    assert earlier.returncode == 0
    assert subprocess.check_output([machine.command, '--version'], text=True) == 'eeglayoutlab 1.0.0\n'


def test_a_failed_or_interrupted_update_leaves_the_installed_version(machine: Machine) -> None:
    assert machine.run().returncode == 0
    machine.publish('1.1.0')
    (machine.record / 'fail').touch()
    failed = machine.run()
    assert failed.returncode == 1 and 'EEGLayoutLab 1.1.0 could not be installed' in failed.stderr
    assert [path.name for path in (machine.prefix / 'envs').iterdir()] == ['1.0.0']
    assert not (machine.prefix / 'work').exists()
    assert subprocess.check_output([machine.command, '--version'], text=True) == 'eeglayoutlab 1.0.0\n'

    # micromamba reported success, but a library is missing: an interruption can leave that.
    (machine.record / 'fail').unlink()
    (machine.record / 'unloadable').touch()
    partial = machine.run()
    assert partial.returncode == 1 and 'is not complete; run this again' in partial.stderr
    assert [path.name for path in (machine.prefix / 'envs').iterdir()] == ['1.0.0']

    # The same for an environment whose python cannot import pip.
    (machine.record / 'unloadable').unlink()
    (machine.record / 'missing').write_text('pip\n', encoding='utf-8')
    without_pip = machine.run()
    assert without_pip.returncode == 1 and 'is not complete; run this again' in without_pip.stderr
    assert [path.name for path in (machine.prefix / 'envs').iterdir()] == ['1.0.0']
    (machine.record / 'missing').unlink()
    (machine.record / 'unloadable').touch()

    # An environment without its mark was cut short, even if its program starts: it is made again.
    (machine.record / 'unloadable').unlink()
    (machine.prefix / 'envs/1.0.0/.eeglayoutlab-complete').unlink()
    repaired = machine.run('--version', '1.0.0')
    assert repaired.returncode == 0 and 'already installed' not in repaired.stdout
    assert (machine.prefix / 'envs/1.0.0/.eeglayoutlab-complete').is_file()


def test_an_older_version_in_use_is_kept_and_blocks_an_uninstall(machine: Machine) -> None:
    assert machine.run().returncode == 0
    program = machine.prefix / 'envs/1.0.0/bin/busy'
    program.write_text('#!/bin/sh\nread -r line\n', encoding='utf-8')
    program.chmod(0o755)
    busy = subprocess.Popen(['/bin/sh', str(program)], stdin=subprocess.PIPE)
    try:
        machine.publish('1.1.0')
        update = machine.run()
        assert update.returncode == 0 and 'Version 1.0.0 is still running and was kept' in update.stdout
        assert program.exists()
        refused = machine.run('--uninstall')
        assert refused.returncode == 1 and 'is running' in refused.stderr and machine.command.exists()
    finally:
        busy.communicate(b'\n')
    assert machine.run().returncode == 0
    assert [path.name for path in (machine.prefix / 'envs').iterdir()] == ['1.1.0']


def test_leaves_files_that_are_not_its_own(machine: Machine) -> None:
    machine.command.parent.mkdir(parents=True)
    machine.command.write_text('mine', encoding='utf-8')
    result = machine.run()
    assert result.returncode == 0 and 'was left alone' in result.stdout
    assert machine.command.read_text() == 'mine'
    assert f'{machine.prefix}/envs/1.0.0/bin/eeglayoutlab quickstart' in result.stdout

    other = machine.home / 'other'
    other.mkdir()
    (other / 'notes.txt').write_text('mine', encoding='utf-8')
    for options in (['--prefix', str(other)], ['--uninstall', '--prefix', str(other)]):
        refused = machine.run(*options)
        assert refused.returncode == 1, options
        assert [path.name for path in other.iterdir()] == ['notes.txt']


def test_uninstall_keeps_data_workspaces_and_added_files(machine: Machine) -> None:
    assert machine.run().returncode == 0
    kept = [machine.home / 'eeglayoutlab-workspace/study.json', machine.prefix / 'notes.txt']
    for path in kept:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('mine', encoding='utf-8')
    result = machine.run('--uninstall')
    assert result.returncode == 0, result.stderr
    assert machine.files() == {str(path.relative_to(machine.home)) for path in kept}
    assert 'model data and calculation records:' in result.stdout


@pytest.mark.parametrize('options, message', [
    (['--data', 'everything'], '--data takes full, base or none'),
    (['--version'], '--version needs a value'),
    (['--version', '1.0; echo'], 'not a version'),
    (['--version', '..'], 'not a version'),
    (['--version', '1.0.'], 'not a version'),
    (['--prefix', '/tmp/a b'], 'path with spaces'),
    (['--nonsense'], 'unknown option --nonsense'),
])
def test_refuses_options_before_installing(machine: Machine, options: list[str], message: str) -> None:
    result = machine.run(*options)
    assert result.returncode == 1 and message in result.stderr
    assert not (machine.record / 'arguments').exists() and not machine.command.exists()


def test_a_script_that_was_cut_short_does_nothing(machine: Machine) -> None:
    script = SCRIPT.read_bytes().rstrip()
    ends = [*range(500, len(script), 997), *range(len(script) - 14, len(script))]
    for end in ends:
        machine.run(script=script[:end])
        assert not list(machine.home.iterdir()) and not list(machine.record.iterdir()), end


@pytest.mark.parametrize('programs, message', [
    ({'uname': 'case "$1" in -s) echo Darwin;; *) echo arm64;; esac', 'sw_vers': 'echo 13.6.1'}, 'macOS 14 or newer'),
    ({'uname': 'case "$1" in -s) echo Darwin;; *) echo x86_64;; esac', 'sysctl': 'exit 1'}, 'Intel Macs'),
    ({'uname': 'case "$1" in -s) echo Linux;; *) echo aarch64;; esac'}, 'Linux on aarch64 is not supported'),
    ({'uname': 'case "$1" in -s) echo Linux;; *) echo x86_64;; esac', 'getconf': 'echo glibc 2.17'},
     'this system has 2.17'),
    ({'uname': 'case "$1" in -s) echo Linux;; *) echo x86_64;; esac', 'getconf': 'exit 1'}, 'musl'),
    ({'uname': 'echo MINGW64_NT'}, 'use WSL2'),
])
def test_refuses_an_unsupported_machine(machine: Machine, tmp_path: Path, programs: dict[str, str],
                                        message: str) -> None:
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for name, body in programs.items():
        (bin_dir / name).write_text(f'#!/bin/sh\n{body}\n', encoding='utf-8')
        (bin_dir / name).chmod(0o755)
    result = machine.run(PATH=f'{bin_dir}:{machine.env["PATH"]}')
    assert result.returncode == 1 and message in result.stderr
    assert not list(machine.home.iterdir())


def test_a_download_that_does_not_match_its_digest_is_not_run(machine: Machine, tmp_path: Path) -> None:
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    (bin_dir / 'curl').write_text(
        '#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\n'
        f'case "$3" in */latest) echo 1.0.0 ;; *) printf "#!/bin/sh\\ntouch {machine.record}/ran\\n" ;; esac > "$2"\n',
        encoding='utf-8')
    (bin_dir / 'curl').chmod(0o755)
    result = machine.run(PATH=f'{bin_dir}:{machine.env["PATH"]}', EEGLAYOUTLAB_MICROMAMBA='')
    assert result.returncode == 1 and 'does not match its SHA-256' in result.stderr
    assert not (machine.record / 'ran').exists()
    assert machine.files() == {'.local/opt/eeglayoutlab/.eeglayoutlab-install'}


def _in_terminal(machine: Machine, answer: str, **env: str) -> str:
    """Runs ``cat install.sh | sh`` in a terminal of its own and answers its question; returns what it showed."""
    pid, terminal = pty.fork()
    if pid == 0:
        os.execve('/bin/sh', ['/bin/sh', '-c', f'cat "{SCRIPT}" | /bin/sh'], {**machine.env, **env})
    shown = b''
    answered = False
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if not select.select([terminal], [], [], 1)[0]:
            continue
        try:
            block = os.read(terminal, 4096)
        except OSError:  # Linux: the other end closed
            break
        if not block:
            break
        shown += block
        if not answered and b'[1]: ' in shown:
            os.write(terminal, answer.encode() + b'\n')
            answered = True
    os.close(terminal)
    _, status = os.waitpid(pid, 0)
    assert os.waitstatus_to_exitcode(status) == 0, shown.decode()
    return shown.decode().replace('\r\n', '\n')


@pytest.mark.parametrize('answer, env, ran', [
    ('', {}, 'RAN quickstart\n'),
    ('2', {}, 'RAN quickstart --base-only\n'),
    ('1', {'SSH_CONNECTION': '1 2 3 4'}, 'RAN quickstart --no-browser --port 8765\n'),
    ('3', {}, None),
])
def test_asks_in_a_terminal_which_data_to_download(machine: Machine, answer: str, env: dict[str, str],
                                                   ran: str | None) -> None:
    shown = _in_terminal(machine, answer, **env)
    if ran is None:
        assert 'RAN' not in shown and 'To start it' in shown
    else:
        assert shown.endswith(ran)
    assert ('ssh -L 8765:127.0.0.1:8765' in shown) == bool(env)


def test_data_option_downloads_without_asking_or_starting(machine: Machine) -> None:
    for option, ran in (('full', 'RAN data install\n'), ('base', 'RAN data install base\n'), ('none', None)):
        result = machine.run('--data', option)
        assert result.returncode == 0
        assert ran is None and 'RAN' not in result.stdout or ran in result.stdout
        assert 'To start it' in result.stdout


def test_default_addresses_are_the_public_site(machine: Machine) -> None:
    text = SCRIPT.read_text(encoding='utf-8')
    assert 'CHANNEL=${EEGLAYOUTLAB_CHANNEL:-https://eeglayout.org/conda}' in text
    digests = re.findall(r'^MICROMAMBA_SHA256_\w+=(\w+)$', text, re.MULTILINE)
    assert len(digests) == 2 and all(re.fullmatch('[0-9a-f]{64}', digest) for digest in digests)
    help_text = machine.run('--help')
    assert help_text.returncode == 0 and not list(machine.home.iterdir())
