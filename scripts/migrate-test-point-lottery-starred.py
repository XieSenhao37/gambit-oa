#!/usr/bin/env python3
"""Add is_starred columns to point_lottery_prizes and point_lottery_draws on the explicitly verified test database.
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
SQL = ROOT.parent / 'GambitServer/sql/20261204_point_lottery_starred.sql'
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
statements = [s.strip() for s in clean.split(';') if s.strip()]
names = ['point_lottery_prizes', 'point_lottery_draws']
expected_statements = [
    'ALTER TABLE `point_lottery_prizes` ADD COLUMN `is_starred` TINYINT NOT NULL DEFAULT 0 AFTER `status`',
    'ALTER TABLE `point_lottery_draws` ADD COLUMN `is_starred` TINYINT NOT NULL DEFAULT 0 AFTER `prize_type`',
]
if statements != expected_statements:
    sys.exit('MIGRATION_BLOCKED: unexpected schema statement')

engine = create_engine(os.environ['DATABASE_URL'], echo=False)
with engine.connect() as conn:
    if conn.execute(text('SELECT DATABASE()')).scalar() != 'gambit':
        sys.exit('MIGRATION_BLOCKED: database mismatch')
    inspector = inspect(conn)
    has_starred = {}
    counts_before = {}
    for n in names:
        if not inspector.has_table(n):
            sys.exit('MIGRATION_BLOCKED: missing table ' + n)
        cols = {c['name'] for c in inspector.get_columns(n)}
        has_starred[n] = 'is_starred' in cols
        counts_before[n] = conn.execute(text('SELECT COUNT(*) FROM ' + n)).scalar()
    print(json.dumps({
        'Preflight': 'passed',
        'Target': 'Guangzhou test database:21085/gambit',
        'HasIsStarred': has_starred,
        'RowCountsBefore': counts_before,
        'SchemaSHA256': payload['SHA256'],
    }, ensure_ascii=True), flush=True)
    if payload['Apply']:
        for n, statement in zip(names, statements):
            if not has_starred[n]:
                conn.exec_driver_sql(statement)
        conn.commit()
        inspector = inspect(conn)
        verified_cols = {}
        counts_after = {}
        for n in names:
            cols = {c['name']: c for c in inspector.get_columns(n)}
            if 'is_starred' not in cols:
                sys.exit('MIGRATION_FAILED: is_starred missing on ' + n)
            col = cols['is_starred']
            if str(col.get('default')) not in ('0', "'0'") or col.get('nullable', True):
                sys.exit('MIGRATION_FAILED: is_starred column spec mismatch on ' + n)
            verified_cols[n] = True
            counts_after[n] = conn.execute(text('SELECT COUNT(*) FROM ' + n)).scalar()
            if counts_after[n] != counts_before[n]:
                sys.exit('MIGRATION_FAILED: row count changed on ' + n)
        print(json.dumps({
            'Migration': 'verified',
            'VerifiedIsStarred': verified_cols,
            'RowCounts': counts_after,
            'ExistingBusinessDataChanged': False,
        }, ensure_ascii=True), flush=True)
engine.dispose()
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('test_deploy', ROOT / 'scripts/deploy-test-server.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.config()
    sql = SQL.read_text()
    payload = {'SQL': sql, 'SHA256': hashlib.sha256(sql.encode()).hexdigest(), 'Apply': args.apply}
    command = 'docker exec -i gambit-oa-test python -c ' + shlex.quote(REMOTE)
    env = dict(
        os.environ,
        LC_ALL='C',
        LANG='C',
        DISPLAY='codex',
        SSH_ASKPASS_REQUIRE='force',
        SSH_ASKPASS=str(ROOT / 'scripts/ssh-askpass-test-server.sh'),
    )
    result = subprocess.run(
        [
            'ssh', '-T', '-o', 'BatchMode=no', '-o', 'PreferredAuthentications=password',
            '-o', 'NumberOfPasswordPrompts=1', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=2',
            '-p', '22', 'root@49.232.4.107', command,
        ],
        input=json.dumps(payload),
        text=True,
        env=env,
    )
    raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
