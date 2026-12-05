import {
  createPointLotteryPrize,
  deletePointLotteryPrize,
  getPointLotteryConfig,
  queryPointLotteryCouponPromotions,
  queryPointLotteryPrizes,
  queryPointLotteryRecords,
  reorderPointLotteryPrizes,
  updatePointLotteryConfig,
  updatePointLotteryPrize,
  updatePointLotteryPrizeStar,
  updatePointLotteryPrizeStatus,
} from '@/services/point';
import { HolderOutlined } from '@ant-design/icons';
import { PageContainer } from '@ant-design/pro-components';
import {
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  message,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useCallback, useEffect, useState } from 'react';

const { Text } = Typography;
const COUPON_SCENE_LABELS: Record<number, string> = { 0: '桌游', 1: '饮品' };

const formatScenes = (scenes?: number[]) => {
  if (!scenes?.length) return '';
  return scenes.map((scene) => COUPON_SCENE_LABELS[scene] || `场景${scene}`).join('/');
};

type PrizeForm = {
  Name: string;
  Type: 'coupon' | 'none';
  CouponPromotionId?: number;
  Weight: number;
  Stock: number;
  Sort: number;
  IsStarred?: boolean;
};

const defaultConfig: API.PointLotteryConfig = {
  Enabled: false,
  CostPoints: 1,
  DailyLimit: 0,
  RulesText: '',
};

const PointLotteryPage: React.FC = () => {
  const [configForm] = Form.useForm<API.PointLotteryConfig>();
  const [prizeForm] = Form.useForm<PrizeForm>();
  const prizeType = Form.useWatch('Type', prizeForm);
  const [config, setConfig] = useState(defaultConfig);
  const [prizes, setPrizes] = useState<API.PointLotteryPrize[]>([]);
  const [promotions, setPromotions] = useState<API.PointLotteryCouponPromotion[]>([]);
  const [records, setRecords] = useState<API.PointLotteryRecord[]>([]);
  const [recordsTotal, setRecordsTotal] = useState(0);
  const [recordsPage, setRecordsPage] = useState(1);
  const [recordFilter, setRecordFilter] = useState<{ NickName?: string; PrizeType?: 'coupon' | 'none' }>({});
  const [editing, setEditing] = useState<API.PointLotteryPrize | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [savingConfig, setSavingConfig] = useState(false);
  const [savingPrize, setSavingPrize] = useState(false);
  const [statusLoadingId, setStatusLoadingId] = useState<number>();
  const [starLoadingId, setStarLoadingId] = useState<number>();
  const [draggingId, setDraggingId] = useState<number | null>(null);
  const [dragOverId, setDragOverId] = useState<number | null>(null);
  const [reordering, setReordering] = useState(false);

  const loadConfig = useCallback(async () => {
    setLoading(true);
    try {
      const response = await getPointLotteryConfig();
      if (response.Code === 0 && response.Data) {
        setConfig(response.Data);
        configForm.setFieldsValue(response.Data);
      } else {
        message.error(response.Message || '读取抽奖配置失败');
      }
    } catch {
      message.error('读取抽奖配置失败');
    } finally {
      setLoading(false);
    }
  }, [configForm]);

  const loadPrizes = useCallback(async () => {
    try {
      const response = await queryPointLotteryPrizes();
      if (response.Code === 0) setPrizes(response.Data?.Items || []);
      else message.error(response.Message || '读取奖品失败');
    } catch {
      message.error('读取奖品失败');
    }
  }, []);

  const loadPromotions = useCallback(async () => {
    try {
      const response = await queryPointLotteryCouponPromotions();
      if (response.Code === 0) setPromotions(response.Data?.Items || []);
      else message.error(response.Message || '读取优惠券活动失败');
    } catch {
      message.error('读取优惠券活动失败');
    }
  }, []);

  const loadRecords = useCallback(async (
    page: number,
    filters: { NickName?: string; PrizeType?: 'coupon' | 'none' },
  ) => {
    try {
      const response = await queryPointLotteryRecords({
        PageNo: page,
        PageSize: 20,
        ...filters,
      });
      if (response.Code === 0) {
        setRecords(response.Data?.Items || []);
        setRecordsTotal(response.Data?.Total || 0);
        setRecordsPage(page);
      } else {
        message.error(response.Message || '读取抽奖记录失败');
      }
    } catch {
      message.error('读取抽奖记录失败');
    }
  }, []);

  useEffect(() => {
    void Promise.all([loadConfig(), loadPrizes(), loadPromotions(), loadRecords(1, {})]);
  }, [loadConfig, loadPrizes, loadPromotions, loadRecords]);

  const saveConfig = async () => {
    const values = await configForm.validateFields();
    setSavingConfig(true);
    try {
      const response = await updatePointLotteryConfig(values);
      if (response.Code === 0) {
        setConfig(values);
        message.success('抽奖配置已保存');
      } else {
        message.error(response.Message || '保存失败');
      }
    } finally {
      setSavingConfig(false);
    }
  };

  const openCreate = () => {
    setEditing(null);
    prizeForm.resetFields();
    const maxSort = prizes.reduce((max, item) => Math.max(max, item.Sort || 0), 0);
    prizeForm.setFieldsValue({ Type: 'none', Weight: 0, Stock: -1, Sort: maxSort + 1, IsStarred: false });
    setModalOpen(true);
  };

  const openEdit = (prize: API.PointLotteryPrize) => {
    setEditing(prize);
    prizeForm.setFieldsValue({
      Name: prize.Name,
      Type: prize.Type,
      CouponPromotionId: prize.CouponPromotionId ?? undefined,
      Weight: prize.Weight,
      Stock: prize.Stock,
      Sort: prize.Sort,
      IsStarred: Boolean(prize.IsStarred),
    });
    setModalOpen(true);
  };

  const savePrize = async () => {
    const values = await prizeForm.validateFields();
    const payload: PrizeForm = {
      ...values,
      IsStarred: values.Type === 'coupon' ? Boolean(values.IsStarred) : false,
    };
    setSavingPrize(true);
    try {
      const response = editing
        ? await updatePointLotteryPrize(editing.Id, payload)
        : await createPointLotteryPrize(payload);
      if (response.Code === 0) {
        message.success(editing ? '奖品已保存' : '奖品已添加');
        setModalOpen(false);
        await loadPrizes();
      } else {
        message.error(response.Message || '保存失败');
      }
    } finally {
      setSavingPrize(false);
    }
  };

  const changeStatus = async (prize: API.PointLotteryPrize, enabled: boolean) => {
    setStatusLoadingId(prize.Id);
    try {
      const response = await updatePointLotteryPrizeStatus(prize.Id, enabled ? 1 : 0);
      if (response.Code === 0) {
        message.success(enabled ? '奖品已启用' : '奖品已停用');
        await loadPrizes();
      } else {
        message.error(response.Message || '状态更新失败');
      }
    } finally {
      setStatusLoadingId(undefined);
    }
  };

  const changeStar = async (prize: API.PointLotteryPrize, isStarred: boolean) => {
    setStarLoadingId(prize.Id);
    try {
      const response = await updatePointLotteryPrizeStar(prize.Id, isStarred);
      if (response.Code === 0) {
        message.success(isStarred ? '已设为星标奖品' : '已取消星标');
        await loadPrizes();
      } else {
        message.error(response.Message || '星标更新失败');
      }
    } finally {
      setStarLoadingId(undefined);
    }
  };

  const removePrize = async (prize: API.PointLotteryPrize) => {
    const response = await deletePointLotteryPrize(prize.Id);
    if (response.Code === 0) {
      message.success('奖品已删除');
      await loadPrizes();
    } else {
      message.error(response.Message || '删除失败');
    }
  };

  const commitReorder = async (sourceId: number, targetId: number) => {
    if (reordering || sourceId === targetId) return;
    const fromIndex = prizes.findIndex((item) => item.Id === sourceId);
    const toIndex = prizes.findIndex((item) => item.Id === targetId);
    if (fromIndex < 0 || toIndex < 0 || fromIndex === toIndex) return;

    const previousPrizes = prizes;
    const nextPrizes = [...prizes];
    const [moved] = nextPrizes.splice(fromIndex, 1);
    nextPrizes.splice(toIndex, 0, moved);
    const optimisticPrizes = nextPrizes.map((item, idx) => ({ ...item, Sort: idx + 1 }));

    setPrizes(optimisticPrizes);
    setReordering(true);
    try {
      const response = await reorderPointLotteryPrizes(optimisticPrizes.map((item) => item.Id));
      if (response.Code === 0) {
        message.success('排序已保存');
      } else {
        setPrizes(previousPrizes);
        message.error(response.Message || '排序保存失败');
      }
    } catch {
      setPrizes(previousPrizes);
      message.error('排序保存失败');
    } finally {
      setReordering(false);
    }
  };

  const enabledPrizeCount = prizes.filter((item) => item.Status === 1).length;

  const prizeColumns: ColumnsType<API.PointLotteryPrize> = [
    {
      title: '排序',
      width: 72,
      render: (_, __, index) => (
        <Space size={6} style={{ color: '#8c8c8c', userSelect: 'none' }}>
          <HolderOutlined style={{ cursor: reordering ? 'not-allowed' : 'grab' }} />
          <span>{index + 1}</span>
        </Space>
      ),
    },
    {
      title: '奖品名称',
      dataIndex: 'Name',
      width: 200,
      render: (value: string, row) => (
        <Space size={6}>
          <span>{value}</span>
          {row.IsStarred && <Tag color="gold">星标</Tag>}
        </Space>
      ),
    },
    {
      title: '奖品类型',
      dataIndex: 'Type',
      width: 110,
      render: (value: API.PointLotteryPrize['Type']) => value === 'coupon' ? '优惠券' : '谢谢参与',
    },
    {
      title: '关联优惠券',
      dataIndex: 'CouponPromotionTitle',
      width: 300,
      render: (_, row) => {
        if (row.Type !== 'coupon') return '—';
        const sceneText = formatScenes(row.CouponApplicableScenes);
        const primaryTitle = row.CouponActivityName || row.CouponPromotionTitle || `券 #${row.CouponPromotionId}`;
        const subParts = [
          row.CouponPromotionTitle && row.CouponPromotionTitle !== primaryTitle ? row.CouponPromotionTitle : '',
          row.CouponThreshold || '',
          sceneText,
          row.CouponPromotionId ? `#${row.CouponPromotionId}` : '',
        ].filter(Boolean);
        return (
          <div>
            <Space size={6} wrap>
              <Text strong>{primaryTitle}</Text>
              {row.CouponBenefit && <Tag color="blue">{row.CouponBenefit}</Tag>}
            </Space>
            {subParts.length > 0 && (
              <div>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {subParts.join(' · ')}
                </Text>
              </div>
            )}
          </div>
        );
      },
    },
    {
      title: '星标奖品',
      dataIndex: 'IsStarred',
      width: 110,
      render: (value: boolean, row) => row.Type === 'coupon' ? (
        <Switch
          checked={Boolean(value)}
          loading={starLoadingId === row.Id}
          checkedChildren="星标"
          unCheckedChildren="普通"
          onChange={(checked) => void changeStar(row, checked)}
        />
      ) : '—',
    },
    { title: '权重', dataIndex: 'Weight', width: 90 },
    {
      title: '中奖概率',
      dataIndex: 'Probability',
      width: 110,
      render: (value: number) => `${value.toFixed(2)}%`,
    },
    {
      title: '已发 / 库存',
      width: 130,
      render: (_, row) => `${row.IssuedCount} / ${row.Stock === -1 ? '不限' : row.Stock}`,
    },
    {
      title: '可用券数',
      dataIndex: 'Available',
      width: 100,
      render: (value: number, row) => row.Type === 'coupon' ? (value < 0 ? '不限' : value) : '—',
    },
    {
      title: '状态',
      dataIndex: 'Status',
      width: 100,
      render: (value: number, row) => (
        <Switch
          checked={value === 1}
          loading={statusLoadingId === row.Id}
          checkedChildren="启用"
          unCheckedChildren="停用"
          onChange={(enabled) => void changeStatus(row, enabled)}
        />
      ),
    },
    {
      title: '操作',
      width: 130,
      render: (_, row) => (
        <Space>
          <Button type="link" onClick={() => openEdit(row)}>编辑</Button>
          <Popconfirm title="确认删除这个奖品？" onConfirm={() => void removePrize(row)}>
            <Button type="link" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const recordColumns: ColumnsType<API.PointLotteryRecord> = [
    { title: '时间', dataIndex: 'CreatedAt', width: 180 },
    { title: '玩家昵称', dataIndex: 'NickName', width: 160 },
    {
      title: '奖品',
      dataIndex: 'PrizeName',
      render: (value: string, row) => (
        <Space size={6}>
          <span>{value}</span>
          {row.IsStarred && <Tag color="gold">星标</Tag>}
        </Space>
      ),
    },
    {
      title: '奖品类型',
      dataIndex: 'PrizeType',
      width: 110,
      render: (value: API.PointLotteryRecord['PrizeType']) => value === 'coupon'
        ? <Tag color="blue">优惠券</Tag>
        : <Tag>谢谢参与</Tag>,
    },
    { title: '消耗积分', dataIndex: 'CostPoints', width: 110 },
    { title: '券记录 ID', dataIndex: 'CouponRecordId', width: 110, render: (value) => value || '—' },
  ];

  const configTab = (
    <Card loading={loading}>
      <Form form={configForm} layout="vertical" initialValues={defaultConfig} style={{ maxWidth: 720 }}>
        <Form.Item label="活动状态" name="Enabled" valuePropName="checked" tooltip="关闭后小程序不自动弹出，入口显示暂未开放">
          <Switch checkedChildren="开启" unCheckedChildren="关闭" />
        </Form.Item>
        <Form.Item
          label="每次消耗积分"
          name="CostPoints"
          rules={[{ required: true, message: '请输入每次消耗积分' }, { type: 'number', min: 1, message: '消耗积分至少为 1' }]}
        >
          <InputNumber min={1} precision={0} addonAfter="积分" style={{ width: 240 }} />
        </Form.Item>
        <Form.Item label="每人每日上限" name="DailyLimit" tooltip="0 表示不限次数" rules={[{ required: true, type: 'number', min: 0 }]}>
          <InputNumber min={0} precision={0} addonAfter="次 / 日" style={{ width: 240 }} />
        </Form.Item>
        <Form.Item label="活动规则" name="RulesText" rules={[{ max: 500, message: '最多 500 个字符' }]}>
          <Input.TextArea rows={5} maxLength={500} showCount placeholder="填写玩家可见的抽奖规则" />
        </Form.Item>
        <Space>
          <Button type="primary" loading={savingConfig} onClick={() => void saveConfig()}>保存配置</Button>
          <Button onClick={() => void loadConfig()}>重新加载</Button>
          <Tag color={config.Enabled ? 'green' : 'default'}>{config.Enabled ? '活动已开启' : '活动已关闭'}</Tag>
        </Space>
      </Form>
    </Card>
  );

  const prizesTab = (
    <Card
      title={(
        <Space size={10}>
          <span>抽奖奖品</span>
          <Tag color={enabledPrizeCount === 8 ? 'green' : 'orange'}>
            当前启用 {enabledPrizeCount} / 8
          </Tag>
        </Space>
      )}
      extra={<Button type="primary" onClick={openCreate}>新增奖品</Button>}
    >
      <p>小程序为固定 8 格九宫格抽奖（开启活动须固定配置 8 个启用奖品）；设为「星标奖品」的优惠券会在九宫格与中奖弹幕中高亮突出显示。库存为 -1 表示不限。</p>
      <Table<API.PointLotteryPrize>
        rowKey="Id"
        size="middle"
        columns={prizeColumns}
        dataSource={prizes}
        pagination={false}
        onRow={(record) => {
          const fromIndex = draggingId !== null ? prizes.findIndex((item) => item.Id === draggingId) : -1;
          const toIndex = prizes.findIndex((item) => item.Id === record.Id);
          const isDropTarget = dragOverId === record.Id && draggingId !== null && draggingId !== record.Id;
          const movingUp = fromIndex > toIndex;
          return {
            draggable: !reordering,
            style: {
              cursor: reordering ? 'wait' : 'grab',
              opacity: draggingId === record.Id ? 0.45 : 1,
              backgroundColor: isDropTarget ? '#f0f7ff' : undefined,
              boxShadow: isDropTarget
                ? (movingUp ? 'inset 0 2px 0 0 #1677ff' : 'inset 0 -2px 0 0 #1677ff')
                : undefined,
              transition: 'background-color 0.15s ease',
            },
            onDragStart: (event) => {
              const target = event.target as HTMLElement | null;
              if (reordering || target?.closest('button, input, a, .ant-switch, .ant-popover')) {
                event.preventDefault();
                return;
              }
              event.dataTransfer.effectAllowed = 'move';
              event.dataTransfer.setData('text/plain', String(record.Id));
              setDraggingId(record.Id);
            },
            onDragOver: (event) => {
              if (reordering || draggingId === null) return;
              event.preventDefault();
              event.dataTransfer.dropEffect = 'move';
              if (dragOverId !== record.Id) {
                setDragOverId(record.Id);
              }
            },
            onDrop: (event) => {
              event.preventDefault();
              const sourceId = draggingId ?? Number(event.dataTransfer.getData('text/plain'));
              setDraggingId(null);
              setDragOverId(null);
              if (Number.isInteger(sourceId) && sourceId > 0) {
                void commitReorder(sourceId, record.Id);
              }
            },
            onDragEnd: () => {
              setDraggingId(null);
              setDragOverId(null);
            },
          };
        }}
      />
    </Card>
  );

  const recordsTab = (
    <Card title="抽奖记录">
      <Form
        layout="inline"
        onFinish={(values: { NickName?: string; PrizeType?: 'coupon' | 'none' }) => {
          const filters = { NickName: values.NickName?.trim() || undefined, PrizeType: values.PrizeType };
          setRecordFilter(filters);
          void loadRecords(1, filters);
        }}
      >
        <Form.Item name="NickName"><Input allowClear placeholder="按昵称搜索" /></Form.Item>
        <Form.Item name="PrizeType">
          <Select
            allowClear
            placeholder="全部奖品类型"
            style={{ width: 160 }}
            options={[{ value: 'coupon', label: '优惠券' }, { value: 'none', label: '谢谢参与' }]}
          />
        </Form.Item>
        <Form.Item><Button htmlType="submit" type="primary">查询</Button></Form.Item>
      </Form>
      <Table<API.PointLotteryRecord>
        rowKey="Id"
        style={{ marginTop: 16 }}
        columns={recordColumns}
        dataSource={records}
        pagination={{
          current: recordsPage,
          pageSize: 20,
          total: recordsTotal,
          onChange: (page) => void loadRecords(page, recordFilter),
        }}
      />
    </Card>
  );

  return (
    <PageContainer title="积分抽奖">
      <Tabs
        items={[
          { key: 'config', label: '活动配置', children: configTab },
          { key: 'prizes', label: '奖品管理', children: prizesTab },
          { key: 'records', label: '抽奖记录', children: recordsTab },
        ]}
      />
      <Modal
        title={editing ? '编辑奖品' : '新增奖品'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={() => void savePrize()}
        confirmLoading={savingPrize}
        destroyOnClose
      >
        <Form form={prizeForm} layout="vertical" preserve={false}>
          <Form.Item label="奖品名称" name="Name" rules={[{ required: true, whitespace: true }, { max: 30 }]}>
            <Input maxLength={30} showCount />
          </Form.Item>
          <Form.Item label="奖品类型" name="Type" rules={[{ required: true }]}>
            <Select
              options={[{ value: 'coupon', label: '优惠券' }, { value: 'none', label: '谢谢参与' }]}
              onChange={(value) => {
                if (value !== 'coupon') {
                  prizeForm.setFieldValue('IsStarred', false);
                }
              }}
            />
          </Form.Item>
          {prizeType === 'coupon' && (
            <>
              <Form.Item
                label="关联优惠券"
                name="CouponPromotionId"
                rules={[{ required: true, message: '请选择优惠券活动' }]}
              >
                <Select
                  showSearch
                  optionFilterProp="label"
                  onChange={(promotionId: number) => {
                    const currentName = prizeForm.getFieldValue('Name');
                    if (!currentName || !String(currentName).trim()) {
                      const picked = promotions.find((item) => item.Id === promotionId);
                      if (picked?.ActivityName) {
                        prizeForm.setFieldValue('Name', picked.ActivityName.slice(0, 30));
                      }
                    }
                  }}
                  options={promotions.map((promotion) => {
                    const sceneText = formatScenes(promotion.ApplicableScenes);
                    const meta = [promotion.Threshold, promotion.Title, sceneText, `可用 ${promotion.Available} 张`]
                      .filter(Boolean)
                      .join('｜');
                    return {
                      value: promotion.Id,
                      label: `[#${promotion.Id}] ${promotion.ActivityName} · ${promotion.Benefit}（${meta}）`,
                    };
                  })}
                />
              </Form.Item>
              <Form.Item
                label="星标奖品"
                name="IsStarred"
                valuePropName="checked"
                tooltip="开启后在小程序九宫格和中奖弹幕中以专属高亮样式突出展示"
              >
                <Switch checkedChildren="星标" unCheckedChildren="普通" />
              </Form.Item>
            </>
          )}
          <Form.Item label="权重" name="Weight" rules={[{ required: true, type: 'number', min: 0, max: 1_000_000 }]}>
            <InputNumber min={0} max={1_000_000} precision={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="库存" name="Stock" tooltip="-1 表示不限" rules={[{ required: true, type: 'number', min: -1 }]}>
            <InputNumber min={-1} precision={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="排序" name="Sort" rules={[{ required: true, type: 'number' }]}>
            <InputNumber precision={0} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </PageContainer>
  );
};

export default PointLotteryPage;
