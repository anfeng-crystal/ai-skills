# 金蝶回归测试

这些用例供维护 `ai-skills` 源仓库时按需选用。真实环境验收按对应业务入口执行。

在仓库根目录按组件运行 Python 用例：

```sh
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-cosmic
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-metadata-change
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-observability
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-openapi-client
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-platform
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-testing
```

苍穹 Java 检查使用 `skills/kingdee/kingdee-cosmic/requirements.txt` 中的依赖。平台用例使用 `skills/kingdee/kingdee-platform/scripts/kingdee_dev/requirements.txt` 中的依赖。KingScript 检查使用仓库 npm 依赖，也可用 `TYPESCRIPT_ROOT` 指向已有 TypeScript 安装。

```sh
node --test docs/kingdee-regression/kingdee-kingscript/check-project.test.mjs
node --test docs/kingdee-regression/kingdee-testing/pc-controls.test.mjs
```

PC 控件用例用无头 Chromium 加载本地模拟表单。已有 Chrome 时可将环境变量 `CHROME_CHANNEL` 设为 `chrome`。这些用例只核页面脚本，不连接业务环境。

[报表 JVM 用例](kingdee-report/ReportTransformsTest.java)使用项目的苍穹 7.0 SDK 与依赖类路径。编译该文件和 `skills/kingdee/kingdee-report/assets/ReportTransforms.java`，用同一类路径和项目 JVM 选项运行 `ReportTransformsTest`。测试内的日志工厂和进程退出只供独立 JVM 使用。

[菜单查询用例](archive/test_menu_lookup.py)有两项预期断言在迁移前即失败，仅留作历史资料。
