from functools import wraps
import re
import traceback
import uuid
from pathlib import Path
from werkzeug.exceptions import HTTPException
from flask import Blueprint, jsonify, request, current_app
from sqlalchemy import and_, func, or_, text

from app.models import PayOrder, PointAccount, User, WalletAccount
from app import db
from datetime import datetime
from app.utils.crypto import decrypt_phone, encrypt_phone
from app.middlewares.auth import login_required

user_bp = Blueprint('user', __name__)

USER_LIST_SORT_FIELDS = {
    'PointBalance': 'point_balance',
    'WalletBalance': 'wallet_balance',
    'TotalConsumptionAmount': 'total_consumption_amount',
}
_OPEN_ID_COLLATION_CACHE: dict[tuple[int, str], str | None] = {}
_VALID_COLLATION_RE = re.compile(r'^[A-Za-z0-9_]+$')


def _user_list_errors(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except HTTPException:
            raise
        except Exception as exc:
            db.session.rollback()
            error_id=uuid.uuid4().hex[:12]
            original=getattr(exc,'orig',exc)
            args_value=getattr(original,'args',())
            code=args_value[0] if args_value and isinstance(args_value[0],int) else None
            # Frames only: never log SQL parameters, phone numbers or credential-bearing messages.
            frames=' > '.join(f'{Path(f.filename).name}:{f.lineno}:{f.name}' for f in traceback.extract_tb(exc.__traceback__))
            current_app.logger.error('user_list_failed error_id=%s type=%s database_code=%s frames=%s',error_id,type(exc).__name__,code,frames)
            return jsonify(Code=500,Message='用户列表加载失败，请提供错误编号以核对服务端日志',ErrorId=error_id,Data=None),500
    return wrapped


def _format_user_time(value):
    # PyMySQL returns zero/invalid MySQL DATETIME values as strings.
    # A single legacy date must not crash the entire customer list.
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            current_app.logger.warning('user_list invalid_datetime omitted')
            return None
    return value.strftime('%Y-%m-%d %H:%M:%S')


def _mysql_target_collation(target_table: str) -> str | None:
    bind = db.session.get_bind()
    if bind.dialect.name != 'mysql':
        return None
    cache_key = (id(bind), target_table)
    use_cache = not current_app.testing
    if use_cache and cache_key in _OPEN_ID_COLLATION_CACHE:
        return _OPEN_ID_COLLATION_CACHE[cache_key]
    try:
        rows = db.session.execute(
            text(
                'SELECT TABLE_NAME, COLLATION_NAME '
                'FROM information_schema.COLUMNS '
                'WHERE TABLE_SCHEMA = DATABASE() '
                'AND TABLE_NAME IN (:users_table, :target_table) '
                'AND COLUMN_NAME = :column_name'
            ),
            {
                'users_table': User.__tablename__,
                'target_table': target_table,
                'column_name': 'open_id',
            },
        ).all()
    except Exception:
        current_app.logger.warning('user_list collation_probe_failed target=%s', target_table)
        return None
    collations = {table_name: collation for table_name, collation in rows}
    users_collation = collations.get(User.__tablename__)
    target_collation = collations.get(target_table)
    # Only apply explicit COLLATE when MySQL tables actually differ (e.g. legacy
    # utf8mb4_unicode_ci wallet_accounts vs utf8mb4_0900_ai_ci users). Forcing
    # COLLATE when both sides already match breaks index lookup on the joined column.
    resolved = None
    if (
        users_collation
        and target_collation
        and users_collation != target_collation
        and _VALID_COLLATION_RE.match(target_collation)
    ):
        resolved = target_collation
    if use_cache:
        _OPEN_ID_COLLATION_CACHE[cache_key] = resolved
    return resolved


def _open_id_join_expr(target_table: str):
    collation = _mysql_target_collation(target_table)
    return User.open_id.collate(collation) if collation else User.open_id


def _consumption_subquery():
    return db.session.query(
        PayOrder.open_id.label('open_id'),
        func.sum(PayOrder.amount).label('total_consumption_amount'),
    ).filter(
        PayOrder.deleted_at.is_(None),
        PayOrder.pay_status == 1,
        or_(
            PayOrder.play_order_id.isnot(None),
            PayOrder.catering_id.isnot(None),
        ),
    ).group_by(PayOrder.open_id).subquery()


def _fetch_point_balances(open_ids: list[str]) -> dict[str, int]:
    if not open_ids:
        return {}
    rows = db.session.query(
        PointAccount.open_id,
        PointAccount.balance,
    ).filter(
        PointAccount.deleted_at.is_(None),
        PointAccount.open_id.in_(open_ids),
    ).all()
    return {open_id: int(balance or 0) for open_id, balance in rows}


def _fetch_wallet_balances(open_ids: list[str]) -> dict[str, int]:
    if not open_ids:
        return {}
    rows = db.session.query(
        WalletAccount.open_id,
        WalletAccount.balance,
    ).filter(
        WalletAccount.deleted_at.is_(None),
        WalletAccount.open_id.in_(open_ids),
    ).all()
    return {open_id: int(balance or 0) for open_id, balance in rows}


def _fetch_consumption_amounts(open_ids: list[str]) -> dict[str, int]:
    if not open_ids:
        return {}
    rows = db.session.query(
        PayOrder.open_id,
        func.coalesce(func.sum(PayOrder.amount), 0),
    ).filter(
        PayOrder.deleted_at.is_(None),
        PayOrder.pay_status == 1,
        or_(
            PayOrder.play_order_id.isnot(None),
            PayOrder.catering_id.isnot(None),
        ),
        PayOrder.open_id.in_(open_ids),
    ).group_by(PayOrder.open_id).all()
    return {open_id: int(total or 0) for open_id, total in rows}


def _query_user_page(base_query, sort_field: str | None, sort_order: str, page_size: int, offset: int):
    if sort_field is None:
        page_users = base_query.order_by(User.id.asc()).limit(page_size).offset(offset).all()
        open_ids = list({user.open_id for user in page_users if user.open_id})
        point_map = _fetch_point_balances(open_ids)
        wallet_map = _fetch_wallet_balances(open_ids)
        consumption_map = _fetch_consumption_amounts(open_ids)
        return [
            (
                user,
                point_map.get(user.open_id, 0),
                wallet_map.get(user.open_id, 0),
                consumption_map.get(user.open_id, 0),
            )
            for user in page_users
        ]

    if sort_field == 'PointBalance':
        point_balance = func.coalesce(PointAccount.balance, 0).label('point_balance')
        sort_expr = point_balance.asc() if sort_order == 'asc' else point_balance.desc()
        rows = base_query.with_entities(User, point_balance).outerjoin(
            PointAccount,
            and_(
                PointAccount.open_id == _open_id_join_expr(PointAccount.__tablename__),
                PointAccount.deleted_at.is_(None),
            ),
        ).order_by(sort_expr, User.id.asc()).limit(page_size).offset(offset).all()
        open_ids = list({user.open_id for user, _ in rows if user.open_id})
        wallet_map = _fetch_wallet_balances(open_ids)
        consumption_map = _fetch_consumption_amounts(open_ids)
        return [
            (
                user,
                int(point_balance_value or 0),
                wallet_map.get(user.open_id, 0),
                consumption_map.get(user.open_id, 0),
            )
            for user, point_balance_value in rows
        ]

    if sort_field == 'WalletBalance':
        wallet_balance = func.coalesce(WalletAccount.balance, 0).label('wallet_balance')
        sort_expr = wallet_balance.asc() if sort_order == 'asc' else wallet_balance.desc()
        rows = base_query.with_entities(User, wallet_balance).outerjoin(
            WalletAccount,
            and_(
                WalletAccount.open_id == _open_id_join_expr(WalletAccount.__tablename__),
                WalletAccount.deleted_at.is_(None),
            ),
        ).order_by(sort_expr, User.id.asc()).limit(page_size).offset(offset).all()
        open_ids = list({user.open_id for user, _ in rows if user.open_id})
        point_map = _fetch_point_balances(open_ids)
        consumption_map = _fetch_consumption_amounts(open_ids)
        return [
            (
                user,
                point_map.get(user.open_id, 0),
                int(wallet_balance_value or 0),
                consumption_map.get(user.open_id, 0),
            )
            for user, wallet_balance_value in rows
        ]

    consumption_subquery = _consumption_subquery()
    total_consumption_amount = func.coalesce(
        consumption_subquery.c.total_consumption_amount,
        0,
    ).label('total_consumption_amount')
    sort_expr = (
        total_consumption_amount.asc()
        if sort_order == 'asc'
        else total_consumption_amount.desc()
    )
    rows = base_query.with_entities(User, total_consumption_amount).outerjoin(
        consumption_subquery,
        consumption_subquery.c.open_id == _open_id_join_expr(PayOrder.__tablename__),
    ).order_by(sort_expr, User.id.asc()).limit(page_size).offset(offset).all()
    open_ids = list({user.open_id for user, _ in rows if user.open_id})
    point_map = _fetch_point_balances(open_ids)
    wallet_map = _fetch_wallet_balances(open_ids)
    return [
        (
            user,
            point_map.get(user.open_id, 0),
            wallet_map.get(user.open_id, 0),
            int(total_consumption_value or 0),
        )
        for user, total_consumption_value in rows
    ]


@user_bp.route('/list', methods=['GET'])
@login_required('users')
@_user_list_errors
def get_user_list():
    page = max(1, request.args.get('Current', 1, type=int) or 1)
    page_size = max(1, request.args.get('PageSize', 10, type=int) or 10)
    id = request.args.get('Id', type=int)
    open_id = request.args.get('OpenId')
    role = request.args.get('Role', type=int)
    user_type = request.args.get('UserType', type=int)
    nick_name = request.args.get('NickName')
    phone_number = request.args.get('PhoneNumber')

    # 添加月卡用户筛选
    is_month_card_user = request.args.get('IsMonthCardUser')
    sort_field = request.args.get('SortField')
    sort_order = request.args.get('SortOrder', 'asc')

    if sort_field not in USER_LIST_SORT_FIELDS:
        sort_field = None
    if sort_order not in ('asc', 'desc'):
        sort_order = 'asc'
    if sort_field is None:
        sort_order = 'asc'

    # 仅在 users 基础查询上筛选和计数，避免 COUNT(*) 重复执行多表外连接与全表订单聚合。
    query = db.session.query(User).filter(User.deleted_at.is_(None))

    from flask import g
    if not g.staff.headquarters:
        from app.models import PlayOrder, Catering
        from app.utils.store import get_request_store_id
        sid = get_request_store_id()
        query = query.filter(or_(User.registered_store_id == sid,
            User.open_id.in_(db.session.query(PlayOrder.open_id).filter(PlayOrder.store_id == sid)),
            User.open_id.in_(db.session.query(Catering.open_id).filter(Catering.store_id == sid))))

    if id:
        query = query.filter(User.id == id)
    if open_id:
        query = query.filter(User.open_id == open_id)
    if role is not None:
        query = query.filter(User.role == role)
    if user_type is not None:
        query = query.filter(User.user_type == user_type)
    if nick_name:
        query = query.filter(User.nick_name.like(f'%{nick_name}%'))
    if phone_number:
        # 对输入的手机号进行加密，然后用加密后的值进行筛选
        encrypted_phone = encrypt_phone(phone_number)
        query = query.filter(User.phone_number == encrypted_phone)
    # 月卡用户筛选逻辑：有效月卡需有到期时间且尚未到期。
    if is_month_card_user is not None:
        if is_month_card_user == '1':  # 是月卡用户
            query = query.filter(
                User.month_card_expire.isnot(None),
                User.month_card_expire > datetime.now(),
            )
        elif is_month_card_user == '0':  # 不是月卡用户
            query = query.filter(or_(
                User.month_card_expire.is_(None),
                User.month_card_expire <= datetime.now(),
            ))

    total = query.with_entities(func.count(User.id)).scalar() or 0
    offset = (page - 1) * page_size
    if total == 0 or offset >= total:
        page_rows = []
    else:
        page_rows = _query_user_page(query, sort_field, sort_order, page_size, offset)

    # 格式化返回数据
    users = [{
        'Id': user.id,
        'OpenId': user.open_id,
        'UserType': user.user_type,
        'Role': user.role,
        'NickName': user.nick_name,
        'Gender': user.gender,
        'PhoneNumber': decrypt_phone(user.phone_number) if user.phone_number else None,
        'MonthCardExpire': _format_user_time(user.month_card_expire),
        'PointBalance': int(point_balance_value or 0),
        'WalletBalance': int(wallet_balance_value or 0),
        'TotalConsumptionAmount': int(total_consumption_value or 0),
        'CreatedAt': _format_user_time(user.created_at),
        'UpdatedAt': _format_user_time(user.updated_at)
    } for user, point_balance_value, wallet_balance_value, total_consumption_value in page_rows]

    return jsonify({
        'Code': 0,
        'Message': 'success',
        'Data': {
            'Total': total,
            'CurrentPage': page,
            'PageSize': page_size,
            'Items': users
        }
    })

@user_bp.route('/<int:user_id>', methods=['PUT'])
@login_required('staff-access')
def update_user(user_id):
    return jsonify(Code=400, Message='请在员工及门店授权管理中修改角色', Data=None), 400
