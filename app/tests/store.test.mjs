import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
import { createStore } from 'zustand/vanilla'

// Run from app/ with node --test tests/store.test.mjs. Use the app's TS aliases.
const vite = await createServer({
  server: { middlewareMode: true, watch: null, hmr: false },
  optimizeDeps: { noDiscovery: true, include: [] },
})
after(() => vite.close())
const { api, initApiClient } = await vite.ssrLoadModule('/src/lib/api.ts')
const { createMarketplaceSlice } = await vite.ssrLoadModule('/src/store/slices/marketplace-slice.ts')
const { createInstancesSlice } = await vite.ssrLoadModule('/src/store/slices/instances-slice.ts')
const { createTasksSlice } = await vite.ssrLoadModule('/src/store/slices/tasks-slice.ts')

function storeFor(slice) {
  return createStore((...args) => ({
    notify: (notice) => args[0]({ notice }),
    instances: [
      { name: 'A', loader: 'fabric', version_id: '1.21' },
      { name: 'B', loader: 'forge', version_id: '1.20' },
    ],
    ...slice(...args),
  }))
}

test('a slow search cannot replace newer results or report an obsolete error', async (t) => {
  const { getState } = storeFor(createMarketplaceSlice)
  const old = Promise.withResolvers()
  const search = t.mock.method(api, 'marketplaceSearch', async () => ({ hits: ['new'], total: 1 }))
  search.mock.mockImplementationOnce(() => old.promise)
  const pending = getState().searchMarketplace()
  await getState().searchMarketplace()
  old.resolve({ hits: [], total: 0, error: 'obsolete' })
  await pending
  assert.deepEqual(getState().marketplaceHits, ['new'])
  assert.equal(getState().notice, undefined)
})

test('instance changes while project details are pending invalidate earlier files', async (t) => {
  const { getState } = storeFor(createMarketplaceSlice)
  const first = Promise.withResolvers()
  const project = Promise.withResolvers()
  t.mock.method(api, 'marketplaceProject', () => project.promise)
  t.mock.method(api, 'marketplaceVersions', async (_, id, filters) =>
    filters.instance_name === 'A' ? first.promise : [filters.loader])
  const pending = getState().openMarketplaceDetail('modrinth', 'demo')
  getState().setMarketplaceInstance('B')
  project.resolve({ id: 'demo' })
  first.resolve(['fabric'])
  await pending
  assert.deepEqual(getState().marketplaceVersions, ['forge'])
  assert.equal(getState().marketplaceVersionsLoading, false)
})

test('closing the modal discards pending data and errors', async (t) => {
  const { getState } = storeFor(createMarketplaceSlice)
  t.mock.method(api, 'marketplaceProject', async () => ({ id: 'demo' }))
  t.mock.method(api, 'marketplaceVersions', async () => { throw new Error('obsolete') })
  const pending = getState().openMarketplaceDetail('modrinth', 'demo')
  getState().closeMarketplaceDetail()
  await pending
  assert.equal(getState().marketplaceSelectedProject, null)
  assert.equal(getState().marketplaceProjectLoading, false)
  assert.equal(getState().notice, undefined)
})

test('a poll started before task completion cannot undo the final refresh', async (t) => {
  const { getState } = storeFor(createInstancesSlice)
  const old = Promise.withResolvers()
  const list = t.mock.method(api, 'listInstances', async () => [{ running: false }])
  list.mock.mockImplementationOnce(() => old.promise)
  const poll = getState().refreshInstances()
  await getState().refreshInstances()
  old.resolve([{ running: true }])
  await poll
  assert.equal(getState().instances[0].running, false)
})

test('terminal SSE wins over a late cancel error and the launcher hides only once', async (t) => {
  const store = storeFor(createTasksSlice)
  store.setState({ settings: { close_on_launch: true }, refreshInstances: async () => {} })
  const { getState } = store
  const commands = []
  const originalSource = globalThis.EventSource
  let stream
  globalThis.EventSource = class {
    constructor() { stream = this }
    close() {}
    send(event) { this.onmessage({ data: JSON.stringify(event) }) }
  }
  globalThis.window = { __TAURI_INTERNALS__: { invoke: async (name) => commands.push(name) } }
  t.after(() => {
    globalThis.EventSource = originalSource
    delete globalThis.window
  })
  initApiClient({ port: 1, token: 'test' })
  const cancel = Promise.withResolvers()
  t.mock.method(api, 'cancelTask', () => cancel.promise)
  getState().trackTask('id', 'launch', 'A', 'Starting')
  stream.send({ type: 'log', message: 'Game started (pid 1)' })
  stream.send({ type: 'progress', current: 3, total: 4 })
  const pending = getState().cancelTask('id')
  stream.send({ type: 'complete', success: true, result: { exit_code: 0 } })
  cancel.reject(new Error('task already finished'))
  await pending
  assert.equal(getState().tasks.id.label, 'Finished')
  assert.equal(getState().notice, undefined)
  assert.deepEqual(commands, ['hide_launcher', 'show_launcher'])
})
