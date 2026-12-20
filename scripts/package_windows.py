"""Build the preloaded Windows x64 demo ZIP from the production web target."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def docker(*args):
    subprocess.run(['docker', *args], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', help='Version such as 0.1.0-beta.1')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?', args.version):
        parser.error('Expected a release version.')
    args.output.mkdir(parents=True, exist_ok=True)
    image = 'drift-web:' + args.version
    bundle = args.output / f'Drift-{args.version}-Windows-x64.zip'
    docker('build', '--platform', 'linux/amd64', '--target', 'web', '-t', image, '.')
    with tempfile.TemporaryDirectory(dir=args.output) as directory:
        archive = Path(directory) / 'drift-web.tar'
        docker('image', 'save', '--platform', 'linux/amd64', '-o', str(archive.resolve()), image)
        compose = subprocess.check_output(
            ['docker', 'compose', '-p', 'drift-web', '-f', 'compose.web.yaml', 'config', '--format', 'json'],
            cwd=ROOT, env=dict(os.environ, DRIFT_WEB_PORT='8765'))
        config = json.loads(compose)
        # Let Compose scope resources to the project, including isolated acceptance runs.
        for section in ('volumes', 'networks'):
            for resource in config.get(section, {}).values():
                resource.pop('name', None)
        web = config['services']['web']
        del web['build']
        web.update(image=image, platform='linux/amd64', pull_policy='never')
        content = json.dumps(config, indent=2)
        candidate = Path(directory) / bundle.name
        with ZipFile(candidate, 'w', ZIP_DEFLATED, compresslevel=1) as out:
            out.write(archive, archive.name)
            out.writestr('compose.yaml', content)
            for name in ('Start Drift.bat', 'Stop Drift.bat', 'README.txt'):
                data = (ROOT / 'docker/windows' / name).read_text()
                out.writestr(name, data.replace('\n', '\r\n'))
            out.write(ROOT / 'LICENSE', 'LICENSE')
        candidate.replace(bundle)
    with bundle.open('rb') as source:
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
        checksum = digest.hexdigest()
    bundle.with_suffix('.zip.sha256').write_text(f'{checksum}  {bundle.name}\n')
    print(bundle, checksum)


if __name__ == '__main__':
    main()
