import hashlib
import os
import unittest
from datetime import datetime, timedelta

from app import create_app, db
from app.models import CouponPromotion, CouponRecord, PointLotteryDraw, PointLotteryPrize, Store, User
from app.security.models import OASession, StaffAccount
from app.settlement.models import SettlementControl, SettlementExpense


class PointLotteryTest(unittest.TestCase):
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
            Store(id=1, code='lottery-test', name='测试门店'),
            User(id=1, open_id='lottery-admin'),
            StaffAccount(user_id=1, phone_cipher='test', enabled=True, headquarters=True, version=1),
            OASession(
                token_digest=hashlib.sha256(b'point-lottery-test').hexdigest(),
                user_id=1,
                account_version=1,
                expires_at=datetime.utcnow() + timedelta(hours=1),
            ),
        ])
        db.session.add(SettlementControl(
            id=1,
            cutoff=datetime(2026, 1, 1),
            initialized_at=datetime(2026, 1, 1),
            legacy_wallet_payer=1,
            legacy_card_policy='full-period',
        ))
        now = datetime.utcnow()
        db.session.add(CouponPromotion(
            id=12,
            activity_name='抽奖券活动',
            coupon_type=1,
            title='抽奖优惠券',
            amount=100,
            minimum_amount=0,
            count=10,
            raffle_reserved=2,
            expire=86400,
            start_date=now - timedelta(days=1),
            end_date=now + timedelta(days=1),
            control_roles=[],
            can_re_receive=1,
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

    def call(self, method='get', path='', data=None):
        return getattr(self.client, method)(
            '/admin_api/point-lottery/v1' + path,
            json=data,
            headers={'Authorization': 'Bearer point-lottery-test', 'X-Store-ID': '1'},
        )

    def create_prize(self, name, prize_type='none', weight=1, stock=-1, promotion_id=None, is_starred=False):
        payload = {
            'Name': name,
            'Type': prize_type,
            'Weight': weight,
            'Stock': stock,
            'Sort': 0,
            'IsStarred': is_starred,
        }
        if promotion_id is not None:
            payload['CouponPromotionId'] = promotion_id
        response = self.call('post', '/prizes', payload)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['Data']['Id']

    def enable(self):
        response = self.call('put', '/config', {
            'Enabled': True,
            'CostPoints': 10,
            'DailyLimit': 3,
            'RulesText': '每次消耗 10 积分',
        })
        return response

    def test_config_requires_valid_enabled_prizes(self):
        self.assertEqual(self.call('get', '/config').json['Data'], {
            'Enabled': False,
            'CostPoints': 1,
            'DailyLimit': 0,
            'RulesText': '',
        })
        self.assertEqual(self.enable().status_code, 400)
        for index in range(7):
            self.create_prize(f'谢谢参与{index + 1}', weight=0)
        self.assertEqual(self.enable().status_code, 400)
        self.create_prize('谢谢参与8', weight=0)
        self.assertEqual(self.enable().status_code, 400)
        self.assertEqual(self.call('post', '/prizes', {
            'Name': '第9个',
            'Type': 'coupon',
            'Weight': 1,
            'Stock': -1,
            'Sort': 0,
            'CouponPromotionId': 12,
        }).status_code, 200)
        self.assertEqual(self.enable().status_code, 400)

        rows = self.call('get', '/prizes').json['Data']['Items']
        self.assertEqual(self.call('delete', f"/prizes/{rows[0]['Id']}").status_code, 200)
        response = self.enable()
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json['Data']['Enabled'])

        # Adding a 9th enabled prize while enabled is rejected.
        self.assertEqual(self.call('post', '/prizes', {
            'Name': '超出上限',
            'Type': 'none',
            'Weight': 1,
            'Stock': -1,
            'Sort': 0,
        }).status_code, 400)

    def test_legacy_under_eight_pool_can_expand_up_to_eight(self):
        self.create_prize('优惠券', 'coupon', weight=1, promotion_id=12, is_starred=True)
        none_id = self.create_prize('谢谢参与', weight=1)
        from app.models import Config
        db.session.add(Config(
            config_key='PointLotteryConfig',
            config_value={'Enabled': True, 'CostPoints': 10, 'DailyLimit': 0, 'RulesText': ''},
        ))
        db.session.commit()

        self.assertEqual(self.call('patch', f'/prizes/{none_id}/status', {'Status': 0}).status_code, 400)
        for i in range(6):
            self.create_prize(f'补位{i}', weight=1)
        self.assertEqual(self.call('post', '/prizes', {
            'Name': '第9个', 'Type': 'none', 'Weight': 1, 'Stock': -1, 'Sort': 0,
        }).status_code, 400)

    def test_prize_validation_inventory_probability_and_soft_delete(self):
        invalid = [
            {'Name': '', 'Type': 'none', 'Weight': 1, 'Stock': -1, 'Sort': 0},
            {'Name': '奖', 'Type': 'unknown', 'Weight': 1, 'Stock': -1, 'Sort': 0},
            {'Name': '奖', 'Type': 'none', 'Weight': 1_000_001, 'Stock': -1, 'Sort': 0},
            {'Name': '奖', 'Type': 'none', 'Weight': 1, 'Stock': -2, 'Sort': 0},
            {'Name': '券', 'Type': 'coupon', 'Weight': 1, 'Stock': -1, 'Sort': 0, 'CouponPromotionId': 11},
            {'Name': '券', 'Type': 'coupon', 'Weight': 1, 'Stock': -1, 'Sort': 0, 'CouponPromotionId': 999},
            {'Name': '谢谢参与', 'Type': 'none', 'Weight': 1, 'Stock': -1, 'Sort': 0, 'CouponPromotionId': 12},
            {'Name': '谢谢参与', 'Type': 'none', 'Weight': 1, 'Stock': -1, 'Sort': 0, 'IsStarred': True},
            {'Name': '券', 'Type': 'coupon', 'Weight': 1, 'Stock': -1, 'Sort': 0, 'CouponPromotionId': 12, 'IsStarred': 'yes'},
        ]
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assertEqual(self.call('post', '/prizes', payload).status_code, 400)

        coupon_id = self.create_prize('优惠券', 'coupon', weight=3, stock=5, promotion_id=12, is_starred=True)
        none_id = self.create_prize('谢谢参与', weight=1)
        for index in range(6):
            self.create_prize(f'陪跑{index}', weight=0)
        self.assertEqual(self.enable().status_code, 200)

        rows = self.call('get', '/prizes').json['Data']['Items']
        coupon = next(item for item in rows if item['Id'] == coupon_id)
        none = next(item for item in rows if item['Id'] == none_id)
        self.assertEqual(coupon['Available'], 5)
        self.assertEqual(coupon['Probability'], 75)
        self.assertTrue(coupon['IsStarred'])
        self.assertEqual(coupon['CouponActivityName'], '抽奖券活动')
        self.assertEqual(coupon['CouponBenefit'], '减 ¥1')
        self.assertEqual(coupon['CouponThreshold'], '无门槛')
        self.assertEqual(none['Probability'], 25)
        self.assertFalse(none['IsStarred'])

        self.assertEqual(self.call('patch', f'/prizes/{none_id}/star', {'IsStarred': True}).status_code, 400)
        unstar_resp = self.call('patch', f'/prizes/{coupon_id}/star', {'IsStarred': False})
        self.assertEqual(unstar_resp.status_code, 200, unstar_resp.json)
        self.assertFalse(unstar_resp.json['Data']['IsStarred'])

        db.session.add(CouponRecord(
            promotion_id=12,
            open_id='player',
            status=0,
            received_at=datetime.utcnow(),
            expire_at=datetime.utcnow() + timedelta(days=1),
        ))
        db.session.commit()
        promotion = self.call('get', '/coupon-promotions').json['Data']['Items'][0]
        self.assertEqual(promotion['Available'], 7)
        self.assertEqual(promotion['Benefit'], '减 ¥1')
        self.assertEqual(promotion['Threshold'], '无门槛')

        response = self.call('patch', f'/prizes/{none_id}/status', {'Status': 0})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(db.session.get(PointLotteryPrize, none_id).status, 1)
        response = self.call('delete', f'/prizes/{none_id}')
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(db.session.get(PointLotteryPrize, none_id).deleted_at)

        self.assertEqual(self.call('delete', f'/prizes/{coupon_id}').status_code, 400)
    def test_records_filters_and_settlement_expense_kind(self):
        db.session.add_all([
            PointLotteryDraw(
                created_at=datetime.utcnow() - timedelta(minutes=1),
                open_id='player-1',
                request_key='draw-1',
                cost_points=10,
                prize_id=1,
                prize_name='周末券',
                prize_type='coupon',
                is_starred=True,
                nick_name='小明',
                avatar='https://example.test/avatar.png',
            ),
            PointLotteryDraw(
                created_at=datetime.utcnow(),
                open_id='player-2',
                request_key='draw-2',
                cost_points=10,
                prize_id=2,
                prize_name='谢谢参与',
                prize_type='none',
                is_starred=False,
                nick_name='小红',
            ),
        ])
        db.session.add(SettlementExpense(
            expense_key='lottery:1',
            kind='lottery',
            source_id=1,
            amount=0,
            provider_id=0,
            status='posted',
            completed_at=datetime.utcnow(),
            note='积分抽奖无直接现金成本',
        ))
        db.session.commit()

        response = self.call('get', '/records?NickName=小明&PrizeType=coupon')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['Data']['Total'], 1)
        self.assertEqual(response.json['Data']['Items'][0]['PrizeName'], '周末券')
        self.assertTrue(response.json['Data']['Items'][0]['IsStarred'])

        expenses = self.client.get(
            '/admin_api/settlement/v1/expenses',
            headers={'Authorization': 'Bearer point-lottery-test', 'X-Store-ID': '1'},
        )
        self.assertEqual(expenses.status_code, 200, expenses.json)
        self.assertEqual(expenses.json['Data']['Items'], [])

    def test_authentication_and_config_bounds(self):
        self.assertEqual(self.client.get('/admin_api/point-lottery/v1/config').status_code, 401)
        for payload in (
            {'Enabled': 1, 'CostPoints': 1, 'DailyLimit': 0, 'RulesText': ''},
            {'Enabled': False, 'CostPoints': 0, 'DailyLimit': 0, 'RulesText': ''},
            {'Enabled': False, 'CostPoints': 1, 'DailyLimit': -1, 'RulesText': ''},
            {'Enabled': False, 'CostPoints': 1, 'DailyLimit': 0, 'RulesText': '规' * 501},
        ):
            self.assertEqual(self.call('put', '/config', payload).status_code, 400)

    def test_reorder_prizes(self):
        first = self.call('post', '/prizes', {'Name': '奖项A', 'Type': 'none', 'Weight': 1, 'Stock': -1, 'Sort': 10})
        second = self.call('post', '/prizes', {'Name': '奖项B', 'Type': 'none', 'Weight': 1, 'Stock': -1, 'Sort': 20})
        third = self.call('post', '/prizes', {'Name': '奖项C', 'Type': 'none', 'Weight': 1, 'Stock': -1, 'Sort': 30})
        ids = [first.json['Data']['Id'], second.json['Data']['Id'], third.json['Data']['Id']]

        # Missing/duplicate/deleted/empty IDs are rejected without changing existing sort
        for bad_ids in ([], [ids[0], ids[0], ids[1]], [ids[0], ids[1]], [ids[0], ids[1], ids[2], 9999]):
            bad = self.call('put', '/prizes/reorder', {'Ids': bad_ids})
            self.assertEqual(bad.status_code, 400, bad.json)

        new_order = [ids[2], ids[0], ids[1]]
        ok = self.call('put', '/prizes/reorder', {'Ids': new_order})
        self.assertEqual(ok.status_code, 200, ok.json)
        self.assertEqual(ok.json['Data']['Ids'], new_order)

        listed = self.call('get', '/prizes')
        self.assertEqual(listed.status_code, 200)
        items = listed.json['Data']['Items']
        self.assertEqual([item['Id'] for item in items], new_order)
        self.assertEqual([item['Sort'] for item in items], [1, 2, 3])
