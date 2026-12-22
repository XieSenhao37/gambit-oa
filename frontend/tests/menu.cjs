const fs = require('fs');
const ts = require('typescript');
const vm = require('vm');
const assert = require('node:assert/strict');
const pages = require('../src/config/pages.json');
const output = ts.transpileModule(fs.readFileSync(require.resolve('../src/config/menu.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText;
const context = { exports: {}, require: () => pages };
vm.runInNewContext(output, context);
const menu = ids => JSON.parse(JSON.stringify(context.exports.getGroupedMenuData(ids)));
assert.deepEqual(menu([]), []);
assert.deepEqual(menu(['orders']), [{path:'/order-center',name:'订单中心',children:[{path:'/orders',name:'游玩订单'}]}]);
const full = menu(pages.map(p => p.id));
assert.deepEqual(full.map(p=>p.name), ['工作台','订单中心','桌游管理','餐饮管理','会员与积分','活动与展示','经营与财务','系统设置','零售商城']);
assert.deepEqual(full.find(group => group.path === '/finance-center').children.map(page => page.path),
  ['/dashboard', '/finance-dashboard', '/finance-ledger', '/finance-monthly', '/settlement']);
assert.deepEqual(menu(['finance-dashboard']), [{path:'/finance-center',name:'经营与财务',
  children:[{path:'/finance-dashboard',name:'财务经营大盘'}]}]);
const leaves = full.flatMap(p=>p.children || [p]).map(p=>p.path);
assert.equal(leaves.length, pages.length);
assert.equal(new Set(leaves).size,pages.length);
assert.ok(!JSON.stringify(menu(pages.filter(p=>p.scope!=='admin').map(p=>p.id))).includes('/staff-access'));
assert.ok(!JSON.stringify(menu(['games'])).includes('/game-services'));
assert.deepEqual(menu(['game-service-orders']).map(p=>p.name), ['订单中心']);
assert.equal(pages.find(p=>p.id==='game-service-orders').path,'/game-service-orders');
console.log('Grouped menu and permission filtering checks passed');
