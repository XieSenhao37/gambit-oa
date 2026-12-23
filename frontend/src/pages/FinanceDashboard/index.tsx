import { Table } from '@/components/AdaptiveTable';
import { Panel, Pending, status, useLoad, yuan } from '@/components/Finance';
import { Catalog, Dashboard, Fact, Statement, get } from '@/services/finance';
import { getCurrentStoreId } from '@/utils/pageStores';
import { useModel } from '@umijs/max';
import {
  Alert,
  Button,
  DatePicker,
  Drawer,
  Empty,
  Segmented,
  Space,
  Tag,
  Tooltip,
} from 'antd';
import dayjs from 'dayjs';
import { useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Tooltip as ChartTip,
  Legend,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from 'recharts';
import { DocumentView } from '../FinanceLedger/Documents';

type Metric = 'Income' | 'Expenses' | 'COGS' | 'Profit' | 'Gross';
type Drill = {
  Metric: Metric;
  StoreId: number;
  BusinessID?: number;
  CardID?: number;
  CategoryID?: number;
  title: string;
};
const metrics: Record<Metric, string> = {
  Income: '营业收入',
  COGS: '销货成本',
  Expenses: '经营支出',
  Gross: '业务毛利',
  Profit: '经营利润',
};
const scopes = [
  { label: '全品牌合并', value: 'all' },
  { label: '四店对比', value: 'compare' },
  { label: '当前门店', value: 'store' },
];
function Details({
  month,
  stores,
  drill,
  close,
}: {
  month: string;
  stores: Statement[];
  drill: Drill;
  close: () => void;
}) {
  const [Page, page] = useState(1);
  const [documentID, show] = useState<number>();
  const { initialState } = useModel('@@initialState');
  const sid = getCurrentStoreId();
  const store = initialState?.auth?.Stores.find((x) => x.Id === sid);
  const canView =
    store?.Pages.includes('finance-ledger') &&
    ['manager', 'admin'].includes(store.Role);
  const catalog = useLoad(String(!!documentID), (signal) =>
    documentID && canView
      ? get<Catalog>('catalog', {}, signal)
      : Promise.resolve(undefined),
  );
  const { title, ...params } = drill;
  const { data, error } = useLoad(String(Page), (s) =>
    get<Dashboard>(
      'dashboard',
      {
        ...params,
        Scope: drill.StoreId ? 'store' : 'all',
        StoreId: drill.StoreId || undefined,
        Month: month,
        Page,
      },
      s,
    ),
  );
  const details = data?.Details;
  return (
    <Drawer open title={title} width={760} onClose={close}>
      {details ? (
        <Table<Fact>
          rowKey={(_, i) => String(i)}
          dataSource={details.Items}
          pagination={{
            current: Page,
            pageSize: 50,
            showSizeChanger: false,
            total: details.Total,
            onChange: page,
          }}
          columns={[
            {
              title: '门店',
              width: 100,
              render: (_, r) =>
                stores.find((x) => x.StoreID === r.StoreID)?.Name,
            },
            {
              title: '业务线',
              width: 92,
              render: (_, r) =>
                stores[0].Businesses.find((x) => x.ID === r.BusinessID)?.Name,
            },
            { title: '来源', dataIndex: 'Source', width: 120 },
            {
              title: '原单 / 底稿',
              width: 180,
              render: (_, r) =>
                canView && r.StoreID === sid && r.DocumentID ? (
                  <a onClick={() => show(r.DocumentID)}>{r.Reference}</a>
                ) : (
                  r.Reference
                ),
            },
            {
              title: '金额',
              dataIndex: 'Amount',
              align: 'right',
              render: yuan,
              width: 130,
            },
          ]}
        />
      ) : (
        <Pending error={error || data?.Warnings.join('，')} />
      )}
      {documentID && catalog.data && (
        <DocumentView
          id={documentID}
          ctx={{ catalog: catalog.data, sid, month, refresh: () => {} }}
          readOnly
          close={() => show(undefined)}
        />
      )}
    </Drawer>
  );
}
function StatementPanel({
  data,
  month,
  compare,
}: {
  data: Dashboard;
  month: string;
  compare: boolean;
}) {
  const [drill, set] = useState<Drill>();
  const { Stores, Summary: total } = data;
  if (!Stores.length) return <Empty description="暂无可核对的经营数据" />;
  const visible = compare || !total ? Stores : [total];
  const breakdown = total || Stores[0];
  const click = (amount: number | null, params: Drill) =>
    amount == null ? (
      '—'
    ) : (
      <a
        className={amount < 0 ? 'finance-negative' : ''}
        onClick={() => set(params)}
      >
        {yuan(amount)}
      </a>
    );
  const rows: { name: string; metric: Metric; category?: number }[] = [
    { name: '营业收入', metric: 'Income' },
    { name: '盒装卡牌销货成本', metric: 'COGS' },
    { name: '业务毛利', metric: 'Gross' },
    { name: '经营支出（含物料、奖品）', metric: 'Expenses' },
    ...breakdown.Categories.filter((c) => c.ID !== 1).map((c) => ({
      name: c.Name,
      metric: 'Expenses' as const,
      category: c.ID,
    })),
    { name: '经营利润', metric: 'Profit' },
  ];
  const inventoryPending = Stores.filter((x) => x.COGS == null).map(
    (x) => x.Name,
  );
  const notices = Stores.map((s) =>
    [
      s.PendingClaims && s.PendingClaims + ' 笔待审报销',
      s.MissingDays && s.MissingDays + ' 天未日结',
      s.MissingFixed && s.MissingFixed + ' 项固定费未确认',
      s.COGS == null &&
        (s.InventoryStatus === 'invalid_count' ? '盘点异常' : '待盘点'),
    ]
      .filter(Boolean)
      .join(' · '),
  );
  return (
    <>
      {total && (
        <div className="finance-kpis">
          <div>
            营业收入<strong>{yuan(total.Income)}</strong>
            <small>毛利 {yuan(total.Gross)}</small>
          </div>
          <div className="finance-profit">
            经营利润
            <strong>
              {total.Profit == null ? '待核算' : yuan(total.Profit)}
            </strong>
            <small>
              {inventoryPending.length
                ? inventoryPending.join('、') + ' 需核对盘点'
                : '支出 ' + yuan(total.Expenses)}
            </small>
          </div>
          <div>
            经营现金净流入<strong>{yuan(total.NetCashFlow)}</strong>
            <small>门店资金流水</small>
          </div>
          <div>
            期末自有库存<strong>{yuan(total.Closing)}</strong>
            <small>销货成本 {yuan(total.COGS)}</small>
          </div>
          <div>
            预付及平台待提现
            <strong>{yuan(total.Prepaid + total.Platform)}</strong>
            <small>
              预付 {yuan(total.Prepaid)} · 待提现 {yuan(total.Platform)}
            </small>
          </div>
          <div>
            可用资金<strong>{yuan(total.Available)}</strong>
            <small>
              待报销 {yuan(total.EmployeePayable)} · 欠款 {yuan(total.Debt)}
            </small>
          </div>
        </div>
      )}
      <Space className="finance-notices" wrap size={20}>
        {Stores.map((s, i) => (
          <span key={s.StoreID}>
            <b>{s.Name} </b>
            {status(s.Status)}
            {notices[i]}
          </span>
        ))}
      </Space>
      <Panel
        title="月度经营损益"
        extra={<span className="oa-secondary">单位 · 元</span>}
      >
        <Table
          dataSource={rows}
          rowKey="name"
          pagination={false}
          rowClassName={(r) => (r.category ? '' : 'finance-summary')}
          columns={[
            {
              title: '损益项目',
              width: 230,
              fixed: 'left',
              render: (_, r) =>
                r.category ? (
                  <span style={{ paddingLeft: 18 }}>{r.name}</span>
                ) : (
                  r.name
                ),
            },
            ...visible.map((s) => ({
              title: s.Name,
              width: 158,
              align: 'right' as const,
              render: (_: unknown, r: (typeof rows)[number]) =>
                click(
                  r.category
                    ? s.Categories.find((c) => c.ID === r.category)?.Amount ?? 0
                    : s[r.metric],
                  {
                    Metric: r.metric,
                    CategoryID: r.category,
                    StoreId: s.StoreID,
                    title: s.Name + ' · ' + r.name,
                  },
                ),
            })),
          ]}
        />
      </Panel>
      <Panel title="业务线贡献" extra={<Tag>{breakdown.Name}</Tag>}>
        <ResponsiveContainer width="100%" height={246}>
          <BarChart data={breakdown.Businesses}>
            <CartesianGrid vertical={false} stroke="#eef0f4" />
            <XAxis dataKey="Name" axisLine={false} tickLine={false} />
            <YAxis
              width={78}
              tickFormatter={(n) => (n / 100).toLocaleString()}
              axisLine={false}
              tickLine={false}
            />
            <ChartTip formatter={(v) => yuan(Number(v))} />
            <Legend />
            <Bar
              dataKey="Income"
              name="收入"
              fill="#292d34"
              maxBarSize={30}
              radius={[3, 3, 0, 0]}
            />
            <Bar
              dataKey="Profit"
              name="贡献"
              fill="#1677ff"
              maxBarSize={30}
              radius={[3, 3, 0, 0]}
            />
          </BarChart>
        </ResponsiveContainer>
        <Table
          rowKey="ID"
          pagination={false}
          dataSource={breakdown.Businesses}
          columns={[
            { title: '业务线', dataIndex: 'Name', width: 120 },
            ...(
              ['Income', 'COGS', 'Gross', 'Expenses', 'Profit'] as Metric[]
            ).map((k) => ({
              title: k === 'Profit' ? '扣除归属支出后贡献' : metrics[k],
              align: 'right' as const,
              width: 150,
              render: (_: unknown, b: Statement['Businesses'][number]) =>
                click(b[k], {
                  Metric: k,
                  StoreId: breakdown.StoreID,
                  BusinessID: b.ID,
                  title: b.Name + ' · ' + metrics[k],
                }),
            })),
          ]}
        />
      </Panel>
      <div className="finance-grid">
        <Panel
          title="卡牌 IP"
          extra={
            <Tooltip title="按库存总额盘点，不向各 IP 强行分摊销货成本">
              <span className="oa-secondary">按已标记分录</span>
            </Tooltip>
          }
        >
          <Table
            rowKey="ID"
            pagination={false}
            dataSource={breakdown.Cards}
            columns={[
              { title: '细分', dataIndex: 'Name', width: 120 },
              ...(['Income', 'Expenses'] as const).map((k) => ({
                title: metrics[k],
                align: 'right' as const,
                width: 140,
                render: (_: unknown, r: Statement['Cards'][number]) =>
                  click(r[k], {
                    Metric: k,
                    StoreId: breakdown.StoreID,
                    CardID: r.ID,
                    title: r.Name + ' · ' + metrics[k],
                  }),
              })),
            ]}
          />
        </Panel>
        <Panel title="渠道对账">
          <Table
            pagination={false}
            rowKey={(r) => JSON.stringify([r.Source, r.Method, r.Account])}
            dataSource={breakdown.Channels}
            columns={[
              {
                title: '渠道 / 清算账户',
                width: 180,
                render: (_, r) => (
                  <>
                    {r.Source}
                    <div className="oa-secondary">
                      {[r.Method, r.Account].filter(Boolean).join(' · ')}
                    </div>
                  </>
                ),
              },
              {
                title: '收入',
                width: 116,
                dataIndex: 'Inflow',
                render: yuan,
                align: 'right',
              },
              {
                title: '退款',
                width: 100,
                dataIndex: 'Refund',
                render: yuan,
                align: 'right',
              },
              {
                title: '净额',
                width: 116,
                dataIndex: 'Net',
                render: yuan,
                align: 'right',
              },
            ]}
          />
        </Panel>
      </div>
      {!!breakdown.DailyChannels.length && (
        <Panel title="日结原始总额核对">
          <Table
            rowKey="Source"
            pagination={false}
            dataSource={breakdown.DailyChannels}
            columns={[
              { title: '渠道', dataIndex: 'Source', width: 120 },
              ...Object.entries({
                Raw: '日结原始总额',
                Covered: '已覆盖逐笔',
                Increment: '日结净增量',
                Posted: '收入入账合计',
                Difference: '入账 − 日结',
              }).map(([dataIndex, title]) => ({
                title,
                dataIndex,
                width: 150,
                align: 'right' as const,
                render: (v: number) => (
                  <span
                    className={
                      dataIndex === 'Difference' && v ? 'finance-negative' : ''
                    }
                  >
                    {yuan(v)}
                  </span>
                ),
              })),
            ]}
          />
        </Panel>
      )}
      <Panel title="资金与往来">
        <Table
          dataSource={Stores}
          rowKey="StoreID"
          pagination={false}
          expandable={{
            expandedRowRender: (s) => (
              <Space wrap>
                {s.Accounts.map((a) => (
                  <Tag key={a.Name}>
                    {a.Name} {yuan(a.Amount)}
                  </Tag>
                ))}
              </Space>
            ),
          }}
          columns={[
            { title: '门店', dataIndex: 'Name', width: 120 },
            ...Object.entries({
              Available: '可用资金',
              Platform: '待提现',
              Personal: '个人代收',
              Prepaid: '预付款',
              EmployeePayable: '待报销',
              Debt: '欠款',
              Deposit: '押金负债',
            }).map(([dataIndex, title]) => ({
              title,
              dataIndex,
              width: 138,
              align: 'right' as const,
              render: yuan,
            })),
          ]}
        />
      </Panel>
      {drill && (
        <Details
          month={month}
          stores={Stores}
          drill={drill}
          close={() => set(undefined)}
        />
      )}
    </>
  );
}
export default function FinanceDashboard() {
  const [month, setMonth] = useState(dayjs().format('YYYY-MM'));
  const [scope, setScope] = useState('all');
  const [version, refresh] = useState(0);
  const queryScope = scope === 'store' ? 'store' : 'all';
  const sid = getCurrentStoreId();
  const key = `${month}:${queryScope}:${queryScope === 'store' ? sid : 0}:${version}`;
  const { data, error } = useLoad(key, (s) =>
    get<Dashboard>(
      'dashboard',
      { Month: month, Scope: queryScope, StoreId: sid },
      s,
    ),
  );
  const states = [...new Set(data?.Stores.map((s) => s.Status))];
  return (
    <main className="oa-finance">
      <div className="finance-tools">
        <Segmented
          options={scopes}
          value={scope}
          onChange={(v) => setScope(String(v))}
        />
        <Space>
          {states.length === 1 ? status(states[0]) : null}
          <DatePicker
            picker="month"
            value={dayjs(month)}
            allowClear={false}
            onChange={(d) => d && setMonth(d.format('YYYY-MM'))}
          />
          <Button onClick={() => refresh(version + 1)}>刷新</Button>
        </Space>
      </div>
      {data?.Warnings.map((w) => (
        <Alert key={w} type="warning" message={w} showIcon />
      ))}
      {data ? (
        <StatementPanel
          key={key}
          data={data}
          month={month}
          compare={scope === 'compare'}
        />
      ) : (
        <Pending error={error} />
      )}
    </main>
  );
}
