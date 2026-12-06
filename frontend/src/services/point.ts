import { request } from '@umijs/max';

// 积分商品分类
export async function queryPointCategories() {
  return request<API.Response<API.PointCategoryListData>>(
    '/admin_api/point/v1/categories',
    {
      method: 'GET',
    },
  );
}

export async function createPointCategory(data: API.SavePointCategoryParams) {
  return request<API.Response<API.PointCategoryItem>>(
    '/admin_api/point/v1/categories',
    {
      method: 'POST',
      data,
    },
  );
}

export async function updatePointCategory(
  categoryId: number,
  data: API.SavePointCategoryParams,
) {
  return request<API.Response<API.PointCategoryItem>>(
    `/admin_api/point/v1/categories/${categoryId}`,
    {
      method: 'PUT',
      data,
    },
  );
}

export async function updatePointCategoryStatus(
  categoryId: number,
  data: API.UpdatePointStatusParams,
) {
  return request<API.Response<API.PointCategoryItem>>(
    `/admin_api/point/v1/categories/${categoryId}/status`,
    {
      method: 'PATCH',
      data,
    },
  );
}

export async function deletePointCategory(categoryId: number) {
  return request<API.Response<null>>(
    `/admin_api/point/v1/categories/${categoryId}`,
    {
      method: 'DELETE',
    },
  );
}

// 积分商品
export async function queryPointProducts(params: API.QueryPointProductsParams) {
  return request<API.Response<API.PointProductListData>>(
    '/admin_api/point/v1/products',
    {
      method: 'GET',
      params,
    },
  );
}

export async function createPointProduct(formData: FormData) {
  return request<API.Response<API.PointProductItem>>(
    '/admin_api/point/v1/products',
    {
      method: 'POST',
      data: formData,
    },
  );
}

export async function updatePointProduct(
  productId: number,
  formData: FormData,
) {
  return request<API.Response<API.PointProductItem>>(
    `/admin_api/point/v1/products/${productId}`,
    {
      method: 'PUT',
      data: formData,
    },
  );
}

export async function updatePointProductStatus(
  productId: number,
  data: API.UpdatePointStatusParams,
) {
  return request<API.Response<API.PointProductItem>>(
    `/admin_api/point/v1/products/${productId}/status`,
    {
      method: 'PATCH',
      data,
    },
  );
}

export async function deletePointProduct(productId: number) {
  return request<API.Response<null>>(
    `/admin_api/point/v1/products/${productId}`,
    {
      method: 'DELETE',
    },
  );
}

// 积分提取审计
export async function queryPointWithdraws(
  params: API.QueryPointWithdrawsParams,
) {
  return request<API.Response<API.PointWithdrawListData>>(
    '/admin_api/point/v1/withdraws',
    {
      method: 'GET',
      params,
    },
  );
}

// 积分兑换明细
export async function queryPointRedeemOrders(
  params: API.QueryPointRedeemOrdersParams,
) {
  return request<API.Response<API.PointRedeemOrderListData>>(
    '/admin_api/point/v1/redeem-orders',
    {
      method: 'GET',
      params,
    },
  );
}

// 积分规则配置
export async function getPointConfig() {
  return request<API.Response<API.PointConfig>>('/admin_api/point/v1/config', {
    method: 'GET',
  });
}

export async function updatePointConfig(data: API.PointConfig) {
  return request<API.Response<API.PointConfig>>('/admin_api/point/v1/config', {
    method: 'PUT',
    data,
  });
}

export async function getPointLotteryConfig() {
  return request<API.Response<API.PointLotteryConfig>>('/admin_api/point-lottery/v1/config');
}

export async function updatePointLotteryConfig(data: API.PointLotteryConfig) {
  return request<API.Response<API.PointLotteryConfig>>('/admin_api/point-lottery/v1/config', {
    method: 'PUT',
    data,
  });
}

export async function queryPointLotteryPrizes() {
  return request<API.Response<{ Items: API.PointLotteryPrize[] }>>('/admin_api/point-lottery/v1/prizes');
}

export async function queryPointLotteryCouponPromotions() {
  return request<API.Response<{ Items: API.PointLotteryCouponPromotion[] }>>(
    '/admin_api/point-lottery/v1/coupon-promotions',
  );
}

export async function createPointLotteryPrize(data: {
  Name: string;
  Type: 'coupon' | 'none';
  CouponPromotionId?: number;
  Weight: number;
  Stock: number;
  Sort: number;
  IsStarred?: boolean;
}) {
  return request<API.Response<{ Id: number }>>('/admin_api/point-lottery/v1/prizes', {
    method: 'POST',
    data,
  });
}

export async function updatePointLotteryPrize(id: number, data: {
  Name: string;
  Type: 'coupon' | 'none';
  CouponPromotionId?: number;
  Weight: number;
  Stock: number;
  Sort: number;
  IsStarred?: boolean;
}) {
  return request<API.Response<{ Id: number }>>(`/admin_api/point-lottery/v1/prizes/${id}`, {
    method: 'PUT',
    data,
  });
}

export async function updatePointLotteryPrizeStatus(id: number, status: 0 | 1) {
  return request<API.Response<{ Id: number; Status: number }>>(
    `/admin_api/point-lottery/v1/prizes/${id}/status`,
    { method: 'PATCH', data: { Status: status } },
  );
}

export async function updatePointLotteryPrizeStar(id: number, isStarred: boolean) {
  return request<API.Response<{ Id: number; IsStarred: boolean }>>(
    `/admin_api/point-lottery/v1/prizes/${id}/star`,
    { method: 'PATCH', data: { IsStarred: isStarred } },
  );
}

export async function deletePointLotteryPrize(id: number) {
  return request<API.Response<{ Id: number }>>(`/admin_api/point-lottery/v1/prizes/${id}`, {
    method: 'DELETE',
  });
}

export async function reorderPointLotteryPrizes(ids: number[]) {
  return request<API.Response<{ Ids: number[] }>>('/admin_api/point-lottery/v1/prizes/reorder', {
    method: 'PUT',
    data: { Ids: ids },
  });
}

export async function queryPointLotteryRecords(params: {
  PageNo: number;
  PageSize: number;
  NickName?: string;
  PrizeType?: 'coupon' | 'none';
}) {
  return request<API.Response<{ Items: API.PointLotteryRecord[]; Total: number }>>(
    '/admin_api/point-lottery/v1/records',
    { params },
  );
}

export async function getStorePointQuotaOverview(params?: {
  Month?: string;
  Scope?: 'all' | 'store';
}) {
  return request<API.Response<API.StorePointQuotaOverviewData>>(
    '/admin_api/point/v1/store-quota/overview',
    { params },
  );
}

export async function queryStorePointIssuance(params?: {
  Month?: string;
  Scope?: 'all' | 'store';
  TargetStoreId?: number;
  Type?: string;
  Keyword?: string;
  current?: number;
  pageSize?: number;
}) {
  return request<API.Response<API.StorePointIssuanceData>>(
    '/admin_api/point/v1/store-quota/issuance',
    { params },
  );
}

export async function queryStorePointQuotaLedgers(params?: {
  Scope?: 'all' | 'store';
  TargetStoreId?: number;
  EntryType?: 'topup' | 'adjustment';
  TargetMonth?: string;
  current?: number;
  pageSize?: number;
}) {
  return request<API.Response<API.StorePointQuotaLedgersData>>(
    '/admin_api/point/v1/store-quota/ledgers',
    { params },
  );
}

export async function createStorePointQuotaLedger(data: API.CreateStorePointQuotaLedgerParams) {
  return request<API.Response<API.StorePointQuotaLedgerItem>>(
    '/admin_api/point/v1/store-quota/ledgers',
    {
      method: 'POST',
      data,
    },
  );
}
