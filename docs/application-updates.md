# 应用更新

在合包启动的控制台打开「应用更新」。自动检查和自动更新首次都开启，可以分别关闭。自动检查在启动后执行一次，运行时每六小时检查一次。关闭自动检查后，「检查更新」仍可手动使用。关闭自动更新时，检查会显示可用版本，点击「准备更新」可以手动下载安装准备。 [Web 控制台](web-console.md)

| 设置 | 后台行为 |
| --- | --- |
| 两项都开 | 自动检查，下载并校验新版本，在下次正常启动时切换。 |
| 自动检查开，自动更新关 | 自动显示可用版本。用户可以手动准备。 |
| 自动检查关，自动更新开 | 停止定时检查。已准备的自动更新可在下次启动应用。 |
| 两项都关 | 可手动检查和准备。此前自动准备的更新暂停应用。 |

启动器从 [GitHub Releases](https://github.com/shiina-makotsu/digital-life/releases/latest) 查询当前普通发布版，选择当前平台和处理器架构的 ZIP，验证附件大小及 [GitHub 提供的 SHA-256](https://docs.github.com/en/rest/releases/assets#get-a-release-asset) 后才解压和安装依赖。后台准备完成后从原来的 `run.cmd` 或 `run.sh` 启动即可。连接配置、数据库、桌面开关和角色数据继续沿用。下载失败、校验失败或依赖安装中断时，可继续使用当前版本。

新版本安装在原解压目录下的 `updates/versions/`，依赖安装完成后才登记为可启动版本。新版本启动时执行数据库迁移。回退到旧版代码前需核对数据库迁移并使用相匹配的备份。 [备份与恢复](operations.md)

![本机应用更新页，自动检查和自动更新均已开启](images/application-updates.png)

## 本机接口

以下接口由合包启动器启用，需角色所有者令牌。

| 方法 | `/v1/characters/{character_id}/application-updates` |
| --- | --- |
| GET | 返回当前版本、可用版本、已准备版本、状态、检查时间和两项策略。 |
| PUT | 保存 `{"automatic_check": true, "automatic_update": true}`。 |
| POST | `{"action": "check"}` 请求一次手动检查。 `{"action": "download"}` 请求准备新版本。返回 202 表示已排队。 |

应用更新不需要模型或平台聊天凭证。更新设置保存在本机安装目录的 `updates/policy.json`。 [OpenAPI](../schemas/openapi.v1.json)

## 参考资料

1. GitHub. [REST API endpoints for releases](https://docs.github.com/en/rest/releases/releases#get-the-latest-release). GitHub Docs.
2. GitHub. [REST API endpoints for release assets](https://docs.github.com/en/rest/releases/assets#get-a-release-asset). GitHub Docs.
