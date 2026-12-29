# 26 个排障案例的离线复核

编号沿用[排障案例](examples.md)。每段都能在 Python 3.12 中独立运行。样例使用合成值，实际判断要以同一请求、业务键、版本和时间窗的记录为准。

## 1. 容器退出与堆占用

把同一实例连续三次回收后的堆占用和缓存条目数对齐。若内存持续上升而缓存平稳，换查保留对象和堆外占用。

```python
live_mib = [360, 510, 660]
entries = [1200, 1700, 2200]
print([round(m / n, 2) for m, n in zip(live_mib, entries)])
```

本例输出 `[0.3, 0.3, 0.3]`。

## 2. 连接池等待

分开计算请求占用与数据库执行。示例有三秒连接占用，其中只有 180 毫秒用于 SQL。核对连接是否跨越外部调用、异常分支是否归还。

```python
events = dict(acquire=100, sql_start=120, sql_end=300, release=3100)
held = events['release'] - events['acquire']
print(held - (events['sql_end'] - events['sql_start']))
```

本例输出 `2820`。

## 3. 空值重复回源

先按租户与业务键聚合实际回源记录。重复未命中要区分不存在的键、缓存过期和有效数据未刷新。

```python
from collections import Counter
misses = [('a', '42'), ('a', '42'), ('b', '42')]
print(Counter(misses).most_common(1))
```

本例输出 `[(('a', '42'), 2)]`。

## 4. 线程池积压

按提交、开始、完成三个时点分离排队与耗时。示例应先核对调度饱和与阻塞任务。

```python
submit, start, end = 10, 2010, 2050
print(start - submit, end - start)
```

本例输出 `2000 40`。

## 5. 锁与事务

在相同业务键上比较实际锁释放时刻与提交时刻。第二个任务可能在第一笔提交前读到旧版本。

```python
unlock, other_read, committed = 90, 95, 104
print(unlock < other_read < committed)
```

本例输出 `True`。

## 6. 主键冲突

分别对照稳定主键和业务标识。相同主键关联不同业务对象时保留两端快照，核实来源及重新导出范围。

```python
source = {101: 'form-A', 102: 'form-B'}
target = {101: 'form-C'}
print([k for k in source.keys() & target.keys() if source[k] != target[k]])
```

本例输出 `[101]`。

## 7. 脚本依赖顺序

用补丁执行清单定位最早的前置依赖缺失点。回读目标库确定是否已有对应列，勿把文件名排序当成实际执行顺序。

```python
steps = ['create_table', 'create_index', 'add_column']
print(steps.index('add_column') < steps.index('create_index'))
```

本例输出 `False`。

## 8. 扩展表单映射

分别检查基础表单和派生布局的稳定标识、基对象引用与显示名。示例中标识重复，名称不同也不能消除冲突。

```python
from collections import Counter
rows = [('f01', 'base'), ('f01', 'extension')]
print([k for k, count in Counter(r[0] for r in rows).items() if count > 1])
```

本例输出 `['f01']`。

## 9. 文件名编码

分别记录下载响应的文件名参数和保存结果。只将编码参数解码一次，对照有空格、中文和加号的文件名。

```python
from urllib.parse import unquote
name = '%E6%8A%A5%E8%A1%A8%20A%2BB.xlsx'
print(unquote(name, encoding='utf-8', errors='strict'))
```

本例输出 `报表 A+B.xlsx`。

## 10. 语句终止符

按目标导入器的约定检查每个脚本末尾。此处仅作尾部筛查，存储过程与字符串内部的分号要交由目标方言解析器核验。

```python
scripts = {'01.sql': 'SELECT 1;', '02.sql': 'SELECT 2\n'}
print([name for name, sql in scripts.items() if not sql.rstrip().endswith(';')])
```

本例输出 `['02.sql']`。

## 11. 同名元数据覆盖

以实际入包的相对路径为键比对内容摘要。整包摘要不同还可能只是 ZIP 时间或排序发生变化。

```python
from hashlib import sha256
old = {'form.dym': b'v1'}
new = {'form.dym': b'v2'}
print([k for k in old.keys() & new.keys() if sha256(old[k]).digest() != sha256(new[k]).digest()])
```

本例输出 `['form.dym']`。

## 12. 补丁版本长度

取出最终生成值，核对前缀和补零。示例限制只用于演算，正式长度以本次部署的目标定义为准。

```python
limit = 12
version = 'DEMO-0001.002'
print(len(version), len(version) > limit)
```

本例输出 `13 True`。

## 13. 复制数据中心

先比对库路由，再核对实例的缓存命名空间。两个数据中心即使连接不同的库，缓存仍可能共用同一前缀。

```python
centers = [('db-a', 'cache-1'), ('db-b', 'cache-1')]
print(len(set(x[0] for x in centers)), len(set(x[1] for x in centers)))
```

本例输出 `2 1`。

## 14. 多语言标识重复

用元数据稳定键和语言组合分组。相同译名可能属于不同对象，不能只按显示值去重。

```python
from collections import Counter
keys = [('A', 'zh_CN'), ('A', 'zh_CN'), ('B', 'zh_CN')]
print([key for key, count in Counter(keys).items() if count > 1])
```

本例输出 `[('A', 'zh_CN')]`。

## 15. 代理侧过期记录

只核对已脱敏的到期通知和失败时间。代理拒绝后应用可能根本未收到请求，单独保留代理和应用的结论。

```python
from datetime import date
expiry, failed = date(2026, 3, 1), date(2026, 3, 2)
print((failed - expiry).days)
```

本例输出 `1`。

## 16. 功能许可与消息投递

把许可核验、任务生成和投递区分开。只从提供的状态记录找第一处未通过的环节。

```python
states = [('license', False), ('queued', None), ('delivered', None)]
print(next((name for name, state in states if state is False), 'unconfirmed'))
```

本例输出 `license`。

## 17. 物理表名

计算生成后全名的字符数及目标编码字节数。还需检查截断冲突、索引名和扩展后缀。

```python
name = 'demo_订单'
print(len(name), len(name.encode('utf-8')))
```

本例输出 `7 11`。

## 18. 热部署类来源

同一类在多个制品中出现时，以处理本次请求的实例所记录的实际加载位置为准。

```python
sources = ['build/classes', 'patch/classes']
loaded = 'patch/classes'
print(loaded == sources[0])
```

本例输出 `False`。

## 19. 上传身份与权限

用同一追踪代号对齐已脱敏的两层结果。身份已核实时，核对资源范围与当前版本的权限快照。

```python
events = [('authentication', 'ok'), ('authorization', 'denied')]
print([stage for stage, result in events if result == 'denied'])
```

本例输出 `['authorization']`。

## 20. 分库标识

取出补丁引用的逻辑库集合，与目标中心已登记路由做差集。空值、别名和被停用的路由另核。

```python
required = {'base', 'orders'}
configured = {'base'}
print(sorted(required - configured))
```

本例输出 `['orders']`。

## 21. 升级后的类缺失

对照补丁需要的类、已部署文件和实例实际加载记录。文件已到位而实例仍加载旧版时，应先确认生效时机。

```python
required = {'TimeRule'}
packaged = {'TimeRule'}
loaded = {'OldRule'}
print(sorted((required & packaged) - loaded))
```

本例输出 `['TimeRule']`。

## 22. 绑定后空指针

按页面入口与打开方式记录模型、引用字段、分录集合的状态。先确认是否允许为空，再判断是否需要补齐加载。

```python
states = {'model': True, 'customer': None, 'rows': []}
print([key for key, value in states.items() if value is None])
```

本例输出 `['customer']`。

## 23. 操作前空指针

将实际操作键和已选择记录数放在一起核实。工具栏、行操作与列表批量入口的上下文可能不同。

```python
events = [('view', 0), ('approve', 0), ('approve', 2)]
print([e for e in events if e[0] == 'approve' and e[1] == 0])
```

本例输出 `[('approve', 0)]`。

## 24. 操作完成回调

把成功记录与失败记录分列。异步任务或部分成功的操作须回读最终状态，不要对整批执行同一种后续动作。

```python
result = [('A', True), ('B', False), ('C', None)]
print([key for key, ok in result if ok is True])
```

本例输出 `['A']`。

## 25. 外层事务回滚

以主键关联保存结果、外层事务终态和消息记录。检查回滚后是否仍有可见的外部副作用。

```python
saved, committed, notified = True, False, True
print(saved and not committed and notified)
```

本例输出 `True`。

## 26. 多个挂载点写同一字段

按进入顺序记录事件、插件代号和字段前后值。先定位第二次写入，再核对顺序、权限及规则重算。

```python
writes = [('bind', 'A', 1, 2), ('afterBind', 'B', 2, 0)]
print([plugin for _, plugin, old, new in writes if old != new])
```

本例输出 `['A', 'B']`。
