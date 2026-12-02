#!/usr/bin/env python3
"""Verify MaaS's concurrent index after its embedded startup migrations."""
import importlib.machinery
import importlib.util
from pathlib import Path
import subprocess
import sys

loader = importlib.machinery.SourceFileLoader(
    'pricetag_schema_client', str(Path(__file__).with_name('external-database')))
spec = importlib.util.spec_from_loader(loader.name, loader)
client = importlib.util.module_from_spec(spec)
loader.exec_module(client)

INDEX_QUERY = ("SELECT i.indisvalid FROM pg_index i"
               " JOIN pg_class c ON i.indexrelid = c.oid"
               " JOIN pg_namespace n ON n.oid = c.relnamespace"
               " WHERE n.nspname = current_schema() AND c.relname = 'idx_api_keys_labels_gin'")


def verify(directory=Path('/etc/praxis-pricetag')):
    if (directory / 'external-maas-db.env').is_file():
        result = client.psql(directory / 'external-maas-db.env', command=INDEX_QUERY)
    else:
        result = subprocess.run(client.service_prefix() + [
            'podman', 'exec', 'pricetag-db', 'psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1',
            '-U', 'maas', '-d', 'maas', '-c', INDEX_QUERY],
            cwd='/tmp', check=True, text=True, stdout=subprocess.PIPE, timeout=30).stdout.strip()
    if result.strip() != 't':
        raise RuntimeError('idx_api_keys_labels_gin is missing or invalid after migration; '
                           'REINDEX INDEX CONCURRENTLY idx_api_keys_labels_gin repairs it')


if __name__ == '__main__':
    try:
        verify()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print('MaaS schema verification failed: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
