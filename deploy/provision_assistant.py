"""Initialize only the dedicated assistant IPC volume."""

import os
import stat
from pathlib import Path


root = Path("/assistant-ipc")
identity = (10001, 10001)
info = root.lstat()

if (
    not stat.S_ISDIR(info.st_mode)
    or not root.is_mount()
):
    raise PermissionError("Expected dedicated assistant volume")

if (
    (info.st_uid, info.st_gid) == identity
    and stat.S_IMODE(info.st_mode) == 0o700
):
    print("Assistant IPC directory already initialized")

elif (
    (info.st_uid, info.st_gid) == (0, 0)
    and not any(root.iterdir())
):
    root.chmod(0o700)
    os.chown(root, *identity)
    print("Assistant IPC directory initialized")

else:
    raise PermissionError("Refusing to repair existing storage")
