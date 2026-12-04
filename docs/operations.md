# 本地运维与隔离恢复

## 备份与验证

在具有 PostgreSQL 16 客户端工具的环境执行。源库使用独立的应用数据库，连接从 `DL_DATABASE_URL` 读取。归档及清单含应用状态与可能仍在保留期内的会话信息，存入受访问控制的目录。通过部署配置管理密码与 API 密钥。

```sh
digital-life-maintenance backup backups/digital-life.dump
digital-life-maintenance inspect backups/digital-life.dump
```

备份在同一 PostgreSQL 快照下导出数据并统计表行数。它生成自定义格式的归档和同名 `.json` 清单，包含 SHA-256、大小、源库名称、时间和迁移版本。检查命令验证校验值并读取归档目录。保存时需要保留两个文件。[PostgreSQL 导出文档](https://www.postgresql.org/docs/16/app-pgdump.html)

## 隔离恢复演练

用新的 PostgreSQL 16 数据库从归档验证恢复。目标库以 `dl_restore_` 开头，初始为空。通过独立环境配置 `DL_RESTORE_DATABASE_URL`，并在命令中确认目标库的完整名称。演练期间保持真实渠道、模型和接入服务与该库隔离。

```sh
digital-life-maintenance restore backups/digital-life.dump --target-name dl_restore_exercise
```

命令检查迁移版本、源与目标库名称、归档校验值和目标会话。数据恢复、行数对账和恢复隔离在同一事务中提交。恢复后的角色进入手动休眠，旧运行租约与游标失效，未执行的控制请求和闹钟需要管理员重新提交。待发送和结果未确认的记录转人工核对，保留已送达和平台已接受的事实。已知渠道关闭，既有派发尝试保留用于审计。[PostgreSQL 恢复文档](https://www.postgresql.org/docs/16/app-pgrestore.html) · [PostgreSQL 单事务执行](https://www.postgresql.org/docs/16/app-psql.html)

核对 `runtime.restored` 事件、角色快照版本、未确认发件和最新的外部回执。记录归档时间、恢复用时和审阅结果。正式恢复前，在独立范围落实归档后发生的删除与权限变更，更换运行环境使用的游标签名密钥。生产切换还需要单独核实真实平台的送达记录和外部权限。

展示插件的连接设置随库备份。隔离恢复会关闭已配置的展示连接并提升连接版本，旧游标同时失效。核对角色状态后可用管理员接口按需重新打开。旧迁移版本的备份先用相应版本的运维工具恢复到隔离库，再运行当前版本的数据库迁移。 [展示插件接口](presentation-plugins.md)

## 排查入口

| 现象 | 先检查 |
| --- | --- |
| 接入在线、角色停住 | 检查角色状态、休眠原因及运行器是否持有有效租约。 |
| 闹钟未唤醒 | 查询对应闹钟状态、实际处理时间和可配置宽限期。 |
| 接入没有发送消息 | 查授权范围、渠道开关、发件状态和真实回执。 |
| 数据迁移异常 | 停止应用写入，在独立新库检验备份与迁移结果。 |
| 计费与延迟异常 | 查看当日使用量、未回报调用和当前模式。 |
