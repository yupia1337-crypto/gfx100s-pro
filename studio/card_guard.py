"""Keep the local GFX PRO directory swap and Studio slot update exclusive."""
from contextlib import contextmanager
from pathlib import Path
import os


@contextmanager
def card_write(directory):
    """An open-file lock is released even if the application is interrupted."""
    path = Path(directory) / ".gfx-card.lock"
    if path.is_symlink() or path.is_junction() or path.resolve() != path:
        raise ValueError("请使用工程的本地卡包目录。")
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("测试包正在生成或同步，请等当前操作结束后重试。") from exc
        # Closing the handle releases the lock. Leave the file in place to
        # avoid accidentally creating two different lock files.
        yield
