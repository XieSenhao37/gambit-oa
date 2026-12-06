#!/usr/bin/env python3
"""Add point_transactions.store_id and store_point_quota_ledgers on the explicitly verified test database.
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
SQL = ROOT.parent / 'GambitServer/sql/20261206_store_point_quota.sql'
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
    sys.exit('MIGRATION_BLOCKED: business-data mutation')

statements = [s.strip() for s in clean.split(';') if s.strip()]
if len(statements) != 3:
    sys.exit('MIGRATION_BLOCKED: expected 3 DDL statements')

add_col_stmt, add_idx_stmt, create_tbl_stmt = statements
if add_col_stmt != "ALTER TABLE `point_transactions` ADD COLUMN `store_id` INT NULL DEFAULT NULL COMMENT '归属门店ID：>0为实体门店，0为总部，NULL为未指定' AFTER `account_id`":
    sys.exit('MIGRATION_BLOCKED: unexpected add-column statement')
if add_idx_stmt != 'ALTER TABLE `point_transactions` ADD KEY `idx_point_transactions_store_created` (`store_id`, `created_at`)':
    sys.exit('MIGRATION_BLOCKED: unexpected add-index statement')
if not re.match(r'^CREATE TABLE IF NOT EXISTS `store_point_quota_ledgers`\s*\(', create_tbl_stmt, re.I):
    sys.exit('MIGRATION_BLOCKED: unexpected create-table statement')

expected_ledger_cols = {
    'id', 'store_id', 'entry_type', 'points', 'amount_cents',
    'target_month', 'payment_ref', 'remark', 'request_key',
    'operator_user_id', 'created_at', 'updated_at', 'deleted_at',
}

engine = create_engine(os.environ['DATABASE_URL'], echo=False)
with engine.connect() as conn:
    if conn.execute(text('SELECT DATABASE()')).scalar() != 'gambit':
        sys.exit('MIGRATION_BLOCKED: database mismatch')
    inspector = inspect(conn)
    if not inspector.has_table('point_transactions'):
        sys.exit('MIGRATION_BLOCKED: missing prerequisite table point_transactions')
    pt_cols = {c['name'] for c in inspector.get_columns('point_transactions')}
    pt_indexes = {i['name']: i for i in inspector.get_indexes('point_transactions')}
    has_store_id = 'store_id' in pt_cols
    has_store_idx = 'idx_point_transactions_store_created' in pt_indexes
    has_ledger_table = inspector.has_table('store_point_quota_ledgers')
    pt_count_before = conn.execute(text('SELECT COUNT(*) FROM point_transactions')).scalar()
    ledger_count_before = conn.execute(text('SELECT COUNT(*) FROM store_point_quota_ledgers')).scalar() if has_ledger_table else 0
    print(json.dumps({
        'Preflight': 'passed',
        'Target': 'Guangzhou test database:21085/gambit',
        'HasPointTransactionStoreId': has_store_id,
        'HasPointTransactionStoreIndex': has_store_idx,
        'HasStorePointQuotaLedgersTable': has_ledger_table,
        'PointTransactionsCountBefore': pt_count_before,
        'StorePointQuotaLedgersCountBefore': ledger_count_before,
        'SchemaSHA256': payload['SHA256'],
    }, ensure_ascii=True), flush=True)
    if payload['Apply']:
        if not has_store_id:
            conn.exec_driver_sql(add_col_stmt)
        if not has_store_idx:
            conn.exec_driver_sql(add_idx_stmt)
        if not has_ledger_table:
            conn.exec_driver_sql(create_tbl_stmt)
        conn.commit()
        inspector = inspect(conn)
        pt_cols_after = {c['name']: c for c in inspector.get_columns('point_transactions')}
        if 'store_id' not in pt_cols_after or not pt_cols_after['store_id'].get('nullable', False):
            sys.exit('MIGRATION_FAILED: store_id column spec mismatch on point_transactions')
        pt_indexes_after = {i['name']: i for i in inspector.get_indexes('point_transactions')}
        idx = pt_indexes_after.get('idx_point_transactions_store_created')
        if not idx or idx.get('column_names') != ['store_id', 'created_at']:
            sys.exit('MIGRATION_FAILED: idx_point_transactions_store_created missing or mismatch')
        if not inspector.has_table('store_point_quota_ledgers'):
            sys.exit('MIGRATION_FAILED: store_point_quota_ledgers missing')
        ledger_cols = {c['name'] for c in inspector.get_columns('store_point_quota_ledgers')}
        pk = inspector.get_pk_constraint('store_point_quota_ledgers').get('constrained_columns', [])
        if ledger_cols != expected_ledger_cols or pk != ['id']:
            sys.exit('MIGRATION_FAILED: store_point_quota_ledgers table shape mismatch')
        ledger_indexes = {i['name']: i for i in inspector.get_indexes('store_point_quota_ledgers')}
        uk = ledger_indexes.get('uk_store_point_quota_request_key')
        if not uk or not uk.get('unique') or uk.get('column_names') != ['request_key']:
            sys.exit('MIGRATION_FAILED: uk_store_point_quota_request_key missing')
        pt_count_after = conn.execute(text('SELECT COUNT(*) FROM point_transactions')).scalar()
        if pt_count_after != pt_count_before:
            sys.exit('MIGRATION_FAILED: point_transactions row count changed')
        ledger_count_after = conn.execute(text('SELECT COUNT(*) FROM store_point_quota_ledgers')).scalar()
        print(json.dumps({
            'Migration': 'verified',
            'PointTransactionsCount': pt_count_after,
            'StorePointQuotaLedgersCount': ledger_count_after,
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
    sql = SQL.read_text(encoding='utf-8')
    payload = {'SQL': sql, 'SHA256': hashlib.sha256(sql.encode('utf-8')).hexdigest(), 'Apply': args.apply}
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
