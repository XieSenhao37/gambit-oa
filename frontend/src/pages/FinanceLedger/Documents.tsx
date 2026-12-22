import { Table } from '@/components/AdaptiveTable';
import {
  AccountField,
  Amount,
  Context,
  Editor,
  Occurred,
  Pending,
  actorName,
  cents,
  channels,
  kinds,
  label,
  options,
  states,
  status,
  useLoad,
  useWrite,
  yuan,
} from '@/components/Finance';
import {
  Detail,
  DocumentRow,
  documents,
  get,
  receipt,
  secureURL,
} from '@/services/finance';
import {
  Alert,
  Button,
  DatePicker,
  Descriptions,
  Drawer,
  Form,
  Input,
  Popconfirm,
  Select,
  Space,
  Tag,
  Upload,
  message,
} from 'antd';
import { useState } from 'react';

export function DocumentView({
  readOnly = false,
  id,
  ctx,
  close,
}: {
  readOnly?: boolean;
  id: number;
  ctx: Context;
  close: () => void;
}) {
  const { catalog, refresh, sid } = ctx;
  const { data, error } = useLoad(String(id), (s) =>
    get<Detail>('documents/' + id, {}, s),
  );
  const [modal, open] = useState('');
  const { saving, save } = useWrite(refresh);
  const [attachment, setAttachment] = useState<number>();
  const [uploading, setUploading] = useState(false);
  const [url, view] = useState('');
  const d = data?.Document;
  const review = (Action: string, Note = '') =>
    save(
      'documents/review',
      { ID: id, Version: d?.Version, Action, Note },
      close,
    );
  const canReview =
    !readOnly &&
    d &&
    ['draft', 'pending', 'reviewed'].includes(d.Status) &&
    (d.Status !== 'reviewed' || catalog.actor.HQ);
  const canPay =
    !readOnly &&
    catalog.actor.HQ &&
    d?.Status === 'approved' &&
    d.Matched < d.Amount;
  const remaining = d ? d.Amount - d.Matched : 0;
  return (
    <Drawer
      title={'单据 #' + id}
      open
      width={800}
      onClose={close}
      className="oa-order-detail"
      extra={
        <Space>
          {canReview && (
            <>
              <Button danger disabled={saving} onClick={() => open('reject')}>
                驳回
              </Button>
              <Popconfirm
                title="确认审核通过此单？"
                onConfirm={() => review('approve')}
              >
                <Button
                  type="primary"
                  disabled={
                    saving ||
                    (d.Kind === 'reimbursement' &&
                      d.SubmittedBy === catalog.actor.ID)
                  }
                >
                  {d.Kind === 'reimbursement' && !catalog.actor.HQ
                    ? '初审通过'
                    : '审批通过'}
                </Button>
              </Popconfirm>
            </>
          )}
          {canPay && (
            <Button type="primary" onClick={() => open('pay')}>
              登记打款
            </Button>
          )}
        </Space>
      }
    >
      {data && d ? (
        <Space direction="vertical" size={20} style={{ width: '100%' }}>
          {d.DuplicateWarning && (
            <Alert
              type="warning"
              showIcon
              message="附近时段有相近金额，请核对是否重复"
            />
          )}
          <Descriptions
            column={2}
            bordered
            size="small"
            items={[
              { label: '类型', children: kinds[d.Kind] },
              {
                label: '状态',
                children: (
                  <>
                    {status(d.Status)}
                    {d.PaymentStatus && status(d.PaymentStatus)}
                  </>
                ),
              },
              { label: '金额', children: yuan(d.Amount) },
              { label: '已核销', children: yuan(d.Matched) },
              { label: '提交人', children: actorName(d.SubmittedBy) },
              { label: '营业日', children: d.BizDate },
              { label: '来源', children: channels[d.Source] || d.Source },
              {
                label: '资金账户',
                children: label(catalog.accounts, d.AccountID),
              },
              { label: '备注', children: d.Note || '—' },
              { label: '审核说明', children: d.ReviewNote || '—' },
            ]}
          />
          <Table
            dataSource={data.Lines || []}
            rowKey="ID"
            pagination={false}
            columns={[
              {
                title: '归属',
                width: 136,
                render: (_, r) => (
                  <>
                    {label(catalog.stores, r.StoreID)} · {r.Month}
                  </>
                ),
              },
              {
                title: '业务',
                width: 130,
                render: (_, r) =>
                  [
                    label(catalog.business_lines, r.BusinessLineID),
                    r.CardSubcategoryID
                      ? label(catalog.card_subcategories, r.CardSubcategoryID)
                      : '',
                  ]
                    .filter(Boolean)
                    .join(' / '),
              },
              {
                title: '科目',
                width: 100,
                render: (_, r) =>
                  label(catalog.expense_categories, r.ExpenseCategoryID),
              },
              { title: '备注', width: 136, dataIndex: 'Note' },
              {
                title: '金额',
                width: 125,
                align: 'right',
                dataIndex: 'Amount',
                render: yuan,
              },
            ]}
          />
          {data.Payments?.map((p) => (
            <div key={p.ID}>
              打款 #{p.ID} · {p.OccurredAt.slice(0, 10)} ·{' '}
              {label(catalog.accounts, p.AccountID)} · 本单核销{' '}
              {yuan(data.Matches.find((m) => m.PaymentID === p.ID)?.Amount)}
            </div>
          ))}
          <Space wrap>
            {data.Attachments?.length
              ? data.Attachments.map((a) => (
                  <Button
                    key={a.ID}
                    onClick={async () => {
                      try {
                        view(
                          secureURL(
                            (
                              await get<{ ViewURL: string }>(
                                'attachments/' + a.ID + '/view',
                              )
                            ).ViewURL,
                          ),
                        );
                      } catch {
                        view('');
                      }
                    }}
                  >
                    {a.Kind === 'payout_receipt' ? '打款回单' : '原始凭证'} #
                    {a.ID}
                  </Button>
                ))
              : '暂无凭证'}
          </Space>
        </Space>
      ) : (
        <Pending error={error} />
      )}
      {url && (
        <Drawer title="私有凭证" open width={740} onClose={() => view('')}>
          <iframe
            sandbox=""
            referrerPolicy="no-referrer"
            title="财务凭证"
            src={url}
            style={{ border: 0, width: '100%', height: '78vh' }}
          />
          <a target="_blank" rel="noopener noreferrer" href={url}>
            在新窗口查看
          </a>
        </Drawer>
      )}
      {modal === 'reject' && (
        <Editor
          title="驳回单据"
          saving={saving}
          close={() => open('')}
          submit={(v) => review('reject', v.Note)}
        >
          <Form.Item
            name="Note"
            label="驳回原因"
            rules={[{ required: true, whitespace: true }]}
          >
            <Input.TextArea maxLength={500} />
          </Form.Item>
        </Editor>
      )}
      {modal === 'pay' && d && (
        <Editor
          title={'打款登记 · 待付 ' + yuan(remaining)}
          saving={saving || uploading}
          initial={{ Amount: remaining / 100 }}
          close={() => open('')}
          ok="确认已打款"
          submit={(v) => {
            if (!attachment) {
              message.warning('请先上传打款回单');
              return;
            }
            save(
              'payouts',
              {
                AccountID: v.AccountID,
                OccurredAt: v.OccurredAt.toISOString(),
                Note: v.Note,
                Items: [
                  {
                    DocumentID: id,
                    Version: d.Version,
                    Amount: cents(v.Amount),
                  },
                ],
                AttachmentIDs: [attachment],
              },
              close,
            );
          }}
        >
          <AccountField catalog={catalog} sid={sid} />
          <Amount max={remaining / 100} />
          <Occurred />
          <Form.Item name="Note" label="打款备注">
            <Input />
          </Form.Item>
          <Upload
            accept="image/jpeg,image/png,application/pdf"
            showUploadList={false}
            beforeUpload={async (f) => {
              if (
                f.size > 4 * 1024 * 1024 ||
                !['image/jpeg', 'image/png', 'application/pdf'].includes(f.type)
              ) {
                message.warning('仅限 4 MB 以内的 JPG、PNG 或 PDF');
                return false;
              }
              setAttachment(undefined);
              setUploading(true);
              try {
                setAttachment(await receipt(f));
              } catch {
                message.error('回单上传失败，请重试');
              } finally {
                setUploading(false);
              }
              return false;
            }}
          >
            <Button loading={uploading}>
              {attachment
                ? '已上传 #' + attachment + ' · 更换'
                : '上传打款回单'}
            </Button>
          </Upload>
        </Editor>
      )}
    </Drawer>
  );
}

export default function Documents({
  ctx,
  purchases = false,
}: {
  ctx: Context;
  purchases?: boolean;
}) {
  const { catalog, month } = ctx;
  const { data, error } = useLoad(month, (s) => documents({ Month: month }, s));
  const [id, show] = useState<number>();
  const [filter, set] = useState<Record<string, string | number>>({});
  const [range, date] = useState<string[]>([]);
  const purchaseKinds = ['prepayment', 'inventory_receipt', 'purchase_refund'];
  const items = data?.filter(
    (d) =>
      (!purchases || purchaseKinds.includes(d.Kind)) &&
      (!filter.Kind || d.Kind === filter.Kind) &&
      (!filter.Status || d.Status === filter.Status) &&
      (!filter.PaymentStatus || d.PaymentStatus === filter.PaymentStatus) &&
      (!range.length || (d.BizDate >= range[0] && d.BizDate <= range[1])) &&
      ((!filter.line && !filter.category) ||
        d.Dimensions?.some(
          (l) =>
            (!filter.line || filter.line === l.BusinessLineID) &&
            (!filter.category || filter.category === l.ExpenseCategoryID),
        )),
  );
  const select = (
    name: string,
    title: string,
    values: { label: string; value: string | number }[],
  ) => (
    <Select
      style={{ width: 142 }}
      placeholder={title}
      allowClear
      options={values}
      value={filter[name]}
      onChange={(v) => set({ ...filter, [name]: v })}
    />
  );
  const statusOptions = (keys: string[]) =>
    keys.map((value) => ({ value, label: states[value] }));
  return (
    <>
      {!purchases && (
        <Space wrap style={{ marginBottom: 16 }}>
          {select(
            'Kind',
            '单据类型',
            Object.entries(kinds).map(([value, label]) => ({ value, label })),
          )}
          {select(
            'line',
            '业务线',
            options(
              catalog.business_lines.map(({ ID, Name }) => ({ ID, Name })),
            ),
          )}
          {select(
            'category',
            '支出科目',
            options(
              catalog.expense_categories.map(({ ID, Name }) => ({ ID, Name })),
            ),
          )}
          {select(
            'Status',
            '审批状态',
            statusOptions([
              'draft',
              'pending',
              'reviewed',
              'approved',
              'rejected',
              'posted',
              'withdrawn',
            ]),
          )}
          {select(
            'PaymentStatus',
            '报销状态',
            statusOptions(['unpaid', 'partial', 'paid']),
          )}
          <DatePicker.RangePicker
            placeholder={['营业日起', '营业日止']}
            onChange={(d, v) => date(d ? v : [])}
          />
        </Space>
      )}
      {!data ? (
        <Pending error={error} />
      ) : (
        <Table<DocumentRow>
          rowKey="ID"
          dataSource={items}
          pagination={{
            defaultPageSize: 15,
            showTotal: (n) => '共 ' + n + ' 笔',
          }}
          columns={[
            {
              title: '单据',
              width: 102,
              render: (_, r) => <a onClick={() => show(r.ID)}>#{r.ID}</a>,
            },
            { title: '营业日', dataIndex: 'BizDate', width: 126 },
            {
              title: '类型',
              width: 165,
              render: (_, r) => (
                <Space>
                  {kinds[r.Kind] || r.Kind}
                  {r.DuplicateWarning && <Tag color="orange">疑似重复</Tag>}
                </Space>
              ),
            },
            {
              title: '提交人',
              width: 95,
              render: (_, r) => actorName(r.SubmittedBy),
            },
            {
              title: '金额',
              dataIndex: 'Amount',
              width: 130,
              align: 'right',
              render: yuan,
            },
            {
              title: '已核销',
              dataIndex: 'Matched',
              width: 120,
              align: 'right',
              render: yuan,
            },
            {
              title: '状态',
              width: 186,
              render: (_, r) => (
                <>
                  {status(r.Status)}
                  {r.PaymentStatus && status(r.PaymentStatus)}
                </>
              ),
            },
            { title: '备注', dataIndex: 'Note', width: 175, ellipsis: true },
            {
              title: '操作',
              fixed: 'right',
              width: 90,
              render: (_, r) => <a onClick={() => show(r.ID)}>查看</a>,
            },
          ]}
        />
      )}
      {id && <DocumentView ctx={ctx} id={id} close={() => show(undefined)} />}
    </>
  );
}
