"""Bundle tracked application files, matching Qt/runtime sources and Debian sources."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

name = 'Nimbo-1.0.0-sources'
target = Path('dist') / (name + '.zip')
inventory = Path('dist/license-inventory-linux.json')
sums = {}
with tempfile.TemporaryDirectory() as work, zipfile.ZipFile(target, 'x') as out:
    def add(path, data):
        if path in sums:
            raise ValueError(path)
        sums[path] = hashlib.sha256(data).hexdigest()
        out.writestr(name + '/' + path, data)

    previous = Path(work) / 'dependencies.zip'
    subprocess.run(['curl', '-fsSL', '--retry', '3', '-o', previous,
                    'https://github.com/fandres/nimbo/releases/download/v1.0.0-rc.5/Nimbo-1.0.0-rc.5-sources.zip'], check=True)
    with previous.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != '84831eb19f9416a3b7826f9437260f83cb97c36fc5d3c41697f244f23d7b8f44':
            raise ValueError('Unexpected dependency archive')
    with zipfile.ZipFile(previous) as old:
        for member in old.namelist():
            rel = member.split('/', 1)[1]
            if '/' not in rel and rel.endswith(('.tar.gz', '.tar.xz')):
                add(rel, old.read(member))

    src = Path(work) / 'debian'
    src.mkdir()
    packages = sorted({(item['source'], item['version']) for item in json.loads(inventory.read_text())})
    if not packages:
        raise ValueError('Empty Debian inventory')
    subprocess.run(['apt-get', '-o', 'APT::Sandbox::User=root', '--download-only', 'source',
                    *(pkg + '=' + ver for pkg, ver in packages)], cwd=src, check=True)
    for pkg, ver in packages:
        if not (src / (pkg + '_' + ver.split(':')[-1] + '.dsc')).is_file():
            raise ValueError(pkg)
    for item in src.iterdir():
        add('debian/' + item.name, item.read_bytes())
    add('debian-library-sources.json', inventory.read_bytes())
    for path in subprocess.check_output(['git', 'ls-files', '-z'], text=True).split('\0'):
        if path:
            add('Nimbo/' + path, Path(path).read_bytes())
    add('SHA256SUMS.json', json.dumps(sums, indent=2, sort_keys=True).encode())
with zipfile.ZipFile(target) as archive:
    if archive.testzip():
        raise ValueError('Invalid source archive')
with target.open('rb') as stream:
    target.with_suffix('.zip.sha256').write_text(hashlib.file_digest(stream, 'sha256').hexdigest() + '  ' + target.name + '\n')
