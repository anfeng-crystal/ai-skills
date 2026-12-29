# 单文件 Java 骨架

已有 SDK 和项目时，从项目实际依赖核对包名、父类和需要重写的事件。只有需要新类时才写文件，不借此生成整工程或调整环境。

使用用户已获授权的 KDDT 单文件模板，或工程自己维护的同格式模板；安装包不包含厂商模板。支持 `${PACKAGE_NAME}`、`${CLASS_NAME}`、`${PARENT_FULL_NAME}`、`${PARENT_SIMPLE_NAME}`、`${DESC}`。继承模板要求显式传目标工程确认过的父类。模板来自已审核输入，不自行下载，不将未经审核的生成文件编译或部署。

```sh
python3 scripts/scaffold_java.py --template "<本地模板>" --source-root "<已有 Java 源码目录>" --package "<项目包名>" --class-name "<类名>"
```

只新建一个 `.java` 文件，不覆盖。生成代码通过项目前置 lint 和编译才算代码通过，不提交通用模板所含的内部标识或环境参数。
