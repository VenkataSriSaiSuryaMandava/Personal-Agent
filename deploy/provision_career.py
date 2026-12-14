"""Initialize only the dedicated Career IPC volume."""

import os
import stat
from pathlib import Path


root = Path("/career-ipc")
identity = (10001, 10001)
info = root.lstat()

if (
    not stat.S_ISDIR(info.st_mode)
    or not root.is_mount()
):
    raise PermissionError("Expected dedicated Career volume")

if (
    (info.st_uid, info.st_gid) == identity
    and stat.S_IMODE(info.st_mode) == 0o700
):
    print("Career IPC directory already initialized")

elif (
    (info.st_uid, info.st_gid) == (0, 0)
    and not any(root.iterdir())
):
    root.chmod(0o700)
    os.chown(root, *identity)
    print("Career IPC directory initialized")

else:
    raise PermissionError("Refusing to repair existing storage")
