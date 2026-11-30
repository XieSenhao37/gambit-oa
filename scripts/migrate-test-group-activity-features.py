#!/usr/bin/env python3
"""Apply the reviewed group activity fee/location columns and Run Club type to test only."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT.parent / 'GambitServer/sql/20261130_group_activity_fee_location_type.sql'
REMOTE = r'''
import hashlib, json, os, re, sys
from urllib.parse import urlsplit
from sqlalchemy import create_engine, text, inspect
payload=json.load(sys.stdin)
u=urlsplit(os.environ.get('DATABASE_URL',''))
base=os.environ.get('GAMBIT_SERVER_BASE_URL','').rstrip('/')
if not (u.scheme=='mysql+pymysql' and u.hostname=='gz-cynosdbmysql-grp-n55s87kv.sql.tencentcdb.com' and u.port==21085 and u.path=='/gambit' and base=='https://test-golang-137415-10-1301993689.sh.run.tcloudbase.com'):
    sys.exit('MIGRATION_BLOCKED: target differs from the authorized test environment')
sql=payload['SQL']
if hashlib.sha256(sql.encode()).hexdigest()!=payload['SHA256']:
    sys.exit('MIGRATION_BLOCKED: schema checksum differs')
clean=re.sub(r'(?m)^--[^\n]*','',sql)
statements=[s.strip() for s in clean.split(';') if s.strip()]
prefixes=[
    'SET @group_activity_new_columns',
    'SET @group_activity_ddl',
    'PREPARE group_activity_stmt',
    'EXECUTE group_activity_stmt',
    'DEALLOCATE PREPARE group_activity_stmt',
    'INSERT INTO `group_activity_types`',
    'SELECT `column_name`',
    'SELECT `id`, `name`, `status`, `sort`',
]
if len(statements)!=len(prefixes) or any(not s.upper().startswith(p.upper()) for s,p in zip(statements,prefixes)):
    sys.exit('MIGRATION_BLOCKED: unexpected schema/data statements')
if any(word in clean.upper() for word in ('DROP TABLE','TRUNCATE','DELETE FROM')):
    sys.exit('MIGRATION_BLOCKED: destructive statement')
engine=create_engine(os.environ['DATABASE_URL'], echo=False)
with engine.connect() as conn:
    if conn.execute(text('SELECT DATABASE()')).scalar()!='gambit': sys.exit('MIGRATION_BLOCKED: database mismatch')
    inspector=inspect(conn)
    if not inspector.has_table('group_activities') or not inspector.has_table('group_activity_types'):
        sys.exit('MIGRATION_BLOCKED: expected group activity tables are missing')
    before_columns={c['name'] for c in inspector.get_columns('group_activities')}
    before_type=conn.execute(text('SELECT id,status,deleted_at FROM group_activity_types WHERE name=:name'), {'name':'跑团'}).mappings().first()
    print(json.dumps({'Preflight':'passed','Target':'Guangzhou test database:21085/gambit','ExistingColumnsPresent':sorted(before_columns & {'registration_payment_type','location_name','location_address','location_latitude','location_longitude'}),'RunClubRowExists':before_type is not None},ensure_ascii=True),flush=True)
    if payload['Apply']:
        for statement in statements:
            conn.exec_driver_sql(statement)
        conn.commit()
        inspector=inspect(conn)
        columns={c['name']:c for c in inspector.get_columns('group_activities')}
        expected={'registration_payment_type','location_name','location_address','location_latitude','location_longitude'}
        if not expected.issubset(columns) or str(columns['registration_payment_type'].get('default')).strip("'")!='intent_deposit':
            sys.exit('MIGRATION_FAILED: group_activities columns/default mismatch')
        run_club=conn.execute(text('SELECT id,status,deleted_at FROM group_activity_types WHERE name=:name'), {'name':'跑团'}).mappings().first()
        if not run_club or run_club['status']!=1 or run_club['deleted_at'] is not None:
            sys.exit('MIGRATION_FAILED: Run Club type is missing or disabled')
        print(json.dumps({'Migration':'verified','Columns':sorted(expected),'RunClubTypeID':run_club['id'],'ExistingActivitiesRewritten':False},ensure_ascii=True),flush=True)
engine.dispose()
'''

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true',help='apply after the default read-only test-target preflight')
    args=parser.parse_args()
    spec=importlib.util.spec_from_file_location('test_deploy',ROOT/'scripts/deploy-test-server.py')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    module.config()
    sql=SQL.read_text()
    payload={'SQL':sql,'SHA256':hashlib.sha256(sql.encode()).hexdigest(),'Apply':args.apply}
    command='docker exec -i gambit-oa-test python -c '+shlex.quote(REMOTE)
    env=dict(os.environ,LC_ALL='C',LANG='C',DISPLAY='codex',SSH_ASKPASS_REQUIRE='force',SSH_ASKPASS=str(ROOT/'scripts/ssh-askpass-test-server.sh'))
    result=subprocess.run(['ssh','-T','-o','BatchMode=no','-o','PreferredAuthentications=password','-o','NumberOfPasswordPrompts=1','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=2','-p','22','root@49.232.4.107',command],input=json.dumps(payload),text=True,env=env)
    raise SystemExit(result.returncode)

if __name__=='__main__': main()
