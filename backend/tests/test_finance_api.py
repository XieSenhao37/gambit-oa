import hashlib
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from sqlalchemy import text

from app import create_app, db
from app.models import Store, User, PayOrder, RefundRequest
from app.security.models import StaffAccount, StaffGrant, OASession
from app.settlement.models import SettlementEntry
from app.utils.crypto import encrypt_phone

ROOT = '/admin_api/finance/v1/'
STAMP = datetime(2026, 12, 10, 10)
INVENTORY = dict(Opening=300, Receipts=500, Returns=100, TransferIn=200, TransferOut=50,
                 Prizes=50, Losses=0, Closing=600, COGS=200, InventoryStatus='counted', CountID=5)


class FinanceTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(dict(TESTING=True, OA_LOGIN_MODE='sms', SQLALCHEMY_DATABASE_URI='sqlite://',
            GAMBIT_SERVER_BASE_URL='https://isolated.invalid', GAMBIT_INTERNAL_TOKEN='secret'))
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        db.session.add_all([Store(id=i, code=str(i), name=f'店{i}') for i in (1, 2, 3)])
        db.session.add_all([User(id=7, open_id='staff'),
            StaffAccount(user_id=7, phone_cipher=encrypt_phone('13800138001'),
                         enabled=True, headquarters=False, version=1),
            StaffGrant(user_id=7, store_id=1, role='manager'),
            StaffGrant(user_id=7, store_id=2, role='worker'),
            OASession(token_digest=hashlib.sha256(b'test').hexdigest(), user_id=7,
                      account_version=1, expires_at=datetime.utcnow()+timedelta(hours=1))])
        db.session.commit()
        self.client = self.app.test_client()
        self.headers = {'Authorization':'Bearer test','X-Store-ID':'2','X-Gambit-Staff-ID':'99',
                        'X-Gambit-Role':'founder','X-GAMBIT-INTERNAL-TOKEN':'fake','X-Gambit-Store-ID':'3'}
        mock = patch('app.api.v1.finance.requests.request')
        self.send = mock.start()
        self.addCleanup(mock.stop)
        self.send.return_value.json.return_value = {'Code':0,'Data':{}}

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_roles_and_spoofing(self):
        self.assertEqual(self.client.get(ROOT+'dashboard').status_code, 401)
        self.client.get(ROOT+'overview?Role=founder', headers=self.headers)
        self.assertEqual(self.send.call_args.kwargs['headers'], {'X-Gambit-Staff-ID':'7',
            'X-Gambit-Role':'worker','X-Gambit-Store-ID':'2','X-GAMBIT-INTERNAL-TOKEN':'secret'})
        self.assertNotIn('Role', self.send.call_args.kwargs['params'])
        self.headers['X-Store-ID'] = '1'
        self.client.post(ROOT+'periods/store-submit', json={'StaffID':1,'Role':'hq','Month':'2026-12'},
                         headers=self.headers)
        self.assertEqual(self.send.call_args.kwargs['headers']['X-Gambit-Role'], 'manager')
        self.assertEqual(self.send.call_args.kwargs['json'], {'Month':'2026-12','StoreID':1})
        db.session.get(StaffAccount,7).headquarters = True
        db.session.commit()
        for path, role in [('payouts','founder'), ('periods/close','founder'),
                           ('dictionaries','founder'), ('contracts','hq')]:
            self.assertEqual(self.client.post(ROOT+path,json={},headers=self.headers).status_code,200)
            self.assertEqual(self.send.call_args.kwargs['headers']['X-Gambit-Role'],role)

    def test_writes_denied(self):
        for sid in (2, 1):
            self.headers['X-Store-ID'] = str(sid)
            for path in ['periods/close','policy','dictionaries','payouts','contracts'] + (
                    ['documents/review','transfers','periods/store-submit','inventory/counts'] if sid == 2 else []):
                self.assertEqual(self.client.post(ROOT+path, headers=self.headers,json={}).status_code,403)
        self.assertEqual(self.client.post(ROOT+'transfers',json={'ToStoreID':2},headers=self.headers).status_code,403)
        self.assertEqual(self.client.post(ROOT+'unknown',json={},headers=self.headers).status_code,404)
        self.send.assert_not_called()

    def mock_go(self, method, url, **kw):
        reports = [dict(INVENTORY, StoreID=sid, Status='open', Income=1200, Expenses=50,
                        Automatic={'Total':1000}, AccountBalances={'1':100}, NetCashFlow=80,
                        Debt=5, EmployeePayable=6, Deposit=30, Prepaid=120) for sid in (1,2,3)]
        reports[2].update(InventoryStatus='pending_count', COGS=None, Closing=None)
        data = {'catalog':{'accounts':[dict(ID=1,Name='现金',Kind='cash')]}, 'overview':reports,
                'periods':[dict(StoreID=i, Status='open') for i in (1,2,3)],
                'inventory':{'Inventory':INVENTORY}}[url.split('/')[-1]]
        res = Mock()
        res.json.return_value = {'Code':0, 'Data':data}
        return res

    def fixture(self):
        for query in """
        CREATE TABLE game_service_movements(id,store_id,created_at,service_amount,deposit_amount);
        INSERT INTO game_service_movements VALUES(1,1,'2026-12-02',70,9999);
        CREATE TABLE retail_orders(id,store_id,status,paid_at,amount);
        CREATE TABLE retail_after_sale_lines(after_sale_id,order_line_id,amount);
        CREATE TABLE retail_after_sales(id,store_id,refund_request_id);
        CREATE TABLE retail_order_lines(id,order_id,amount,category_id);
        CREATE TABLE retail_categories(id,name);
        INSERT INTO retail_categories VALUES(1,'拼豆');
        INSERT INTO retail_orders VALUES(1,1,'completed','2026-12-03',100);
        INSERT INTO retail_order_lines VALUES(1,1,100,1);
        INSERT INTO retail_after_sales VALUES(1,1,1);
        INSERT INTO retail_after_sale_lines VALUES(1,1,35);
        CREATE TABLE finance_postings(id,store_id,month,business_line_id,expense_category_id,card_subcategory_id,
            document_id,daily_close_id,transfer_id,amount,debit,credit);
        CREATE TABLE finance_documents(id,source,account_id,method,store_id,kind,status,month);
        CREATE TABLE finance_daily_closes(id,store_id,biz_date,source,terminal,shift,raw_amount,
            covered_amount,net_amount,account_id,method);
        INSERT INTO finance_postings SELECT 1,id,'2026-12',5,0,7,0,1,0,200,'cash','income' FROM stores;
        INSERT INTO finance_postings SELECT 2,id,'2026-12',2,2,0,1,0,0,50,'expense','cash' FROM stores
        """.strip().split(';'):
            db.session.execute(text(query))
        db.session.add_all([PayOrder(id=1, store_id=1, pay_end_time=STAMP, pay_type=4, pay_status=1,
            amount=900, wechat_amount=600, wallet_amount=300, total_amount=5000, catering_id=44, open_id='x'),
            PayOrder(id=2, store_id=1, pay_end_time=datetime(2026,11,10), pay_type=0, pay_status=3,
            amount=100, wechat_amount=100, wechat_refund_amount=100, play_order_id=99, open_id='x'),
            RefundRequest(id=1, status='refunded', refunded_at=STAMP, open_id='x', amount=35,
                          pay_order_id=3, order_id=1, order_type='retail'),
            RefundRequest(id=2, status='refunded', refunded_at=STAMP, open_id='x', amount=100,
                          pay_order_id=2, order_id=99, order_type='play')])
        for kind, amount in [('wallet',240), ('month_card',140), ('point_cost',88888)]:
            db.session.add(SettlementEntry(event_at=STAMP,month='2026-12',biz_key=kind,kind=kind,
                reference='pay:1',payer_id=0,receiver_id=1,amount=amount,detail=''))
        db.session.commit()
        self.send.side_effect = self.mock_go

    def test_worker_comparison_and_net_profit(self):
        self.fixture()
        result = self.client.get(ROOT+'dashboard?Scope=compare&Month=2026-12',headers=self.headers).json['Data']
        self.assertEqual(result['Warnings'],[])
        a,b,c = result['Stores']
        self.assertEqual(a['Businesses'][1]['Income'],840)
        self.assertEqual(a['Businesses'][2]['Income'],65)
        self.assertEqual(a['Income'],840+140+70+65-100+200)
        self.assertEqual(a['Profit'],a['Income']-250)
        self.assertEqual(a['Available'],100)
        self.assertEqual(c['InventoryStatus'],'pending_count')
        self.assertIsNone(c['Profit'])
        self.assertIsNone(result['Summary']['Profit'])
        self.assertEqual(result['Summary']['InventoryStatus'],'pending_count')
        self.assertEqual(result['Summary']['Income'],a['Income']+400)
        detail = self.client.get(ROOT+'dashboard?Scope=store&StoreId=1&Month=2026-12&Metric=Profit',
                                 headers=self.headers).json['Data']['Details']
        self.assertEqual(sum(r['Amount'] for r in detail['Items']),a['Profit'])
        for call in self.send.call_args_list:
            self.assertEqual(call.kwargs['headers']['X-Gambit-Store-ID'],'2')

    def test_incomplete_data(self):
        self.assertEqual(self.client.get(ROOT+'dashboard?Month=2026-13',headers=self.headers).status_code,400)
        self.send.side_effect = self.mock_go
        data = self.client.get(ROOT+'dashboard?Month=2026-12',headers=self.headers).json['Data']
        self.assertTrue(data['Warnings'])
        self.assertNotIn('Summary', data)
        self.app.config['GAMBIT_INTERNAL_TOKEN'] = ''
        result = self.client.get(ROOT+'dashboard',headers=self.headers)
        self.assertEqual(result.status_code,200)
        self.assertIn('未配置',str(result.json['Data']['Warnings']))

    def test_password_admin_has_distinct_audit_identity(self):
        self.app.config['OA_LOGIN_MODE'] = 'password'
        session = db.session.get(OASession, hashlib.sha256(b'test').hexdigest())
        session.user_id = 0
        session.account_version = 0
        db.session.commit()
        self.assertEqual(self.client.post(ROOT+'periods/close', json={'StaffID':7}, headers=self.headers).status_code,200)
        headers = self.send.call_args.kwargs['headers']
        self.assertEqual(headers['X-Gambit-Role'], 'founder')
        self.assertEqual(headers['X-Gambit-Staff-ID'], str(1 << 32))
        self.assertEqual(self.client.post(ROOT+'periods/store-submit',json={},headers=self.headers).status_code,403)

    def test_closed_uses_snapshot_even_when_live_table_is_gone(self):
        self.fixture()
        db.session.execute(text('DROP TABLE retail_orders'))
        def closed(method, url, **kw):
            res = self.mock_go(method,url,**kw)
            data = res.json.return_value['Data']
            if url.endswith('/overview'):
                data[0].update(Status='closed',Profit=950,SettlementVersion=3,
                               Automatic=dict(Play=800,MonthCard=200,GameService=0,
                                              Retail=0,Catering=0,Total=1000))
                res.json.return_value['Data'] = data[:1]
            elif url.endswith('/periods'):
                data[0]['Status'] = 'closed'
            return res
        self.send.side_effect = closed
        result = self.client.get(ROOT+'dashboard?Scope=store&StoreId=1&Month=2026-12',headers=self.headers).json['Data']
        self.assertEqual(result['Warnings'],[])
        self.assertEqual(result['Summary']['StoreID'],1)
        self.assertEqual(result['Summary']['Status'],'closed')
        self.assertEqual(result['Summary']['Profit'],950)

    def test_daily_covers_receipt_once_and_signed_wallet_refund(self):
        self.fixture()
        db.session.add(SettlementEntry(event_at=STAMP,month='2026-12',biz_key='w-r',kind='wallet_refund',
            reference='pay:1',payer_id=0,receiver_id=1,amount=-100,detail=''))
        db.session.execute(text("""INSERT INTO finance_daily_closes VALUES
            (1,1,'2026-12-10','yinbao','','',200,40,160,1,'刷卡')"""))
        db.session.execute(text("UPDATE finance_postings SET amount=160 WHERE store_id=1 AND id=1"))
        db.session.execute(text("INSERT INTO finance_documents VALUES (99,'yinbao',1,'刷卡',1,'income','posted','2026-12')"))
        db.session.execute(text("INSERT INTO finance_postings VALUES(3,1,'2026-12',5,0,7,99,0,0,40,'cash','income')"))
        db.session.commit()
        result = self.client.get(ROOT+'dashboard?Scope=store&StoreId=1&Month=2026-12',headers=self.headers).json['Data']
        self.assertEqual(result['Summary']['Businesses'][1]['Income'],740)
        self.assertEqual(result['Summary']['DailyChannels'],[dict(Source='银豹',Raw=200,Covered=40,
                          Increment=160,Posted=200,Difference=0)])
        self.assertEqual(next(x for x in result['Summary']['Cards'] if x['ID']==7)['Income'],200)

    def test_document_metadata_and_attachment_acl(self):
        self.headers['X-Store-ID']='1'
        db.session.execute(text('CREATE TABLE finance_document_lines(document_id,business_line_id,expense_category_id,month)'))
        db.session.execute(text("INSERT INTO finance_document_lines VALUES(1,5,3,'2026-12'),(2,1,4,'2026-12')"))
        self.send.return_value.json.return_value = {'Code':0,'Data':[{'ID':1}]}
        result = self.client.get(ROOT+'documents?BeforeID=8&StaffID=99',headers=self.headers)
        self.assertEqual(result.json['Data'][0]['Dimensions'],[dict(BusinessLineID=5,ExpenseCategoryID=3,Month='2026-12')])
        self.assertEqual(self.send.call_args.kwargs['params'],{'BeforeID':'8','StoreID':1})
        result = self.client.get(ROOT+'attachments/9/view',headers=self.headers)
        self.assertIn('no-store',result.headers['Cache-Control'])
        self.assertTrue(self.send.call_args.args[1].endswith('/attachments/9/view'))
        self.assertEqual(self.client.post(ROOT+'attachments/upload',json={'Kind':'payout_receipt'},headers=self.headers).status_code,403)
