"""Generate and mount a synthetic MaaS server bundle for the local container fixtures."""
import os
from pathlib import Path
import subprocess

from maas_transport import CA_DIR, MAAS_HOST, TLS_DIR


def bundle(path):
    credentials = Path(__file__).resolve().parents[2] / 'scripts/remote-gateway/credentials'
    subprocess.run([credentials, 'lab-tls', '--directory', path, '--hostname', MAAS_HOST,
                    '--alt-hostname', 'localhost', '--alt-hostname', '127.0.0.1'],
                   stdout=subprocess.DEVNULL, check=True)
    (path / 'server-key.pem').rename(path / 'server.key')
    return path


def mount_options(root, role):
    # These fixtures use rootful Podman with UID/GID 1001 in the app containers.
    # Limit access to the three required files even inside disposable fixtures.
    folder = root / (TLS_DIR if role == 'maas' else CA_DIR)
    os.chown(folder, 0, 1001)
    folder.chmod(0o750)
    for path in folder.iterdir():
        os.chown(path, 0, 1001)
        path.chmod(0o640)
    target = f'/etc/{MAAS_HOST}-' + ('tls' if role == 'maas' else 'ca')
    if role == 'maas':
        return ['-v', f'{folder}:{target}:ro,Z']
    return ['-v', f'{folder / "ca.pem"}:{target}/ca.pem:ro,z']
