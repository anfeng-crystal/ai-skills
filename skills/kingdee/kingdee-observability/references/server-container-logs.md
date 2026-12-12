# 服务器与容器日志

1. 复用项目 SSH 配置，校验主机身份并设连接超时。若连到发布机，只查目标服务所在节点及其已授权入口。
2. 按服务名定位运行容器。有实例名直接用；Docker 按名称查，Kubernetes 限已知命名空间和 Pod。
3. 先限量读，再监听。例如 `docker logs --since 2m --tail 50 CONTAINER` 或 `kubectl logs -n NS POD -c CONTAINER --since=2m --tail=50`。业务日志写文件时，在容器内读配置的文件。
4. 流接通后再复现，按时间或 Trace 关联。给监听设置截止时间，输出脱敏。失败报明卡在连接、定位还是读取，条件有变化再重试。
