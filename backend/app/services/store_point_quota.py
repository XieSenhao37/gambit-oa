"""门店积分额度与发放归属统计服务（1 积分 = 1 元，自 2026-12-01 起算，允许门店赊账）。"""
from collections import defaultdict
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import (
    PayOrder,
    PointTransaction,
    PointWithdrawRecord,
    Store,
    StorePointQuotaLedger,
    User,
)
from app.security.policy import audit
from app.settlement.models import SettlementBatch

SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')
QUOTA_START_DATE = datetime(2026, 12, 1, 0, 0, 0)
QUOTA_START_MONTH = '2026-12'
DEFAULT_INITIAL_QUOTA_POINTS = 1000
POINT_UNIT_CENTS = 100

ENTRY_TYPE_TEXT = {
    'topup': '注资补齐',
    'adjustment': '额度调整',
}

CHANNEL_LABELS = {
    'earn_consume': '消费得积分',
    'withdraw_issue': '店员扫码发放',
    'event_checkin': '赛事签到',
    'event_return': '每月回归奖励',
    'event_referral': '拉新任务奖励',
    'event_report': '赛事激励',
    'game_share': '优质分享奖励',
    'profile_basic': '完善基础资料',
    'profile_extra': '完善玩家名片',
    'adjustment': '积分调整',
    'payment_refund': '退款撤回积分',
}

HQ_PROFILE_TYPES = {'profile_basic', 'profile_extra'}


def _now_shanghai_naive():
    return datetime.now(SHANGHAI_TZ).replace(tzinfo=None)


def _format_time(value):
    return value.strftime('%Y-%m-%d %H:%M:%S') if value else None


def parse_quota_month(month_str):
    if not month_str:
        month_str = max(QUOTA_START_MONTH, _now_shanghai_naive().strftime('%Y-%m'))
    else:
        month_str = str(month_str).strip()
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', month_str):
        raise ValueError('月份格式应为 YYYY-MM')
    if month_str < QUOTA_START_MONTH:
        raise ValueError('积分额度统计自 2026-12 起算')
    year, month = map(int, month_str.split('-'))
    start = datetime(year, month, 1, 0, 0, 0)
    if month == 12:
        end = datetime(year + 1, 1, 1, 0, 0, 0)
    else:
        end = datetime(year, month + 1, 1, 0, 0, 0)
    return month_str, start, end


def _issuance_base_query(start_dt=QUOTA_START_DATE, end_dt=None, tx_type=None):
    query = PointTransaction.query.filter(
        PointTransaction.deleted_at.is_(None),
        PointTransaction.created_at >= start_dt,
        or_(
            and_(PointTransaction.direction == 'in', PointTransaction.type != 'raffle_refund'),
            and_(PointTransaction.direction == 'out', PointTransaction.type == 'payment_refund'),
        ),
    )
    if end_dt is not None:
        query = query.filter(PointTransaction.created_at < end_dt)
    if tx_type:
        query = query.filter(PointTransaction.type == tx_type)
    return query


def _resolve_store_map(transactions):
    """为流水解析归属门店：优先使用 point_transactions.store_id；历史 NULL 行回溯来源批次/支付单/提取单。"""
    resolved = {}
    unresolved = []
    batch_keys = set()
    pay_order_ids = set()
    withdraw_ids = set()

    for txn in transactions:
        if txn.store_id is not None:
            resolved[txn.id] = int(txn.store_id)
            continue
        if txn.type in HQ_PROFILE_TYPES:
            resolved[txn.id] = 0
            continue
        unresolved.append(txn)
        if txn.type == 'payment_refund' and txn.related_pay_order_id:
            batch_keys.add(f'point:earn:{txn.related_pay_order_id}')
        elif txn.biz_key:
            batch_keys.add(txn.biz_key)
        if txn.related_pay_order_id:
            pay_order_ids.add(txn.related_pay_order_id)
        if txn.related_withdraw_id:
            withdraw_ids.add(txn.related_withdraw_id)

    if not unresolved:
        return resolved

    batch_map = {}
    if batch_keys:
        batches = (
            SettlementBatch.query.execution_options(global_reference_check=True)
            .filter(SettlementBatch.kind == 'point', SettlementBatch.source_key.in_(batch_keys))
            .all()
        )
        for batch in batches:
            batch_map[batch.source_key] = int(batch.source_store_id)

    pay_map = {}
    if pay_order_ids:
        orders = (
            PayOrder.query.execution_options(global_reference_check=True)
            .filter(PayOrder.id.in_(pay_order_ids))
            .all()
        )
        for order in orders:
            pay_map[order.id] = int(order.store_id) if order.store_id else 0

    withdraw_map = {}
    if withdraw_ids:
        records = (
            PointWithdrawRecord.query.execution_options(global_reference_check=True)
            .filter(PointWithdrawRecord.id.in_(withdraw_ids))
            .all()
        )
        for rec in records:
            withdraw_map[rec.id] = int(rec.store_id) if rec.store_id else 0

    for txn in unresolved:
        source_key = f'point:earn:{txn.related_pay_order_id}' if (txn.type == 'payment_refund' and txn.related_pay_order_id) else txn.biz_key
        if source_key and source_key in batch_map:
            resolved[txn.id] = batch_map[source_key]
        elif txn.related_pay_order_id and pay_map.get(txn.related_pay_order_id, 0) > 0:
            resolved[txn.id] = pay_map[txn.related_pay_order_id]
        elif txn.related_withdraw_id and withdraw_map.get(txn.related_withdraw_id, 0) > 0:
            resolved[txn.id] = withdraw_map[txn.related_withdraw_id]
        else:
            resolved[txn.id] = 0
    return resolved


def _active_stores(scope_store_id=None):
    query = Store.query.filter(Store.deleted_at.is_(None), Store.status == 1)
    if scope_store_id is not None:
        query = query.filter(Store.id == scope_store_id)
    return query.order_by(Store.sort.asc(), Store.id.asc()).all()


def _effective_ledger_month(ledger):
    if ledger.target_month:
        return ledger.target_month
    return ledger.created_at.strftime('%Y-%m') if ledger.created_at else ''


def get_quota_overview(month_str=None, scope_store_id=None):
    month_str, month_start, month_end = parse_quota_month(month_str)
    stores = _active_stores(scope_store_id)
    store_ids = {s.id for s in stores}

    txns = _issuance_base_query(QUOTA_START_DATE, None).all()
    store_map = _resolve_store_map(txns)

    total_issued = defaultdict(int)
    total_refunded = defaultdict(int)
    month_issued = defaultdict(int)
    month_refunded = defaultdict(int)
    month_channels = defaultdict(lambda: defaultdict(int))
    hq_total_issued = 0
    hq_month_issued = 0

    for txn in txns:
        sid = store_map.get(txn.id, 0)
        in_month = month_start <= txn.created_at < month_end
        if sid == 0:
            if txn.direction == 'in':
                hq_total_issued += txn.amount
                if in_month:
                    hq_month_issued += txn.amount
            else:
                hq_total_issued -= txn.amount
                if in_month:
                    hq_month_issued -= txn.amount
            continue

        if sid not in store_ids:
            continue

        if txn.direction == 'in':
            total_issued[sid] += txn.amount
            if in_month:
                month_issued[sid] += txn.amount
                month_channels[sid][txn.type] += txn.amount
        else:
            total_refunded[sid] += txn.amount
            if in_month:
                month_refunded[sid] += txn.amount
                month_channels[sid][txn.type] -= txn.amount

    ledger_query = StorePointQuotaLedger.query.filter(StorePointQuotaLedger.deleted_at.is_(None))
    if scope_store_id is not None:
        ledger_query = ledger_query.filter(StorePointQuotaLedger.store_id == scope_store_id)
    ledgers = ledger_query.all()

    topup_total = defaultdict(int)
    adjustment_total = defaultdict(int)
    month_topup = defaultdict(int)

    for ledger in ledgers:
        if ledger.store_id not in store_ids:
            continue
        if ledger.entry_type == 'topup':
            topup_total[ledger.store_id] += ledger.points
            if _effective_ledger_month(ledger) == month_str:
                month_topup[ledger.store_id] += ledger.points
        elif ledger.entry_type == 'adjustment':
            adjustment_total[ledger.store_id] += ledger.points

    store_rows = []
    summary = {
        'StoreCount': len(stores),
        'TotalInitialQuotaPoints': 0,
        'TotalTopupPoints': 0,
        'TotalAdjustmentPoints': 0,
        'TotalQuotaPoints': 0,
        'TotalIssuedPoints': 0,
        'TotalRefundedPoints': 0,
        'TotalNetIssuedPoints': 0,
        'TotalRemainingQuotaPoints': 0,
        'TotalDebtPoints': 0,
        'DebtStoreCount': 0,
        'MonthIssuedPoints': 0,
        'MonthRefundedPoints': 0,
        'MonthNetIssuedPoints': 0,
        'MonthTopupPoints': 0,
    }

    for store in stores:
        sid = store.id
        initial = DEFAULT_INITIAL_QUOTA_POINTS
        topup = topup_total[sid]
        adj = adjustment_total[sid]
        total_quota = initial + topup + adj
        issued = total_issued[sid]
        refunded = total_refunded[sid]
        net_issued = issued - refunded
        remaining = total_quota - net_issued
        debt = max(0, -remaining)
        m_issued = month_issued[sid]
        m_refunded = month_refunded[sid]
        m_net = m_issued - m_refunded
        m_topup = month_topup[sid]

        channels = [
            {
                'Type': ch_type,
                'TypeText': CHANNEL_LABELS.get(ch_type, ch_type),
                'Points': ch_pts,
            }
            for ch_type, ch_pts in sorted(
                month_channels[sid].items(),
                key=lambda item: (-abs(item[1]), item[0]),
            )
            if ch_pts != 0
        ]

        store_rows.append({
            'StoreId': sid,
            'StoreName': store.name,
            'InitialQuotaPoints': initial,
            'TopupPoints': topup,
            'AdjustmentPoints': adj,
            'TotalQuotaPoints': total_quota,
            'TotalIssuedPoints': issued,
            'TotalRefundedPoints': refunded,
            'TotalNetIssuedPoints': net_issued,
            'RemainingQuotaPoints': remaining,
            'DebtPoints': debt,
            'MonthIssuedPoints': m_issued,
            'MonthRefundedPoints': m_refunded,
            'MonthNetIssuedPoints': m_net,
            'MonthTopupPoints': m_topup,
            'ChannelBreakdown': channels,
        })

        summary['TotalInitialQuotaPoints'] += initial
        summary['TotalTopupPoints'] += topup
        summary['TotalAdjustmentPoints'] += adj
        summary['TotalQuotaPoints'] += total_quota
        summary['TotalIssuedPoints'] += issued
        summary['TotalRefundedPoints'] += refunded
        summary['TotalNetIssuedPoints'] += net_issued
        summary['TotalRemainingQuotaPoints'] += remaining
        summary['TotalDebtPoints'] += debt
        if debt > 0:
            summary['DebtStoreCount'] += 1
        summary['MonthIssuedPoints'] += m_issued
        summary['MonthRefundedPoints'] += m_refunded
        summary['MonthNetIssuedPoints'] += m_net
        summary['MonthTopupPoints'] += m_topup

    data = {
        'Month': month_str,
        'QuotaStartDate': QUOTA_START_DATE.strftime('%Y-%m-%d'),
        'PointUnitYuan': 1,
        'DefaultInitialQuotaPoints': DEFAULT_INITIAL_QUOTA_POINTS,
        'Summary': summary,
        'Stores': store_rows,
    }
    if scope_store_id is None:
        data['HeadquartersPoints'] = {
            'TotalIssuedPoints': hq_total_issued,
            'MonthIssuedPoints': hq_month_issued,
        }
    return data


def list_issuance_records(
    month_str=None,
    scope_store_id=None,
    store_id_filter=None,
    tx_type=None,
    keyword=None,
    page=1,
    page_size=20,
):
    month_str, month_start, month_end = parse_quota_month(month_str)
    page = max(1, int(page or 1))
    page_size = min(100, max(1, int(page_size or 20)))

    txns = (
        _issuance_base_query(month_start, month_end, tx_type=(tx_type or '').strip() or None)
        .order_by(PointTransaction.created_at.desc(), PointTransaction.id.desc())
        .all()
    )
    store_map = _resolve_store_map(txns)

    if scope_store_id is not None:
        target_store = scope_store_id
    elif store_id_filter is not None:
        target_store = store_id_filter
    else:
        target_store = None

    filtered = [
        txn for txn in txns
        if target_store is None or store_map.get(txn.id, 0) == target_store
    ]

    withdraw_ids = {txn.related_withdraw_id for txn in filtered if txn.related_withdraw_id}
    withdraw_issuer_map = {}
    if withdraw_ids:
        withdraw_rows = (
            PointWithdrawRecord.query.execution_options(global_reference_check=True)
            .filter(PointWithdrawRecord.id.in_(withdraw_ids))
            .all()
        )
        withdraw_issuer_map = {rec.id: (rec.issuer_open_id or '') for rec in withdraw_rows}

    open_ids = {txn.open_id for txn in filtered if txn.open_id} | {
        oid for oid in withdraw_issuer_map.values() if oid
    }
    users = User.query.filter(User.open_id.in_(open_ids)).all() if open_ids else []
    user_map = {u.open_id: u for u in users}

    kw = (keyword or '').strip().lower()
    if kw:
        matched = []
        for txn in filtered:
            user = user_map.get(txn.open_id)
            nick = (user.nick_name or '').lower() if user else ''
            issuer_oid = (
                withdraw_issuer_map.get(txn.related_withdraw_id, '')
                if txn.related_withdraw_id
                else ''
            )
            issuer_user = user_map.get(issuer_oid) if issuer_oid else None
            issuer_nick = (issuer_user.nick_name or '').lower() if issuer_user else ''
            if (
                kw in (txn.open_id or '').lower()
                or kw in nick
                or kw in issuer_oid.lower()
                or kw in issuer_nick
                or kw in (txn.remark or '').lower()
                or kw in (txn.biz_key or '').lower()
            ):
                matched.append(txn)
        filtered = matched

    total = len(filtered)
    page_items = filtered[(page - 1) * page_size:page * page_size]

    stores = {s.id: s.name for s in Store.query.all()}
    stores[0] = '总部'

    items = []
    for txn in page_items:
        sid = store_map.get(txn.id, 0)
        user = user_map.get(txn.open_id)
        issuer_oid = (
            withdraw_issuer_map.get(txn.related_withdraw_id, '')
            if txn.related_withdraw_id
            else ''
        )
        issuer_user = user_map.get(issuer_oid) if issuer_oid else None
        signed = txn.amount if txn.direction == 'in' else -txn.amount
        items.append({
            'Id': txn.id,
            'StoreId': sid,
            'StoreName': stores.get(sid, f'门店 #{sid}'),
            'OpenID': txn.open_id,
            'UserNickName': user.nick_name if user and user.nick_name else '',
            'IssuerOpenID': issuer_oid,
            'IssuerNickName': (
                issuer_user.nick_name if issuer_user and issuer_user.nick_name else ''
            ),
            'Type': txn.type,
            'TypeText': CHANNEL_LABELS.get(txn.type, txn.type),
            'Direction': txn.direction,
            'Amount': txn.amount,
            'SignedPoints': signed,
            'Remark': txn.remark or '',
            'BizKey': txn.biz_key,
            'CreatedAt': _format_time(txn.created_at),
        })

    return {
        'Month': month_str,
        'Total': total,
        'CurrentPage': page,
        'PageSize': page_size,
        'Items': items,
    }


def _serialize_ledger(ledger, store_names, operator_names):
    return {
        'Id': ledger.id,
        'StoreId': ledger.store_id,
        'StoreName': store_names.get(ledger.store_id, f'门店 #{ledger.store_id}'),
        'EntryType': ledger.entry_type,
        'EntryTypeText': ENTRY_TYPE_TEXT.get(ledger.entry_type, ledger.entry_type),
        'Points': ledger.points,
        'AmountCents': ledger.amount_cents,
        'AmountYuan': ledger.amount_cents / 100.0,
        'TargetMonth': ledger.target_month or '',
        'PaymentRef': ledger.payment_ref or '',
        'Remark': ledger.remark or '',
        'RequestKey': ledger.request_key,
        'OperatorUserId': ledger.operator_user_id,
        'OperatorName': operator_names.get(ledger.operator_user_id, f'管理员 #{ledger.operator_user_id}'),
        'CreatedAt': _format_time(ledger.created_at),
    }


def list_quota_ledgers(
    scope_store_id=None,
    store_id_filter=None,
    entry_type=None,
    target_month=None,
    page=1,
    page_size=20,
):
    page = max(1, int(page or 1))
    page_size = min(100, max(1, int(page_size or 20)))

    query = StorePointQuotaLedger.query.filter(StorePointQuotaLedger.deleted_at.is_(None))
    if scope_store_id is not None:
        query = query.filter(StorePointQuotaLedger.store_id == scope_store_id)
    elif store_id_filter is not None:
        query = query.filter(StorePointQuotaLedger.store_id == store_id_filter)

    if entry_type:
        query = query.filter(StorePointQuotaLedger.entry_type == entry_type)
    if target_month:
        query = query.filter(StorePointQuotaLedger.target_month == target_month)

    pagination = query.order_by(StorePointQuotaLedger.created_at.desc(), StorePointQuotaLedger.id.desc()).paginate(
        page=page, per_page=page_size, error_out=False
    )

    store_names = {s.id: s.name for s in Store.query.all()}
    operator_ids = {row.operator_user_id for row in pagination.items if row.operator_user_id}
    operators = User.query.filter(User.id.in_(operator_ids)).all() if operator_ids else []
    operator_names = {u.id: (u.nick_name or f'管理员 #{u.id}') for u in operators}

    return {
        'Total': pagination.total,
        'CurrentPage': pagination.page,
        'PageSize': page_size,
        'Items': [_serialize_ledger(row, store_names, operator_names) for row in pagination.items],
    }


def create_quota_ledger(
    store_id,
    entry_type,
    points,
    target_month,
    payment_ref,
    remark,
    request_key,
    operator_user_id,
):
    if isinstance(store_id, bool) or not isinstance(store_id, int) or store_id <= 0:
        raise ValueError('请选择有效门店')
    store = Store.query.filter(Store.id == store_id, Store.deleted_at.is_(None), Store.status == 1).first()
    if not store:
        raise ValueError('门店不存在或已停用')

    entry_type = str(entry_type or '').strip()
    if entry_type not in ('topup', 'adjustment'):
        raise ValueError('类型必须为注资补齐或额度调整')

    if isinstance(points, bool) or not isinstance(points, int):
        raise ValueError('变动额度必须为整数')
    if entry_type == 'topup':
        if points < 1 or points > 1000000:
            raise ValueError('注资额度必须为 1 至 1000000 的整数')
    else:
        if points == 0 or points < -1000000 or points > 1000000:
            raise ValueError('调整额度必须为 -1000000 至 1000000 之间的非零整数')

    normalized_month = str(target_month).strip() if target_month else None
    if normalized_month:
        parse_quota_month(normalized_month)
    else:
        normalized_month = None

    normalized_ref = str(payment_ref or '').strip()
    if len(normalized_ref) > 200:
        raise ValueError('收款凭证备注最多 200 字')
    normalized_remark = str(remark or '').strip()
    if len(normalized_remark) > 255:
        raise ValueError('备注最多 255 字')
    if entry_type == 'adjustment' and not normalized_remark:
        raise ValueError('额度调整必须填写备注说明')

    if not isinstance(request_key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,64}', request_key):
        raise ValueError('请提供有效的请求标识')

    def _check_existing(existing):
        if (
            existing.store_id != store_id
            or existing.entry_type != entry_type
            or existing.points != points
            or (existing.target_month or None) != normalized_month
        ):
            raise ValueError('请求编号已被其他记录使用')
        store_names = {store.id: store.name}
        operator = db.session.get(User, existing.operator_user_id)
        operator_names = {existing.operator_user_id: operator.nick_name if operator and operator.nick_name else f'管理员 #{existing.operator_user_id}'}
        return _serialize_ledger(existing, store_names, operator_names)

    existing = StorePointQuotaLedger.query.filter_by(request_key=request_key).first()
    if existing:
        return _check_existing(existing)

    now_dt = _now_shanghai_naive()
    ledger = StorePointQuotaLedger(
        store_id=store_id,
        entry_type=entry_type,
        points=points,
        amount_cents=points * POINT_UNIT_CENTS,
        target_month=normalized_month,
        payment_ref=normalized_ref or None,
        remark=normalized_remark or None,
        request_key=request_key,
        operator_user_id=operator_user_id,
        created_at=now_dt,
        updated_at=now_dt,
    )
    try:
        db.session.add(ledger)
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        existing = StorePointQuotaLedger.query.filter_by(request_key=request_key).first()
        if existing:
            return _check_existing(existing)
        raise

    audit(
        'point:store-quota-ledger',
        str(ledger.id),
        {
            'store_id': store_id,
            'entry_type': entry_type,
            'points': points,
            'amount_cents': ledger.amount_cents,
            'target_month': normalized_month,
            'payment_ref': normalized_ref,
            'remark': normalized_remark,
        },
    )
    db.session.commit()

    store_names = {store.id: store.name}
    operator = db.session.get(User, operator_user_id)
    operator_names = {operator_user_id: operator.nick_name if operator and operator.nick_name else f'管理员 #{operator_user_id}'}
    return _serialize_ledger(ledger, store_names, operator_names)
