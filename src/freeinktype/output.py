"""Write outputs only after the last training or verification step succeeds."""

import errno
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def destination(path, *, file=False):
    """Keep the caller's inputs intact. Publish a complete new output by rename."""
    path = Path(path).absolute()
    if path.exists() or path.is_symlink():
        raise ValueError(f"{path} already exists. Choose a new output path.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".freeinktype-", dir=path.parent) as tmp:
        work = Path(tmp) / path.name
        if not file:
            work.mkdir()
        yield work
        if file:
            # A hard link fails safely if another trainer just wrote the same file.
            try:
                path.hardlink_to(work)
            except OSError as exc:
                # FAT and exFAT cards do not support links.
                if exc.errno not in (errno.ENOTSUP, errno.ENOSYS, errno.EPERM, errno.EINVAL):
                    raise
                content = work.read_bytes()
                output = path.open("xb")
                try:
                    with output:
                        output.write(content)
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
        else:
            work.rename(path)
