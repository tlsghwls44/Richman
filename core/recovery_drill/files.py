"""Process-owned roots, descriptor-relative I/O, exclusive atomic publications."""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from core.recovery_drill.contracts import Failure, Member, digest, require

_ROOTS: dict[Path, OwnedRoot] = {}


@dataclass(frozen=True)
class OwnedRoot:
    path: Path
    pid: int
    device: int
    inode: int
    fingerprint: str

    @classmethod
    def create(cls, path: Path) -> OwnedRoot:
        require(
            path.is_absolute()
            and path == path.resolve()
            and not path.exists()
            and not path.is_symlink(),
            Failure.PATH,
        )
        path.mkdir(mode=0o700)
        info = path.stat()
        root = cls(
            path,
            os.getpid(),
            info.st_dev,
            info.st_ino,
            digest(uuid4().bytes + str(info.st_ino).encode()),
        )
        _ROOTS[path] = root
        return root

    def validate(self) -> None:
        require(_ROOTS.get(self.path) is self and self.pid == os.getpid(), Failure.OWNERSHIP)
        info = self.path.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and (info.st_dev, info.st_ino) == (self.device, self.inode)
            and stat.S_IMODE(info.st_mode) == 0o700,
            Failure.PATH,
        )

    @contextmanager
    def parent(self, relative: str, *, create: bool = False) -> Iterator[tuple[int, str]]:
        Member(path=relative, size=0, sha256="0" * 64)
        self.validate()
        fd = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            require((info.st_dev, info.st_ino) == (self.device, self.inode), Failure.OWNERSHIP)
            parts = relative.split("/")
            for part in parts[:-1]:
                if create:
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = following
            yield fd, parts[-1]
        except OSError:
            from core.recovery_drill.contracts import DrillError

            raise DrillError(Failure.PATH) from None
        finally:
            os.close(fd)

    def write(self, relative: str, payload: bytes) -> None:
        with self.parent(relative, create=True) as (fd, name):
            temporary = ".tmp-" + uuid4().hex
            child = os.open(
                temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd
            )
            try:
                with os.fdopen(child, "wb") as stream:
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.link(temporary, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                os.fsync(fd)
            finally:
                os.unlink(temporary, dir_fd=fd)

    def read(self, relative: str, maximum: int) -> bytes:
        with self.parent(relative) as (fd, name):
            child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
            with os.fdopen(child, "rb") as stream:
                info = os.fstat(stream.fileno())
                require(
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= maximum,
                    Failure.PATH,
                )
                result = stream.read(maximum + 1)
                require(len(result) == info.st_size, Failure.INTEGRITY)
                return result

    def inventory(self) -> tuple[str, ...]:
        self.validate()
        files: list[str] = []
        entries = 0
        for parent, dirs, names in os.walk(self.path, followlinks=False):
            for name in (*dirs, *names):
                path = Path(parent) / name
                entries += 1
                require(entries <= 256, Failure.LIMIT)
                Member(path=path.relative_to(self.path).as_posix(), size=0, sha256="0" * 64)
                info = path.lstat()
                require(not stat.S_ISLNK(info.st_mode), Failure.PATH)
                if name in names:
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, Failure.PATH)
                    files.append((Path(parent) / name).relative_to(self.path).as_posix())
                else:
                    require(stat.S_ISDIR(info.st_mode) and any(path.iterdir()), Failure.PATH)
            require(len(files) <= 128, Failure.LIMIT)
        return tuple(sorted(files))


def check_canaries(payloads: list[bytes], canaries: tuple[bytes, ...]) -> None:
    require(all(len(c) >= 12 for c in canaries), Failure.PREFLIGHT)
    require(not any(c in payload for payload in payloads for c in canaries), Failure.SECRET)
