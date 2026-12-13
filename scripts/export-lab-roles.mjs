// Derive seed roles from the existing permission service; never duplicate RBAC masks.
import { createRequire } from 'node:module';
const require = createRequire(new URL('../apps/api/package.json', import.meta.url));
require('tsx/cjs');
const { ensureDefaultServerRoles } = require('./src/services/permissions.ts');
const rows = [];
const db = {
  role: {
    findMany: async () => [],
    create: async ({ data }) => { const row = { ...data, id: `template-${rows.length}` }; rows.push(row); return row; },
  },
  memberRole: { upsert: async () => ({}) },
};
await ensureDefaultServerRoles(db, 'template-server', 'template-owner');
console.log(JSON.stringify(rows, (_key, value) => typeof value === 'bigint' ? value.toString() : value));
