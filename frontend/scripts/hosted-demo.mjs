import { readFile, writeFile } from 'node:fs/promises'
import { build } from 'vite'

const files = [
  '__init__.py', 'browser_api.py', 'config.py', 'db.py', 'ledger.py', 'merchant.py',
  'merchant_messages.py', 'merchant_scenarios.json', 'messages.py', 'pipeline.py',
  'policy.py', 'read_models.py', 'scenarios.json', 'simulator.py', 'tools.py',
]
const sources = Object.fromEntries(await Promise.all(files.map(async name => [
  name, await readFile(new URL('../../backend/' + name, import.meta.url), 'utf8'),
])))
process.env.VITE_HOSTED_DEMO = '1'
await build({ base: './', build: { outDir: 'dist-hosted' } })
await writeFile(new URL('../dist-hosted/demo-python.json', import.meta.url), JSON.stringify(sources))
