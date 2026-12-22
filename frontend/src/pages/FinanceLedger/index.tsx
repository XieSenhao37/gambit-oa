import { Table } from '@/components/AdaptiveTable';
import {
  AccountField,
  Amount,
  Context,
  Editor,
  IPField,
  Pending,
  cents,
  channels,
  label,
  options,
  required,
  status,
  useLoad,
  usePeriod,
  useWrite,
  yuan,
} from '@/components/Finance';
import { Daily, Entry, Transfer, get } from '@/services/finance';
import {
  Button,
  Form,
  Input,
  Popconfirm,
  Select,
  Space,
  Switch,
  Tabs,
  TimePicker,
} from 'antd';
import dayjs from 'dayjs';
import { useState } from 'react';
import Documents from './Documents';

function Transfers({ ctx }: { ctx: Context }) {
  const { month, catalog, sid, refresh } = ctx;
  const { data, error } = useLoad(month, (s) =>
    get<Transfer[]>('transfers', { Month: month }, s),
  );
  const [editing, edit] = useState(false);
  const { saving, save } = useWrite(refresh);
  return (
    <>
      <Button
        type="primary"
        onClick={() => edit(true)}
        style={{ marginBottom: 16 }}
      >
        申请调入
      </Button>
      {error ? (
        <Pending error={error} />
      ) : (
        <Table
          rowKey="ID"
          loading={data === undefined}
          dataSource={data || []}
          columns={[
            { title: '平调单', dataIndex: 'ID', width: 90 },
            {
              title: '调出门店',
              width: 125,
              render: (_, r) => label(catalog.stores, r.FromStoreID),
            },
            {
              title: '调入门店 / 运费承担方',
              width: 178,
              render: (_, r) => label(catalog.stores, r.ToStoreID),
            },
            {
              title: '卡牌细分',
              width: 130,
              render: (_, r) =>
                label(catalog.card_subcategories, r.CardSubcategoryID),
            },
            {
              title: '成本',
              dataIndex: 'Cost',
              align: 'right',
              width: 120,
              render: yuan,
            },
            {
              title: '运费',
              dataIndex: 'Freight',
              align: 'right',
              width: 96,
              render: yuan,
            },
            { title: '备注', dataIndex: 'Note', width: 166 },
            {
              title: '状态',
              width: 126,
              render: (_, r) =>
                r.Status === 'pending' ? '待调出店确认' : status(r.Status),
            },
            {
              title: '操作',
              width: 150,
              render: (_, r) =>
                r.Status === 'pending' && r.FromStoreID === sid ? (
                  <Space>
                    {['confirm', 'reject'].map((Action) => (
                      <Popconfirm
                        key={Action}
                        title={
                          Action === 'confirm'
                            ? '确认按成本调出？'
                            : '拒绝此申请？'
                        }
                        onConfirm={() =>
                          save('transfers/confirm', {
                            ID: r.ID,
                            Version: r.Version,
                            Action,
                          })
                        }
                      >
                        <Button size="small" disabled={saving}>
                          {Action === 'confirm' ? '确认' : '拒绝'}
                        </Button>
                      </Popconfirm>
                    ))}
                  </Space>
                ) : (
                  '—'
                ),
            },
          ]}
        />
      )}
      {editing && (
        <Editor
          ok="确认调入申请"
          title={'成本平调至' + label(catalog.stores, sid) + ' · ' + month}
          initial={{ Freight: 0 }}
          saving={saving}
          close={() => edit(false)}
          submit={(v) =>
            save('transfers', {
              ...v,
              Month: month,
              ToStoreID: sid,
              Cost: cents(v.Cost),
              Freight: cents(v.Freight),
            })
          }
        >
          <Form.Item name="FromStoreID" label="调出门店" rules={required}>
            <Select
              options={options(catalog.stores.filter((s) => s.ID !== sid))}
            />
          </Form.Item>
          <IPField catalog={catalog} />
          <Amount name="Cost" title="原采购成本" />
          <Amount name="Freight" title="运费（本店承担）" zero />
          <Form.Item noStyle shouldUpdate>
            {({ getFieldValue }) =>
              getFieldValue('Freight') > 0 && (
                <AccountField catalog={catalog} sid={sid} />
              )
            }
          </Form.Item>
          <Form.Item name="Note" label="货品与数量" rules={required}>
            <Input />
          </Form.Item>
        </Editor>
      )}
    </>
  );
}
function Closes({ ctx }: { ctx: Context }) {
  const { data, error } = useLoad(ctx.month, (s) =>
    get<Daily[]>('daily-closes', { Month: ctx.month }, s),
  );
  return data ? (
    <Table
      rowKey="ID"
      dataSource={data}
      columns={[
        { title: '营业日', dataIndex: 'BizDate', width: 130 },
        {
          title: '渠道',
          width: 110,
          render: (_, r) => channels[r.Source] || r.Source,
        },
        {
          title: '终端 / 班次',
          width: 152,
          render: (_, r) =>
            [r.Terminal, r.Shift].filter(Boolean).join(' / ') || '全日',
        },
        {
          title: '账户',
          render: (_, r) => label(ctx.catalog.accounts, r.AccountID),
        },
        { title: '清算方式', dataIndex: 'Method', width: 116 },
        ...Object.entries({
          RawAmount: '原始总额',
          CoveredAmount: '已覆盖逐笔',
          NetAmount: '净入账',
        }).map(([dataIndex, title]) => ({
          dataIndex,
          title,
          render: yuan,
          align: 'right' as const,
          width: 136,
        })),
      ]}
    />
  ) : (
    <Pending error={error} />
  );
}
const dictionary = {
  business_lines: '一级业务线',
  card_subcategories: '卡牌细分',
  expense_categories: '支出科目',
};
function Dictionary({ ctx }: { ctx: Context }) {
  const { catalog, sid, refresh } = ctx;
  const [kind, change] = useState<keyof typeof dictionary>('business_lines');
  const [item, edit] = useState<Partial<Entry>>();
  const [policy, configure] = useState(false);
  const { saving, save } = useWrite(refresh);
  const cutoff = dayjs()
    .startOf('day')
    .add(
      catalog.policies?.find((p) => p.StoreID === sid)?.CutoffMinutes || 0,
      'minute',
    );
  return (
    <>
      <div className="finance-tools" style={{ marginBottom: 18 }}>
        <Space>
          <Select
            style={{ width: 155 }}
            value={kind}
            onChange={change}
            options={Object.entries(dictionary).map(([value, label]) => ({
              value,
              label,
            }))}
          />
          <Button type="primary" onClick={() => edit({})}>
            新增
          </Button>
        </Space>
        <Button onClick={() => configure(true)}>
          本店切日时间 · {cutoff.format('HH:mm')}
        </Button>
      </div>
      <Table
        rowKey="ID"
        dataSource={catalog[kind]}
        pagination={false}
        columns={[
          { title: 'ID', dataIndex: 'ID', width: 84 },
          { title: '名称', dataIndex: 'Name' },
          {
            title: '启用',
            width: 100,
            render: (_, r) => (
              <Switch
                disabled={saving}
                checked={r.Enabled}
                onChange={(Enabled) =>
                  save('dictionaries', { Kind: kind, ID: r.ID, Enabled })
                }
              />
            ),
          },
          {
            title: '操作',
            width: 164,
            render: (_, r) => (
              <Space>
                <Button size="small" onClick={() => edit(r)}>
                  改名
                </Button>
                <Popconfirm
                  title={'删除「' + r.Name + '」？'}
                  description="历史引用会阻止删除。"
                  onConfirm={() =>
                    save('dictionaries', { Kind: kind, ID: r.ID, Delete: true })
                  }
                >
                  <Button danger size="small" disabled={saving}>
                    删除
                  </Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      {item && (
        <Editor
          title={
            (item.ID ? '改名 · #' + item.ID : '新增') + ' ' + dictionary[kind]
          }
          saving={saving}
          initial={item}
          close={() => edit(undefined)}
          submit={(v) =>
            save('dictionaries', {
              ID: item.ID,
              Kind: kind,
              Name: v.Name.trim(),
            })
          }
        >
          <Form.Item
            name="Name"
            label="名称"
            rules={[{ required: true, whitespace: true }]}
          >
            <Input maxLength={50} />
          </Form.Item>
        </Editor>
      )}
      {policy && (
        <Editor
          title="本店营业日切换时间"
          saving={saving}
          initial={{ time: cutoff }}
          close={() => configure(false)}
          submit={(v) =>
            save('policy', {
              CutoffMinutes: v.time.hour() * 60 + v.time.minute(),
            })
          }
        >
          <Form.Item name="time" label="切日时间" rules={required}>
            <TimePicker format="HH:mm" />
          </Form.Item>
        </Editor>
      )}
    </>
  );
}
export default function FinanceLedger() {
  const { query, chooser, sid, month, refresh, version } = usePeriod();
  const [tab, set] = useState('docs');
  const catalog = query.data;
  const ctx = catalog && { catalog, sid, month, refresh };
  return (
    <main className="oa-finance">
      <div className="finance-tools">{chooser}</div>
      <div className="oa-panel">
        {ctx ? (
          <Tabs
            key={month + version}
            activeKey={tab}
            onChange={set}
            items={[
              {
                key: 'docs',
                label: '收支与报销',
                children: <Documents ctx={ctx} />,
              },
              {
                key: 'transfers',
                label: '跨店成本平调',
                children: <Transfers ctx={ctx} />,
              },
              {
                key: 'daily',
                label: '渠道日结',
                children: <Closes ctx={ctx} />,
              },
              ...(ctx.catalog.actor.HQ
                ? [
                    {
                      key: 'dict',
                      label: '财务字典',
                      children: <Dictionary ctx={ctx} />,
                    },
                  ]
                : []),
            ]}
          />
        ) : (
          <Pending error={query.error} />
        )}
      </div>
    </main>
  );
}
