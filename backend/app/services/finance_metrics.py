"""Read-only operating statement. Monetary values are signed integer cents.

Go owns postings, cash balances, inventory and immutable close snapshots. Only
the open period's automatic component is replaced with OA source events.
"""
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import bindparam, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models import Store
from app.settlement.cards import card_view
from app.settlement.clock import now
from app.settlement.models import SettlementCardPool, SettlementCardUsage, SettlementCardPeriod
from app.settlement.reports import current
from app.settlement.service import apportion, month_bounds

BUSINESSES = '桌游 吧台 拼豆 电玩 卡牌 单卡 门店'.split()
CATEGORIES = '进货 物料 奖品 营销投流 日杂 兼职人力 全职人力 场地与物业 其他'.split()
CHANNELS = dict(yinbao='银豹', sqb='收钱吧', douyin='抖音', meituan='美团',
                direct='线下直收', personal='个人代收', cash='现金', cards_share='单卡分成')
CARD_KINDS = ('month_card', 'month_card_carry')
INVENTORY = ('Opening', 'Receipts', 'Returns', 'TransferIn', 'TransferOut',
             'Prizes', 'Losses', 'Closing', 'COGS')

_RETAIL_SCHEMA_CACHE = {}


def _retail_schema_info(schema):
    engine = db.engine
    if engine.dialect.name != 'sqlite':
        key = str(engine.url)
        cached = _RETAIL_SCHEMA_CACHE.get(key)
        if cached is not None:
            return cached
    refund_cols = {c['name'] for c in schema.get_columns('retail_after_sale_lines')}
    line_key = next((k for k in ('order_line_id', 'line_id', 'order_item_id') if k in refund_cols), None)
    table = next((t for t in ('retail_order_lines', 'retail_order_items') if schema.has_table(t)), None)
    cols = {c['name'] for c in schema.get_columns(table)} if table else set()
    info = (line_key, table, cols)
    if engine.dialect.name != 'sqlite':
        _RETAIL_SCHEMA_CACHE[str(engine.url)] = info
    return info


def _prefetch_store_data(sids, month, catalog, reports, periods):
    if len(sids) <= 1:
        return None
    params = dict(sids=list(sids), month=month, prefix=month + '-%')
    expand = bindparam('sids', expanding=True)

    # 1. Manual postings for all selected stores in one query
    manual_by_store = defaultdict(list)
    q_manual = text("""SELECT p.id,p.store_id,p.business_line_id,p.expense_category_id,p.card_subcategory_id,
        p.document_id,p.daily_close_id,p.transfer_id,p.amount,p.debit,p.credit,
        COALESCE(d.source,c.source) AS source,COALESCE(d.method,c.method) AS method,
        COALESCE(d.account_id,c.account_id) AS account FROM finance_postings p
        LEFT JOIN finance_documents d ON d.id=p.document_id
        LEFT JOIN finance_daily_closes c ON c.id=p.daily_close_id
        WHERE p.store_id IN :sids AND p.month=:month AND (p.credit='income' OR p.debit='expense')""").bindparams(expand)
    for r in db.session.execute(q_manual, params).mappings():
        ref = (f'单据 #{r.document_id}' if r.document_id else f'日结 #{r.daily_close_id}'
               if r.daily_close_id else f'平调 #{r.transfer_id}' if r.transfer_id else f'分录 #{r.id}')
        manual_by_store[r.store_id].append(
            event(CHANNELS.get(r.source, r.source or '库存'), ref, r.business_line_id,
                  r.amount, r.card_subcategory_id, r.expense_category_id if r.debit == 'expense' else 0,
                  DocumentID=r.document_id, Method=r.method, AccountID=r.account)
        )

    # 2. Daily closes for all selected stores in one query
    closes_by_store = defaultdict(list)
    q_closes = text("""SELECT id,store_id,biz_date,source,terminal,shift,raw_amount,covered_amount,
        net_amount,account_id,method FROM finance_daily_closes
        WHERE store_id IN :sids AND biz_date LIKE :prefix ORDER BY biz_date DESC,id DESC""").bindparams(expand)
    for r in db.session.execute(q_closes, params).mappings():
        closes_by_store[r.store_id].append(
            dict(ID=r.id, BizDate=r.biz_date, Source=r.source, Terminal=r.terminal,
                 Shift=r.shift, RawAmount=r.raw_amount, CoveredAmount=r.covered_amount,
                 NetAmount=r.net_amount, AccountID=r.account_id, Method=r.method)
        )

    # 3. Pending reimbursement claims for all selected stores in one query
    pending_by_store = {sid: 0 for sid in sids}
    q_pending = text("""SELECT store_id,count(*) AS n FROM finance_documents
        WHERE store_id IN :sids AND month=:month AND kind='reimbursement'
        AND status IN ('pending','reviewed') GROUP BY store_id""").bindparams(expand)
    for r in db.session.execute(q_pending, params).mappings():
        pending_by_store[r.store_id] = r.n

    # 4. If all open stores share the same cutoff window, prefetch play/catering/wallet/game_service in bulk
    open_sids = [sid for sid in sids if sid in reports and reports[sid].get('Status') != 'closed']
    cutoffs = {next((v['CutoffMinutes'] for v in catalog.get('policies') or [] if v['StoreID'] == sid), 0)
               for sid in open_sids}
    auto_by_store = None
    if open_sids and len(cutoffs) == 1:
        start, end = month_bounds(month)
        offset = timedelta(minutes=next(iter(cutoffs)))
        ap = dict(sids=open_sids, start=start + offset, end=end + offset)
        auto_by_store = {sid: [] for sid in open_sids}
        where = """p.store_id IN :sids AND p.deleted_at IS NULL AND p.pay_status IN (1,3)
            AND p.pay_type IN (0,4) AND p.month_card_order_id IS NULL
            AND p.wallet_recharge_order_id IS NULL AND p.group_activity_participant_id IS NULL
            AND (p.play_order_id IS NOT NULL OR p.catering_id IS NOT NULL)"""
        payments = db.session.execute(text(f"""SELECT p.id,p.store_id,p.play_order_id,p.catering_id,p.wechat_amount AS amount
            FROM pay_orders p WHERE {where} AND p.pay_end_time>=:start AND p.pay_end_time<:end""").bindparams(expand), ap).mappings().all()
        refunds = db.session.execute(text(f"""SELECT p.id,p.store_id,p.play_order_id,p.catering_id,-p.wechat_refund_amount AS amount,
            (SELECT count(*) FROM refund_requests x WHERE x.pay_order_id=p.id AND x.deleted_at IS NULL
            AND x.status='refunded') AS successes
            FROM pay_orders p JOIN refund_requests r ON r.pay_order_id=p.id WHERE {where}
            AND r.deleted_at IS NULL AND r.status='refunded'
            AND r.refunded_at>=:start AND r.refunded_at<:end""").bindparams(expand), ap).mappings().all()
        if any(r.successes != 1 for r in refunds):
            # Fall back to per-store evaluation so only the affected store raises
            auto_by_store = None
        else:
            join = "('pay:' || p.id)" if db.engine.dialect.name == 'sqlite' else "CONCAT('pay:',p.id)"
            wallet = db.session.execute(text(f"""SELECT p.id,e.receiver_id AS store_id,p.play_order_id,p.catering_id,e.amount FROM settlement_entries e
                JOIN pay_orders p ON e.reference={join}
                WHERE e.receiver_id IN :sids AND e.event_at>=:start AND e.event_at<:end
                AND e.kind IN ('wallet','wallet_refund')""").bindparams(expand), ap).mappings().all()
            bad_store = set()
            for source, group in [('微信', payments), ('微信', refunds), ('储值本金', wallet)]:
                for r in group:
                    if bool(r.play_order_id) == bool(r.catering_id):
                        bad_store.add(r.store_id)
                        continue
                    if r.amount:
                        auto_by_store[r.store_id].append(
                            event(source, f'支付 #{r.id}', 1 if r.play_order_id else 2, r.amount)
                        )
            for r in db.session.execute(text("""SELECT id,store_id,service_amount FROM game_service_movements
                WHERE store_id IN :sids AND created_at>=:start AND created_at<:end AND service_amount<>0""").bindparams(expand), ap).mappings():
                auto_by_store[r.store_id].append(event('桌游租售', f'变动 #{r.id}', 1, r.service_amount))
            retail_sids = {
                r.store_id for r in db.session.execute(text("""SELECT DISTINCT store_id FROM retail_orders
                    WHERE store_id IN :sids AND paid_at>=:start AND paid_at<:end
                    AND status IN ('paid','shipped','completed','refunded','fulfilled')""").bindparams(expand), ap).mappings()
            } | {
                r.store_id for r in db.session.execute(text("""SELECT DISTINCT a.store_id FROM retail_after_sales a
                    JOIN refund_requests r ON r.id=a.refund_request_id WHERE a.store_id IN :sids
                    AND r.status='refunded' AND r.deleted_at IS NULL AND r.refunded_at>=:start AND r.refunded_at<:end""").bindparams(expand), ap).mappings()
            }
            for sid in bad_store:
                auto_by_store.pop(sid, None)
    else:
        retail_sids = set(open_sids)

    return dict(manual=manual_by_store, closes=closes_by_store, pending=pending_by_store,
                auto_base=auto_by_store, retail_sids=retail_sids)


def stores():
    return [dict(ID=s.id, Name=s.name) for s in db.session.query(Store.id, Store.name)
            .filter(Store.status == 1, Store.deleted_at.is_(None)).order_by(Store.sort, Store.id)]


def rows(sql, params):
    return db.session.execute(text(sql), params).mappings().all()


def attach_dimensions(docs):
    # IDs are from the already scoped Go result, never client input.
    by_id = {d['ID']: d for d in docs}
    for d in docs:
        d['Dimensions'] = []
    query = text('''SELECT document_id,business_line_id,expense_category_id,month
                    FROM finance_document_lines WHERE document_id IN :ids''')
    for doc, biz, category, month in db.session.execute(query.bindparams(
            bindparam('ids', expanding=True)), {'ids': list(by_id)}):
        by_id[doc]['Dimensions'].append(dict(BusinessLineID=biz, ExpenseCategoryID=category, Month=month))


def daily_closes(sid, month):
    return [dict(ID=r.id, BizDate=r.biz_date, Source=r.source, Terminal=r.terminal,
                 Shift=r.shift, RawAmount=r.raw_amount, CoveredAmount=r.covered_amount,
                 NetAmount=r.net_amount, AccountID=r.account_id, Method=r.method)
            for r in rows('''SELECT id,biz_date,source,terminal,shift,raw_amount,covered_amount,
                            net_amount,account_id,method FROM finance_daily_closes
                            WHERE store_id=:sid AND biz_date LIKE :prefix ORDER BY biz_date DESC,id DESC''',
                          dict(sid=sid, prefix=month+'-%'))]


def event(source, ref, biz, amount, ip=0, category=0, **fields):
    return dict(Source=source, Reference=str(ref), BusinessID=biz, Amount=int(amount),
                CardID=ip or 0, CategoryID=category or 0, **fields)


def play_payments(p):
    where = """p.store_id=:sid AND p.deleted_at IS NULL AND p.pay_status IN (1,3)
        AND p.pay_type IN (0,4) AND p.month_card_order_id IS NULL
        AND p.wallet_recharge_order_id IS NULL AND p.group_activity_participant_id IS NULL
        AND (p.play_order_id IS NOT NULL OR p.catering_id IS NOT NULL)"""
    payments = rows(f"""SELECT p.id,p.play_order_id,p.catering_id,p.wechat_amount AS amount
        FROM pay_orders p WHERE {where} AND p.pay_end_time>=:start AND p.pay_end_time<:end""", p)
    refunds = rows(f"""SELECT p.id,p.play_order_id,p.catering_id,-p.wechat_refund_amount AS amount,
        (SELECT count(*) FROM refund_requests x WHERE x.pay_order_id=p.id AND x.deleted_at IS NULL
        AND x.status='refunded') AS successes
        FROM pay_orders p JOIN refund_requests r ON r.pay_order_id=p.id WHERE {where}
        AND r.deleted_at IS NULL AND r.status='refunded'
        AND r.refunded_at>=:start AND r.refunded_at<:end""", p)
    # PayOrder holds a cumulative WeChat leg. Never repeat it for multiple successes.
    if any(r.successes != 1 for r in refunds):
        raise ValueError('同一支付单多笔成功退款，需核对微信拆分')
    join = "('pay:' || p.id)" if db.engine.dialect.name == 'sqlite' else "CONCAT('pay:',p.id)"
    wallet = rows(f"""SELECT p.id,p.play_order_id,p.catering_id,e.amount FROM settlement_entries e
        JOIN pay_orders p ON e.reference={join}
        WHERE e.receiver_id=:sid AND e.event_at>=:start AND e.event_at<:end
        AND e.kind IN ('wallet','wallet_refund')""", p)
    for source, group in [('微信', payments), ('微信', refunds), ('储值本金', wallet)]:
        for r in group:
            if bool(r.play_order_id) == bool(r.catering_id):
                raise ValueError('支付单归属异常')
            if r.amount:
                yield event(source, f'支付 #{r.id}', 1 if r.play_order_id else 2, r.amount)


def month_cards(month):
    report = current(month)
    if report:
        return [(e['receiver_id'], event('月卡分配', e['reference'], 1, e['amount']))
                for e in report.payload['entries'] if e['kind'] in CARD_KINDS], report.status
    booked = rows("""SELECT receiver_id,reference,amount FROM settlement_entries
        WHERE month=:month AND kind IN ('month_card','month_card_carry')""", dict(month=month))
    if booked:
        return [(r.receiver_id, event('月卡分配', r.reference, 1, r.amount)) for r in booked], 'posted'
    start, end = month_bounds(month)
    pools = SettlementCardPool.query.filter(SettlementCardPool.starts_at < end,
                                            SettlementCardPool.ends_at > start).all()
    ids = [pool.id for pool in pools]
    uses, periods = defaultdict(list), defaultdict(list)
    for u in SettlementCardUsage.query.filter(SettlementCardUsage.pool_id.in_(ids)):
        uses[u.pool_id].append(u)
    for part in SettlementCardPeriod.query.filter(SettlementCardPeriod.pool_id.in_(ids)):
        periods[part.pool_id].append(part)
    estimates = []
    for pool in pools:
        view = card_view(pool, month, uses[pool.id], periods[pool.id])
        for share in view['estimated'] + (view['carry_shares'] or []):
            estimates.append((share['store_id'], event('月卡试算', f'月卡 #{pool.id}', 1, share['amount'])))
    return estimates, 'estimate' if pools else 'empty'


def retail_dimension(name, catalog):
    for item in catalog.get('card_subcategories') or []:
        if item['Name'].lower() in name.lower():
            return 5, item['ID']
    for item in catalog.get('business_lines') or []:
        if item['Name'] in name:
            return item['ID'], 0
    for index, tokens in enumerate(('桌游', '吧台 饮品 餐饮 酒水', '拼豆', '电玩', '卡牌', '单卡'), 1):
        if any(token in name for token in tokens.split()):
            return index, 0
    return 5, 0


def retail(p, catalog, schema, warnings):
    # Allocate order-level cents by paid line weights. Refund events carry
    # their own amounts and may occur in a different month.
    paid = rows("""SELECT id,amount FROM retail_orders WHERE store_id=:sid
        AND paid_at>=:start AND paid_at<:end
        AND status IN ('paid','shipped','completed','refunded','fulfilled')""", p)
    line_key, table, cols = _retail_schema_info(schema)
    refunds = rows(f"""SELECT a.id,l.amount,{('l.'+line_key) if line_key else 'NULL'} AS line_id
        FROM retail_after_sale_lines l JOIN retail_after_sales a ON a.id=l.after_sale_id
        JOIN refund_requests r ON r.id=a.refund_request_id WHERE a.store_id=:sid
        AND r.status='refunded' AND r.deleted_at IS NULL AND r.refunded_at>=:start AND r.refunded_at<:end""", p)
    if not paid and not refunds:
        return
    groups, dims = defaultdict(dict), {}
    try:
        if not table:
            raise StopIteration
        category = 'l.category_id' if 'category_id' in cols else 'pr.category_id'
        products = '' if 'category_id' in cols else 'LEFT JOIN retail_products pr ON pr.id=l.product_id'
        query = text(f"""SELECT l.id,l.order_id,l.amount,c.name FROM {table} l
            {products} LEFT JOIN retail_categories c ON c.id={category}
            JOIN retail_orders o ON o.id=l.order_id WHERE o.store_id=:sid AND
            ((o.paid_at>=:start AND o.paid_at<:end) OR l.id IN :lines)""")
        data = db.session.execute(query.bindparams(bindparam('lines', expanding=True)),
                                  dict(p, lines=[r.line_id for r in refunds])).mappings()
        for line in data:
            dims[line.id] = retail_dimension(line.name or '', catalog)
            groups[line.order_id][line.id] = line.amount
    except (SQLAlchemyError, StopIteration):
        warnings.append('商城分类未就绪，未匹配的款项暂归卡牌')
    for order in paid:
        weights = groups[order.id]
        parts = apportion(order.amount, weights) if sum(weights.values()) else {0: order.amount}
        for lid, amount in parts.items():
            biz, ip = dims.get(lid, (5, 0))
            yield event('零售商城', f'订单 #{order.id}', biz, amount, ip)
    for refund in refunds:
        biz, ip = dims.get(refund.line_id, (5, 0))
        yield event('零售商城', f'售后 #{refund.id}', biz, -refund.amount, ip)


def automatic(p, catalog, schema, warnings):
    yield from play_payments(p)
    for r in rows("""SELECT id,service_amount FROM game_service_movements
        WHERE store_id=:sid AND created_at>=:start AND created_at<:end AND service_amount<>0""", p):
        yield event('桌游租售', f'变动 #{r.id}', 1, r.service_amount)
    yield from retail(p, catalog, schema, warnings)


def manual(sid, month):
    for r in rows("""SELECT p.id,p.business_line_id,p.expense_category_id,p.card_subcategory_id,
        p.document_id,p.daily_close_id,p.transfer_id,p.amount,p.debit,p.credit,
        COALESCE(d.source,c.source) AS source,COALESCE(d.method,c.method) AS method,
        COALESCE(d.account_id,c.account_id) AS account FROM finance_postings p
        LEFT JOIN finance_documents d ON d.id=p.document_id
        LEFT JOIN finance_daily_closes c ON c.id=p.daily_close_id
        WHERE p.store_id=:sid AND p.month=:month AND (p.credit='income' OR p.debit='expense')""",
                  dict(sid=sid, month=month)):
        ref = (f'单据 #{r.document_id}' if r.document_id else f'日结 #{r.daily_close_id}'
               if r.daily_close_id else f'平调 #{r.transfer_id}' if r.transfer_id else f'分录 #{r.id}')
        yield event(CHANNELS.get(r.source, r.source or '库存'), ref, r.business_line_id,
                    r.amount, r.card_subcategory_id, r.expense_category_id if r.debit == 'expense' else 0,
                    DocumentID=r.document_id, Method=r.method, AccountID=r.account)


def dimensions(catalog, key, defaults):
    values = {i: label for i, label in enumerate(defaults, 1)}
    values.update({v['ID']: v['Name'] for v in catalog.get(key) or []})
    return values


def add(values):
    values = list(values)
    return None if None in values else sum(values)


def contribution(items, cost):
    income = sum(x['Amount'] for x in items if not x['CategoryID'])
    expense = sum(x['Amount'] for x in items if x['CategoryID'])
    direct = sum(x['Amount'] for x in items if x['CategoryID'] in (2, 3))
    return dict(Income=income, Expenses=expense, COGS=cost,
                Gross=None if cost is None else income-cost-direct,
                Profit=None if cost is None else income-cost-expense)


def cash(report, accounts):
    balances = report['AccountBalances'] or {}
    amounts = defaultdict(int)
    result = []
    for key, amount in balances.items():
        account = accounts.get(int(key), {})
        amounts[account.get('Kind')] += amount
        result.append(dict(Name=account.get('Name', f'账户 #{key}'), Amount=amount))
    return dict(Accounts=result, Available=sum(amounts[k] for k in ('cash', 'yinbao', 'sqb')),
                Platform=amounts['meituan']+amounts['douyin'], Personal=amounts['personal'],
                **{k: report[k] for k in ('NetCashFlow', 'Debt', 'EmployeePayable', 'Deposit', 'Prepaid')})


def summarize(store, report, items, catalog, status):
    sid = store['ID']
    cost = report.get('COGS') if report.get('InventoryStatus') == 'counted' else None
    inventory = {k: report.get(k) for k in INVENTORY}
    inventory['COGS'] = cost
    accounts = {a['ID']: a for a in catalog.get('accounts') or []}
    data = dict(StoreID=sid, Name=store['Name'], Status=status,
                InventoryStatus=report.get('InventoryStatus') or 'pending_count',
                Pending=report.get('Pending'), MissingFixed=report.get('MissingFixed'),
                DailyCloses=report.get('DailyCloses'), **inventory, **cash(report, accounts))
    data.update(contribution(items, cost))
    data['CountID'] = report.get('CountID')
    lines = dimensions(catalog, 'business_lines', BUSINESSES)
    ips = dimensions(catalog, 'card_subcategories', '符文战场 万智牌 FAB 宝可梦 洛卡纳 航海王 高达 球星与收藏卡 其他'.split())
    categories = dimensions(catalog, 'expense_categories', CATEGORIES)
    groups, cards, channels, expenses = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(int)
    for item in items:
        item['StoreID'] = sid
        biz, ip, category = item['BusinessID'], item['CardID'], item['CategoryID']
        groups[biz].append(item)
        if biz == 5:
            cards[ip].append(item)
        if category:
            expenses[category] += item['Amount']
        else:
            account = accounts.get(item.get('AccountID'), {}).get('Name', '')
            channels[item['Source'], item.get('Method') or '', account].append(item['Amount'])
    data['Businesses'] = [dict(ID=i, Name=name, **contribution(groups[i], cost if i == 5 else 0))
                          for i, name in lines.items()]
    data['Cards'] = [dict(ID=i, Name=ips.get(i, '未细分'), **contribution(cards[i], None))
                     for i in dict.fromkeys([*ips, *cards])]
    data['Categories'] = [dict(ID=i, Name=name, Amount=expenses[i]) for i, name in categories.items()]
    data['Channels'] = [dict(Source=k[0], Method=k[1], Account=k[2],
                             Inflow=sum(max(0, v) for v in amounts),
                             Refund=-sum(min(0, v) for v in amounts), Net=sum(amounts))
                        for k, amounts in channels.items()]
    return data


def snapshot_events(report):
    auto = report['Automatic']
    for key, name, biz in [('Play', '游玩', 1), ('Catering', '餐饮', 2),
                            ('GameService', '桌游租售', 1), ('MonthCard', '月卡分配', 1),
                            ('Retail', '零售商城', 5)]:
        if auto[key]:
            yield event(name, f"清分 v{report['SettlementVersion']} · 关账快照", biz, auto[key])


def store_statement(store, report, period, inventory, month, catalog, schema, cards, warnings, prefetched=None):
    sid = store['ID']
    start, end = month_bounds(month)
    cutoff = next((v['CutoffMinutes'] for v in catalog.get('policies') or []
                   if v['StoreID'] == sid), 0)
    offset = timedelta(minutes=cutoff)
    closed = report['Status'] == 'closed'
    if (period.get('Status') == 'closed') != closed:
        raise ValueError('期间状态变化，请刷新')
    if closed:
        auto = list(snapshot_events(report))
        status = 'closed'
    else:
        if report['Automatic'].get('Missing'):
            raise ValueError('自动收入数据源未就绪')
        if inventory:
            if any(inventory[k] != report[k] for k in INVENTORY):
                raise ValueError('库存已变化，请刷新')
            report.update(inventory)
        if cards is None:
            raise ValueError('月卡分配未就绪')
        p = dict(sid=sid, start=start+offset, end=end+offset)
        auto_base = prefetched.get('auto_base') if prefetched else None
        if auto_base is not None and sid in auto_base:
            auto = list(auto_base[sid])
            if sid in (prefetched.get('retail_sids') or ()):
                auto.extend(retail(p, catalog, schema, warnings))
        else:
            auto = list(automatic(p, catalog, schema, warnings))
        auto.extend(item for receiver, item in cards if receiver == sid)
        status = 'settlement_confirmed' if report.get('SettlementReportID') else (
            'pre_close' if period.get('Status') == 'store_submitted' or end+offset <= now() else 'realtime')
    entries = list(prefetched['manual'][sid]) if prefetched else list(manual(sid, month))
    # Never add the Go automatic component a second time. Check the independent
    # posting breakdown against the upstream totals before displaying details.
    check = contribution(entries, 0)
    if (check['Income'] != report['Income'] - report['Automatic']['Total']
            or check['Expenses'] != report['Expenses']):
        raise ValueError('明细与总账不一致，请刷新核对')
    items = auto + entries
    result = summarize(store, report, items, catalog, status)
    if closed and (result['Income'] != report['Income'] or result['Profit'] != report['Profit']):
        raise ValueError('关账快照与分录不一致')
    closes = prefetched['closes'][sid] if prefetched else daily_closes(sid, month)
    # Compare the total for each register with postings, not with a second
    # revenue stream. Unclosed receipts remain visible as a difference.
    reconciled = defaultdict(lambda: [0, 0, 0, 0])
    for close in closes:
        values = reconciled[CHANNELS.get(close['Source'], close['Source'])]
        values[0] += close['RawAmount']
        values[1] += close['CoveredAmount']
        values[2] += close['NetAmount']
    for channel in result['Channels']:
        if channel['Source'] in ('银豹', '收钱吧', '美团', '抖音'):
            reconciled[channel['Source']][3] += channel['Net']
    result['DailyChannels'] = [dict(Source=source, Raw=raw, Covered=covered, Increment=net,
                                    Posted=posted, Difference=posted-raw)
                               for source, (raw, covered, net, posted) in reconciled.items()]
    elapsed = max(0, (min(end, now()-offset).date()-start.date()).days)
    dates = {c['BizDate'] for c in closes}
    result['MissingDays'] = sum((start + timedelta(days=n)).date().isoformat() not in dates
                                for n in range(elapsed))
    result['PendingClaims'] = (prefetched['pending'][sid] if prefetched else
        rows("""SELECT count(*) AS n FROM finance_documents
        WHERE store_id=:sid AND month=:month AND kind='reimbursement'
        AND status IN ('pending','reviewed')""", dict(sid=sid, month=month))[0].n)
    if result['COGS'] is not None:
        for key, name, sign in [('Opening','期初',1), ('Receipts','到货',1), ('Returns','退回',-1),
                                ('TransferIn','调入',1), ('TransferOut','调出',-1), ('Prizes','奖品',-1),
                                ('Losses','盘亏',-1), ('Closing','期末',-1)]:
            items.append(event('库存', f"{name} · 底稿 #{report['CountID']}", 5,
                               sign*result[key], StoreID=sid, Cost=True))
    return result, items


def drill(items, args):
    metric = args.get('Metric')
    business = args.get('BusinessID', type=int)
    card = args.get('CardID', type=int)
    category = args.get('CategoryID', type=int)
    selected = []
    for item in items:
        if business is not None and item['BusinessID'] != business:
            continue
        if card is not None and (item['BusinessID'] != 5 or item['CardID'] != card):
            continue
        if category is not None and item['CategoryID'] != category:
            continue
        kind = 'COGS' if item.get('Cost') else 'Expenses' if item['CategoryID'] else 'Income'
        if metric == 'Gross' and kind == 'Expenses' and item['CategoryID'] not in (2, 3):
            continue
        if metric in ('Gross', 'Profit') or kind == metric:
            sign = -1 if metric in ('Gross', 'Profit') and kind != 'Income' else 1
            selected.append(dict(item, Kind=kind, Amount=item['Amount']*sign))
    offset = max(0, args.get('Page', 1, type=int)-1)*50
    return dict(Items=selected[offset:offset+50], Total=len(selected))


def dashboard(month, target, current_store, read, warnings, args):
    selected = [s for s in stores() if target is None or s['ID'] == target]
    if not selected:
        return dict(Stores=[], Warnings=['未找到营业中的门店'])
    batch = getattr(read, 'batch', None)
    if batch is not None:
        calls = [('catalog', {}), ('periods', dict(Month=month))]
        if target in (None, current_store):
            calls.append(('inventory', dict(Month=month, StoreID=current_store)))
        ov_start = len(calls)
        if target is None and len(selected) > 1:
            for s in selected:
                calls.append(('overview', dict(Month=month, StoreID=s['ID'])))
        else:
            calls.append(('overview', dict(Month=month, StoreID=target or 0)))
        res = batch(calls)
        catalog = res[0]
        periods = {v['StoreID']: v for v in res[1] or []}
        inventory = (res[2] or {}) if target in (None, current_store) else {}
        overview = []
        for chunk in res[ov_start:]:
            if isinstance(chunk, list):
                overview.extend(chunk)
        if not catalog or not overview:
            return dict(Stores=[], Warnings=warnings or ['财务概览未就绪'])
    else:
        catalog = read('catalog')
        overview = read('overview', Month=month, StoreID=target or 0) if catalog else None
        if not overview:
            return dict(Stores=[], Warnings=warnings or ['财务概览未就绪'])
        periods = {v['StoreID']: v for v in read('periods', Month=month) or []}
        # Go restricts inventory detail to the actor's store. Peer summary fields
        # are already embedded in overview and do not require impersonation.
        inventory = {}
        if target in (None, current_store):
            inventory = read('inventory', Month=month, StoreID=current_store) or {}
    reports = {v['StoreID']: v for v in overview}
    cards = None
    if any(v['Status'] != 'closed' for v in overview):
        try:
            cards, mode = month_cards(month)
            if mode in ('estimate', 'draft'):
                warnings.append('月卡按试算或清分草稿展示，待确认')
        except (SQLAlchemyError, ValueError):
            warnings.append('月卡数据未就绪')
    results, details = [], []
    schema = inspect(db.session.connection())
    prefetched = None
    try:
        prefetched = _prefetch_store_data([s['ID'] for s in selected], month, catalog, reports, periods)
    except SQLAlchemyError:
        prefetched = None
    for store in selected:
        sid = store['ID']
        try:
            result, events = store_statement(store, reports[sid], periods[sid],
                inventory.get('Inventory') if sid == current_store else None,
                month, catalog, schema, cards, warnings, prefetched=prefetched)
            results.append(result)
            if args.get('Metric'):
                details.extend(events)
        except (SQLAlchemyError, KeyError, ValueError, TypeError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else '财务明细缺失或表结构未就绪'
            warnings.append(f"{store['Name']}：{message}")
    if len(results) != len(selected):
        warnings.append('数据不全，暂停展示合并金额')
    data = dict(Stores=results, Complete=len(results) == len(selected),
                Warnings=list(dict.fromkeys(warnings)))
    if data['Complete']:
        data['Summary'] = results[0] if target else combined(results)
    if args.get('Metric') and data['Complete']:
        data['Details'] = drill(details, args)
    return data


def combined(results):
    status_order = ('realtime', 'pre_close', 'settlement_confirmed', 'closed')
    summary = dict(Name='全品牌', StoreID=0,
                   Status=min((s['Status'] for s in results), key=status_order.index),
                   InventoryStatus=next((s['InventoryStatus'] for s in results
                                         if s['InventoryStatus'] != 'counted'), 'counted'))
    for key in ('Income','Expenses','Gross','Profit','Available','Platform','NetCashFlow',
                'Prepaid','Debt','Deposit','EmployeePayable','Personal', *INVENTORY):
        summary[key] = add(s[key] for s in results)
    for collection in ('Businesses', 'Cards', 'Categories', 'Channels', 'DailyChannels'):
        groups = defaultdict(list)
        for store in results:
            for row in store[collection]:
                key = row.get('ID', (row.get('Source'), row.get('Method'), row.get('Account')))
                groups[key].append(row)
        summary[collection] = [
            {k: add(r[k] for r in group) if k != 'ID' and (isinstance(v, int) or v is None)
             else v for k, v in group[0].items()} for group in groups.values()]
    return summary
