import { Table } from '@/components/AdaptiveTable';
import {
  AccountField,
  Amount,
  Context,
  Editor,
  Occurred,
  Panel,
  Pending,
  actorName,
  cents,
  label,
  options,
  required,
  status,
  useLoad,
  usePeriod,
  useWrite,
  yuan,
} from '@/components/Finance';
import {
  Contract,
  Period,
  Report,
  calculateShare,
  documents,
  get,
} from '@/services/finance';
import {
  Alert,
  Button,
  DatePicker,
  Descriptions,
  Drawer,
  Form,
  Input,
  InputNumber,
  Popconfirm,
  Radio,
  Select,
  Space,
  Switch,
  Tabs,
  Tag,
  message,
} from 'antd';
import dayjs from 'dayjs';
import { useState } from 'react';
import Inventory, { inventoryNames } from './Inventory';

function Contracts({ ctx, locked }: { ctx: Context; locked: boolean }) {
  const { catalog, refresh, month } = ctx;
  const { data, error } = useLoad(month, (s) =>
    get<Contract[]>('contracts', {}, s),
  );
  const { saving, save } = useWrite(refresh);
  const [item, edit] = useState<Partial<Contract>>();
  const hq = catalog.actor.HQ;
  return (
    <>
      <div className="finance-tools" style={{ marginBottom: 16 }}>
        <span className="oa-secondary">
          按生效日、终止日与免租期折算，生成后在台账审核。
        </span>
        {!locked && (
          <Space>
            {hq && <Button onClick={() => edit({})}>新增合同</Button>}
            <Popconfirm
              title={'生成 ' + month + ' 的固定费用草稿？'}
              onConfirm={() =>
                save('contracts/generate', { Month: month }, (result) =>
                  message.info(
                    '当月共 ' +
                      (Array.isArray(result) ? result.length : 0) +
                      ' 笔固定费',
                  ),
                )
              }
            >
              <Button type="primary" loading={saving}>
                生成当月草稿
              </Button>
            </Popconfirm>
          </Space>
        )}
      </div>
      {error ? (
        <Pending error={error} />
      ) : (
        <Table
          rowKey="ID"
          loading={data === undefined}
          dataSource={data || []}
          columns={[
            { title: '合同名称', dataIndex: 'Name', width: 200 },
            {
              title: '归属业务',
              width: 120,
              render: (_, r) => label(catalog.business_lines, r.BusinessLineID),
            },
            {
              title: '科目',
              width: 128,
              render: (_, r) =>
                label(catalog.expense_categories, r.ExpenseCategoryID),
            },
            {
              title: '月费',
              align: 'right',
              dataIndex: 'MonthlyAmount',
              width: 138,
              render: yuan,
            },
            {
              title: '生效区间',
              width: 220,
              render: (_, r) => r.StartDate + ' 至 ' + (r.EndDate || '长期'),
            },
            {
              title: '免租截至',
              width: 130,
              render: (_, r) => r.FreeUntil || '—',
            },
            {
              title: '状态',
              width: 85,
              render: (_, r) => (r.Enabled ? '启用' : '停用'),
            },
            {
              title: '操作',
              width: 90,
              render: (_, r) =>
                hq && !locked ? <a onClick={() => edit(r)}>编辑</a> : '—',
            },
          ]}
        />
      )}
      {item && (
        <Editor
          title={item.ID ? '编辑合同' : '新增固定费用合同'}
          saving={saving}
          close={() => edit(undefined)}
          initial={{
            Name: item.Name,
            BusinessLineID: item.BusinessLineID ?? 7,
            ExpenseCategoryID: item.ExpenseCategoryID ?? 8,
            MonthlyAmount: item.MonthlyAmount
              ? item.MonthlyAmount / 100
              : undefined,
            Enabled: item.Enabled ?? true,
            StartDate: dayjs(item.StartDate || month + '-01'),
            EndDate: item.EndDate ? dayjs(item.EndDate) : null,
            FreeUntil: item.FreeUntil ? dayjs(item.FreeUntil) : null,
          }}
          submit={(v) =>
            save('contracts', {
              ...v,
              ID: item.ID,
              Version: item.Version,
              MonthlyAmount: cents(v.MonthlyAmount),
              StartDate: v.StartDate.format('YYYY-MM-DD'),
              EndDate: v.EndDate?.format('YYYY-MM-DD') || '',
              FreeUntil: v.FreeUntil?.format('YYYY-MM-DD') || '',
            })
          }
        >
          <Form.Item name="Name" label="合同名称" rules={required}>
            <Input />
          </Form.Item>
          <Space wrap>
            <Form.Item name="BusinessLineID" label="业务线" rules={required}>
              <Select
                style={{ width: 160 }}
                options={options(catalog.business_lines)}
              />
            </Form.Item>
            <Form.Item
              name="ExpenseCategoryID"
              label="支出科目"
              rules={required}
            >
              <Select
                style={{ width: 180 }}
                options={options(
                  catalog.expense_categories.filter((i) => i.ID !== 1),
                )}
              />
            </Form.Item>
          </Space>
          <Amount name="MonthlyAmount" title="整月费用" />
          <Space wrap>
            <Form.Item name="StartDate" label="生效日" rules={required}>
              <DatePicker />
            </Form.Item>
            <Form.Item name="EndDate" label="终止日（含）">
              <DatePicker />
            </Form.Item>
            <Form.Item name="FreeUntil" label="免租截至（含）">
              <DatePicker />
            </Form.Item>
            <Form.Item name="Enabled" label="启用" valuePropName="checked">
              <Switch />
            </Form.Item>
          </Space>
        </Editor>
      )}
    </>
  );
}

function Share({ ctx, locked }: { ctx: Context; locked: boolean }) {
  const { catalog, sid, month, refresh } = ctx;
  const { data, error } = useLoad(month, (s) =>
    documents({ Month: month, Kind: 'cards_share' }, s),
  );
  const [editing, edit] = useState(false);
  const { saving, save } = useWrite(refresh);
  if (!data) return <Pending error={error} />;
  return (
    <>
      <div className="finance-tools">
        <span>线下回收价 × 3%（每张最高 ¥3） · 线下售卖利润 × 20%</span>
        {!locked && !data.length && (
          <Button type="primary" onClick={() => edit(true)}>
            录入门店分成
          </Button>
        )}
      </div>
      <Table
        rowKey="ID"
        pagination={false}
        dataSource={data}
        columns={[
          { title: '单号', dataIndex: 'ID' },
          { title: '归属月', dataIndex: 'Month' },
          { title: '营业日', dataIndex: 'BizDate' },
          { title: '分成合计', dataIndex: 'Amount', render: yuan },
          { title: '状态', dataIndex: 'Status', render: status },
        ]}
      />
      {editing && (
        <Editor
          title={month + ' · GAMBIT Cards 门店分成'}
          close={() => edit(false)}
          saving={saving}
          initial={{
            mode: 'calc',
            lines: [{ quantity: 1, price: 0 }],
            profit: 0,
            Method: '转账',
          }}
          submit={(v) => {
            const values = calculateShare(v);
            if (!values.Recycling && !values.Sales) {
              message.warning('分成合计须大于 0');
              return;
            }
            save('cards-share', {
              ...values,
              Method: v.Method,
              AccountID: v.AccountID,
              Month: month,
              OccurredAt: v.OccurredAt.toISOString(),
            });
          }}
        >
          <Form.Item name="mode">
            <Radio.Group
              options={[
                { label: '按单价计算', value: 'calc' },
                { label: '录入已核算金额', value: 'manual' },
              ]}
            />
          </Form.Item>
          <Form.Item noStyle shouldUpdate>
            {({ getFieldValue }) =>
              getFieldValue('mode') === 'calc' ? (
                <>
                  <Form.List name="lines">
                    {(fields, { add, remove }) => (
                      <>
                        {fields.map(({ name, key }) => (
                          <Space wrap key={key}>
                            <Amount
                              name={[name, 'price']}
                              title="回收单价"
                              zero
                            />
                            <Form.Item
                              name={[name, 'quantity']}
                              rules={required}
                              label="张数"
                            >
                              <InputNumber min={1} max={100000} precision={0} />
                            </Form.Item>
                            <Button onClick={() => remove(name)}>移除</Button>
                          </Space>
                        ))}
                        <Button
                          type="dashed"
                          onClick={() => add({ quantity: 1 })}
                        >
                          增加一组单价
                        </Button>
                      </>
                    )}
                  </Form.List>
                  <Amount name="profit" title="线下售卖利润" zero />
                </>
              ) : (
                <>
                  <Amount name="Recycling" title="回收返点" zero />
                  <Amount name="Sales" title="利润抽成" zero />
                </>
              )
            }
          </Form.Item>
          <Form.Item shouldUpdate>
            {({ getFieldsValue }) => {
              const a = calculateShare(getFieldsValue(true));
              return (
                <Alert
                  message={
                    '回收 ' +
                    yuan(a.Recycling) +
                    ' + 售卖 ' +
                    yuan(a.Sales) +
                    ' = ' +
                    yuan(a.Recycling + a.Sales)
                  }
                />
              );
            }}
          </Form.Item>
          <AccountField catalog={catalog} sid={sid} />
          <Form.Item name="Method" label="结算方式" rules={required}>
            <Input />
          </Form.Item>
          <Occurred />
        </Editor>
      )}
    </>
  );
}

function Snapshot({
  ctx,
  r,
  close,
}: {
  ctx: Context;
  r: Report;
  close: () => void;
}) {
  return (
    <Drawer
      title={
        ctx.month +
        ' · ' +
        label(ctx.catalog.stores, r.StoreID) +
        ' · 已关账快照'
      }
      width={720}
      open
      onClose={close}
    >
      <Descriptions
        column={2}
        bordered
        size="small"
        items={[
          ...Object.entries({
            Income: '营业收入',
            Expenses: '经营支出',
            Profit: '利润',
            NetCashFlow: '现金净流入',
            Prepaid: '预付',
            EmployeePayable: '待报销',
            Debt: '欠款',
            Deposit: '押金',
            ...inventoryNames,
          }).map(([k, label]) => ({
            label,
            children: yuan(r[k as keyof Report] as number),
          })),
          { label: '盘点底稿', children: '#' + r.CountID },
          {
            label: '清分版本',
            children: '#' + r.SettlementReportID + ' · v' + r.SettlementVersion,
          },
          {
            label: '清分摘要',
            span: 2,
            children: (
              <code style={{ wordBreak: 'break-all' }}>
                {r.SettlementDigest}
              </code>
            ),
          },
        ]}
      />
      <Table
        rowKey="id"
        pagination={false}
        dataSource={Object.entries(r.ByBusiness).map(([id, row]) => ({
          id,
          ...row,
        }))}
        columns={[
          {
            title: '业务线',
            render: (_, b) => label(ctx.catalog.business_lines, Number(b.id)),
          },
          { title: '收入', dataIndex: 'Income', render: yuan },
          { title: '支出', dataIndex: 'Expenses', render: yuan },
          { title: '贡献', dataIndex: 'Profit', render: yuan },
        ]}
      />
    </Drawer>
  );
}
function Month({
  ctx,
  tab,
  setTab,
}: {
  ctx: Context;
  tab: string;
  setTab: (s: string) => void;
}) {
  const { sid, catalog, month, refresh } = ctx;
  const { data, error } = useLoad(month, (s) =>
    Promise.all([
      get<Period[]>('periods', { Month: month }, s),
      get<Report[]>('overview', { Month: month }, s),
    ]),
  );
  const [snap, view] = useState<Report>();
  const { saving, save } = useWrite(refresh);
  if (!data) return <Pending error={error} />;
  const [periods, reports] = data;
  const locked = periods.find((p) => p.StoreID === sid)?.Status !== 'open';
  const rows = periods.map((p) => ({
    ...p,
    report: reports?.find((r) => r.StoreID === p.StoreID),
  }));
  return (
    <>
      <Panel
        title="月结进度"
        extra={
          <Tag>
            {periods.filter((p) => p.Status === 'closed').length} /{' '}
            {periods.length} 已关账
          </Tag>
        }
      >
        <Table
          rowKey="StoreID"
          dataSource={rows}
          pagination={false}
          columns={[
            {
              title: '门店',
              width: 125,
              render: (_, p) => (
                <strong>{label(catalog.stores, p.StoreID)}</strong>
              ),
            },
            { title: '期间', width: 136, dataIndex: 'Status', render: status },
            {
              title: '提交人',
              width: 94,
              render: (_, p) => actorName(p.SubmittedBy),
            },
            {
              title: '待审 / 缺固定费',
              width: 146,
              render: (_, p) =>
                p.report
                  ? p.report.Pending + ' / ' + p.report.MissingFixed
                  : '—',
            },
            {
              title: '库存',
              width: 116,
              render: (_, p) => status(p.report?.InventoryStatus || ''),
            },
            {
              title: '清分',
              width: 106,
              render: (_, p) =>
                p.report?.SettlementReportID
                  ? '已确认 v' + p.report.SettlementVersion
                  : '待确认',
            },
            {
              title: '利润',
              align: 'right',
              width: 130,
              render: (_, p) => yuan(p.report?.Profit),
            },
            {
              title: '操作',
              width: 202,
              fixed: 'right',
              render: (_, p) => {
                const r = p.report;
                if (!r) return '—';
                if (p.Status === 'closed')
                  return <a onClick={() => view(r)}>查看只读快照</a>;
                if (sid !== p.StoreID) return '—';
                const submit =
                  p.Status === 'open' &&
                  catalog.actor.Stores?.[sid] === 'manager';
                const final =
                  p.Status === 'store_submitted' &&
                  catalog.actor.HQ &&
                  catalog.actor.ID !== p.SubmittedBy;
                if (!submit && !final)
                  return p.Status === 'open'
                    ? '等待本店店长提交'
                    : '等待创始人确认';
                const title = submit ? '店长提交确认' : '创始人最终确认关账';
                return (
                  <Popconfirm
                    title={
                      month +
                      ' · ' +
                      label(catalog.stores, sid) +
                      ' · ' +
                      title +
                      '？'
                    }
                    description={
                      submit
                        ? '提交后本店当期将锁定。'
                        : '关账后生成不可变快照，无法撤销。'
                    }
                    onConfirm={() =>
                      save(submit ? 'periods/store-submit' : 'periods/close', {
                        Month: month,
                      })
                    }
                  >
                    <Button
                      type="primary"
                      disabled={
                        saving ||
                        r.COGS == null ||
                        !!r.Pending ||
                        !!r.MissingFixed ||
                        (final && !r.SettlementReportID)
                      }
                    >
                      {title}
                    </Button>
                  </Popconfirm>
                );
              },
            },
          ]}
        />
        {snap && <Snapshot ctx={ctx} r={snap} close={() => view(undefined)} />}
      </Panel>
      <section className="oa-panel">
        <Tabs
          activeKey={tab}
          onChange={setTab}
          items={[
            {
              key: 'contracts',
              label: '固定费用合同',
              children: <Contracts ctx={ctx} locked={locked} />,
            },
            {
              key: 'stock',
              label: '采购与月底盘点',
              children: <Inventory ctx={ctx} locked={locked} />,
            },
            {
              key: 'share',
              label: 'GAMBIT Cards 分成',
              children: <Share ctx={ctx} locked={locked} />,
            },
          ]}
        />
      </section>
    </>
  );
}
export default function FinanceMonthly() {
  const { chooser, query, sid, month, refresh, version } = usePeriod();
  const [tab, setTab] = useState('contracts');
  return (
    <main className="oa-finance">
      <div className="finance-tools">{chooser}</div>
      {query.data ? (
        <Month
          key={month + version}
          ctx={{ catalog: query.data, sid, month, refresh }}
          tab={tab}
          setTab={setTab}
        />
      ) : (
        <Pending error={query.error} />
      )}
    </main>
  );
}
