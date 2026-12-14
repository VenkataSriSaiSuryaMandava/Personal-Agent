"""One-shot, offline bootstrap. Never repair populated storage or rotate in place."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import secrets


def provision_vault_key(server):
    target = server / "provider-vault.key"
    temporary = server / f".provider-vault-{secrets.token_hex(16)}"
    try:
        with temporary.open("x") as key:
            key.write(secrets.token_hex(32))
            key.flush()
            os.fsync(key.fileno())
        os.link(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    directory = os.open(server, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def main():
    identity = (10001, 10001)
    if sys.argv[1:] == ["provider-vault"]:
        server = Path("/rpc-config")
        info = server.lstat()
        if not server.is_mount() or (info.st_uid, info.st_gid) != identity or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError("Expected existing private gateway config volume")
        os.setgroups([])
        os.setgid(identity[1])
        os.setuid(identity[0])
        os.umask(0o077)
        provision_vault_key(server)
        return
    if sys.argv[1:]:
        raise ValueError("Unknown provisioning operation")
    roots = [Path(name) for name in (
        "/rpc-config", "/rpc-client", "/rpc-control", "/rpc-state",
        "/dispatch", "/context-ipc", "/owner-data",
    )]
    initialize = []
    for root in roots:
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or not root.is_mount():
            raise PermissionError("Expected dedicated volume")
        if (info.st_uid, info.st_gid) == identity and stat.S_IMODE(info.st_mode) == 0o700:
            continue
        if (info.st_uid, info.st_gid) != (0, 0) or any(root.iterdir()):
            raise PermissionError("Refusing to repair existing storage")
        initialize.append(root)
    for root in initialize:
        root.chmod(0o700)
        os.chown(root, *identity)

    os.setgroups([])
    os.setgid(identity[1])
    os.setuid(identity[0])
    os.umask(0o077)
    server, client = roots[:2]
    if any(server.iterdir()) or any(client.iterdir()):
        raise FileExistsError("Use a fresh pair of RPC volumes")
    # Exclusive creation also prevents concurrent setup from overwriting a pair.
    with (server / "server.pem").open("xb") as key:
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                        "ec_paramgen_curve:prime256v1"], stdout=key, check=True)
    with (server / "server.crt").open("xb") as cert:
        subprocess.run([
            "openssl", "req", "-x509", "-new", "-key", str(server / "server.pem"),
            "-days", "180", "-subj", "/CN=ai-gateway",
            "-addext", "subjectAltName=DNS:ai-gateway",
            "-addext", "basicConstraints=critical,CA:FALSE",
            "-addext", "extendedKeyUsage=serverAuth",
        ], stdout=cert, check=True)
    with (server / "rpc.key").open("x") as key:
        key.write(os.urandom(32).hex())
    provision_vault_key(server)
    for source, destination in (
        (server / "server.crt", server / "ca.crt"),
        (server / "server.crt", client / "ca.crt"),
        (server / "rpc.key", client / "rpc.key"),
    ):
        with source.open("rb") as src, destination.open("xb") as dst:
            shutil.copyfileobj(src, dst)


if __name__ == "__main__":
    main()
