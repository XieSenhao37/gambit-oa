#!/usr/bin/env python3
"""Apply only the reviewed point lottery prize and draw tables to the explicitly verified test database.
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
SQL = ROOT.parent / 'GambitServer/sql/20261203_point_lottery.sql'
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
names=['point_lottery_prizes','point_lottery_draws']
if len(statements)!=2 or any(not re.match(r'^CREATE TABLE IF NOT EXISTS `?'+n+r'`?\s*\(',s,re.I) for n,s in zip(names,statements)):
    sys.exit('MIGRATION_BLOCKED: unexpected schema statement')
if any(word in clean.upper() for word in ('DROP TABLE','TRUNCATE','DELETE FROM','INSERT INTO','UPDATE ','ALTER TABLE')):
    sys.exit('MIGRATION_BLOCKED: business-data mutation')
expected={
 'point_lottery_prizes':{'id','created_at','updated_at','deleted_at','name','prize_type','coupon_promotion_id','weight','stock','issued_count','sort','status'},
 'point_lottery_draws':{'id','created_at','open_id','request_key','cost_points','prize_id','prize_name','prize_type','coupon_promotion_id','coupon_record_id','nick_name','avatar'},
}
engine=create_engine(os.environ['DATABASE_URL'], echo=False)
with engine.connect() as conn:
    if conn.execute(text('SELECT DATABASE()')).scalar()!='gambit': sys.exit('MIGRATION_BLOCKED: database mismatch')
    inspector=inspect(conn)
    print(json.dumps({'Preflight':'passed','Target':'Guangzhou test database:21085/gambit','Exists':{n:inspector.has_table(n) for n in names},'SchemaSHA256':payload['SHA256']},ensure_ascii=True),flush=True)
    if payload['Apply']:
        for statement in statements:
            conn.exec_driver_sql(statement)
        conn.commit()
        inspector=inspect(conn)
        for name in names:
            columns={c['name'] for c in inspector.get_columns(name)}
            primary=inspector.get_pk_constraint(name).get('constrained_columns',[])
            if columns!=expected[name] or primary!=['id']:
                sys.exit('MIGRATION_FAILED: table shape mismatch '+name)
        indexes=inspector.get_indexes('point_lottery_draws')
        if not any(i['name']=='uq_point_lottery_draw_open_request' and i.get('unique') and i['column_names']==['open_id','request_key'] for i in indexes):
            sys.exit('MIGRATION_FAILED: request key unique index missing')
        counts={n:conn.execute(text('SELECT COUNT(*) FROM '+n)).scalar() for n in names}
        print(json.dumps({'Migration':'verified','RowCounts':counts,'ExistingBusinessDataChanged':False},ensure_ascii=True),flush=True)
engine.dispose()
'''

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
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
