"""Exclusive ownership of the local Mac library, including first launch."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat

from drift_data.provider.doctor import atomic
from ui.jobs import JobWorker


FORMAT = b'OpenMarketKit desktop library v1\n'
MARKER = 'library.version'
JOBS = 'downloads/v1/jobs/jobs.sqlite3'


def library_path():
    return Path.home() / 'Library' / 'Application Support' / 'OpenMarketKit'


def _owned(info, *, folder=False, private=False):
    valid = stat.S_ISDIR(info.st_mode) if folder else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    if (not valid or info.st_uid != os.getuid()
            or info.st_mode & (0o077 if private else 0o022)):
        raise ValueError('Unsafe library entry')


@contextmanager
def library_slot():
    """Lock the name outside the library so restore cannot race first launch."""
    root = library_path()
    if not root.is_absolute():
        raise ValueError('Invalid home directory')
    for parent in (root.parent.parent, root.parent):
        parent.mkdir(mode=0o700, exist_ok=True)
        _owned(parent.lstat(), folder=True)
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(root.parent / '.OpenMarketKit.lock', flags, 0o600)
    try:
        _owned(os.fstat(fd), private=True)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield root
    finally:
        os.close(fd)


def check_tree(root):
    """Check metadata only. Verify dataset bytes when opened, as in Docker."""
    _owned(root.lstat(), folder=True, private=True)
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                directory = stat.S_ISDIR(info.st_mode)
                _owned(info, folder=directory, private=directory)
                if directory:
                    pending.append(entry.path)


@contextmanager
def open_library(root):
    """Hold inside library_slot() for the whole service lifetime."""
    root.mkdir(mode=0o700, exist_ok=True)
    check_tree(root)
    marker = root / MARKER
    existing = marker.exists()
    if existing:
        if marker.read_bytes() != FORMAT or not (root / JOBS).is_file():
            raise ValueError('Incomplete or unsupported library')
    elif any(root.iterdir()) and not (root / JOBS).is_file():
        raise ValueError('Unrecognized library')
    # Also take the original worker lock. A legacy service using this path
    # must never race recovery of an interrupted job.
    with JobWorker(root) as jobs:
        if not existing:
            atomic(marker, FORMAT)
        yield jobs
