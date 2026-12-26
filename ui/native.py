"""Mac launcher child. Run with python -m ui.native and a private stdin pipe."""
import os
from pathlib import Path
import select
import sqlite3
import stat
import sys

from ui.app import Application, bind_workspace
from ui.jobs import JobWorker


def library_path():
    return Path.home() / 'Library' / 'Application Support' / 'OpenMarketKit'


def prepare_library():
    root = library_path()
    if not root.is_absolute():
        raise ValueError('Invalid home directory')
    for folder in (root.parent.parent, root.parent, root):
        folder.mkdir(mode=0o700, exist_ok=True)
        info = folder.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & (0o077 if folder == root else 0o022)):
            raise ValueError('Unsafe application directory')
    return root


class NativeApplication(Application):
    # Browser cookies span ports. Never overwrite the legacy Docker cookie.
    cookie_name = 'omk_native_session'


def serve(root, control):
    with JobWorker(root) as jobs:
        app = NativeApplication(root, 0, jobs=jobs)
        app.job_session = app.job_inputs
        channels = {}
        server = bind_workspace(app, '127.0.0.1', 0, channels=channels)
        try:
            print(f'READY http://{app.authority}', flush=True)
            # Keep socket operations on one thread. The dedicated parent pipe
            # accepts only a shutdown request. EOF also covers a launcher crash.
            while server.accepting:
                if select.select([control], [], [], 0)[0]:
                    # Stop even on invalid input, never wait for a partial line.
                    os.read(control, 5)
                    return
                server.asyncore.loop(map=channels, timeout=0.1, count=1)
            raise OSError('Workspace service stopped')
        finally:
            app.close()
            jobs.request_stop()
            # Release any writer waiting on a slow browser, then drain active
            # requests before JobWorker releases exclusive library ownership.
            for channel in list(server.active_channels.values()):
                channel.handle_close()
            server.task_dispatcher.shutdown(timeout=float('inf'))
            server.close()


def main():
    try:
        os.umask(0o077)
        serve(prepare_library(), sys.stdin.fileno())
    except (OSError, ValueError, sqlite3.Error):
        print('Could not open OpenMarketKit. Check for another running copy and library permissions.',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
