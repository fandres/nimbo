"""Build native release packages. Does not download tools or access business data."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collect_licenses import collect

ROOT = Path(__file__).resolve().parents[1]


def run(command, **kwargs):
    subprocess.run([str(part) for part in command], check=True, **kwargs)


def target():
    if sys.platform == 'darwin' and platform.machine().lower() in ('arm64','x86_64'):
        return 'macos'
    if platform.machine().lower() not in ('x86_64', 'amd64'):
        raise SystemExit('This release targets x86-64 only.')
    if sys.platform == 'win32':
        return 'windows'
    if sys.platform == 'linux':
        release = platform.freedesktop_os_release()
        if release.get('ID') != 'debian' or release.get('VERSION_ID') != '13':
            raise SystemExit('Build the Linux package on Debian 13, not on the development host.')
        return 'linux'
    raise SystemExit('Build on Debian 13, Windows 11 or macOS (Apple Silicon / Intel).')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--appimagetool', type=Path, help='Local appimagetool executable (Linux only)')
    parser.add_argument('--runtime', type=Path, help='Local x86-64 AppImage type-2 runtime (Linux only)')
    parser.add_argument('--execution-environment', choices=('native', 'wine'), default='native',
                        help='Record whether Windows tools ran on Windows or through Wine')
    args = parser.parse_args()
    system = target()
    if sys.version_info[:2] != (3, 13):
        raise SystemExit('Use Python 3.13 for these release recipes.')
    for name, version in [('PySide6', '6.12.0'), ('PyInstaller', '6.22.3'),
                          ('cryptography', '51.0.1'), ('keyring', '25.7.0')]:
        if importlib.metadata.version(name) != version:
            raise SystemExit(f'Install packaging/requirements.txt: {name} must be {version}.')
    if system == 'linux':
        if not args.appimagetool or not args.appimagetool.is_file() or not args.runtime or not args.runtime.is_file():
            raise SystemExit('Provide --appimagetool and --runtime paths; see docs/releases/nimbo-alpha.md.')
        args.appimagetool = args.appimagetool.resolve()
        args.runtime = args.runtime.resolve()
    version = tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']['version']
    version = re.sub(r'a(\d+)$', r'-alpha.\1', version)
    version = re.sub(r'b(\d+)$', r'-beta.\1', version)
    version = re.sub(r'rc(\d+)$', r'-rc.\1', version)
    output = ROOT / 'dist'
    output.mkdir(exist_ok=True)
    architecture='arm64' if platform.machine().lower()=='arm64' else 'x86_64'
    basename = f'Nimbo-{version}-{system}-{architecture}'
    artifact = output / (basename + ('.AppImage' if system == 'linux' else '.dmg' if system == 'macos' else '.zip'))
    if artifact.exists():
        raise SystemExit(f'Refusing to overwrite {artifact}; move it first.')
    with tempfile.TemporaryDirectory(prefix='nimbo-build-') as temporary:
        work = Path(temporary)
        icon=ROOT/'packaging/nimbo.ico'
        extra=[]
        if system=='macos':
            from macos import app_icon
            icon=app_icon(ROOT,work)
            extra=['--osx-bundle-identifier','io.github.fandres.nimbo','--target-architecture',architecture]
        run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
             '--additional-hooks-dir', ROOT / 'packaging/hooks',
             '--exclude-module', 'readline',
             '--windowed', '--name', 'Nimbo', '--paths', ROOT / 'src',
             '--add-data', str(ROOT/'src/mi_negocio/assets')+os.pathsep+'mi_negocio/assets',
             '--icon', icon, *extra,
             '--distpath', work / 'dist', '--workpath', work / 'work', '--specpath', work,
             ROOT / 'packaging/entry.py'])
        bundle = work / 'dist/Nimbo'
        if system=='macos':
            bundle=work/'dmg';bundle.mkdir()
            shutil.copytree(work/'dist/Nimbo.app',bundle/'Nimbo.app',symlinks=True)
        executable = bundle / ('Nimbo.app/Contents/MacOS/Nimbo' if system=='macos' else 'Nimbo.exe' if system == 'windows' else 'Nimbo')
        environment = dict(os.environ, QT_QPA_PLATFORM='offscreen')
        run([executable, '--smoke-test'], env=environment, timeout=30)
        shutil.copy2(ROOT / 'docs/releases/LEEME-rc.txt', bundle)
        shutil.copy2(ROOT / f'docs/releases/{version}.md', bundle / 'NOVEDADES.md')
        if system == 'windows':
            shutil.copy2(ROOT / 'docs/releases/PRUEBA-WINDOWS11.txt', bundle)
        shutil.copy2(ROOT / 'LICENSE', bundle / 'LICENSE-Nimbo-MIT.txt')
        shutil.copy2(ROOT / 'docs/releases/THIRD-PARTY-NOTICES.txt', bundle)
        shutil.copy2(ROOT / 'docs/releases/REEMPLAZAR-BIBLIOTECAS.txt', bundle)
        # Do not accidentally ship plugins/modules that Nimbo does not use.
        forbidden = [path for path in bundle.rglob('*') if path.is_file() and
                     any(name in path.name.lower() for name in ('virtualkeyboard', 'qt6pdf', 'qpdf'))]
        if forbidden:raise SystemExit('Unexpected Qt modules: '+str(forbidden))
        notices = bundle / 'third-party-licenses'
        # Include installed license/notice files rather than any local commercial data.
        native = {'linux': ('SecretStorage', 'jeepney'), 'windows': ('pywin32-ctypes',), 'macos': ()}
        for name in ('PySide6', 'PySide6-Essentials', 'PySide6-Addons', 'shiboken6', 'PyInstaller',
                     'cryptography', 'cffi', 'pycparser', 'keyring', 'jaraco.classes', 'jaraco.context',
                     'jaraco.functools', 'more-itertools', *native[system]):
            distribution = importlib.metadata.distribution(name)
            for file in distribution.files or []:
                if any(word in str(file).lower() for word in ('license', 'copying', 'notice')):
                    source = Path(distribution.locate_file(file))
                    if source.is_file():
                        destination = notices / name / str(file).replace('..', '_')
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(source, destination)
        collect(bundle, ROOT)
        if system == 'windows':
            shutil.make_archive(str(output / basename), 'zip', root_dir=bundle.parent, base_dir=bundle.name)
        elif system=='macos':
            from macos import create_dmg
            create_dmg(bundle,artifact,work,version,environment)
        else:
            appdir = work / 'Nimbo.AppDir'
            appdir.mkdir()
            shutil.copytree(bundle, appdir / 'usr')
            for asset in ('nimbo.desktop', 'nimbo.svg'):
                shutil.copy2(ROOT / 'packaging' / asset, appdir)
            launcher = appdir / 'AppRun'
            launcher.write_text('#!/bin/sh\nAPPDIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"\nexec "$APPDIR/usr/Nimbo" "$@"\n')
            launcher.chmod(0o755)
            run([args.appimagetool, '--appimage-extract-and-run', '--runtime-file', args.runtime,
                 appdir, artifact], env=dict(os.environ, ARCH='x86_64'))
            run([artifact, '--appimage-extract-and-run', '--smoke-test'], env=environment, timeout=60)
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    artifact.with_suffix(artifact.suffix + '.sha256').write_text(f'{digest}  {artifact.name}\n')
    freeze = subprocess.check_output([sys.executable, '-m', 'pip', 'freeze'], text=True)
    tools = {}
    if system == 'linux':
        tools = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in [('appimagetool', args.appimagetool), ('runtime', args.runtime)]}
    manifest = dict(version=version, target=system, architecture=platform.machine(),
                    python=platform.python_version(), build_os=platform.platform(),
                    distribution=platform.freedesktop_os_release() if system == 'linux' else {}, packages=freeze.splitlines(),
                    smoke_test='passed', execution_environment=args.execution_environment, desktop_test='pending', macos_signing='ad-hoc; not notarized' if system=='macos' else None, sha256=digest, build_tools_sha256=tools)
    artifact.with_suffix(artifact.suffix + '.json').write_text(json.dumps(manifest, indent=2))
    print(f'Built {artifact}. Real desktop testing is still required.')


if __name__ == '__main__':
    main()
