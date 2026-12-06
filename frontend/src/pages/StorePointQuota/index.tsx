import {
  createStorePointQuotaLedger,
  getStorePointQuotaOverview,
  queryStorePointIssuance,
  queryStorePointQuotaLedgers,
} from '@/services/point';
import { createRequestKey } from '@/utils/requestKey';
import { ReloadOutlined } from '@ant-design/icons';
import { PageContainer } from '@ant-design/pro-components';
import { useModel } from '@umijs/max';
import {
  Button,
  Card,
  Col,
  DatePicker,
  Form,
  Input,
  InputNumber,
  Modal,
  Radio,
  Row,
  Segmented,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

const QUOTA_START_MONTH = '2026-12';

const CHANNEL_OPTIONS = [
  { label: '全部渠道', value: '' },
  { label: '消费得积分', value: 'earn_consume' },
  { label: '店员扫码发放', value: 'withdraw_issue' },
  { label: '赛事签到', value: 'event_checkin' },
  { label: '每月回归奖励', value: 'event_return' },
  { label: '拉新任务奖励', value: 'event_referral' },
  { label: '赛事激励', value: 'event_report' },
  { label: '优质分享奖励', value: 'game_share' },
  { label: '退款撤回积分', value: 'payment_refund' },
  { label: '完善基础资料（总部）', value: 'profile_basic' },
  { label: '完善玩家名片（总部）', value: 'profile_extra' },
  { label: '积分调整', value: 'adjustment' },
];

const ENTRY_TYPE_OPTIONS = [
  { label: '全部类型', value: '' },
  { label: '注资补齐', value: 'topup' },
  { label: '额度调整', value: 'adjustment' },
];

function getDefaultMonth() {
  const nowMonth = dayjs().format('YYYY-MM');
  return nowMonth < QUOTA_START_MONTH ? QUOTA_START_MONTH : nowMonth;
}

function formatSignedPoints(points: number) {
  if (points > 0) return `+${points}`;
  return String(points);
}

export default function StorePointQuotaPage() {
  const { initialState } = useModel('@@initialState');
  const isHQ = Boolean(initialState?.auth?.Headquarters);

  const [month, setMonth] = useState<string>(getDefaultMonth);
  const [scope, setScope] = useState<'all' | 'store'>(() =>
    isHQ ? 'all' : 'store',
  );
  const [activeTab, setActiveTab] = useState<'issuance' | 'ledgers'>('issuance');

  const [overviewLoading, setOverviewLoading] = useState(false);
  const [overview, setOverview] = useState<API.StorePointQuotaOverviewData>();

  const [issuanceLoading, setIssuanceLoading] = useState(false);
  const [issuanceData, setIssuanceData] =
    useState<API.StorePointIssuanceData>();
  const [issuancePage, setIssuancePage] = useState(1);
  const [issuancePageSize, setIssuancePageSize] = useState(20);
  const [issuanceStoreId, setIssuanceStoreId] = useState<number | undefined>();
  const [issuanceType, setIssuanceType] = useState<string>('');
  const [issuanceKeyword, setIssuanceKeyword] = useState<string>('');
  const [keywordInput, setKeywordInput] = useState<string>('');

  const [ledgersLoading, setLedgersLoading] = useState(false);
  const [ledgersData, setLedgersData] =
    useState<API.StorePointQuotaLedgersData>();
  const [ledgersPage, setLedgersPage] = useState(1);
  const [ledgersPageSize, setLedgersPageSize] = useState(20);
  const [ledgerStoreId, setLedgerStoreId] = useState<number | undefined>();
  const [ledgerEntryType, setLedgerEntryType] = useState<
    'topup' | 'adjustment' | ''
  >('');
  const [ledgerMonthFilter, setLedgerMonthFilter] = useState<string>('');

  const [modalOpen, setModalOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm();
  const entryTypeWatch = Form.useWatch('EntryType', form);
  const requestKeyRef = useRef<string>('');

  const effectiveScope: 'all' | 'store' = isHQ ? scope : 'store';

  const loadOverview = useCallback(async () => {
    setOverviewLoading(true);
    try {
      const res = await getStorePointQuotaOverview({
        Month: month,
        Scope: effectiveScope,
      });
      if (res?.Data) {
        setOverview(res.Data);
      }
    } catch {
      // handled globally
    } finally {
      setOverviewLoading(false);
    }
  }, [month, effectiveScope]);

  const loadIssuance = useCallback(async () => {
    setIssuanceLoading(true);
    try {
      const res = await queryStorePointIssuance({
        Month: month,
        Scope: effectiveScope,
        TargetStoreId: effectiveScope === 'all' ? issuanceStoreId : undefined,
        Type: issuanceType || undefined,
        Keyword: issuanceKeyword || undefined,
        current: issuancePage,
        pageSize: issuancePageSize,
      });
      if (res?.Data) {
        setIssuanceData(res.Data);
      }
    } catch {
      // handled globally
    } finally {
      setIssuanceLoading(false);
    }
  }, [
    month,
    effectiveScope,
    issuanceStoreId,
    issuanceType,
    issuanceKeyword,
    issuancePage,
    issuancePageSize,
  ]);

  const loadLedgers = useCallback(async () => {
    setLedgersLoading(true);
    try {
      const res = await queryStorePointQuotaLedgers({
        Scope: effectiveScope,
        TargetStoreId: effectiveScope === 'all' ? ledgerStoreId : undefined,
        EntryType: ledgerEntryType || undefined,
        TargetMonth: ledgerMonthFilter || undefined,
        current: ledgersPage,
        pageSize: ledgersPageSize,
      });
      if (res?.Data) {
        setLedgersData(res.Data);
      }
    } catch {
      // handled globally
    } finally {
      setLedgersLoading(false);
    }
  }, [
    effectiveScope,
    ledgerStoreId,
    ledgerEntryType,
    ledgerMonthFilter,
    ledgersPage,
    ledgersPageSize,
  ]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    loadIssuance();
  }, [loadIssuance]);

  useEffect(() => {
    loadLedgers();
  }, [loadLedgers]);

  const refreshAll = useCallback(() => {
    loadOverview();
    loadIssuance();
    loadLedgers();
  }, [loadOverview, loadIssuance, loadLedgers]);

  const storeOptions = useMemo(() => {
    if (overview?.Stores?.length) {
      return overview.Stores.map((s) => ({
        label: s.StoreName,
        value: s.StoreId,
      }));
    }
    return (initialState?.auth?.Stores ?? []).map((s) => ({
      label: s.Name,
      value: s.Id,
    }));
  }, [overview?.Stores, initialState?.auth?.Stores]);

  const openLedgerModal = (row?: API.StorePointQuotaStoreRow) => {
    requestKeyRef.current = createRequestKey();
    form.setFieldsValue({
      TargetStoreId: row?.StoreId ?? storeOptions[0]?.value,
      EntryType: 'topup',
      Points: row && row.DebtPoints > 0 ? row.DebtPoints : undefined,
      TargetMonth: dayjs(month, 'YYYY-MM'),
      PaymentRef: '',
      Remark: '',
    });
    setModalOpen(true);
  };

  const handleCreateLedger = async () => {
    const values = await form.validateFields();
    if (!requestKeyRef.current) {
      requestKeyRef.current = createRequestKey();
    }
    setSubmitting(true);
    try {
      await createStorePointQuotaLedger({
        TargetStoreId: values.TargetStoreId,
        EntryType: values.EntryType,
        Points: Number(values.Points),
        TargetMonth: values.TargetMonth
          ? values.TargetMonth.format('YYYY-MM')
          : undefined,
        PaymentRef: values.PaymentRef?.trim() || undefined,
        Remark: values.Remark?.trim() || undefined,
        RequestKey: requestKeyRef.current,
      });
      message.success('额度登记成功');
      requestKeyRef.current = '';
      setModalOpen(false);
      form.resetFields();
      refreshAll();
    } catch {
      // handled globally; keep requestKeyRef for safe retry
    } finally {
      setSubmitting(false);
    }
  };

  const storeColumns: ColumnsType<API.StorePointQuotaStoreRow> = [
    {
      title: '门店',
      dataIndex: 'StoreName',
      key: 'StoreName',
      width: 140,
      render: (name: string) => <Typography.Text strong>{name}</Typography.Text>,
    },
    {
      title: '初始额度',
      dataIndex: 'InitialQuotaPoints',
      key: 'InitialQuotaPoints',
      width: 96,
      align: 'right',
    },
    {
      title: '累计注资',
      dataIndex: 'TopupPoints',
      key: 'TopupPoints',
      width: 96,
      align: 'right',
    },
    {
      title: '累计调整',
      dataIndex: 'AdjustmentPoints',
      key: 'AdjustmentPoints',
      width: 96,
      align: 'right',
      render: (val: number) => (val > 0 ? `+${val}` : val),
    },
    {
      title: '累计净发放',
      dataIndex: 'TotalNetIssuedPoints',
      key: 'TotalNetIssuedPoints',
      width: 112,
      align: 'right',
      render: (val: number, row) => (
        <Space size={4}>
          <span>{val}</span>
          {row.TotalRefundedPoints > 0 && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              (退{row.TotalRefundedPoints})
            </Typography.Text>
          )}
        </Space>
      ),
    },
    {
      title: '实时剩余额度',
      dataIndex: 'RemainingQuotaPoints',
      key: 'RemainingQuotaPoints',
      width: 168,
      align: 'right',
      render: (val: number, row) =>
        row.DebtPoints > 0 ? (
          <Space size={6}>
            <Typography.Text strong type="danger">
              {val}
            </Typography.Text>
            <Tag color="error">赊账 {row.DebtPoints} 元</Tag>
          </Space>
        ) : (
          <Typography.Text strong style={{ color: '#389e0d' }}>
            {val}
          </Typography.Text>
        ),
    },
    {
      title: `${month} 净发放`,
      dataIndex: 'MonthNetIssuedPoints',
      key: 'MonthNetIssuedPoints',
      minWidth: 220,
      render: (val: number, row) => (
        <Space direction="vertical" size={4}>
          <Typography.Text strong>{val} 积分</Typography.Text>
          {row.ChannelBreakdown?.length > 0 && (
            <Space size={[4, 4]} wrap>
              {row.ChannelBreakdown.map((item) => (
                <Tag key={item.Type} style={{ marginInlineEnd: 0 }}>
                  {item.TypeText} {item.Points}
                </Tag>
              ))}
            </Space>
          )}
        </Space>
      ),
    },
    {
      title: `${month} 注资`,
      dataIndex: 'MonthTopupPoints',
      key: 'MonthTopupPoints',
      width: 100,
      align: 'right',
      render: (val: number) => `¥${val}`,
    },
    {
      title: '操作',
      key: 'actions',
      width: isHQ ? 168 : 96,
      render: (_, row) => (
        <Space size={4}>
          <Button
            type="link"
            size="small"
            onClick={() => {
              setIssuanceStoreId(row.StoreId);
              setIssuancePage(1);
              setActiveTab('issuance');
            }}
          >
            明细
          </Button>
          {isHQ && (
            <Button
              type="link"
              size="small"
              onClick={() => openLedgerModal(row)}
            >
              登记注资
            </Button>
          )}
        </Space>
      ),
    },
  ];

  const issuanceColumns: ColumnsType<API.StorePointIssuanceItem> = [
    {
      title: '时间',
      dataIndex: 'CreatedAt',
      key: 'CreatedAt',
      width: 170,
    },
    {
      title: '归属门店',
      dataIndex: 'StoreName',
      key: 'StoreName',
      width: 130,
    },
    {
      title: '渠道',
      dataIndex: 'TypeText',
      key: 'TypeText',
      width: 130,
      render: (text: string, row) => (
        <Tag color={row.Direction === 'out' ? 'orange' : 'blue'}>{text}</Tag>
      ),
    },
    {
      title: '积分',
      dataIndex: 'SignedPoints',
      key: 'SignedPoints',
      width: 96,
      align: 'right',
      render: (val: number) => (
        <Typography.Text
          strong
          style={{ color: val >= 0 ? '#389e0d' : '#cf1322' }}
        >
          {formatSignedPoints(val)}
        </Typography.Text>
      ),
    },
    {
      title: '会员',
      dataIndex: 'UserNickName',
      key: 'UserNickName',
      width: 140,
      render: (name: string, row) => name || row.OpenID,
    },
    {
      title: '发放员工',
      dataIndex: 'IssuerNickName',
      key: 'IssuerNickName',
      width: 120,
      render: (name: string, row) => name || row.IssuerOpenID || '-',
    },
    {
      title: '说明',
      dataIndex: 'Remark',
      key: 'Remark',
      ellipsis: true,
    },
    {
      title: '业务单号',
      dataIndex: 'BizKey',
      key: 'BizKey',
      width: 220,
      ellipsis: true,
    },
  ];

  const ledgerColumns: ColumnsType<API.StorePointQuotaLedgerItem> = [
    {
      title: '时间',
      dataIndex: 'CreatedAt',
      key: 'CreatedAt',
      width: 170,
    },
    {
      title: '门店',
      dataIndex: 'StoreName',
      key: 'StoreName',
      width: 130,
    },
    {
      title: '类型',
      dataIndex: 'EntryTypeText',
      key: 'EntryTypeText',
      width: 110,
      render: (text: string, row) => (
        <Tag color={row.EntryType === 'topup' ? 'green' : 'purple'}>{text}</Tag>
      ),
    },
    {
      title: '额度变动',
      dataIndex: 'Points',
      key: 'Points',
      width: 100,
      align: 'right',
      render: (val: number) => (
        <Typography.Text
          strong
          style={{ color: val >= 0 ? '#389e0d' : '#cf1322' }}
        >
          {formatSignedPoints(val)}
        </Typography.Text>
      ),
    },
    {
      title: '对应金额',
      dataIndex: 'AmountYuan',
      key: 'AmountYuan',
      width: 100,
      align: 'right',
      render: (val: number) => `¥${val}`,
    },
    {
      title: '归属月份',
      dataIndex: 'TargetMonth',
      key: 'TargetMonth',
      width: 100,
      render: (val: string) => val || '-',
    },
    {
      title: '凭证号',
      dataIndex: 'PaymentRef',
      key: 'PaymentRef',
      width: 160,
      ellipsis: true,
      render: (val: string) => val || '-',
    },
    {
      title: '备注',
      dataIndex: 'Remark',
      key: 'Remark',
      ellipsis: true,
      render: (val: string) => val || '-',
    },
    {
      title: '操作人',
      dataIndex: 'OperatorName',
      key: 'OperatorName',
      width: 110,
      render: (val: string) => val || '-',
    },
  ];

  const summary = overview?.Summary;

  return (
    <PageContainer
      header={{
        title: false,
      }}
      extra={
        <Space wrap>
          <DatePicker
            picker="month"
            allowClear={false}
            value={dayjs(month, 'YYYY-MM')}
            disabledDate={(d) =>
              d.isBefore(dayjs(`${QUOTA_START_MONTH}-01`), 'month') ||
              d.isAfter(dayjs(), 'month')
            }
            onChange={(d) => {
              if (!d) return;
              setMonth(d.format('YYYY-MM'));
              setIssuancePage(1);
            }}
          />
          {isHQ && (
            <Segmented
              value={scope}
              options={[
                { label: '全部门店', value: 'all' },
                { label: '当前门店', value: 'store' },
              ]}
              onChange={(val) => {
                const next = val as 'all' | 'store';
                setScope(next);
                setIssuanceStoreId(undefined);
                setLedgerStoreId(undefined);
                setIssuancePage(1);
                setLedgersPage(1);
              }}
            />
          )}
          <Button icon={<ReloadOutlined />} onClick={refreshAll}>
            刷新
          </Button>
          {isHQ && (
            <Button type="primary" onClick={() => openLedgerModal()}>
              登记注资
            </Button>
          )}
        </Space>
      }
    >
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
        <Row gutter={[16, 16]}>
          <Col xs={24} sm={12} lg={6}>
            <Card loading={overviewLoading}>
              <Statistic
                title="实时剩余额度"
                value={summary?.TotalRemainingQuotaPoints ?? 0}
                suffix="积分"
                valueStyle={{
                  color:
                    (summary?.TotalRemainingQuotaPoints ?? 0) < 0
                      ? '#cf1322'
                      : '#389e0d',
                }}
              />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card loading={overviewLoading}>
              <Statistic
                title="当前待补齐（赊账）"
                value={summary?.TotalDebtPoints ?? 0}
                suffix="元"
                valueStyle={{
                  color:
                    (summary?.TotalDebtPoints ?? 0) > 0 ? '#cf1322' : undefined,
                }}
              />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card loading={overviewLoading}>
              <Statistic
                title={`${month} 净发放`}
                value={summary?.MonthNetIssuedPoints ?? 0}
                suffix="积分"
              />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card loading={overviewLoading}>
              <Statistic
                title={`${month} 已注资`}
                value={summary?.MonthTopupPoints ?? 0}
                suffix="元"
              />
            </Card>
          </Col>
        </Row>

        <Card
          title="门店额度总览"
          extra={
            <Space size={8} wrap>
              <Tag>1 积分 = 1 元</Tag>
              <Tag>自 {overview?.QuotaStartDate ?? '2026-12-01'} 起算</Tag>
              {overview?.HeadquartersPoints && (
                <Tag color="blue">
                  总部资料积分：本月 {overview.HeadquartersPoints.MonthIssuedPoints}{' '}
                  / 累计 {overview.HeadquartersPoints.TotalIssuedPoints}
                </Tag>
              )}
            </Space>
          }
        >
          <Table<API.StorePointQuotaStoreRow>
            rowKey="StoreId"
            loading={overviewLoading}
            dataSource={overview?.Stores ?? []}
            columns={storeColumns}
            pagination={false}
            scroll={{ x: 1080 }}
          />
        </Card>

        <Card>
          <Tabs
            activeKey={activeTab}
            onChange={(key) => setActiveTab(key as 'issuance' | 'ledgers')}
            items={[
              {
                key: 'issuance',
                label: '发放明细',
                children: (
                  <Space
                    direction="vertical"
                    size={12}
                    style={{ width: '100%' }}
                  >
                    <Space wrap>
                      {effectiveScope === 'all' && (
                        <Select
                          allowClear
                          placeholder="全部门店"
                          style={{ width: 160 }}
                          value={issuanceStoreId}
                          options={storeOptions}
                          onChange={(val) => {
                            setIssuanceStoreId(val);
                            setIssuancePage(1);
                          }}
                        />
                      )}
                      <Select
                        style={{ width: 180 }}
                        value={issuanceType}
                        options={CHANNEL_OPTIONS}
                        onChange={(val) => {
                          setIssuanceType(val);
                          setIssuancePage(1);
                        }}
                      />
                      <Input.Search
                        allowClear
                        placeholder="搜索会员 / 发放员工 / 说明 / 业务单号"
                        style={{ width: 280 }}
                        value={keywordInput}
                        onChange={(e) => {
                          const v = e.target.value;
                          setKeywordInput(v);
                          if (!v) {
                            setIssuanceKeyword('');
                            setIssuancePage(1);
                          }
                        }}
                        onSearch={(val) => {
                          setIssuanceKeyword(val.trim());
                          setIssuancePage(1);
                        }}
                      />
                    </Space>
                    <Table<API.StorePointIssuanceItem>
                      rowKey="Id"
                      loading={issuanceLoading}
                      dataSource={issuanceData?.Items ?? []}
                      columns={issuanceColumns}
                      scroll={{ x: 1080 }}
                      pagination={{
                        current: issuancePage,
                        pageSize: issuancePageSize,
                        total: issuanceData?.Total ?? 0,
                        showSizeChanger: true,
                        onChange: (page, size) => {
                          setIssuancePage(page);
                          setIssuancePageSize(size);
                        },
                      }}
                    />
                  </Space>
                ),
              },
              {
                key: 'ledgers',
                label: '注资与调整记录',
                children: (
                  <Space
                    direction="vertical"
                    size={12}
                    style={{ width: '100%' }}
                  >
                    <Space wrap>
                      {effectiveScope === 'all' && (
                        <Select
                          allowClear
                          placeholder="全部门店"
                          style={{ width: 160 }}
                          value={ledgerStoreId}
                          options={storeOptions}
                          onChange={(val) => {
                            setLedgerStoreId(val);
                            setLedgersPage(1);
                          }}
                        />
                      )}
                      <Select
                        style={{ width: 150 }}
                        value={ledgerEntryType}
                        options={ENTRY_TYPE_OPTIONS}
                        onChange={(val) => {
                          setLedgerEntryType(
                            val as 'topup' | 'adjustment' | '',
                          );
                          setLedgersPage(1);
                        }}
                      />
                      <DatePicker
                        picker="month"
                        allowClear
                        placeholder="筛选归属月份"
                        value={
                          ledgerMonthFilter
                            ? dayjs(ledgerMonthFilter, 'YYYY-MM')
                            : null
                        }
                        onChange={(d) => {
                          setLedgerMonthFilter(d ? d.format('YYYY-MM') : '');
                          setLedgersPage(1);
                        }}
                      />
                    </Space>
                    <Table<API.StorePointQuotaLedgerItem>
                      rowKey="Id"
                      loading={ledgersLoading}
                      dataSource={ledgersData?.Items ?? []}
                      columns={ledgerColumns}
                      scroll={{ x: 1020 }}
                      pagination={{
                        current: ledgersPage,
                        pageSize: ledgersPageSize,
                        total: ledgersData?.Total ?? 0,
                        showSizeChanger: true,
                        onChange: (page, size) => {
                          setLedgersPage(page);
                          setLedgersPageSize(size);
                        },
                      }}
                    />
                  </Space>
                ),
              },
            ]}
          />
        </Card>
      </Space>

      <Modal
        title="登记注资 / 额度调整"
        open={modalOpen}
        confirmLoading={submitting}
        destroyOnClose
        onCancel={() => {
          setModalOpen(false);
          requestKeyRef.current = '';
        }}
        onOk={handleCreateLedger}
      >
        <Form
          form={form}
          layout="vertical"
          onValuesChange={() => {
            requestKeyRef.current = createRequestKey();
          }}
        >
          <Form.Item
            name="TargetStoreId"
            label="门店"
            rules={[{ required: true, message: '请选择门店' }]}
          >
            <Select options={storeOptions} placeholder="选择门店" />
          </Form.Item>
          <Form.Item
            name="EntryType"
            label="类型"
            rules={[{ required: true, message: '请选择类型' }]}
          >
            <Radio.Group
              options={[
                { label: '注资补齐', value: 'topup' },
                { label: '额度调整', value: 'adjustment' },
              ]}
            />
          </Form.Item>
          <Form.Item
            name="Points"
            label="额度（1 分 = 1 元）"
            rules={[
              { required: true, message: '请输入整数额度' },
              {
                validator: async (_, value) => {
                  if (value === undefined || value === null || value === '') {
                    return;
                  }
                  if (!Number.isInteger(value) || value === 0) {
                    throw new Error('请输入非零整数');
                  }
                  if (entryTypeWatch === 'topup' && value < 1) {
                    throw new Error('注资补齐必须大于 0');
                  }
                },
              },
            ]}
          >
            <InputNumber
              style={{ width: '100%' }}
              precision={0}
              min={entryTypeWatch === 'topup' ? 1 : undefined}
              placeholder={
                entryTypeWatch === 'adjustment'
                  ? '正数增加额度，负数扣减额度'
                  : '请输入注资金额（元）/ 积分'
              }
              addonAfter="分 / 元"
            />
          </Form.Item>
          <Form.Item name="TargetMonth" label="归属月份">
            <DatePicker
              picker="month"
              allowClear
              style={{ width: '100%' }}
              disabledDate={(d) =>
                d.isBefore(dayjs(`${QUOTA_START_MONTH}-01`), 'month')
              }
            />
          </Form.Item>
          <Form.Item name="PaymentRef" label="凭证号 / 流水号">
            <Input maxLength={128} placeholder="选填" />
          </Form.Item>
          <Form.Item
            name="Remark"
            label="备注"
            rules={
              entryTypeWatch === 'adjustment'
                ? [{ required: true, message: '额度调整需填写备注' }]
                : undefined
            }
          >
            <Input.TextArea
              rows={2}
              maxLength={255}
              placeholder={
                entryTypeWatch === 'adjustment'
                  ? '请填写调整原因'
                  : '选填'
              }
            />
          </Form.Item>
        </Form>
      </Modal>
    </PageContainer>
  );
}
