const runtime = 'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/'

async function boot() {
  importScripts(runtime + 'pyodide.js')
  const response = await fetch(new URL('../demo-python.json', self.location.href))
  if (!response.ok) throw new Error('Could not load the hosted simulator.')
  const sources = await response.json()
  const python = await self.loadPyodide({ indexURL: runtime })
  await python.loadPackage('sqlite3')
  python.FS.mkdirTree('/resolve/backend')
  for (const [name, source] of Object.entries(sources)) {
    python.FS.writeFile('/resolve/backend/' + name, source)
  }
  python.runPython("import sys; sys.path.insert(0, '/resolve'); from backend.browser_api import dispatch")
  return python.globals.get('dispatch')
}

const ready = boot()
self.onmessage = async ({ data: { id, path, body } }) => {
  try {
    const dispatch = await ready
    self.postMessage({ id, ...JSON.parse(await dispatch(JSON.stringify({ path, body }))) })
  } catch (error) {
    self.postMessage({ id, error: 'Hosted simulator unavailable. Refresh and try again.' })
    console.error(error)
  }
}
