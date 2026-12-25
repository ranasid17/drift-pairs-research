"""Build preloaded OpenMarketKit desktop ZIPs from the production web target."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def docker(root, *args):
    subprocess.run(['docker', *args], cwd=root, check=True)


def main(*, both=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', help='Version such as 0.1.0-beta.1')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?', args.version):
        parser.error('Expected a release version.')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if not both:
        package(ROOT, args.version, output, 'windows', 'Windows-x64', 'amd64')
        return

    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    destination = output / f'OpenMarketKit-{args.version}'
    if destination.exists():
        parser.error(f'Choose a fresh output directory. {destination} already exists.')
    from verify_desktop import verify_pair
    with tempfile.TemporaryDirectory(dir=output) as temp:
        snapshot = Path(temp) / 'source.tar'
        subprocess.run(['git', 'archive', '--format=tar', '-o', str(snapshot), revision],
                       cwd=ROOT, check=True)
        root = Path(temp) / 'source'
        with tarfile.open(snapshot) as archive:
            archive.extractall(root, filter='data')
        staging = Path(temp) / 'packages'
        staging.mkdir()
        package(root, args.version, staging, 'macos', 'macOS-arm64', 'arm64', revision)
        package(root, args.version, staging, 'windows', 'Windows-x64', 'amd64', revision)
        verify_pair(staging, args.version, revision)
        staging.rename(destination)
    print(destination, revision)


def package(root, version, output, system, label, arch, revision=None):
    platform = 'linux/' + arch
    image = 'drift-web:' + version
    if revision:
        image += f'-{arch}-{revision[:12]}'
    bundle = output / f'OpenMarketKit-{version}-{label}.zip'
    docker(root, 'build', '--platform', platform, '--target', 'web', '-t', image, '.')
    with tempfile.TemporaryDirectory(dir=output) as directory:
        archive = Path(directory) / 'drift-web.tar'
        docker(root, 'image', 'save', '--platform', platform, '-o', str(archive.resolve()), image)
        compose = subprocess.check_output(
            ['docker', 'compose', '-p', 'drift-web', '-f', 'compose.web.yaml', 'config', '--format', 'json'],
            cwd=root, env=dict(os.environ, DRIFT_WEB_PORT='8765'))
        config = json.loads(compose)
        # Let Compose scope resources to the project, including isolated acceptance runs.
        for section in ('volumes', 'networks'):
            for resource in config.get(section, {}).values():
                resource.pop('name', None)
        web = config['services']['web']
        del web['build']
        web.update(image=image, platform=platform, pull_policy='never')
        content = json.dumps(config, indent=2)
        candidate = Path(directory) / bundle.name
        with ZipFile(candidate, 'w', ZIP_DEFLATED, compresslevel=1) as out:
            out.write(archive, archive.name)
            out.writestr('compose.yaml', content)
            if revision:
                out.writestr('REVISION.txt', revision + '\n')
            extension = 'command' if system == 'macos' else 'bat'
            for name in (f'Start Drift.{extension}', f'Stop Drift.{extension}', 'README.txt'):
                data = (root / 'docker' / system / name).read_text()
                if system == 'windows':
                    data = data.replace('\n', '\r\n')
                entry = ZipInfo(name.replace('Drift', 'OpenMarketKit'))
                entry.create_system = 3
                mode = 0o100755 if name.endswith('.command') else 0o100644
                entry.external_attr = mode << 16
                out.writestr(entry, data)
            out.write(root / 'LICENSE', 'LICENSE')
        candidate.replace(bundle)
    with bundle.open('rb') as source:
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
        checksum = digest.hexdigest()
    bundle.with_suffix('.zip.sha256').write_text(f'{checksum}  {bundle.name}\n')
    print(bundle.name, checksum)


if __name__ == '__main__':
    main(both=True)
