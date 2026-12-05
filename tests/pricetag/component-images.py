#!/usr/bin/env python3
"""Smoke-test the two application images against disposable PostgreSQL."""
import argparse
import http.client
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts/pricetag'))
from prepare import POSTGRES
from maas_transport import CA_DIR, MAAS_HOST, TLS_DIR, VALIDATE_PATH, origin, server_tls
from maas_tls_fixture import bundle, mount_options

METERING_ORIGIN = 'https://gateway.example'


def podman(*args, **kwargs):
    return subprocess.run(['podman', *map(str, args)], check=True, text=True,
                          stdout=subprocess.PIPE, **kwargs).stdout.strip()


def status(url, data=None):
    request = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=3) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def ready(url):
    for _ in range(90):
        try:
            if status(url) == 200:
                return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError('Service did not become ready: ' + url)


def verify_metering_login(url, key, *, trusted):
    # This host hop goes directly to the disposable loopback-published PriceTag
    # port. PriceTag itself must make the key-validation request over MaaS TLS.
    client = http.client.HTTPConnection(urllib.parse.urlsplit(url).netloc, timeout=5)
    try:
        client.request('POST', '/login', urllib.parse.urlencode({'api_key': key}), {
            'Content-Type': 'application/x-www-form-urlencoded',
            'Origin': METERING_ORIGIN, 'Sec-Fetch-Site': 'same-origin',
        })
        with client.getresponse() as response:
            location = response.getheader('Location', '')
            session = any(name.lower() == 'set-cookie' and value.startswith('metering_session=')
                          for name, value in response.getheaders())
            expected = (session and location.startswith('/') and not location.startswith('/login')
                        if trusted else not session and location == '/login?error=invalid')
            if response.status != 302 or not expected:
                raise RuntimeError('PriceTag MaaS HTTPS login did not match the expected trust result')
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--maas-image', required=True)
    parser.add_argument('--metering-image', required=True)
    parser.add_argument('--maas-tls', action='store_true',
                        help='exercise a verified HTTPS MaaS listener with compatible PriceTag')
    args = parser.parse_args()
    prefix = 'pricetag-ci-' + uuid.uuid4().hex[:12]
    containers = [prefix + '-' + role for role in ('db', 'maas', 'metering')]
    db, maas, metering = containers
    podman('network', 'create', prefix)
    try:
        network = json.loads(podman('network', 'inspect', prefix))[0]
        with tempfile.TemporaryDirectory(prefix='pricetag-image-test-') as directory:
            root = Path(directory)
            # Synthetic credentials only; nothing is published beyond loopback.
            password = secrets.token_hex(24)
            pg_env = root / 'postgres.env'
            pg_env.write_text('POSTGRES_PASSWORD=' + password + '\n')
            pg_env.chmod(0o600)
            # The image account creates its own 0700 PGDATA below a writable
            # tmpfs (root-owned on podman 5), so no chown of the mount is
            # needed; 1 GiB holds bootstrap databases plus WAL.
            podman('run', '-d', '--name', db, '--network', prefix, '--network-alias', 'db',
                   '--env-file', pg_env, '--tmpfs', '/var/lib/postgresql/data:rw,size=1g,mode=1777',
                   '-e', 'PGDATA=/var/lib/postgresql/data/pgdata', POSTGRES)
            for _ in range(90):
                if subprocess.run(['podman', 'exec', db, 'pg_isready', '-U', 'postgres'],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                    break
                time.sleep(1)
            else:
                raise RuntimeError('PostgreSQL did not become ready')
            for database in ('maas', 'metering'):
                podman('exec', db, 'createdb', '-U', 'postgres', database)
            maas_mounts, metering_mounts = [], []
            ca = None
            internal = origin(args.maas_tls)
            tls_environment = ''
            if args.maas_tls:
                source = bundle(root / 'maas-input')
                (root / TLS_DIR).mkdir(mode=0o700)
                (root / CA_DIR).mkdir(mode=0o700)
                for name in ('server.pem', 'server.key'):
                    shutil.copyfile(source / name, root / TLS_DIR / name)
                    (root / TLS_DIR / name).chmod(0o600)
                ca = source / 'ca.pem'
                mounted_ca = root / CA_DIR / 'ca.pem'
                shutil.copyfile(bundle(root / 'wrong-ca') / 'ca.pem', mounted_ca)
                maas_mounts = mount_options(root, 'maas')
                metering_mounts = mount_options(root, 'metering')
                tls_environment = ''.join(f'{key}={value}\n' for key, value in server_tls().items())
            maas_env = root / 'maas.env'
            # Synthetic credentials only; the env file is read client-side by
            # podman, so it never needs to be readable inside a container.
            maas_env.write_text(f'DATABASE_URL=postgres://postgres:{password}@db:5432/maas?sslmode=disable\n'
                                'TENANT_NAME=models-as-a-service\nAPI_KEY_MAX_EXPIRATION_DAYS=90\n'
                                'MAAS_DEPLOYMENT_PROFILE=enmaas\nMAAS_SUBSCRIPTION_MODE=standalone\n'
                                'MAAS_ADMIN_USERS=admin\nMETRICS_SECURE=false\nADDRESS=0.0.0.0:8080\n'
                                + tls_environment)
            maas_env.chmod(0o600)
            common = ['--network', prefix, '--read-only', '--cap-drop', 'all',
                      '--security-opt', 'no-new-privileges', '--user', '1001:1001',
                      '-p', '127.0.0.1::8080']
            podman('run', '-d', '--name', maas, *common, '--network-alias', MAAS_HOST,
                   '--env-file', maas_env, *maas_mounts, args.maas_image)
            maas_url = origin(args.maas_tls, podman('port', maas, '8080/tcp'))
            import runpy
            runpy.run_path(str(Path(__file__).resolve().parents[2] / 'scripts/pricetag/maas-ready.py'))['verify'](maas_url, ca=ca)
            env = root / 'metering.env'
            tls_metering = ''
            if args.maas_tls:
                tls_metering = ('MAAS_API_CA_FILE=/etc/pricetag-maas-ca/ca.pem\nDEPLOYMENT_MODE=standalone\n'
                                f'MANAGEMENT_PUBLIC_ORIGIN={METERING_ORIGIN}\n'
                                f'MANAGEMENT_API_SECRET={secrets.token_hex(32)}\n')
            env.write_text(f'DATABASE_URL=postgres://postgres:{password}@db:5432/metering?sslmode=disable\n'
                           'M2M_AUTH_REQUIRED=true\nM2M_SHARED_SECRET=' + secrets.token_hex(32) + '\n'
                           'SESSION_SECRET=' + secrets.token_hex(32) + '\n'
                           f'MAAS_VALIDATE_URL={internal}{VALIDATE_PATH}\n'
                           f'MAAS_API_URL={internal}\nKEY_SERVICE_URL={internal}\n'
                           + tls_metering)
            env.chmod(0o600)
            podman('run', '-d', '--name', metering, *common, '--env-file', env, *metering_mounts, args.metering_image)
            metering_url = 'http://' + podman('port', metering, '8080/tcp')
            ready(metering_url + '/ready')
            if status(metering_url + '/api/v1/events', b'{}') != 401:
                raise RuntimeError('Metering accepted a request without machine credentials')
            if args.maas_tls:
                key_file = root / 'recipient.key'
                maas_key = Path(__file__).resolve().parents[2] / 'scripts/pricetag/maas-key'
                subprocess.run([sys.executable, maas_key, 'create', '--subject', 'tls-smoke',
                                '--url', maas_url, '--ca', ca, '--output', key_file],
                               check=True, stdout=subprocess.DEVNULL)
                key = key_file.read_text().strip()
                verify_metering_login(metering_url, key, trusted=False)
                shutil.copyfile(ca, mounted_ca)
                podman('restart', metering)
                metering_url = 'http://' + podman('port', metering, '8080/tcp')
                ready(metering_url + '/ready')
                verify_metering_login(metering_url, key, trusted=True)
                print('PASS: PriceTag MaaS HTTPS rejected the wrong CA and authenticated with the trusted CA')
            # Both services migrate their databases at startup, without Kubernetes.
            for database in ('maas', 'metering'):
                count = podman('exec', db, 'psql', '-U', 'postgres', '-d', database, '-Atc',
                               "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
                if int(count) == 0:
                    raise RuntimeError(database + ' migrations created no tables')
            print('PASS: standalone readiness, database migrations and metering authentication')
    except Exception:
        for container in containers:
            subprocess.run(['podman', 'logs', '--tail', '30', container], check=False)
        raise
    finally:
        for container in reversed(containers):
            subprocess.run(['podman', 'rm', '-f', container], check=False, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        subprocess.run(['podman', 'network', 'rm', prefix], check=False, stdout=subprocess.DEVNULL)


if __name__ == '__main__':
    main()
