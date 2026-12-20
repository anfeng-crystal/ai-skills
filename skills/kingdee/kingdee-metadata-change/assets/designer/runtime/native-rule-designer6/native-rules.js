/** Local host for Kingdee's installed rule-designer. No vendor code is distributed here. */
(function (global) {
  'use strict'
  const runtimes = new Map()
  const copy = value => JSON.parse(JSON.stringify(value))
  const mounted = new WeakMap()

  function publicRoot(input) {
    const href = new URL(input || '/public/', document.baseURI)
    if (href.origin !== location.origin || href.protocol !== location.protocol || href.search || href.hash) {
      throw Error('请使用同源静态资源目录')
    }
    if (!href.pathname.endsWith('/')) href.pathname += '/'
    return href.href
  }

  async function modules(base) {
    if (runtimes.has(base)) return runtimes.get(base)
    const request = (async () => {
      const scope = global.CQDesignerScope ||= {}
      global.DESIGNER_BASE_ENTRY ||= base + 'designer-base/designerBaseRemoteEntry.js'
      async function expose(name, file, key) {
        if (!global[name]) {
          await new Promise((resolve, reject) => {
            const script = document.createElement('script')
            script.src = base + file
            script.onload = resolve
            script.onerror = () => reject(Error('本机未能加载 ' + file))
            document.head.append(script)
          })
        }
        const entry = global[name]
        if (!entry?.get || !entry?.init) throw Error('本机未找到组件入口 ' + name)
        await entry.init(scope)
        return (await entry.get(key))()
      }
      await expose('designer_base', 'designer-base/designerBaseRemoteEntry.js', './Main')
      const { RuleDesigner } = await expose('rule_designer', 'rule-designer/ruleRemoteEntry.js', './Main')
      const react = await expose('kd_libs', 'kd-libs/kdLibsRemoteEntry.js', './react')
      const dom = await expose('kd_libs', 'kd-libs/kdLibsRemoteEntry.js', './react-dom')
      if (!RuleDesigner || !react?.createElement || !dom?.render) throw Error('规则设计器组件或 React 不可用')
      return { RuleDesigner, react, dom }
    })()
    runtimes.set(base, request)
    try { return await request } catch (error) { runtimes.delete(base); throw error }
  }

  async function localLanguage(base) {
    const response = await fetch(base + 'lang/zh_CN.json', { credentials: 'omit', redirect: 'error' })
    if (!response.ok) throw Error('无法读取本机中文资源')
    return response.json()
  }

  // RaiseEventType uses bits 0–2. Other bits are part of the original SDK action.
  const triggerBits = { FieldChanged: 1, ItemAdded: 4, Initialized: 2 }
  const initialMask = type => type === 'formmeta' ? 251 : 253
  const eventNames = mask => Object.keys(triggerBits).filter(name => mask & triggerBits[name])
  const branches = ['TrueActions', 'FalseActions']
  function readMask(value, fallback) {
    if (value == null || value === '') return fallback
    if (!Array.isArray(value) && /^\d+$/.test(String(value))) {
      const mask = Number(value)
      if (mask <= 255) return mask
      throw Error('规则触发掩码超过 255')
    }
    const names = Array.isArray(value) ? value : String(value).split(',')
    return names.reduce((mask, name) => {
      if (!name) return mask
      if (!Object.hasOwn(triggerBits, name)) throw Error('无法识别规则触发时机 ' + name)
      return mask | triggerBits[name]
    }, fallback & 248)
  }

  function referenceTables(items) {
    const byKey = new Map(), byId = new Map()
    for (const item of items || []) {
      if (!item.Id || !item.Key) continue
      byKey.set(item.Key, byKey.has(item.Key) && byKey.get(item.Key) !== item.Id ? null : item.Id)
      byId.set(item.Id, byId.has(item.Id) && byId.get(item.Id) !== item.Key ? null : item.Key)
    }
    return { byKey, byId }
  }

  function draftBridge(input, type) {
    const fields = referenceTables(input.entitymeta?.Items)
    const controls = referenceTables(input.formmeta?.Items)
    const defaultMask = initialMask(type)
    const graph = copy(input)
    const root = graph[type].Items[0]
    const storedRules = new Map()
    const storedActions = new Map()
    const actionKey = (rule, action) => JSON.stringify([rule.Id, action.Id])
    function references(action, toGraph) {
      const name = action.ActionType || action._Type_ || ''
      const records = name.endsWith('ControlAction') ? controls : fields
      if (!Array.isArray(action.Fields)) return
      for (const ref of action.Fields) {
        if (!ref || typeof ref !== 'object') continue
        const id = ref.Id ?? ref.Key
        const mapping = toGraph ? records.byKey : records.byId
        if (mapping.get(id) === null) throw Error('字段或控件标识不唯一，无法转换 ' + id)
        if (mapping.has(id)) ref.Id = mapping.get(id)
      }
    }
    for (const rule of root.Rules || []) {
      storedRules.set(rule.Id, copy(rule))
      if (rule.Enabled != null) rule.Enabled = !['false','0'].includes(String(rule.Enabled).toLowerCase())
      for (const side of branches) for (const action of rule[side] || []) {
        const mask = readMask(action.RET, defaultMask)
        storedActions.set(actionKey(rule, action), { mask, original: copy(action) })
        action.ActionType ||= action._Type_
        action._Type_ ||= action.ActionType
        action.RET = eventNames(mask)
        references(action, true)
      }
    }
    // RuleDesigner rebuilds Rules for every selected node. This host edits only the root.
    // Merge onto the input snapshot to retain rules on unrelated controls and SDK fields.
    function toDraft(next) {
      const result = copy(input)
      const target = result[type].Items[0]
      const rows = next[type].Items[0].Rules || []
      const converted = rows.map(row => {
        const original = storedRules.get(row.Id)
        const rule = { ...original, ...row }
        for (const side of branches) {
          if (!row[side]?.length) {
            if (original?.[side]?.length === 0) rule[side] = []
            else delete rule[side]
            continue
          }
          rule[side] = row[side].map(value => {
            const stored = storedActions.get(actionKey(row, value))
            const action = copy(value)
            action.RET = readMask(value.RET, stored?.mask ?? defaultMask)
            references(action, false)
            if (!stored?.original?.__Type__) delete action.__Type__
            return action
          })
        }
        return rule
      })
      if (converted.length || Object.hasOwn(target, 'Rules')) target.Rules = converted
      return result
    }
    return { graph, toDraft }
  }

  function rootSettings(data, metaType, root, options) {
    const fieldItems = data.entitymeta?.Items?.slice(1) || []
    const controls = data.formmeta?.Items?.slice(1) || []
    const treeMap = {}
    function addTree(key, items, title) {
      const seen = new Set()
      const children = []
      for (const item of items) {
        if (!item.Id || typeof item.Key !== 'string' || !/^[A-Za-z_][A-Za-z_0-9]*$/.test(item.Key) || seen.has(item.Key)) continue
        seen.add(item.Key)
        const text = String(item.Name || item.Key).replace(/["<>{}]/g, '') + '(' + item.Key + ')'
        children.push({ id: item.Key, data: item.Id, text, longText: text })
      }
      if (children.length) treeMap[key] = { id: key, data: root.Id, text: title, longText: title, children }
      return children.length ? key : undefined
    }
    const fields = addTree('local-fields', fieldItems, data.entitymeta?.Name || '字段')
    const widgets = addTree('local-controls', controls, data.formmeta?.Name || '控件')
    // A reference picker may use only paths already declared in this document. Never invent a remote schema.
    const paths = new Set()
    for (const rule of root.Rules || []) for (const key of branches) for (const action of rule[key] || []) {
      if (action._Type_ !== 'TakeBasePropertyAction' || !Array.isArray(action.Expression)) continue
      for (const pair of action.Expression) if (/^[a-zA-Z_]\w*(?:[.][a-zA-Z_]\w*){1,3}$/.test(pair.SrcField)) paths.add(pair.SrcField)
    }
    let refs
    if (paths.size) {
      refs = 'local-reference'
      treeMap[refs] = { id: refs, data: root.Id, text: '原包引用字段', children: Array.from(paths, k => ({ id: k, data: k, text: k, longText: k })) }
    }
    const types = { PreCondition: fields }
    const descriptors = metaType === 'formmeta'
      ? [['ShowFieldAction','显示字段'], ['HideFieldAction','隐藏字段'], ['LockFieldAction','锁定字段'], ['UnlockFieldAction','解锁字段'],
         ['ShowControlAction','显示控件'], ['HideControlAction','隐藏控件'], ['LockControlAction','锁定控件'], ['UnlockControlAction','解锁控件']]
      : [['FormulaAction','公式计算'], ['ClearValueAction','清空字段值'], ['SetEqutionAction','设置当前编辑字段值到指定字段'], ...(refs ? [['TakeBaseProAction','携带基础资料属性到指定列']] : [])]
    const serviceType = []
    for (const [id, title] of descriptors) {
      const tree = id.includes('Control') ? widgets : fields
      if (!tree) continue
      types[id] = id === 'SetEqutionAction' ? { source: fields, target: fields } :
        id === 'TakeBaseProAction' ? { source: refs, target: fields } : tree
      serviceType.push({ id, metaClass: id === 'TakeBaseProAction' ? 'TakeBasePropertyAction' : id, title, tips: title, checked: eventNames(initialMask(metaType)),
        supportFieldChanged: true, supportItemAdded: true, supportInitialized: true })
    }
    return [{
      metaType, entity: { [root.Id]: types }, treeMap,
      rulesTree: [{ data: root.Id, type: root._Type_, text: root.Name || root.Key, children: [] }],
      showRule: { entityId: root.Id },
      lockRules: options.lockRules || [],
      serviceType: options.serviceType || serviceType,
      functionTypes: options.functionTypes || [],
      functionOperations: options.functionOperations || ['+', '-', '*', '/', '=', '>', '<', '>=', '<=', '(', ')']
    }]
  }

  async function open(host, options = {}) {
    if (!(host instanceof HTMLElement) || !host.isConnected) throw Error('请提供已挂载的规则设计器容器')
    if (!host.clientWidth || !host.clientHeight) throw Error('请先为规则设计器设置可见宽高')
    if (mounted.has(host)) throw Error('该容器已打开规则设计器，请先销毁旧实例')
    if (host.childElementCount) throw Error('规则设计器需要独立的空容器')
    const { metaType, meta, data } = options
    if (!['formmeta', 'entitymeta'].includes(metaType)) throw Error('请选择界面规则或业务规则')
    const origin = data?.[metaType]?.Items?.[0]
    if (!origin?.Id || !origin._Type_) throw Error('当前模板缺少可编辑的规则根节点')
    const catalog = meta?.[metaType] || meta
    if (!Array.isArray(catalog?.Categories)) throw Error('当前模板缺少 SDK 模型定义')
    const bridge = options.mode === 'custom' ? draftBridge(data, metaType) : null
    const info = copy(options.ruleMetaInfo || rootSettings(data, metaType, origin, options))
    const base = publicRoot(options.publicBase)
    const token = {}
    mounted.set(host, token)
    let dom, api, latest = copy(data), serial = 0
    const alive = () => mounted.get(host) === token
    const notify = (kind, value) => options.onMessage?.(kind, value)
    const getData = () => copy(latest)
    const getRules = () => copy(latest[metaType].Items[0].Rules || [])
    function destroy() {
      if (!alive()) return
      mounted.delete(host)
      serial++
      dom?.unmountComponentAtNode(host)
      api = undefined
    }

    async function invokeAction(name, args) {
      if (name !== 'validateFormula') {
        if (options.invokeAction) return options.invokeAction(name, args, api)
        return notify('unsupported', '未接入本机操作 ' + name)
      }
      const seq = ++serial
      const expression = String(args?.[0] ?? '')
      let result
      try {
        result = options.validateFormula
          ? await options.validateFormula(expression, { data: getData(), metaType, action: name })
          : { ok: false, error: '未连接本机原厂公式解析器' }
      } catch (error) {
        result = { ok: false, error: error.message || '本机公式校验失败' }
      }
      await Promise.resolve()
      if (!alive() || seq !== serial) return
      const ok = result?.ok === true
      const msg = ok ? '本机原厂解析器已校验' : String(result?.error || result?.message || result?.unsupported?.join('、') || '本机公式校验未通过')
      api?.validateFormula?.({ result: ok ? 'success' : 'fail', msg })
      notify(ok ? 'formula' : 'error', msg)
    }

    try {
      const [binding, lang] = await Promise.all([modules(base), options.lang || localLanguage(base)])
      const { react, RuleDesigner } = binding
      dom = binding.dom
      const getLangMsg = (key, ...args) => String(lang[key] ?? key ?? '').replace(/\{(\d+)\}/g, (_, i) => args[i] ?? '')
      const props = {
        data: bridge?.graph || copy(latest),
        meta: metaType === 'formmeta' ? { formmeta: catalog } : catalog,
        metaType, selectMetaType: metaType, ruleMetaInfo: info, getLangMsg, invokeAction,
        // RuleDesigner renders field chips but persists the underlying key in PreCondition.
        getEncodeValue: value => String(value ?? '').replace(/\{\{Field id="([A-Za-z_][A-Za-z_0-9]*)" text="[^"]*"\}\}/g, '$1'),
        onApi(value) { if (alive()) api = value },
        onData(next, event) {
          if (!alive()) return
          latest = bridge ? bridge.toDraft(next) : next
          options.onData?.(getData(), event)
        },
        showMessage: message => notify('message', message),
        handleCustomInputEditor: options.handleCustomInputEditor || (property => notify('unsupported', '未接入本机属性编辑器 ' + property))
      }
      dom.render(react.createElement(RuleDesigner, props), host)
      const until = performance.now() + 3500
      while (!api?.data && performance.now() < until && !host.innerText.includes('view has an error')) await new Promise(resolve => setTimeout(resolve, 16))
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      if (!api?.data || !host.children.length || host.innerText.includes('view has an error')) {
        throw Error('本机规则组件初始化失败，请核对模型与宿主参数')
      }
      return Object.freeze({ getData, getRules, destroy, get api() { return api } })
    } catch (error) {
      destroy()
      throw error
    }
  }
  global.CQNativeRules = Object.freeze({ open })
})(window)
