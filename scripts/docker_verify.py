"""Actual Docker acceptance on synthetic data; no provider requests or image push."""
import argparse
from compression import zstd
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from docker_prepare import prepare


class VerificationError(RuntimeError):pass


def scan(stream, needles):
    """Search binary streams across chunk boundaries without extracting image layers."""
    keep=max(map(len,needles))-1;tail=b''
    while content:=stream.read(1024*1024):
        content=tail+content
        if any(n in content for n in needles):raise VerificationError('Sentinel leaked into a protected artifact.')
        tail=content[-keep:]


def scan_image(path,needles):
    with tarfile.open(path) as archive:
        for member in archive:
            if not member.isfile():continue
            with archive.extractfile(member) as stream:
                magic=stream.read(4);stream.seek(0)
                if magic.startswith(b'\x1f\x8b'):
                    with gzip.GzipFile(fileobj=stream) as decoded:scan(decoded,needles)
                elif magic==b'\x28\xb5\x2f\xfd':
                    with zstd.ZstdFile(stream) as decoded:scan(decoded,needles)
                else:scan(stream,needles)


def hashes(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def verify(architecture):
    actual={'aarch64':'arm64','arm64':'arm64','x86_64':'amd64'}.get(platform.machine())
    if platform.system() not in ('Linux','Darwin') or actual!=architecture:
        raise VerificationError('Use a native host for the requested architecture; no emulation claim.')
    if not shutil.which('docker'):raise VerificationError('Docker unavailable; acceptance remains pending.')
    root=Path(__file__).resolve().parents[1]
    logs=[];needles=[('DRIFT_D11_SENTINEL_'+uuid.uuid4().hex).encode() for _ in range(3)]
    env=dict(os.environ)
    for name in ('POLYGON_API_KEY','MASSIVE_API_KEY','DRIFT_CREDENTIALS_FILE'):env.pop(name,None)
    def run(args,*,cwd=None,expected=0,extra_env=None):
        result=subprocess.run(args,cwd=cwd,env={**env,**(extra_env or {})},capture_output=True,text=True)
        logs.append(result.stdout+result.stderr)
        if result.returncode!=expected:
            safe=(result.stdout+result.stderr)[-6000:]
            for needle in needles:safe=safe.replace(needle.decode(),'<redacted>')
            print(safe,file=sys.stderr)
            raise VerificationError('Docker acceptance command failed.')
        return result.stdout
    with tempfile.TemporaryDirectory(prefix='drift-docker-') as temporary:
        temp=Path(temporary);context=temp/'context';context.mkdir()
        # Never send untracked user data/secrets to Docker. Inject fake ones into
        # this isolated tracked checkout to exercise the real .dockerignore rules.
        tracked=subprocess.check_output(['git','ls-files','-z'],cwd=root).decode().split('\0')
        for name in filter(None,tracked):
            source=root/name
            if source.is_symlink():raise VerificationError('Tracked source symlink rejected.')
            target=context/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
        for index,name in enumerate(('.env','credentials.toml','qusa/private.pem','configs/data/raw.bin',
            'configs/reports/report.html','src/drift_data/provider/credentials.env','tests/secrets_fixture.py',
            'ui/.env', 'ui/credentials.json', 'ui/session.key', 'ui/downloads/jobs.sqlite3',
            'ui/tests/private.py', 'ui/screenshots/private.png', 'src/drift_data/provider/private.key','.git/fake-auth-config','src/drift_data/provider/unknown.bin')):
            target=context/name
            if target.exists():raise VerificationError('Sentinel would overwrite tracked source.')
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(needles[index%3])
        workspace=temp/'workspace';env_file=prepare(workspace)
        project='drift-d11-'+uuid.uuid4().hex[:10]
        image='drift-data:'+project;test_image=image+'-verification'
        engine=json.loads(run(['docker','version','--format','{{json .Server}}']))
        compose_version=run(['docker','compose','version','--short']).strip()
        if engine['Os']!='linux' or engine['Arch']!=architecture:
            raise VerificationError('Docker must use a native Linux engine for the requested architecture.')
        print('Verify filtered build context',flush=True)
        filtered=temp/'filtered'
        run(['docker','build','--target','context-audit','--output','type=local,dest='+str(filtered),'.'],cwd=context)
        for path in filtered.rglob('*'):
            if path.is_file():
                try:
                    with path.open('rb') as stream:scan(stream,needles)
                except VerificationError:
                    raise VerificationError('Excluded path entered build context: '+str(path.relative_to(filtered))) from None
        assert not (filtered/'qusa').exists() and not (filtered/'.git').exists()
        web_image = image + '-web'
        print('Build production, web and verification images',flush=True)
        for target,tag in (('production',image),('verification',test_image),('web',web_image)):
            run(['docker','build','--target',target,'--tag',tag,'.'],cwd=context)
        info=json.loads(run(['docker','image','inspect',image]))[0]
        if info['Architecture']!=architecture or info['Config']['User']!='10001:10001':
            raise VerificationError('Image architecture/non-root identity mismatch.')
        run(['docker','history','--no-trunc',image])
        web = json.loads(run(['docker','image','inspect',web_image]))[0]
        if web['Architecture'] != architecture or web['Config']['User'] != '10001:10001':
            raise VerificationError('Web image architecture/non-root identity mismatch.')
        run(['docker','history','--no-trunc',web_image])
        print('Run installed container tests with network disabled',flush=True)
        security=['--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
            '--pids-limit','128','--tmpfs','/tmp:rw,noexec,nosuid,size=256m,mode=1777',
            '--user',str(os.getuid())+':'+str(os.getgid())]
        run(['docker','run','--rm',*security,test_image])
        print('Create native synthetic replay baseline with socket guards',flush=True)
        expected=temp/'native.json'
        run([sys.executable,str(context/'scripts/docker_fixture.py'),'--source-root',str(context),
            '--output',str(workspace/'replay'/'bundle'),'--expected',str(expected)],cwd=context,
            extra_env={'PYTHONPATH':str(context/'tests/offline_guard')})
        native=json.loads(expected.read_text());before=hashes(workspace/'replay')
        base=['docker','compose','--project-name',project,'--env-file',env_file,'-f',str(context/'compose.yaml')]
        # Compose uses this unique already-built image instead of rebuilding.
        override=temp/'image.yaml';override.write_text('services:\n  offline:\n    image: '+image+'\n  online:\n    image: '+image+'\n')
        # Keep the online service out of the offline model, including its secrets.
        offline_override=temp/'offline-image.yaml';offline_override.write_text('services:\n  offline:\n    image: '+image+'\n')
        offline=base+['-f',str(offline_override)]
        model=json.loads(run(offline+['config','--format','json']))
        service=model['services']['offline']
        assert service['network_mode']=='none' and service['read_only'] and not service.get('secrets')
        assert not service.get('ports') and not service.get('privileged')
        run(offline+['run','--rm','offline','--help'])
        valid=json.loads(run(offline+['run','--rm','offline','validate-config','--config','/work/config.toml']))
        assert valid['status']=='valid'
        run(offline+['run','--rm','offline','reproduce','--config','/work/config.toml','--dataset','../invalid'],expected=6)
        probe="""
import errno,json,os,socket
assert os.getuid()!=0
for name in ('POLYGON_API_KEY','MASSIVE_API_KEY'):assert name not in os.environ
try:socket.create_connection(('1.1.1.1',443),timeout=.2)
except OSError:pass
else:raise AssertionError('network available')
for path in ('/root-write-probe','/work/config.toml','/work/replay/write-probe'):
    try:open(path,'a').close()
    except OSError as error:assert error.errno in (errno.EROFS,errno.EACCES)
    else:raise AssertionError('read-only input writable')
for path in ('/work/data/persist.json','/work/reports/persist.json','/tmp/write-probe'):
    with open(path,'w') as stream:stream.write('persistent')
print(json.dumps({'non_root':True,'network_disabled':True,'readonly_inputs':True}))
"""
        run(offline+['run','--rm','--entrypoint','python','offline','-c',probe])
        cpp_version=run(offline+['run','--rm','--entrypoint','dpkg-query','offline','-W','-f=${Version}','libstdc++6']).strip()
        assert cpp_version=='12.2.0-14+deb12u1'
        print('Verify portable replay and native/container logical parity',flush=True)
        summary=json.loads(run(offline+['run','--rm','offline','replay','--bundle','/work/replay/bundle',
            '--output','/work/reports/replayed']))
        parent=workspace/'reports/replayed/reports'/native['dataset_id']/'reproductions'/summary['reproduction_id']
        result=json.loads((parent/'result.json').read_text())
        assert result['matched'] and result['quality_equal'] and result['coverage_equal']
        assert native['tables']=={k:v['rebuilt_logical_hash'] for k,v in result['tables'].items()}
        assert native['logical_quality_hash']==result['logical_quality_hash']
        assert before==hashes(workspace/'replay')
        assert (workspace/'data/persist.json').read_text()=='persistent'
        assert (workspace/'reports/persist.json').read_text()=='persistent'
        print('Verify explicit online profile credential mount without provider requests',flush=True)
        credential=temp/'provider.env';credential.write_bytes(b'POLYGON_API_KEY='+needles[0]+b'\n');credential.chmod(0o600)
        online=base+['-f',str(context/'compose.online.yaml'),'-f',str(override),'--profile','online']
        online_env={'DRIFT_CREDENTIALS_FILE':str(credential)}
        online_model=json.loads(run(online+['config','--format','json'],extra_env=online_env))['services']['online']
        assert online_model['network_mode']=='bridge' and online_model['read_only']
        assert online_model['secrets'] and not online_model.get('ports')
        credential_probe="""
import errno,json
path='/run/secrets/provider_credentials'
with open(path) as stream:assert stream.read().startswith('POLYGON_API_KEY=')
try:open(path,'a').close()
except OSError as error:assert error.errno in (errno.EROFS,errno.EACCES)
else:raise AssertionError('credential mount writable')
print(json.dumps({'credential_readable':True,'credential_readonly':True,'provider_requests':0}))
"""
        run(online+['run','--rm','--entrypoint','python','online','-c',credential_probe],extra_env=online_env)
        # Runtime secrets intentionally appear only in the explicitly mounted file,
        # never in build context, saved image layers/history/config or command logs.
        print('Scan image layers, configuration, history and logs for sentinels',flush=True)
        archive=temp/'images.tar';run(['docker','image','save','--output',str(archive),image,test_image,web_image])
        scan_image(archive,needles)
        for log in logs:scan(io.BytesIO(log.encode()),needles)
        base_record=json.loads((context/'docker/base.json').read_text())
        report={'architecture':architecture,'host_machine':platform.machine(),'host_system':platform.system(),'image_id':info['Id'],
            'web_image_id':web['Id'],'base':base_record,'docker_server_version':engine['Version'],'compose_version':compose_version,
            'libstdc++6':cpp_version,'native_container_logical_parity':True,'container_test_modules':['test_reporting','test_reproduction'],
            'non_root':True,'network_disabled_offline':True,'readonly_inputs_unchanged':True,
            'persistent_outputs_after_container_removal':True,'sentinel_scan_passed':True,
            'online_credential_mount_verified':True,'provider_requests':0,
            'local_macos_docker':'verified' if platform.system()=='Darwin' else 'not_tested','dataset_scope':'synthetic XOM/XLE only'}
        print('D11_VERIFIED '+json.dumps(report,sort_keys=True),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--architecture',choices=('arm64','amd64'),required=True)
    args=parser.parse_args()
    try:verify(args.architecture)
    except (VerificationError,AssertionError,OSError,ValueError,KeyError) as error:
        raise SystemExit('docker_verification_failed: '+str(error)) from None
