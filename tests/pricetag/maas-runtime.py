#!/usr/bin/env python3
"""Readiness must require the complete standalone management contract."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import urllib.error

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('maas_ready', ROOT / 'scripts/pricetag/maas-ready.py')
ready = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ready)


def response(body, status=200):
    value = io.StringIO(json.dumps(body))
    value.status = status
    return value


class Readiness(unittest.TestCase):
    def test_owner_scoped_read_only_probe(self):
        client = Mock()
        client.open.side_effect = [response({'status': 'healthy'}), response({'dryRun': True, 'revokedCount': 0})]
        with patch.object(ready.urllib.request, 'build_opener', return_value=client):
            ready.verify()
        request = client.open.call_args.args[0]
        self.assertEqual(request.full_url, 'http://127.0.0.1:18086/v1/api-keys/bulk-revoke')
        self.assertEqual(json.loads(request.data), {'username': 'enmaas-readiness-probe', 'dryRun': True})
        self.assertEqual(request.get_header('X-maas-username'), 'enmaas-readiness-probe')
        self.assertNotIn('admin', request.get_header('X-maas-group'))

    def test_healthy_service_with_missing_or_invalid_contract_is_rejected(self):
        for failure in (urllib.error.HTTPError('http://localhost', 404, 'missing', {}, None),
                        response({'revokedCount': 0}), response({'dryRun': True, 'revokedCount': True}),
                        response({'dryRun': True, 'revokedCount': '0'}),
                        response({'dryRun': True, 'revokedCount': -1}), response([]), response(None)):
            with self.subTest(failure=type(failure).__name__):
                client = Mock()
                client.open.side_effect = [response({}), failure]
                with patch.object(ready.urllib.request, 'build_opener', return_value=client):
                    with self.assertRaisesRegex(ValueError, 'required bulk-revocation'):
                        ready.verify()

    def test_health_failure_never_probes_management(self):
        client = Mock()
        client.open.side_effect = OSError('synthetic')
        with patch.object(ready.urllib.request, 'build_opener', return_value=client), patch.object(ready.time, 'sleep'):
            with self.assertRaisesRegex(ValueError, 'left running'):
                ready.verify(attempts=2)
        self.assertEqual(client.open.call_count, 2)

    def test_existing_service_wait_does_not_require_new_management_routes(self):
        client = Mock()
        client.open.side_effect = [response({})]
        with patch.object(ready.urllib.request, 'build_opener', return_value=client):
            ready.verify(health_only=True)
        self.assertEqual(client.open.call_count, 1)

    def test_start_does_not_interrupt_migration_on_retry(self):
        source = (ROOT / 'scripts/pricetag/start').read_text()
        block = source[source.index('maas_state='):source.index('if [[ "${external_database}" == 1 ]]; then',
                       source.index('maas_state='))]
        for state, health, restarted in (('active', 1, False), ('activating', 1, False),
                                         ('active', 0, True), ('inactive', 1, True),
                                         ('failed', 1, True), ('deactivating', 0, False)):
            with self.subTest(state=state, health=health), tempfile.TemporaryDirectory() as directory:
                script = Path(directory) / 'start.sh'
                script.write_text('set -eu\nSCRIPT_DIR=/unused\n'
                    f'as_service() {{ case "$*" in *show*) echo {state};; *restart*) echo RESTART;; esac; }}\n' +
                    f'python3() {{ case "$*" in *--health-only*) return {health};; *) return 0;; esac; }}\n'
                    'die() { exit 1; }\n' + block)
                result = subprocess.run(['bash', str(script)], capture_output=True, text=True)
                self.assertEqual('RESTART' in result.stdout, restarted)
                self.assertEqual(result.returncode == 0, restarted)

    def test_schema_check_requires_clean_version_and_valid_index(self):
        for condition in ('version=6', 'NOT dirty', 'i.indisvalid', 'current_schema()', 'idx_api_keys_labels_gin'):
            self.assertIn(condition, ready.SCHEMA_SQL)
        self.assertNotIn('CREATE', ready.SCHEMA_SQL)


if __name__ == '__main__':
    unittest.main()
