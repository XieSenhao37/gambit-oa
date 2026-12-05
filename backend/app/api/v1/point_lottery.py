from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, request
from sqlalchemy import func

from app import db
from app.middlewares.auth import login_required
from app.models import Config, CouponPromotion, CouponRecord, PointLotteryDraw, PointLotteryPrize
from app.security.policy import audit

point_lottery_bp = Blueprint('point_lottery', __name__)
CONFIG_KEY = 'PointLotteryConfig'
REFERRAL_COUPON_PROMOTION_ID = 11
REQUIRED_ENABLED_PRIZES = 8
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')
DEFAULT_CONFIG = {'Enabled': False, 'CostPoints': 1, 'DailyLimit': 0, 'RulesText': ''}


def _now():
    return datetime.now(SHANGHAI_TZ).replace(tzinfo=None)


def _config_row():
    return Config.query.filter_by(config_key=CONFIG_KEY).first()


def _config_value(row=None):
    value = DEFAULT_CONFIG.copy()
    if row and isinstance(row.config_value, dict):
        for key in value:
            if key in row.config_value:
                value[key] = row.config_value[key]
    return value


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _issued_count(promotion_id):
    return db.session.query(func.count(CouponRecord.id)).filter(
        CouponRecord.promotion_id == promotion_id,
        CouponRecord.deleted_at.is_(None),
    ).scalar() or 0


def _promotion_available(promotion, now):
    return max(0, promotion.count - (promotion.raffle_reserved or 0) - _issued_count(promotion.id))


def _active_promotion(promotion_id, now):
    if not _is_int(promotion_id) or promotion_id <= 0 or promotion_id == REFERRAL_COUPON_PROMOTION_ID:
        return None
    promotion = CouponPromotion.query.filter(
        CouponPromotion.id == promotion_id,
        CouponPromotion.deleted_at.is_(None),
        CouponPromotion.start_date <= now,
        CouponPromotion.end_date > now,
    ).first()
    return promotion


def _enabled_prizes():
    return PointLotteryPrize.query.filter(
        PointLotteryPrize.deleted_at.is_(None),
        PointLotteryPrize.status == 1,
    ).all()


def _validate_enabled_prizes(previous_enabled_count=None):
    if not _config_value(_config_row())['Enabled']:
        return
    prizes = _enabled_prizes()
    if not any(prize.weight > 0 for prize in prizes):
        raise ValueError('活动开启时至少需要一个权重大于 0 的奖品')
    if previous_enabled_count is not None and previous_enabled_count < REQUIRED_ENABLED_PRIZES:
        if not previous_enabled_count <= len(prizes) <= REQUIRED_ENABLED_PRIZES:
            raise ValueError('九宫格活动开启时须固定配置 8 个启用奖品')
        return
    if len(prizes) != REQUIRED_ENABLED_PRIZES:
        raise ValueError('九宫格活动开启时须固定配置 8 个启用奖品')


def _validate_prize(body):
    name = body.get('Name')
    prize_type = body.get('Type')
    weight = body.get('Weight')
    stock = body.get('Stock')
    sort = body.get('Sort', 0)
    promotion_id = body.get('CouponPromotionId')
    is_starred = body.get('IsStarred', False)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30:
        raise ValueError('奖品名称须为 1 至 30 个字符')
    if prize_type not in ('coupon', 'none'):
        raise ValueError('奖品类型无效')
    if not isinstance(is_starred, bool):
        raise ValueError('星标参数无效')
    if not _is_int(weight) or not 0 <= weight <= 1_000_000:
        raise ValueError('权重须为 0 至 1000000 的整数')
    if not _is_int(stock) or (stock != -1 and stock < 0):
        raise ValueError('库存须为 -1 或非负整数')
    if not _is_int(sort):
        raise ValueError('排序须为整数')
    if prize_type == 'coupon':
        if not _active_promotion(promotion_id, _now()):
            raise ValueError('请选择有效的非邀请优惠券活动')
    else:
        if promotion_id not in (None, ''):
            raise ValueError('谢谢参与奖品不能关联优惠券活动')
        if is_starred:
            raise ValueError('谢谢参与不能设为星标奖品')
    return {
        'name': name.strip(),
        'prize_type': prize_type,
        'coupon_promotion_id': promotion_id if prize_type == 'coupon' else None,
        'weight': weight,
        'stock': stock,
        'sort': sort,
        'is_starred': is_starred if prize_type == 'coupon' else False,
    }


def _format_yuan(cents):
    text = f'{cents / 100:.2f}'.rstrip('0').rstrip('.')
    return f'¥{text}'


def _coupon_benefit(promotion):
    coupon_type = promotion.coupon_type
    amount = promotion.amount or 0
    if coupon_type == 0:
        return f'减 {amount} 小时'
    if coupon_type == 1:
        return f'减 {_format_yuan(amount)}'
    if coupon_type == 2:
        discount = f'{amount / 10:.1f}'.rstrip('0').rstrip('.')
        return f'{discount} 折'
    if coupon_type == 3:
        return '免单'
    return '优惠券'


def _coupon_threshold(promotion):
    minimum = promotion.minimum_amount or 0
    if minimum <= 0:
        return '无门槛'
    if promotion.coupon_type == 0:
        return f'满 {minimum} 小时可用'
    return f'满 {_format_yuan(minimum)} 可用'


def _prize_view(prize, now, probabilities):
    raw_promotion = db.session.get(CouponPromotion, prize.coupon_promotion_id) if prize.coupon_promotion_id else None
    available = max(0, prize.stock - prize.issued_count) if prize.stock >= 0 else -1
    promotion_title = raw_promotion.title if raw_promotion else None
    activity_name = raw_promotion.activity_name if raw_promotion else None
    coupon_type = raw_promotion.coupon_type if raw_promotion else None
    coupon_amount = raw_promotion.amount if raw_promotion else None
    coupon_minimum = raw_promotion.minimum_amount if raw_promotion else None
    coupon_scenes = list(raw_promotion.applicable_scenes or []) if raw_promotion else []
    coupon_benefit = _coupon_benefit(raw_promotion) if raw_promotion else None
    coupon_threshold = _coupon_threshold(raw_promotion) if raw_promotion else None
    if prize.prize_type == 'coupon':
        active_promotion = _active_promotion(prize.coupon_promotion_id, now)
        if active_promotion:
            available = min(available, _promotion_available(active_promotion, now)) if available >= 0 else _promotion_available(active_promotion, now)
        else:
            available = 0
    return {
        'Id': prize.id,
        'Name': prize.name,
        'Type': prize.prize_type,
        'CouponPromotionId': prize.coupon_promotion_id,
        'CouponPromotionTitle': promotion_title,
        'CouponActivityName': activity_name,
        'CouponType': coupon_type,
        'CouponAmount': coupon_amount,
        'CouponMinimumAmount': coupon_minimum,
        'CouponApplicableScenes': coupon_scenes,
        'CouponBenefit': coupon_benefit,
        'CouponThreshold': coupon_threshold,
        'Weight': prize.weight,
        'Stock': prize.stock,
        'IssuedCount': prize.issued_count,
        'Sort': prize.sort,
        'Status': prize.status,
        'IsStarred': bool(prize.is_starred),
        'Available': available,
        'Probability': probabilities.get(prize.id, 0),
    }


@point_lottery_bp.get('/config')
@login_required('point-lottery')
def get_config():
    return jsonify({'Code': 0, 'Message': 'success', 'Data': _config_value(_config_row())})


@point_lottery_bp.put('/config')
@login_required('point-lottery')
def update_config():
    body = request.get_json(silent=True) or {}
    enabled = body.get('Enabled')
    cost = body.get('CostPoints')
    limit = body.get('DailyLimit')
    rules = body.get('RulesText', '')
    if not isinstance(enabled, bool) or not _is_int(cost) or cost < 1:
        return jsonify({'Code': 1, 'Message': '每次消耗积分须为大于等于 1 的整数', 'Data': None}), 400
    if not _is_int(limit) or limit < 0:
        return jsonify({'Code': 1, 'Message': '每日上限须为非负整数', 'Data': None}), 400
    if not isinstance(rules, str) or len(rules) > 500:
        return jsonify({'Code': 1, 'Message': '活动规则最多 500 个字符', 'Data': None}), 400
    value = {'Enabled': enabled, 'CostPoints': cost, 'DailyLimit': limit, 'RulesText': rules.strip()}
    try:
        if enabled:
            prizes = _enabled_prizes()
            if len(prizes) != REQUIRED_ENABLED_PRIZES:
                raise ValueError('开启活动前须固定配置 8 个启用奖品')
            if not any(prize.weight > 0 for prize in prizes):
                raise ValueError('开启活动前至少需要一个权重大于 0 的奖品')
        now = datetime.utcnow()
        row = _config_row()
        if row:
            row.config_value = value
            row.updated_at = now
        else:
            db.session.add(Config(config_key=CONFIG_KEY, config_value=value, created_at=now, updated_at=now))
        audit('point-lottery:config', CONFIG_KEY, value)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'Code': 1, 'Message': str(error), 'Data': None}), 400
    return jsonify({'Code': 0, 'Message': '保存成功', 'Data': value})


@point_lottery_bp.get('/prizes')
@login_required('point-lottery')
def list_prizes():
    now = _now()
    prizes = PointLotteryPrize.query.filter(PointLotteryPrize.deleted_at.is_(None)).order_by(
        PointLotteryPrize.sort.asc(), PointLotteryPrize.id.asc(),
    ).all()
    weighted = []
    total = 0
    for prize in prizes:
        if prize.status != 1 or prize.weight <= 0:
            continue
        if prize.stock >= 0 and prize.issued_count >= prize.stock:
            continue
        if prize.prize_type == 'coupon':
            promotion = _active_promotion(prize.coupon_promotion_id, now)
            if not promotion or _promotion_available(promotion, now) <= 0:
                continue
        weighted.append(prize)
        total += prize.weight
    probabilities = {prize.id: prize.weight * 100 / total for prize in weighted} if total else {}
    items = [_prize_view(prize, now, probabilities) for prize in prizes]
    return jsonify({'Code': 0, 'Message': 'success', 'Data': {'Items': items}})


@point_lottery_bp.get('/coupon-promotions')
@login_required('point-lottery')
def list_coupon_promotions():
    now = _now()
    promotions = CouponPromotion.query.filter(
        CouponPromotion.deleted_at.is_(None),
        CouponPromotion.id != REFERRAL_COUPON_PROMOTION_ID,
        CouponPromotion.start_date <= now,
        CouponPromotion.end_date > now,
    ).order_by(CouponPromotion.end_date.asc(), CouponPromotion.id.asc()).all()
    items = [{
        'Id': item.id,
        'Title': item.title,
        'ActivityName': item.activity_name,
        'CouponType': item.coupon_type,
        'Amount': item.amount,
        'MinimumAmount': item.minimum_amount,
        'ApplicableScenes': list(item.applicable_scenes or []),
        'Benefit': _coupon_benefit(item),
        'Threshold': _coupon_threshold(item),
        'Available': _promotion_available(item, now),
        'StartDate': _format_time(item.start_date),
        'EndDate': _format_time(item.end_date),
    } for item in promotions]
    return jsonify({'Code': 0, 'Message': 'success', 'Data': {'Items': items}})


@point_lottery_bp.post('/prizes')
@login_required('point-lottery')
def create_prize():
    body = request.get_json(silent=True) or {}
    try:
        previous_enabled_count = len(_enabled_prizes())
        values = _validate_prize(body)
        now = datetime.utcnow()
        prize = PointLotteryPrize(**values, created_at=now, updated_at=now, status=1)
        db.session.add(prize)
        db.session.flush()
        _validate_enabled_prizes(previous_enabled_count)
        audit('point-lottery:prize', str(prize.id), values)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'Code': 1, 'Message': str(error), 'Data': None}), 400
    return jsonify({'Code': 0, 'Message': '创建成功', 'Data': {'Id': prize.id}})


@point_lottery_bp.put('/prizes/<int:prize_id>')
@login_required('point-lottery')
def update_prize(prize_id):
    prize = PointLotteryPrize.query.filter_by(id=prize_id).with_for_update().first_or_404()
    body = request.get_json(silent=True) or {}
    try:
        previous_enabled_count = len(_enabled_prizes())
        values = _validate_prize(body)
        for key, value in values.items():
            setattr(prize, key, value)
        prize.updated_at = datetime.utcnow()
        db.session.flush()
        _validate_enabled_prizes(previous_enabled_count)
        audit('point-lottery:prize', str(prize.id), values)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'Code': 1, 'Message': str(error), 'Data': None}), 400
    return jsonify({'Code': 0, 'Message': '保存成功', 'Data': {'Id': prize.id}})


@point_lottery_bp.patch('/prizes/<int:prize_id>/status')
@login_required('point-lottery')
def update_prize_status(prize_id):
    body = request.get_json(silent=True) or {}
    status = body.get('Status')
    if not _is_int(status) or status not in (0, 1):
        return jsonify({'Code': 1, 'Message': '状态无效', 'Data': None}), 400
    previous_enabled_count = len(_enabled_prizes())
    prize = PointLotteryPrize.query.filter_by(id=prize_id).with_for_update().first_or_404()
    prize.status = status
    prize.updated_at = datetime.utcnow()
    try:
        _validate_enabled_prizes(previous_enabled_count)
        audit('point-lottery:prize-status', str(prize.id), {'Status': status})
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'Code': 1, 'Message': str(error), 'Data': None}), 400
    return jsonify({'Code': 0, 'Message': '保存成功', 'Data': {'Id': prize.id, 'Status': prize.status}})


@point_lottery_bp.patch('/prizes/<int:prize_id>/star')
@login_required('point-lottery')
def update_prize_star(prize_id):
    body = request.get_json(silent=True) or {}
    is_starred = body.get('IsStarred')
    if not isinstance(is_starred, bool):
        return jsonify({'Code': 1, 'Message': '星标参数无效', 'Data': None}), 400
    prize = PointLotteryPrize.query.filter_by(id=prize_id).with_for_update().first_or_404()
    if prize.prize_type != 'coupon':
        return jsonify({'Code': 1, 'Message': '仅优惠券奖品可设为星标奖品', 'Data': None}), 400
    prize.is_starred = is_starred
    prize.updated_at = datetime.utcnow()
    audit('point-lottery:prize-star', str(prize.id), {'IsStarred': is_starred})
    db.session.commit()
    return jsonify({'Code': 0, 'Message': '保存成功', 'Data': {'Id': prize.id, 'IsStarred': bool(prize.is_starred)}})


@point_lottery_bp.delete('/prizes/<int:prize_id>')
@login_required('point-lottery')
def delete_prize(prize_id):
    previous_enabled_count = len(_enabled_prizes())
    prize = PointLotteryPrize.query.filter_by(id=prize_id).with_for_update().first_or_404()
    prize.deleted_at = datetime.utcnow()
    prize.updated_at = datetime.utcnow()
    try:
        _validate_enabled_prizes(previous_enabled_count)
        audit('point-lottery:prize-delete', str(prize.id))
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'Code': 1, 'Message': str(error), 'Data': None}), 400
    return jsonify({'Code': 0, 'Message': '删除成功', 'Data': {'Id': prize.id}})


@point_lottery_bp.put('/prizes/reorder')
@login_required('point-lottery')
def reorder_prizes():
    body = request.get_json(silent=True) or {}
    ids = body.get('Ids')
    if (
        not isinstance(ids, list)
        or not ids
        or not all(_is_int(item) and item > 0 for item in ids)
        or len(set(ids)) != len(ids)
    ):
        return jsonify({'Code': 1, 'Message': '排序参数无效', 'Data': None}), 400
    prizes = PointLotteryPrize.query.filter(
        PointLotteryPrize.deleted_at.is_(None),
    ).with_for_update().all()
    prize_map = {prize.id: prize for prize in prizes}
    if set(ids) != set(prize_map.keys()):
        db.session.rollback()
        return jsonify({'Code': 1, 'Message': '奖品列表已变更，请刷新后重试', 'Data': None}), 400
    now = datetime.utcnow()
    for index, prize_id in enumerate(ids, start=1):
        prize = prize_map[prize_id]
        prize.sort = index
        prize.updated_at = now
    audit('point-lottery:prize-reorder', 'prizes', {'Ids': ids})
    db.session.commit()
    return jsonify({'Code': 0, 'Message': '排序已保存', 'Data': {'Ids': ids}})


@point_lottery_bp.get('/records')
@login_required('point-lottery')
def list_records():
    try:
        page_no = int(request.args.get('PageNo', 1))
        page_size = int(request.args.get('PageSize', 20))
    except (TypeError, ValueError):
        return jsonify({'Code': 1, 'Message': '分页参数无效', 'Data': None}), 400
    if page_no < 1 or page_size < 1 or page_size > 100:
        return jsonify({'Code': 1, 'Message': '分页参数无效', 'Data': None}), 400
    query = PointLotteryDraw.query
    nickname = request.args.get('NickName', '').strip()
    prize_type = request.args.get('PrizeType', '').strip()
    if nickname:
        query = query.filter(PointLotteryDraw.nick_name.like(f'%{nickname}%'))
    if prize_type in ('coupon', 'none'):
        query = query.filter(PointLotteryDraw.prize_type == prize_type)
    elif prize_type:
        return jsonify({'Code': 1, 'Message': '奖品类型无效', 'Data': None}), 400
    total = query.count()
    rows = query.order_by(PointLotteryDraw.created_at.desc(), PointLotteryDraw.id.desc()).offset(
        (page_no - 1) * page_size,
    ).limit(page_size).all()
    items = [{
        'Id': row.id,
        'CreatedAt': _format_time(row.created_at),
        'NickName': row.nick_name or '玩家',
        'Avatar': row.avatar,
        'PrizeName': row.prize_name,
        'PrizeType': row.prize_type,
        'IsStarred': bool(row.is_starred),
        'CostPoints': row.cost_points,
        'CouponRecordId': row.coupon_record_id,
    } for row in rows]
    return jsonify({'Code': 0, 'Message': 'success', 'Data': {'Items': items, 'Total': total}})


def _format_time(value):
    return value.strftime('%Y-%m-%d %H:%M:%S') if value else None
