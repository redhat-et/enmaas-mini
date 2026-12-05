#!/usr/bin/env python3
"""Verify the standalone key-service runtime before bootstrapping users."""
import argparse
import json
import time
import urllib.error
import urllib.request

SCHEMA_SQL = """SELECT EXISTS (SELECT 1 FROM schema_migrations WHERE version=6 AND NOT dirty)
AND EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON i.indexrelid=c.oid
JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=current_schema()
AND c.relname='idx_api_keys_labels_gin' AND i.indisvalid)"""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verify(url='http://127.0.0.1:18086', attempts=60, health_only=False):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    for _ in range(attempts):
        try:
            with opener.open(url + '/health', timeout=2) as response:
                if response.status == 200:
                    break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise ValueError('MaaS API did not become ready; the service was left running')
    if health_only:
        return
    # This owner-scoped dry-run does not create identities/keys or revoke any.
    subject = 'enmaas-readiness-probe'
    req = urllib.request.Request(url + '/v1/api-keys/bulk-revoke', method='POST',
        data=json.dumps({'username': subject, 'dryRun': True}).encode(),
        headers={'Content-Type': 'application/json', 'X-MaaS-Username': subject,
                 'X-MaaS-Group': '["system:authenticated"]'})
    try:
        with opener.open(req, timeout=5) as response:
            result = json.load(response)
            if (response.status != 200 or not isinstance(result, dict)
                    or result.get('dryRun') is not True
                    or type(result.get('revokedCount')) is not int
                    or result['revokedCount'] < 0):
                raise ValueError('MaaS bulk-revocation dry-run contract is unavailable')
    except (OSError, ValueError):
        raise ValueError('MaaS image does not provide the required bulk-revocation contract; no user bootstrap performed') from None


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--schema-sql', action='store_true')
    parser.add_argument('--health-only', action='store_true',
                        help='wait for an already running service before restarting it')
    args = parser.parse_args()
    if args.schema_sql:
        print(SCHEMA_SQL)
    else:
        try:
            verify(health_only=args.health_only)
        except ValueError as error:
            raise SystemExit(str(error)) from None
