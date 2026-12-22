#!/usr/bin/env python3
"""Create the 22 finance_* tables on the explicitly authorized Guangzhou test database.
Default mode performs read-only preflight. Credentials remain inside the test container.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT.parent / 'GambitServer/sql/20261223_finance_system.sql'

EXPECTED_TABLES = [
    'finance_business_lines',
    'finance_card_subcategories',
    'finance_expense_categories',
    'finance_accounts',
    'finance_requests',
    'finance_documents',
    'finance_document_lines',
    'finance_payments',
    'finance_matches',
    'finance_postings',
    'finance_daily_closes',
    'finance_daily_lines',
    'finance_transfers',
    'finance_inventory_moves',
    'finance_inventory_counts',
    'finance_inventory_count_lines',
    'finance_fixed_contracts',
    'finance_attachments',
    'finance_periods',
    'finance_monthly_reports',
    'finance_store_policies',
    'finance_grants',
]

REMOTE = r'''
import hashlib, json, os, re, sys
from urllib.parse import urlsplit
from sqlalchemy import create_engine, text, inspect

payload = json.load(sys.stdin)
u = urlsplit(os.environ.get('DATABASE_URL', ''))
base = os.environ.get('GAMBIT_SERVER_BASE_URL', '').rstrip('/')
if not (
    u.scheme == 'mysql+pymysql'
    and u.hostname == 'gz-cynosdbmysql-grp-n55s87kv.sql.tencentcdb.com'
    and u.port == 21085
    and u.path == '/gambit'
    and base == 'https://test-golang-137415-10-1301993689.sh.run.tcloudbase.com'
):
    sys.exit('MIGRATION_BLOCKED: target differs from the authorized test environment')

sql = payload['SQL']
if hashlib.sha256(sql.encode()).hexdigest() != payload['SHA256']:
    sys.exit('MIGRATION_BLOCKED: schema checksum differs')

clean = re.sub(r'(?m)^--[^\n]*', '', sql)
scrubbed = re.sub(r'\bON\s+UPDATE\s+CURRENT_TIMESTAMP(?:\(\d+\))?', '', clean, flags=re.I)
if any(word in scrubbed.upper() for word in ('DROP TABLE', 'TRUNCATE', 'DELETE FROM', 'INSERT INTO', 'UPDATE ')):
    sys.exit('MIGRATION_BLOCKED: non-DDL statement detected')

statements = [s.strip() for s in clean.split(';') if s.strip()]
expected_tables = payload['ExpectedTables']
if len(statements) != len(expected_tables):
    sys.exit(f'MIGRATION_BLOCKED: expected {len(expected_tables)} DDL statements, got {len(statements)}')

for stmt in statements:
    if not re.match(r'^CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+`?finance_[a-z0-9_]+`?\s*\(', stmt, re.I):
        sys.exit(f'MIGRATION_BLOCKED: unexpected statement prefix: {stmt[:80]}')

engine = create_engine(os.environ['DATABASE_URL'], echo=False)
with engine.connect() as conn:
    if conn.execute(text('SELECT DATABASE()')).scalar() != 'gambit':
        sys.exit('MIGRATION_BLOCKED: database mismatch')
    inspector = inspect(conn)
    existing_before = sorted(t for t in expected_tables if inspector.has_table(t))
    missing_before = sorted(t for t in expected_tables if not inspector.has_table(t))
    print(json.dumps({
        'Preflight': 'passed',
        'Target': 'Guangzhou test database:21085/gambit',
        'ExistingCountBefore': len(existing_before),
        'MissingCountBefore': len(missing_before),
        'SchemaSHA256': payload['SHA256'],
    }, ensure_ascii=True), flush=True)
    if payload['Apply']:
        for stmt in statements:
            conn.exec_driver_sql(stmt)
        conn.commit()
        inspector = inspect(conn)
        missing_after = sorted(t for t in expected_tables if not inspector.has_table(t))
        if missing_after:
            sys.exit(f'MIGRATION_FAILED: missing tables after apply: {missing_after}')
        print(json.dumps({
            'Migration': 'verified',
            'TablesReady': len(expected_tables),
            'MissingAfter': [],
            'ExistingBusinessDataChanged': False,
        }, ensure_ascii=True), flush=True)
engine.dispose()
'''


def load_deploy_config():
    spec = importlib.util.spec_from_file_location('deploy_test_server', ROOT / 'scripts/deploy-test-server.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.config()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Apply CREATE TABLE IF NOT EXISTS statements')
    args = parser.parse_args()
    load_deploy_config()
    sql = SQL.read_text(encoding='utf-8')
    payload = json.dumps({
        'SQL': sql,
        'SHA256': hashlib.sha256(sql.encode()).hexdigest(),
        'ExpectedTables': EXPECTED_TABLES,
        'Apply': args.apply,
    })
    remote_cmd = 'docker exec -i gambit-oa-test python3 -c ' + shlex.quote(REMOTE)
    env = dict(os.environ, LC_ALL='C', LANG='C', DISPLAY='codex', SSH_ASKPASS_REQUIRE='force',
               SSH_ASKPASS=str(ROOT / 'scripts/ssh-askpass-test-server.sh'))
    res = subprocess.run([
        'ssh', '-T', '-o', 'BatchMode=no', '-o', 'PreferredAuthentications=password',
        '-o', 'NumberOfPasswordPrompts=1', '-o', 'StrictHostKeyChecking=yes',
        '-o', 'ConnectTimeout=15', '-p', '22', 'root@49.232.4.107', remote_cmd
    ], input=payload, text=True, env=env)
    raise SystemExit(res.returncode)


if __name__ == '__main__':
    main()
