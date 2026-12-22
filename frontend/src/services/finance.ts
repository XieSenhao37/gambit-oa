import { request } from '@umijs/max';
import { newRequestKey } from './requestKey';

export type Named = { ID: number; Name: string };
export type Entry = Named & { Enabled: boolean; Sort: number };
export type Account = Entry & { StoreID: number; Kind: string };
export type Catalog = {
  business_lines: Entry[];
  card_subcategories: Entry[];
  expense_categories: Entry[];
  policies: { StoreID: number; CutoffMinutes: number }[];
  accounts: Account[];
  stores: Named[];
  actor: { ID: number; HQ: boolean; Stores: Record<number, string> };
};
export interface Inventory {
  InventoryStatus: string;
  CountID: number;
  Opening: number | null;
  Closing: number | null;
  COGS: number | null;
  Receipts: number;
  Returns: number;
  TransferIn: number;
  TransferOut: number;
  Prizes: number;
  Losses: number;
}
export interface Contribution {
  Income: number;
  Expenses: number;
  COGS: number | null;
  Profit: number | null;
  Gross: number | null;
}
export interface Report extends Inventory {
  StoreID: number;
  Status: string;
  Income: number;
  Expenses: number;
  Profit: number | null;
  Prepaid: number;
  EmployeePayable: number;
  Debt: number;
  Deposit: number;
  NetCashFlow: number;
  Pending: number;
  MissingFixed: number;
  DailyCloses: number;
  SettlementReportID: number;
  SettlementVersion: number;
  SettlementDigest: string;
  Automatic: Record<string, number>;
  ByBusiness: Record<string, Contribution>;
  AccountBalances: Record<number, number>;
}
export type Statement = Inventory &
  Contribution & {
    Name: string;
    StoreID: number;
    Status: string;
    Available: number;
    Platform: number;
    Personal: number;
    Prepaid: number;
    EmployeePayable: number;
    Debt: number;
    Deposit: number;
    NetCashFlow: number;
    PendingClaims: number;
    MissingDays: number;
    MissingFixed: number;
    Accounts: { Name: string; Amount: number }[];
    Businesses: (Named & Contribution)[];
    Cards: (Named & Contribution)[];
    Categories: (Named & { Amount: number })[];
    DailyChannels: {
      Source: string;
      Raw: number;
      Covered: number;
      Increment: number;
      Posted: number;
      Difference: number;
    }[];
    Channels: {
      Source: string;
      Method: string;
      Account: string;
      Inflow: number;
      Refund: number;
      Net: number;
    }[];
  };
export type Fact = {
  Source: string;
  StoreID: number;
  BusinessID: number;
  CardID: number;
  Reference: string;
  Amount: number;
  DocumentID?: number;
};
export type Dashboard = {
  Stores: Statement[];
  Summary?: Statement;
  Warnings: string[];
  Details?: { Items: Fact[]; Total: number };
};
export type Dimension = {
  BusinessLineID: number;
  ExpenseCategoryID: number;
  Month: string;
};
export type Line = Dimension & {
  StoreID: number;
  CardSubcategoryID: number;
  Amount: number;
  Note: string;
};
export type DocumentRow = {
  ID: number;
  Version: number;
  Kind: string;
  Status: string;
  StoreID: number;
  BizDate: string;
  Month: string;
  Amount: number;
  SubmittedBy: number;
  PaymentStatus: string;
  Note: string;
  ReviewNote: string;
  Matched: number;
  Source: string;
  AccountID: number;
  Method: string;
  DuplicateWarning: boolean;
  Dimensions: Dimension[];
  RelatedID: number;
};
export type Detail = {
  Document: DocumentRow;
  Lines: Line[];
  Attachments: { ID: number; Kind: string }[];
  Payments: {
    ID: number;
    Amount: number;
    OccurredAt: string;
    AccountID: number;
  }[];
  Matches: { PaymentID: number; Amount: number }[];
};
export type Transfer = {
  ID: number;
  Version: number;
  FromStoreID: number;
  ToStoreID: number;
  Cost: number;
  Freight: number;
  Status: string;
  Note: string;
  CardSubcategoryID: number;
};
export type Daily = {
  ID: number;
  BizDate: string;
  Source: string;
  Terminal: string;
  Shift: string;
  RawAmount: number;
  CoveredAmount: number;
  NetAmount: number;
  AccountID: number;
  Method: string;
};
export type Contract = Named &
  Dimension & {
    StartDate: string;
    EndDate: string;
    FreeUntil: string;
    MonthlyAmount: number;
    Enabled: boolean;
    Version: number;
  };
export type Stock = {
  Inventory: Inventory;
  Moves: {
    ID: number;
    Kind: string;
    Amount: number;
    CardSubcategoryID: number;
    Note: string;
  }[];
  Counts: {
    ID: number;
    Basis: string;
    Version: number;
    CountedBy: number;
    ReviewedBy: number;
    ClosingAmount: number;
  }[];
  Lines: Line[];
};
export type Period = {
  StoreID: number;
  Month: string;
  Status: string;
  SubmittedBy: number;
  ClosedBy: number;
  ClosedAt: string;
};
const root = '/admin_api/finance/v1/';
export async function get<T>(
  path: string,
  params: object = {},
  signal?: AbortSignal,
) {
  const res = await request<{ Data: T }>(root + path, {
    params,
    timeout: 60000,
    signal,
  });
  return res.Data;
}
export async function post<T>(
  path: string,
  body: object,
  key = newRequestKey(),
) {
  const res = await request<{ Data: T }>(root + path, {
    method: 'POST',
    data: { ...body, RequestKey: key },
    timeout: 30000,
  });
  return res.Data;
}
export async function documents(params: object, signal: AbortSignal) {
  const result: DocumentRow[] = [];
  let BeforeID: number | undefined;
  while (!signal.aborted) {
    const page: DocumentRow[] =
      (await get<DocumentRow[]>(
        'documents',
        { ...params, BeforeID },
        signal,
      )) || [];
    result.push(...page);
    if (page.length < 100) break;
    const cursor = page[page.length - 1].ID;
    if (BeforeID && cursor >= BeforeID) throw Error('单据分页异常');
    BeforeID = cursor;
  }
  return result;
}
export function secureURL(url: string) {
  const parsed = new URL(url);
  if (parsed.protocol !== 'https:') throw Error('凭证地址不安全');
  return parsed.href;
}
export async function receipt(file: File) {
  const signed = await post<{
    AttachmentID: number;
    UploadURL: string;
    Headers: Record<string, string>;
  }>('attachments/upload', { Kind: 'payout_receipt', ContentType: file.type });
  const response = await fetch(secureURL(signed.UploadURL), {
    method: 'PUT',
    headers: { 'Content-Type': file.type, ...signed.Headers },
    body: file,
    credentials: 'omit',
    referrerPolicy: 'no-referrer',
    redirect: 'error',
  });
  if (!response.ok) throw Error('回单上传失败');
  await post('attachments/finalize', { ID: signed.AttachmentID });
  return signed.AttachmentID;
}

export function cents(value: number) {
  const n = Math.round(value * 100);
  if (!Number.isSafeInteger(n)) throw Error('金额无效');
  return n;
}

// Apply the ceiling per individual card before multiplying by quantity.
export function calculateShare(v: {
  mode?: string;
  Recycling?: number;
  Sales?: number;
  profit?: number;
  lines?: { price?: number; quantity?: number }[];
}) {
  if (v.mode === 'manual')
    return { Recycling: cents(v.Recycling || 0), Sales: cents(v.Sales || 0) };
  const Recycling = (v.lines || []).reduce(
    (sum, l) =>
      sum +
      Math.min(300, Math.floor((cents(l?.price || 0) * 3 + 50) / 100)) *
        (l?.quantity || 0),
    0,
  );
  return { Recycling, Sales: Math.floor((cents(v.profit || 0) + 2) / 5) };
}
