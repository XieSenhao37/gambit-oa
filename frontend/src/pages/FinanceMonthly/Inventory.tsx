import { Table } from '@/components/AdaptiveTable';
import {
  AccountField,
  Amount,
  Context,
  Editor,
  IPField,
  Occurred,
  Pending,
  cents,
  kinds,
  label,
  options,
  required,
  status,
  useLoad,
  useWrite,
  yuan,
} from '@/components/Finance';
import { Stock, get } from '@/services/finance';
import {
  Button,
  Descriptions,
  Form,
  Input,
  InputNumber,
  Select,
  Space,
} from 'antd';
import { useState } from 'react';
import Documents from '../FinanceLedger/Documents';
export const inventoryNames = {
  Opening: '期初',
  Receipts: '到货',
  Returns: '采购退回',
  TransferIn: '调入',
  TransferOut: '调出',
  Prizes: '奖品领用',
  Losses: '盘亏',
  Closing: '期末盘点',
  COGS: '销货成本',
};
const moves: Record<string, string> = {
  receipt: '到货',
  return: '退回',
  transfer_in: '调入',
  transfer_out: '调出',
  prize: '奖品领用',
  loss: '盘亏',
};
const purchase = ['prepayment', 'inventory_receipt', 'purchase_refund'];
export default function Inventory({
  ctx,
  locked,
}: {
  ctx: Context;
  locked: boolean;
}) {
  const { catalog, sid, month, refresh } = ctx;
  const { data, error } = useLoad(month, (s) =>
    get<Stock>('inventory', { Month: month }, s),
  );
  const [action, open] = useState('');
  const { save, saving } = useWrite(refresh);
  const close = () => open('');
  if (!data) return <Pending error={error} />;
  const { Inventory: v, Counts, Lines, Moves } = data;
  const latest = Counts?.find((c) => c.ID === v.CountID);
  return (
    <Space direction="vertical" size={20} style={{ width: '100%' }}>
      <div className="finance-tools">
        {status(v.InventoryStatus)}
        {!locked && (
          <Space wrap>
            {purchase.map((k) => (
              <Button key={k} onClick={() => open(k)}>
                {kinds[k]}
              </Button>
            ))}
            <Button onClick={() => open('move')}>奖品领用 / 盘亏</Button>
            <Button type="primary" onClick={() => open('count')}>
              {v.CountID ? '修订盘点' : '登记盘点'}
            </Button>
          </Space>
        )}
      </div>
      <Descriptions
        bordered
        size="small"
        column={{ xs: 1, sm: 2, md: 3 }}
        items={Object.entries(inventoryNames).map(([key, label]) => ({
          label,
          children: yuan(v[key as keyof typeof inventoryNames]),
        }))}
      />
      {latest && (
        <>
          <strong>
            底稿 v{latest.Version} · 盘点人 #{latest.CountedBy} · {latest.Basis}
          </strong>
          <Table
            rowKey="ID"
            pagination={false}
            dataSource={Lines || []}
            columns={[
              {
                title: '卡牌细分',
                render: (_, r) =>
                  label(catalog.card_subcategories, r.CardSubcategoryID),
              },
              { title: '说明', dataIndex: 'Note' },
              {
                title: '期末成本',
                dataIndex: 'Amount',
                render: yuan,
                align: 'right',
              },
            ]}
          />
        </>
      )}
      <strong>采购记录</strong>
      <Documents ctx={ctx} purchases />
      <strong>库存变动</strong>
      <Table
        rowKey="ID"
        dataSource={Moves || []}
        columns={[
          { title: '编号', dataIndex: 'ID', width: 100 },
          { title: '变动类型', render: (_, r) => moves[r.Kind] || r.Kind },
          {
            title: '细分',
            render: (_, r) =>
              label(catalog.card_subcategories, r.CardSubcategoryID),
          },
          { title: '备注', dataIndex: 'Note' },
          { title: '成本', align: 'right', dataIndex: 'Amount', render: yuan },
        ]}
      />
      {purchase.includes(action) && (
        <Editor
          title={month + ' · ' + kinds[action]}
          saving={saving}
          close={close}
          submit={(form) => {
            const {
              Amount,
              CardSubcategoryID,
              OccurredAt,
              RelatedID,
              AccountID,
              Note,
              Method,
            } = form;
            const offset = action === 'inventory_receipt' && RelatedID;
            save('documents', {
              Kind: action,
              Month: month,
              OccurredAt: OccurredAt.toISOString(),
              RelatedID: RelatedID || 0,
              AccountID: offset ? 0 : AccountID,
              Source: 'supplier',
              Method: offset ? '预付核销' : Method,
              Note,
              Amount: cents(Amount),
              Lines: [
                { BusinessLineID: 5, CardSubcategoryID, Amount: cents(Amount) },
              ],
            });
          }}
        >
          {action !== 'prepayment' && (
            <Form.Item
              name="RelatedID"
              label={
                action === 'inventory_receipt'
                  ? '核销预付单号（现付留空）'
                  : '退还预付单号（库存退货留空）'
              }
            >
              <InputNumber min={1} precision={0} />
            </Form.Item>
          )}
          <IPField catalog={catalog} />
          <Amount />
          <Occurred />
          <Form.Item noStyle shouldUpdate>
            {({ getFieldValue }) =>
              !(
                action === 'inventory_receipt' && getFieldValue('RelatedID')
              ) && (
                <>
                  <AccountField catalog={catalog} sid={sid} />
                  <Form.Item name="Method" label="结算方式" rules={required}>
                    <Select
                      options={['转账', '现金', '微信', '支付宝'].map(
                        (value) => ({ value, label: value }),
                      )}
                    />
                  </Form.Item>
                </>
              )
            }
          </Form.Item>
          <Form.Item name="Note" label="供应商及货品" rules={required}>
            <Input />
          </Form.Item>
        </Editor>
      )}
      {action === 'move' && (
        <Editor
          title={month + ' · 非销售出库'}
          saving={saving}
          close={close}
          submit={(form) =>
            save('inventory/moves', {
              ...form,
              Amount: cents(form.Amount),
              Month: month,
            })
          }
        >
          <Form.Item name="Kind" label="变动类型" rules={required}>
            <Select
              options={['prize', 'loss'].map((value) => ({
                value,
                label: moves[value],
              }))}
            />
          </Form.Item>
          <IPField catalog={catalog} />
          <Amount title="成本" />
          <Form.Item name="Note" label="用途或原因" rules={required}>
            <Input />
          </Form.Item>
        </Editor>
      )}
      {action === 'count' && (
        <Editor
          title={month + ' · 盘点底稿'}
          close={close}
          saving={saving}
          initial={{
            Basis: latest?.Basis,
            OpeningAmount: v.Opening == null ? undefined : v.Opening / 100,
            Lines: Lines?.length
              ? Lines.map((l) => ({
                  CardSubcategoryID: l.CardSubcategoryID || undefined,
                  Note: l.Note,
                  Amount: l.Amount / 100,
                }))
              : [{}],
          }}
          submit={(form) =>
            save('inventory/counts', {
              Month: month,
              ReplacesID: v.CountID,
              Basis: form.Basis,
              OpeningAmount:
                form.OpeningAmount == null
                  ? undefined
                  : cents(form.OpeningAmount),
              Lines: form.Lines.map((l: any) => ({
                ...l,
                Amount: cents(l.Amount),
              })),
            })
          }
        >
          <Amount
            name="OpeningAmount"
            title="期初自有库存（首次必填，后续留空结转）"
            zero
            optional
          />
          <Form.Item name="Basis" label="估值依据" rules={required}>
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.List name="Lines">
            {(fields, { add, remove }) => (
              <>
                {fields.map(({ key, name }) => (
                  <div key={key}>
                    <Space align="start" wrap>
                      <Form.Item
                        label="卡牌细分"
                        name={[name, 'CardSubcategoryID']}
                      >
                        <Select
                          style={{ width: 138 }}
                          allowClear
                          placeholder="合计"
                          options={options(catalog.card_subcategories)}
                        />
                      </Form.Item>
                      <Amount name={[name, 'Amount']} title="期末成本" zero />
                      <Button
                        disabled={fields.length === 1}
                        onClick={() => remove(name)}
                      >
                        移除
                      </Button>
                    </Space>
                    <Form.Item name={[name, 'Note']}>
                      <Input placeholder="货品、数量或估值说明" />
                    </Form.Item>
                  </div>
                ))}
                <Button type="dashed" onClick={() => add({})}>
                  添加盘点行
                </Button>
              </>
            )}
          </Form.List>
          <Form.Item noStyle shouldUpdate>
            {({ getFieldValue }) => (
              <p>
                期末合计　
                {yuan(
                  (getFieldValue('Lines') || []).reduce(
                    (sum: number, l: any) => sum + cents(l?.Amount || 0),
                    0,
                  ),
                )}
              </p>
            )}
          </Form.Item>
        </Editor>
      )}
    </Space>
  );
}
