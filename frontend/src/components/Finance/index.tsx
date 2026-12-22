import { Catalog, Named, get, post } from '@/services/finance';
import { newRequestKey } from '@/services/requestKey';
import { getCurrentStoreId } from '@/utils/pageStores';
import {
  Alert,
  Button,
  DatePicker,
  Form,
  InputNumber,
  Modal,
  Select,
  Space,
  Spin,
  Tag,
  message,
} from 'antd';
import dayjs from 'dayjs';
import { ReactNode, useEffect, useRef, useState } from 'react';
import './index.less';

export const actorName = (id: number) =>
  id === 2 ** 32 ? 'OA 临时管理员' : id ? '#' + id : '—';
export const yuan = (amount?: number | null) =>
  amount == null
    ? '—'
    : (amount / 100).toLocaleString('zh-CN', {
        style: 'currency',
        currency: 'CNY',
      });
export { cents } from '@/services/finance';
export const label = (items: Named[], id: number) =>
  items?.find((x) => x.ID === id)?.Name || (id ? '#' + id : '—');
export const options = (items: (Named & { Enabled?: boolean })[]) =>
  items
    .filter((i) => i.Enabled !== false)
    .map((i) => ({ label: i.Name, value: i.ID }));
export const states: Record<string, string> = {
  open: '待提交',
  store_submitted: '店长已提交',
  closed: '已关账',
  pending: '待审核',
  approved: '已通过',
  reviewed: '待终审',
  rejected: '已驳回',
  withdrawn: '已撤回',
  posted: '已入账',
  draft: '草稿',
  unpaid: '未打款',
  partial: '部分打款',
  paid: '已打款',
  confirmed: '已确认',
  realtime: '实时',
  pre_close: '预结',
  settlement_confirmed: '清分已确认',
  pending_count: '待盘点',
  invalid_count: '盘点异常',
  counted: '已盘点',
};
export const status = (s: string) =>
  s ? (
    <Tag
      color={
        [
          'closed',
          'confirmed',
          'paid',
          'approved',
          'posted',
          'counted',
        ].includes(s)
          ? 'green'
          : ['rejected', 'invalid_count'].includes(s)
          ? 'red'
          : ['pending', 'pending_count', 'unpaid', 'draft'].includes(s)
          ? 'orange'
          : 'blue'
      }
    >
      {states[s] || s}
    </Tag>
  ) : (
    '—'
  );
export const kinds: Record<string, string> = {
  expense: '门店付款',
  income: '补记收款',
  reimbursement: '垫付报销',
  fixed: '固定费',
  prepayment: '采购预付',
  inventory_receipt: '采购到货',
  purchase_refund: '采购退款',
  cards_share: '单卡分成',
  deposit: '收押金',
  deposit_return: '退押金',
  debt: '借款',
  repayment: '还款',
  asset_capex: '固定资产',
  internal_transfer: '内部划转',
};
export const channels: Record<string, string> = {
  yinbao: '银豹',
  sqb: '收钱吧',
  douyin: '抖音',
  meituan: '美团',
  cash: '现金',
  personal: '个人代收',
  direct: '直收',
  contract: '合同',
  cards_share: '单卡分成',
  supplier: '供应商',
};
export const required = [{ required: true, message: '请填写此项' }];
export function useLoad<T>(
  key: string,
  load: (signal: AbortSignal) => Promise<T>,
) {
  const [result, set] = useState<{ key: string; data?: T; error?: string }>();
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) set({ key, data });
      })
      .catch((e) => {
        if (!controller.signal.aborted)
          set({
            key,
            error: e.response?.data?.Message || e.message || '读取失败',
          });
      });
    return () => controller.abort();
  }, [key]);
  return result?.key === key ? result : { key };
}
export function Pending({ error }: { error?: string }) {
  return error ? (
    <Alert type="error" showIcon message={error} />
  ) : (
    <div className="oa-panel">
      <Spin />
    </div>
  );
}
export function usePeriod() {
  const [month, setMonth] = useState(dayjs().format('YYYY-MM'));
  const [version, setVersion] = useState(0);
  const refresh = () => setVersion((v) => v + 1);
  const sid = getCurrentStoreId();
  const query = useLoad('catalog' + version, (s) =>
    get<Catalog>('catalog', {}, s),
  );
  const chooser = (
    <Space>
      <DatePicker
        picker="month"
        allowClear={false}
        value={dayjs(month)}
        onChange={(date) => date && setMonth(date.format('YYYY-MM'))}
      />
      <Button onClick={refresh}>刷新</Button>
    </Space>
  );
  return { month, sid, refresh, chooser, version, query };
}
export type Context = {
  catalog: Catalog;
  month: string;
  sid: number;
  refresh: () => void;
};
export function Panel({
  title,
  extra,
  children,
}: {
  title: string;
  extra?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="oa-panel">
      <div className="oa-section-heading">
        <h3>{title}</h3>
        {extra}
      </div>
      {children}
    </section>
  );
}
export function Amount({
  name = 'Amount',
  title = '金额',
  zero = false,
  optional = false,
  max,
}: {
  name?: string | (string | number)[];
  title?: string;
  zero?: boolean;
  optional?: boolean;
  max?: number;
}) {
  return (
    <Form.Item name={name} label={title} rules={optional ? [] : required}>
      <InputNumber
        prefix="¥"
        min={zero ? 0 : 0.01}
        max={max ?? 99999999}
        precision={2}
        style={{ width: '100%' }}
      />
    </Form.Item>
  );
}
export function AccountField({
  catalog,
  sid,
}: {
  catalog: Catalog;
  sid: number;
}) {
  return (
    <Form.Item name="AccountID" label="资金账户" rules={required}>
      <Select
        options={options(catalog.accounts.filter((a) => a.StoreID === sid))}
      />
    </Form.Item>
  );
}
export function IPField({ catalog }: { catalog: Catalog }) {
  return (
    <Form.Item name="CardSubcategoryID" label="卡牌细分">
      <Select allowClear options={options(catalog.card_subcategories)} />
    </Form.Item>
  );
}
export function Occurred() {
  return (
    <Form.Item
      name="OccurredAt"
      label="实际发生时间"
      initialValue={dayjs()}
      rules={required}
    >
      <DatePicker showTime style={{ width: '100%' }} />
    </Form.Item>
  );
}
export function useWrite(refresh: () => void) {
  const cache = useRef(new Map<string, string>());
  const busy = useRef(false);
  const [saving, setSaving] = useState(false);
  async function save(
    path: string,
    data: object,
    done?: (value: unknown) => void,
  ) {
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    const signature = path + JSON.stringify(data);
    const key = cache.current.get(signature) || newRequestKey();
    cache.current.set(signature, key);
    try {
      const result = await post(path, data, key);
      cache.current.delete(signature);
      message.success('操作成功');
      done?.(result);
      refresh();
    } catch {
      /* Global error handler preserves the upstream message. */
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }
  return { save, saving };
}
export function Editor({
  title,
  children,
  initial,
  close,
  submit,
  saving,
  ok = '保存',
}: {
  title: string;
  children: ReactNode;
  initial?: object;
  close: () => void;
  submit: (values: any) => void;
  saving: boolean;
  ok?: string;
}) {
  const [form] = Form.useForm();
  return (
    <Modal
      open
      title={title}
      className="oa-operation-modal"
      maskClosable={false}
      confirmLoading={saving}
      okText={ok}
      onOk={() => form.submit()}
      onCancel={() => {
        if (saving) return;
        if (form.isFieldsTouched())
          Modal.confirm({
            title: '放弃未保存的更改？',
            okText: '放弃',
            onOk: close,
          });
        else close();
      }}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={initial}
        onFinish={submit}
        preserve={false}
        disabled={saving}
      >
        {children}
      </Form>
    </Modal>
  );
}
