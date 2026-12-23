"""Authenticated OA gateway. All financial writes and voucher ACLs belong to Go."""
from concurrent.futures import ThreadPoolExecutor
from flask import Blueprint, abort, current_app, g, jsonify, request
import requests
from requests.adapters import HTTPAdapter
from sqlalchemy.exc import SQLAlchemyError

from app.middlewares.auth import login_required
from app.security.login_mode import ADMIN_ID, login_mode
from app.security.policy import can_page
from app.services import finance_metrics as metrics
from app.settlement.clock import now

bp = Blueprint('finance', __name__)
# Password-mode OA admin has local ID 0. Go requires a positive int64.
# Use a distinct service principal outside the uint32 staff ID range, never
# impersonate a real staff account. OA audit records retain the original ID.
OA_PASSWORD_ADMIN = 1 << 32
DASH, LEDGER, MONTHLY = 'finance-dashboard', 'finance-ledger', 'finance-monthly'
FOUNDER = {'periods/close', 'dictionaries', 'policy', 'payouts'}
WITH_STORE = {'daily-close', 'inventory/counts', 'inventory/moves',
              'attachments/upload', 'policy', 'payouts', 'cards-share', 'contracts',
              'contracts/generate', 'periods/store-submit', 'periods/close'}

_ORIG_REQUEST = requests.request
_SESSION = requests.Session()
_ADAPTER = HTTPAdapter(pool_connections=16, pool_maxsize=32)
_SESSION.mount('http://', _ADAPTER)
_SESSION.mount('https://', _ADAPTER)
_POOL = ThreadPoolExecutor(max_workers=8)


class UpstreamError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def role(path):
    if g.staff.headquarters or getattr(g.staff, 'role', '') == 'admin':
        return 'founder' if path in FOUNDER else 'hq'
    return 'manager' if g.grants.get(g.store_id) == 'manager' else 'worker'


def _upstream_context(path):
    base = (current_app.config.get('GAMBIT_SERVER_BASE_URL') or '').rstrip('/')
    token = current_app.config.get('GAMBIT_INTERNAL_TOKEN')
    if not base or not token:
        raise UpstreamError('财务服务尚未配置', 503)
    staff_id = g.staff.user_id
    if staff_id == ADMIN_ID and g.staff.headquarters and login_mode() == 'password':
        staff_id = OA_PASSWORD_ADMIN
    elif not 0 < staff_id < OA_PASSWORD_ADMIN:
        raise UpstreamError('无效员工编号', 403)
    headers = {'X-GAMBIT-INTERNAL-TOKEN': token, 'X-Gambit-Staff-ID': str(staff_id),
               'X-Gambit-Role': role(path), 'X-Gambit-Store-ID': str(g.store_id)}
    return base, headers


def _upstream_call(base, headers, path, params=None, body=None):
    sender = _SESSION.request if requests.request is _ORIG_REQUEST else requests.request
    try:
        res = sender('POST' if body is not None else 'GET',
            f'{base}/microapp_api/admin/finance/v1/{path}', headers=headers,
            params=params, json=body, timeout=(3, 25), allow_redirects=False)
        res.raise_for_status()
        result = res.json()
        if not isinstance(result, dict) or 'Code' not in result:
            raise ValueError()
        if result['Code'] != 0:
            raise UpstreamError(result.get('Msg') or result.get('Message') or '财务操作失败', 400)
        return result.get('Data')
    except (requests.RequestException, ValueError):
        raise UpstreamError('财务服务未响应，请刷新核对后按原编号重试')


def upstream(path, params=None, body=None):
    base, headers = _upstream_context(path)
    return _upstream_call(base, headers, path, params=params, body=body)


@bp.errorhandler(UpstreamError)
def upstream_error(error):
    return jsonify(Code=error.status, Message=str(error)), error.status


@bp.after_request
def private_response(response):
    response.headers['Cache-Control'] = 'private, no-store'
    return response


def clean_payload():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        abort(400, description='请求格式错误')
    return {k: v for k, v in payload.items()
            if k.replace('_', '').lower() not in ('actor', 'role', 'staffid', 'storeid', 'operatorid')}


def register(path, pages, write=False, restricted=False):
    @login_required(*pages)
    def proxy(**ids):
        target = path.replace('<int:item>', str(ids.get('item', '')))
        if restricted and role(target) == 'worker':
            abort(403, description='需要本店店长权限')
        if write:
            actor = role(target)
            if (target in FOUNDER or target == 'contracts') and actor not in ('hq', 'founder'):
                abort(403, description='需要总部管理权限')
            if target == 'periods/store-submit' and actor != 'manager':
                abort(403, description='仅本店店长可提交')
            data = clean_payload()
            if target == 'attachments/upload' and data.get('Kind') == 'payout_receipt' and actor != 'hq':
                abort(403, description='仅总部可上传打款回单')
            if target in WITH_STORE:
                data['StoreID'] = g.store_id
            if target == 'transfers':
                if any(k.lower() == 'tostoreid' and v != g.store_id for k, v in data.items()):
                    abort(403, description='请由调入门店申请')
                data['ToStoreID'] = g.store_id
            result = upstream(target, body=data)
        else:
            params = {k: request.args[k] for k in ('Month', 'Kind', 'Status', 'BeforeID',
                      'BizDate', 'Source', 'Terminal', 'Shift') if k in request.args}
            if path in ('documents', 'inventory', 'transfers', 'contracts', 'daily-close/preview'):
                params['StoreID'] = g.store_id
            if path == 'overview' and request.args.get('Scope') == 'store':
                params['StoreID'] = g.store_id
            result = upstream(target, params)
            if target == 'catalog' and isinstance(result, dict):
                result['stores'] = metrics.stores()
            if target == 'documents' and result:
                try:
                    metrics.attach_dimensions(result)
                except SQLAlchemyError:
                    raise UpstreamError('单据明细表未就绪', 503)
        return jsonify(Code=0, Data=result)

    method = 'POST' if write else 'GET'
    bp.add_url_rule('/' + path, method + '_' + path.replace('/', '_'), proxy, methods=[method])


for endpoint in ('capabilities', 'catalog', 'overview', 'periods'):
    register(endpoint, (DASH, MONTHLY, LEDGER))
for endpoint in ('documents', 'documents/<int:item>', 'attachments/<int:item>/view'):
    register(endpoint, (LEDGER, MONTHLY), restricted=True)
for endpoint in ('daily-close/preview', 'transfers'):
    register(endpoint, (LEDGER,), restricted=True)
for endpoint in ('inventory', 'contracts'):
    register(endpoint, (MONTHLY,), restricted=True)
for endpoint in ('documents/withdraw', 'documents/review', 'documents/review-batch',
                 'payouts', 'daily-close', 'transfers', 'transfers/confirm', 'policy',
                 'dictionaries', 'attachments/upload', 'attachments/finalize'):
    register(endpoint, (LEDGER,), True, True)
for endpoint in ('contracts', 'contracts/generate', 'inventory/counts', 'inventory/moves',
                 'cards-share', 'periods/store-submit', 'periods/close'):
    register(endpoint, (MONTHLY,), True, True)


@bp.post('/documents')
@login_required(LEDGER, MONTHLY)
def submit():
    data = clean_payload()
    if not isinstance(data.get('Kind'), str) or sum(k.lower() == 'kind' for k in data) != 1:
        abort(400)
    purchase = data['Kind'] in ('prepayment', 'inventory_receipt', 'purchase_refund')
    if role('documents') == 'worker' or not can_page(MONTHLY if purchase else LEDGER, g.store_id):
        abort(403)
    data['StoreID'] = g.store_id
    return jsonify(Code=0, Data=upstream('documents', body=data))


def month_arg():
    value = request.args.get('Month', now().strftime('%Y-%m'))
    try:
        start, _ = metrics.month_bounds(value)
        if start.year < 2000 or start.year >= 9999:
            raise ValueError()
    except (ValueError, OverflowError):
        abort(400, description='月份格式应为 YYYY-MM')
    return value


@bp.get('/daily-closes')
@login_required(LEDGER)
def daily_closes():
    if role('daily-closes') == 'worker':
        abort(403)
    try:
        return jsonify(Code=0, Data=metrics.daily_closes(g.store_id, month_arg()))
    except SQLAlchemyError:
        raise UpstreamError('日结记录未就绪', 503)


@bp.get('/dashboard')
@login_required('session')
def dashboard():
    # StoreId is a reporting dimension only. Never elevate the gateway identity
    # to the selected peer store, including when drilling into a comparison.
    authorized = [s['ID'] for s in metrics.stores()
                  if (g.staff.headquarters or s['ID'] in g.grants) and can_page(DASH, s['ID'])]
    if not authorized:
        abort(403)
    current = request.headers.get('X-Store-ID', type=int)
    g.store_id = current if current in authorized else authorized[0]
    month = month_arg()
    scope = request.args.get('Scope', 'all')
    sid = request.args.get('StoreId', type=int) if 'StoreId' in request.args else g.store_id
    if scope not in ('all', 'compare', 'store') or (scope == 'store' and (sid is None or sid <= 0)):
        abort(400, description='请检查视图与门店')
    warnings = []

    def read(path, **params):
        try:
            return upstream(path, params)
        except UpstreamError as exc:
            warnings.append(f'{path}：{exc}')
            return None

    def read_batch(calls):
        if len(calls) <= 1 or requests.request is not _ORIG_REQUEST:
            return [read(path, **params) for path, params in calls]
        prepared = []
        for path, params in calls:
            try:
                prepared.append((path, params, _upstream_context(path), None))
            except UpstreamError as exc:
                prepared.append((path, params, None, exc))
        futures = {}
        for idx, (path, params, ctx, exc) in enumerate(prepared):
            if ctx is not None:
                base, headers = ctx
                futures[idx] = _POOL.submit(_upstream_call, base, headers, path, params)
        results = [None] * len(calls)
        for idx, (path, _, _, exc) in enumerate(prepared):
            if exc is not None:
                warnings.append(f'{path}：{exc}')
                continue
            try:
                results[idx] = futures[idx].result()
            except UpstreamError as err:
                warnings.append(f'{path}：{err}')
        return results

    read.batch = read_batch

    try:
        data = metrics.dashboard(month, sid if scope == 'store' else None, g.store_id,
                                 read, warnings, request.args)
    except (SQLAlchemyError, ValueError, KeyError, TypeError, AttributeError):
        current_app.logger.warning('财务报表数据不完整，请核对表结构与上游版本')
        data = dict(Stores=[], Warnings=warnings + ['财务数据未就绪，请核对表结构与服务版本'])
    return jsonify(Code=0, Data=dict(data, Month=month, Scope=scope))
