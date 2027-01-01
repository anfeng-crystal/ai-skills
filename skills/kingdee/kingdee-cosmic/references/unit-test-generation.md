# 离线执行

已有测试入口优先。单独验证时，业务代码先对真实 SDK 编译，测试源码放临时目录。用项目 JDK 和依赖运行，类路径按宿主分隔并整体传参。

项目已有离线测试入口时，以下用 `$OFFLINE_JAVA` 表示兼容的运行脚本路径。没有该入口时，直接按项目命令编译、在独立 JVM 开启断言并验证。

```text
python3 "$OFFLINE_JAVA" --classpath "<已编译业务类、SDK、测试库>" --main example.Check --isolate-log Check.java
```

`--list-libs` 只列出类路径显式 JAR 和 `目录/*` 中常见的 Mockito、Byte Buddy、Objenesis、JUnit 文件，支持目录链接。它不证明依赖兼容或测试通过。受限 JVM 使用 inline mock 时可显式传 `--agent` 和项目可信的匹配代理路径，仅注入测试 JVM，不改全局配置。

脚本把测试编译到临时目录，在新 JVM 开启断言并透传失败。仅需隔离配置中心的日志初始化且目标 SDK 的 Log 接口匹配时加 `--isolate-log`。测试专用 LogFactory 只记录 warn/error 次数，不验证日志内容、级别配置或发送。不得加入业务产物。脚本不拦截网络和写库，用例必须自行替代外部调用。

需要对照时，在同一命令指定 `--before-classpath "<改前产物及依赖>" --expect-assertion "业务断言消息"`。只编译一次测试，两次使用独立 JVM。改前必须由主线程抛出消息完全匹配的 `AssertionError`。改前通过、缺类、初始化异常、断言不符或改后仍失败都会返回非零。用例用 `assert actual.equals(expected) : "业务结果"` 之类的明确断言。不要拿 Mockito 自身的失败输出作为断言消息。

每个测试 JVM 默认限时 60 秒，可用 `--timeout 秒数` 调整。超时返回 124，不算复现。先检查循环结束条件、父子主键和集合替身，确认真实耗时后再延长。

已有 Mockito 时可按实际读取点提供数据。

```java
DynamicObject row = mock(DynamicObject.class);
DynamicObjectType type = mock(DynamicObjectType.class);
when(row.getDynamicObjectType()).thenReturn(type);
when(type.getName()).thenReturn(entity);
```

对查询服务提供受控返回，捕获真实业务方法传入的过滤条件。用 `getProperty()`、`getCP()`、`getValue()` 及嵌套条件核对，不格式化过滤器。对输出或副作用断言，至少让故障输入能使断言失败。若被测目标就是平台初始化或序列化，须在获准的真实运行环境验收。

### 查询与数据集

静态服务用项目支持的 MockMaker，在 try-with-resources 内注册和释放 `MockedStatic`，参数匹配到实际重载。按真实读取方式给 Row 赋值，单次消费用 `when(dataSet.iterator()).thenReturn(rows.iterator())`，不要让 `hasNext()` 始终为真。分别验证空集、多行、读取中断、关闭责任和失败后的结果。替身只能证明调用与消费逻辑，真实 SQL、权限和 Algo 运算另验。
