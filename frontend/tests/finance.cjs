const fs = require('node:fs');
const assert = require('node:assert/strict');
const ts = require('typescript');
const vm = require('node:vm');
const output = ts.transpileModule(
  fs.readFileSync(require.resolve('../src/services/finance.ts'), 'utf8'),
  {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
    },
  },
).outputText;
const calls = [];
const request = async (url, options) => {
  calls.push({ url, options });
  if (url.endsWith('/documents')) {
    if (options.params.BeforeID) return { Data: [{ ID: 1 }] };
    return { Data: Array.from({ length: 100 }, (_, i) => ({ ID: 101 - i })) };
  }
  if (url.endsWith('/attachments/upload'))
    return {
      Data: {
        AttachmentID: 98,
        UploadURL: 'https://private.invalid/receipt',
        Headers: { 'x-cos-forbid-overwrite': 'true' },
      },
    };
  return { Data: {} };
};
let upload;
const context = {
  exports: {},
  URL,
  require: (id) =>
    id === '@umijs/max' ? { request } : { newRequestKey: () => 'retry-key' },
  fetch: async (url, options) => {
    upload = { url, options };
    return { ok: true };
  },
};
vm.runInNewContext(output, context);
const finance = context.exports;
(async () => {
  const share = finance.calculateShare({
    lines: [
      { price: 180, quantity: 3 },
      { price: 10.5, quantity: 1 },
    ],
    profit: 100.01,
  });
  assert.equal(share.Recycling, 932);
  assert.equal(share.Sales, 2000);
  assert.equal(
    finance.calculateShare({ mode: 'manual', Recycling: 12.39, Sales: 9.08 })
      .Recycling,
    1239,
  );
  assert.equal(finance.cents(261.97), 26197);
  assert.throws(() => finance.secureURL('http://example.invalid/voucher'));
  const docs = await finance.documents(
    { Month: '2026-12' },
    new AbortController().signal,
  );
  assert.equal(docs.length, 101);
  assert.equal(calls[1].options.params.BeforeID, 2);
  assert.equal(await finance.receipt({ type: 'image/png' }), 98);
  assert.equal(upload.options.credentials, 'omit');
  assert.equal(upload.options.redirect, 'error');
  assert.equal(upload.options.headers['x-cos-forbid-overwrite'], 'true');
  assert.equal(calls.at(-1).url, '/admin_api/finance/v1/attachments/finalize');
  assert.equal(calls.at(-1).options.data.RequestKey, 'retry-key');
  assert.equal(calls.at(-1).options.data.ID, 98);
  console.log(
    'Finance share rounding, pagination and private voucher checks passed',
  );
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
