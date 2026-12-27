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
const { createModsSlice } = await vite.ssrLoadModule('/src/store/slices/mods-slice.ts')
const { createVersionsSlice } = await vite.ssrLoadModule('/src/store/slices/versions-slice.ts')
const { subscribeTask } = await vite.ssrLoadModule('/src/lib/sse.ts')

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

test('a slow mod list and a late toggle cannot replace the newly opened instance', async (t) => {
  const store = storeFor(createModsSlice)
  store.setState({ refreshInstances: async () => {} })
  const { getState } = store
  const old = Promise.withResolvers()
  const toggle = Promise.withResolvers()
  const list = t.mock.method(api, 'listMods', (name) => name === 'A' ? old.promise : Promise.resolve(['B.jar']))
  t.mock.method(api, 'toggleMod', () => toggle.promise)
  getState().openModManager('A')
  const pending = getState().toggleMod('A', 'A.jar', true)
  getState().closeModManager()
  getState().openModManager('B')
  await Promise.resolve()
  old.resolve(['A.jar'])
  toggle.resolve()
  await pending
  assert.equal(list.mock.callCount(), 2)
  assert.deepEqual(getState().mods, ['B.jar'])
  assert.equal(getState().modsLoading, false)
})

test('an old poll cannot restore a removed instance or hide a new one', async (t) => {
  const store = storeFor(createInstancesSlice)
  const { getState } = store
  const a = { name: 'A' }
  store.setState({ instances: [a], trackTask() {} })
  const old = Promise.withResolvers()
  t.mock.method(api, 'listInstances', () => old.promise)
  t.mock.method(api, 'deleteInstance', async () => ({}))
  t.mock.method(api, 'createInstance', async () => ({ instance: a }))
  const poll = getState().refreshInstances()
  await getState().deleteInstance('A', false)
  old.resolve([a])
  await poll
  assert.deepEqual(getState().instances, [])
  assert.equal(getState().instancesLoading, false)
  const next = Promise.withResolvers()
  api.listInstances.mock.mockImplementationOnce(() => next.promise)
  const refresh = getState().refreshInstances()
  await getState().createInstance(a)
  next.resolve([])
  await refresh
  assert.deepEqual(getState().instances, [a])
})

test('rename follows the selected instance but respects a later user selection', async (t) => {
  const store = storeFor(createInstancesSlice)
  const { getState } = store
  t.mock.method(api, 'updateInstance', async () => ({ instance: { name: 'C' } }))
  t.mock.method(api, 'listInstances', async () => [{ name: 'B' }, { name: 'C' }])
  for (const switchAway of [false, true]) {
    getState().selectInstance('A')
    const pending = getState().updateInstance('A', { name: 'C' })
    if (switchAway) getState().selectInstance('B')
    await pending
    assert.equal(getState().selectedInstance, switchAway ? 'B' : 'C')
  }
})

test('snapshot preference changes while a release-only list is in flight', async (t) => {
  const { getState } = storeFor(createVersionsSlice)
  const old = Promise.withResolvers()
  t.mock.method(api, 'listVersions', async (snapshots) => snapshots ? { versions: ['snapshot'] } : old.promise)
  const pending = getState().loadVersions(false)
  await getState().loadVersions(true)
  old.resolve({ versions: ['release'] })
  await pending
  assert.deepEqual(getState().versions, ['snapshot'])
  assert.equal(getState().versionsLoading, false)
})

test('turning snapshots off keeps only cached releases when refresh fails', async (t) => {
  const store = storeFor(createVersionsSlice)
  const release = { id: '1.21', type: 'release' }
  store.setState({ versions: [release, { id: '24w14a', type: 'snapshot' }] })
  t.mock.method(api, 'listVersions', async () => { throw new Error('offline') })
  await store.getState().loadVersions(false)
  assert.deepEqual(store.getState().versions, [release])
  assert.equal(store.getState().versionsLoading, false)
})

test('reconnect attempts do not extend the task heartbeat deadline', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const original = globalThis.EventSource
  let stream
  globalThis.EventSource = class {
    static CLOSED = 2
    readyState = 0
    constructor() { stream = this }
    close() { this.readyState = 2 }
  }
  t.after(() => { globalThis.EventSource = original })
  initApiClient({ port: 1, token: 'test' })
  const onError = t.mock.fn()
  subscribeTask('test', { onError })
  t.mock.timers.tick(5000)
  stream.onmessage({ data: JSON.stringify({ type: 'heartbeat' }) })
  for (let i = 0; i < 3; i++) {
    t.mock.timers.tick(3000)
    stream.onerror()
  }
  assert.equal(onError.mock.callCount(), 0)
  t.mock.timers.tick(1001)
  assert.equal(onError.mock.callCount(), 1)
  assert.equal(stream.readyState, 2)
})

test('task history stays bounded without evicting active or focused tasks', (t) => {
  const store = storeFor(createTasksSlice)
  store.setState({ refreshInstances: async () => {} })
  const original = globalThis.EventSource
  let stream
  globalThis.EventSource = class {
    constructor() { stream = this }
    close() {}
    finish() { this.onmessage({ data: JSON.stringify({ type: 'complete', success: true }) }) }
  }
  t.after(() => { globalThis.EventSource = original })
  initApiClient({ port: 1, token: 'test' })
  const { getState } = store
  getState().trackTask('running', 'install', 'A', 'Working')
  const active = stream
  for (let i = 0; i < 30; i++) {
    getState().trackTask(`task-${i}`, 'install', 'B', 'Working')
    getState().focusTask('task-0')
    stream.finish()
  }
  const tasks = getState().tasks
  active.finish()
  assert.equal(Object.keys(tasks).length, 21)
  assert.equal(tasks.running.running, true)
  assert.equal(tasks['task-0'].success, true)
  assert.equal(Object.keys(getState().tasks).length, 20)
  assert.equal(getState().tasks.running.success, true)
  assert.equal(getState().tasks['task-0'].success, true)
  assert.equal(getState().tasks['task-11'], undefined)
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
