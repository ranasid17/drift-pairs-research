"""Mac launcher child. Run with python -m ui.native and a private stdin pipe."""
import os
import select
import sqlite3
import sys

from ui.app import Application, bind_workspace
from ui.native_store import library_slot, open_library


class NativeApplication(Application):
    # Browser cookies span ports. Never overwrite the legacy Docker cookie.
    cookie_name = 'omk_native_session'


def serve(root, control):
    with open_library(root) as jobs:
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
        with library_slot() as root:
            serve(root, sys.stdin.fileno())
    except (OSError, ValueError, sqlite3.Error):
        print('Could not open OpenMarketKit. Check for another running copy and library permissions.',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
