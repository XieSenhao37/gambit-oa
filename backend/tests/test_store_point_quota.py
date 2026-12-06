import hashlib
import os
import unittest
from datetime import datetime, timedelta

from app import create_app, db
from app.models import (
    PayOrder,
    PointAccount,
    PointTransaction,
    PointWithdrawRecord,
    Store,
    StorePointQuotaLedger,
    User,
)
from app.security.models import OASession, StaffAccount, StaffGrant
from app.settlement.models import SettlementBatch


class StorePointQuotaTest(unittest.TestCase):
    def setUp(self):
        self.original_settlement_enabled = os.environ.get('STORE_SETTLEMENT_ENABLED')
        os.environ['STORE_SETTLEMENT_ENABLED'] = 'true'
        self.app = create_app({
            'TESTING': True,
            'OA_LOGIN_MODE': 'sms',
            'SQLALCHEMY_DATABASE_URI': 'sqlite://',
            'GAMBIT_SERVER_BASE_URL': '',
            'GAMBIT_INTERNAL_TOKEN': '',
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        db.session.add_all([
            Store(id=1, code='nanshan', name='南山店', sort=1, status=1),
            Store(id=2, code='luohu', name='罗湖店', sort=2, status=1),
            User(id=1, open_id='hq-admin', nick_name='总部管理员'),
            User(id=2, open_id='store1-manager', nick_name='南山店长'),
            User(id=3, open_id='store1-worker', nick_name='南山店员'),
            User(id=10, open_id='player-a', nick_name='玩家A'),
            User(id=11, open_id='player-b', nick_name='玩家B'),
            StaffAccount(user_id=1, phone_cipher='hq', enabled=True, headquarters=True, version=1),
            StaffAccount(user_id=2, phone_cipher='mgr', enabled=True, headquarters=False, version=1),
            StaffAccount(user_id=3, phone_cipher='wrk', enabled=True, headquarters=False, version=1),
            StaffGrant(user_id=2, store_id=1, role='manager'),
            StaffGrant(user_id=3, store_id=1, role='worker'),
            OASession(
                token_digest=hashlib.sha256(b'hq-token').hexdigest(),
                user_id=1,
                account_version=1,
                expires_at=datetime.utcnow() + timedelta(hours=1),
            ),
            OASession(
                token_digest=hashlib.sha256(b'mgr-token').hexdigest(),
                user_id=2,
                account_version=1,
                expires_at=datetime.utcnow() + timedelta(hours=1),
            ),
            OASession(
                token_digest=hashlib.sha256(b'wrk-token').hexdigest(),
                user_id=3,
                account_version=1,
                expires_at=datetime.utcnow() + timedelta(hours=1),
            ),
        ])

        db.session.add_all([
            PointAccount(id=1, open_id='player-a', balance=1500, status=0),
            PointAccount(id=2, open_id='player-b', balance=300, status=0),
            PayOrder(id=101, open_id='player-a', store_id=1, amount=50000, pay_status=1, pay_type=0),
            PayOrder(id=102, open_id='player-b', store_id=2, amount=20000, pay_status=1, pay_type=0),
            PointWithdrawRecord(
                id=201,
                open_id='player-a',
                points=15,
                status=1,
                store_id=2,
                issuer_open_id='store1-worker',
                expire_at=datetime(2026, 12, 3, 12, 0, 0),
            ),
        ])

        db.session.add_all([
            # Pre-2026-12-01 transaction: must be excluded from Dec 2026 quota & stats.
            PointTransaction(
                id=1,
                open_id='player-a',
                account_id=1,
                store_id=1,
                type='earn_consume',
                direction='in',
                amount=999,
                balance_before=0,
                balance_after=999,
                biz_key='point:earn:pre-dec',
                remark='11月消费',
                created_at=datetime(2026, 11, 30, 23, 59, 59),
            ),
            # Dec 1 transaction with store_id=NULL -> fallback via SettlementBatch (store 1).
            PointTransaction(
                id=2,
                open_id='player-a',
                account_id=1,
                store_id=None,
                type='earn_consume',
                direction='in',
                amount=1200,
                balance_before=0,
                balance_after=1200,
                related_pay_order_id=101,
                biz_key='point:earn:101',
                remark='微信支付消费得积分',
                created_at=datetime(2026, 12, 1, 10, 0, 0),
            ),
            # Refund revocation with store_id=NULL -> fallback to point:earn:101 -> store 1.
            PointTransaction(
                id=3,
                open_id='player-a',
                account_id=1,
                store_id=None,
                type='payment_refund',
                direction='out',
                amount=100,
                balance_before=1200,
                balance_after=1100,
                related_pay_order_id=101,
                biz_key='point:refund:101',
                remark='退款撤回积分',
                created_at=datetime(2026, 12, 2, 11, 0, 0),
            ),
            # Withdraw issue with store_id=NULL -> fallback to PointWithdrawRecord.store_id (store 2).
            PointTransaction(
                id=4,
                open_id='player-a',
                account_id=1,
                store_id=None,
                type='withdraw_issue',
                direction='in',
                amount=15,
                balance_before=1100,
                balance_after=1115,
                related_withdraw_id=201,
                biz_key='point:withdraw:201',
                remark='积分提取发放',
                created_at=datetime(2026, 12, 3, 12, 0, 0),
            ),
            # Direct store_id=2 transaction (takes precedence over everything).
            PointTransaction(
                id=5,
                open_id='player-b',
                account_id=2,
                store_id=2,
                type='event_checkin',
                direction='in',
                amount=5,
                balance_before=0,
                balance_after=5,
                biz_key='event:checkin:501',
                remark='赛事签到',
                created_at=datetime(2026, 12, 4, 15, 0, 0),
            ),
            # Profile reward -> HQ (0), must NOT deduct store quota.
            PointTransaction(
                id=6,
                open_id='player-b',
                account_id=2,
                store_id=None,
                type='profile_basic',
                direction='in',
                amount=2,
                balance_before=5,
                balance_after=7,
                biz_key='profile:11:basic',
                remark='完善基础资料',
                created_at=datetime(2026, 12, 4, 16, 0, 0),
            ),
            # Non-issuance entries -> must NOT count.
            PointTransaction(
                id=7,
                open_id='player-b',
                account_id=2,
                store_id=1,
                type='raffle_refund',
                direction='in',
                amount=50,
                balance_before=7,
                balance_after=57,
                biz_key='raffle:1:player-b:refund',
                remark='抽奖退回',
                created_at=datetime(2026, 12, 5, 10, 0, 0),
            ),
            PointTransaction(
                id=8,
                open_id='player-b',
                account_id=2,
                store_id=1,
                type='redeem',
                direction='out',
                amount=30,
                balance_before=57,
                balance_after=27,
                biz_key='point:redeem:1',
                remark='积分兑换',
                created_at=datetime(2026, 12, 5, 11, 0, 0),
            ),
        ])

        db.session.add(SettlementBatch(
            kind='point',
            open_id='player-a',
            source_key='point:earn:101',
            source_store_id=1,
            responsible_store_id=1,
            face_total=1200,
            remaining=1100,
        ))
        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        if self.original_settlement_enabled is None:
            os.environ.pop('STORE_SETTLEMENT_ENABLED', None)
        else:
            os.environ['STORE_SETTLEMENT_ENABLED'] = self.original_settlement_enabled

    def _call(self, token, method='get', path='', data=None, store_id='1'):
        return getattr(self.client, method)(
            '/admin_api/point/v1/store-quota' + path,
            json=data,
            headers={'Authorization': f'Bearer {token}', 'X-Store-ID': store_id},
        )

    def test_overview_arrears_and_attribution(self):
        resp = self._call('hq-token', path='/overview?Month=2026-12&Scope=all')
        self.assertEqual(resp.status_code, 200, resp.json)
        data = resp.json['Data']
        self.assertEqual(data['Month'], '2026-12')
        self.assertEqual(data['DefaultInitialQuotaPoints'], 1000)
        self.assertEqual(data['HeadquartersPoints'], {'TotalIssuedPoints': 2, 'MonthIssuedPoints': 2})

        stores = {row['StoreId']: row for row in data['Stores']}
        # Store 1: initial 1000 - (1200 issued - 100 refunded = 1100 net) = -100 (debt 100)
        s1 = stores[1]
        self.assertEqual(s1['TotalIssuedPoints'], 1200)
        self.assertEqual(s1['TotalRefundedPoints'], 100)
        self.assertEqual(s1['TotalNetIssuedPoints'], 1100)
        self.assertEqual(s1['RemainingQuotaPoints'], -100)
        self.assertEqual(s1['DebtPoints'], 100)

        # Store 2: initial 1000 - (15 withdraw + 5 event = 20) = 980 remaining, 0 debt
        s2 = stores[2]
        self.assertEqual(s2['TotalIssuedPoints'], 20)
        self.assertEqual(s2['TotalRefundedPoints'], 0)
        self.assertEqual(s2['TotalNetIssuedPoints'], 20)
        self.assertEqual(s2['RemainingQuotaPoints'], 980)
        self.assertEqual(s2['DebtPoints'], 0)

        summary = data['Summary']
        self.assertEqual(summary['TotalDebtPoints'], 100)
        self.assertEqual(summary['DebtStoreCount'], 1)
        self.assertEqual(summary['TotalRemainingQuotaPoints'], 880)

    def test_topup_idempotency_and_adjustment(self):
        payload = {
            'TargetStoreId': 1,
            'EntryType': 'topup',
            'Points': 500,
            'TargetMonth': '2026-12',
            'PaymentRef': '银行回单-001',
            'Remark': '补齐12月欠款并预存',
            'RequestKey': 'quota_req_key_00001',
        }
        r1 = self._call('hq-token', 'post', '/ledgers', payload)
        self.assertEqual(r1.status_code, 200, r1.json)
        self.assertEqual(r1.json['Data']['AmountCents'], 50000)

        # Same request_key + same payload -> idempotent replay
        r2 = self._call('hq-token', 'post', '/ledgers', payload)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json['Data']['Id'], r1.json['Data']['Id'])
        self.assertEqual(StorePointQuotaLedger.query.count(), 1)

        # Same request_key + different payload -> rejected
        r3 = self._call('hq-token', 'post', '/ledgers', {**payload, 'Points': 600})
        self.assertEqual(r3.status_code, 400)

        # Adjustment requires remark
        r_no_remark = self._call('hq-token', 'post', '/ledgers', {
            'TargetStoreId': 1,
            'EntryType': 'adjustment',
            'Points': -50,
            'RequestKey': 'quota_req_key_00002',
        })
        self.assertEqual(r_no_remark.status_code, 400)

        r_adj = self._call('hq-token', 'post', '/ledgers', {
            'TargetStoreId': 1,
            'EntryType': 'adjustment',
            'Points': -50,
            'Remark': '核对调减',
            'RequestKey': 'quota_req_key_00002',
        })
        self.assertEqual(r_adj.status_code, 200, r_adj.json)

        # HQ can register topup for store 2 while X-Store-ID header is 1
        r_store2 = self._call('hq-token', 'post', '/ledgers', {
            'TargetStoreId': 2,
            'EntryType': 'topup',
            'Points': 200,
            'RequestKey': 'quota_req_key_00003',
        }, store_id='1')
        self.assertEqual(r_store2.status_code, 200, r_store2.json)
        self.assertEqual(r_store2.json['Data']['StoreId'], 2)

        overview = self._call('hq-token', path='/overview?Month=2026-12&Scope=all').json['Data']
        s1 = next(row for row in overview['Stores'] if row['StoreId'] == 1)
        # 1000 initial + 500 topup - 50 adj - 1100 net = 350 remaining
        self.assertEqual(s1['RemainingQuotaPoints'], 350)
        self.assertEqual(s1['DebtPoints'], 0)
        self.assertEqual(s1['MonthTopupPoints'], 500)

        hq_issuance_s2 = self._call('hq-token', path='/issuance?Month=2026-12&Scope=all&TargetStoreId=2', store_id='1')
        self.assertEqual(hq_issuance_s2.status_code, 200, hq_issuance_s2.json)
        items_s2 = hq_issuance_s2.json['Data']['Items']
        self.assertEqual([item['StoreId'] for item in items_s2], [2, 2])
        withdraw_item = next(item for item in items_s2 if item['Type'] == 'withdraw_issue')
        event_item = next(item for item in items_s2 if item['Type'] == 'event_checkin')
        self.assertEqual(withdraw_item['IssuerOpenID'], 'store1-worker')
        self.assertEqual(withdraw_item['IssuerNickName'], '南山店员')
        self.assertEqual(event_item['IssuerOpenID'], '')
        self.assertEqual(event_item['IssuerNickName'], '')

        issuer_search = self._call('hq-token', path='/issuance?Month=2026-12&Scope=all&Keyword=南山店员')
        self.assertEqual(issuer_search.status_code, 200, issuer_search.json)
        self.assertEqual([item['Id'] for item in issuer_search.json['Data']['Items']], [4])

        # Old /withdraws route has been removed.
        old_withdraws = self.client.get(
            '/admin_api/point/v1/withdraws',
            headers={'Authorization': 'Bearer hq-token', 'X-Store-ID': '1'},
        )
        self.assertEqual(old_withdraws.status_code, 404)

    def test_store_scope_and_permissions(self):
        # Manager at store 1 sees only store 1 even with Scope=all and TargetStoreId=2
        mgr_overview = self._call('mgr-token', path='/overview?Month=2026-12&Scope=all', store_id='1')
        self.assertEqual(mgr_overview.status_code, 200, mgr_overview.json)
        self.assertNotIn('HeadquartersPoints', mgr_overview.json['Data'])
        self.assertEqual([s['StoreId'] for s in mgr_overview.json['Data']['Stores']], [1])

        mgr_issuance = self._call('mgr-token', path='/issuance?Month=2026-12&TargetStoreId=2', store_id='1')
        self.assertEqual(mgr_issuance.status_code, 200, mgr_issuance.json)
        self.assertTrue(len(mgr_issuance.json['Data']['Items']) > 0)
        self.assertTrue(all(item['StoreId'] == 1 for item in mgr_issuance.json['Data']['Items']))

        # Manager cannot register topup
        mgr_post = self._call('mgr-token', 'post', '/ledgers', {
            'TargetStoreId': 1,
            'EntryType': 'topup',
            'Points': 100,
            'RequestKey': 'quota_req_key_mgr_deny',
        })
        self.assertEqual(mgr_post.status_code, 403)

        # Worker does not have store-point-quota permission by default
        wrk_overview = self._call('wrk-token', path='/overview?Month=2026-12', store_id='1')
        self.assertEqual(wrk_overview.status_code, 403)

        # Month before 2026-12 rejected
        bad_month = self._call('hq-token', path='/overview?Month=2026-11&Scope=all')
        self.assertEqual(bad_month.status_code, 400)
