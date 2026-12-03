# 博客草稿与发布接入

## 生成 Valaxy 草稿

在你指定的暂存目录写入草稿。文章包含标题、带时区的日期、标签和分类，写出的文件带 `draft: true`。暂存目录建议与博客线上构建目录分开。Valaxy 默认将 `pages/posts/` 下的 Markdown 视为文章，可在站点配置中覆盖草稿编译规则。 [Valaxy 目录](https://valaxy.site/guide/getting-started) · [Valaxy 草稿规则](https://valaxy.site/guide/post)

```bash
mkdir -p blog-staging
uv run --locked python -m digital_life.adapters.blog \
  --slug late-night-notes --title '深夜笔记' --body-file notes.md \
  --date '2026-12-04T05:00:00+08:00' --tag 日常 --stage blog-staging
```

省略 `--stage` 可预览 Markdown 和修订指纹。对同一目录、文件名和修订重复暂存会复用文件。目录里已有不同内容时返回冲突。

## 发布流程

实验包的 `extension/digital-life/blog-tools.mjs` 描述了 `create → save → publish` 和修订校验。随包的 `extension/blog/client.mjs` 是禁用占位，无法从它确认远程地址、鉴权和构建回执格式。

makotsu.xyz 的接入方式是写入部署方指定的 Valaxy 文章目录。先用预览命令检查 Markdown，记下输出的 `revision`，将同一份标题、正文、日期、标签和分类传到下面的命令。发布源码时移除 `draft: true`，其余内容以这份修订为准。

```bash
uv run --locked python -m digital_life.adapters.blog \
  --slug late-night-notes --title '深夜笔记' --body-file notes.md \
  --date '2026-12-04T05:00:00+08:00' --tag 日常 \
  --site makotsu.xyz --site-root /path/to/valaxy --articles pages/posts \
  --journal /path/to/bot-state/blog.sqlite --publish-approved-revision REVIEWED_SHA256
```

`--site-root` 指向已有的 Valaxy 根目录，`--articles` 是其中实际的文章子目录，默认 `pages/posts`。SQLite 日志放在站点目录之外。现有同名文章的内容不同时，本次操作失败，原文件保留。同一版本重复调用复用先前的结果。站点启用了自动构建时，稿件进入文章目录后即可被其发布流程拾取，因此应先完成审核。

`source_ready` 表示文章源码已写入。现有 Valaxy 部署流程负责构建和上线。若写入后回执丢失，把上面的 `--publish-approved-revision REVIEWED_SHA256` 换成 `--reconcile`，用原稿检查目标文件和原日志。CLI 可以确认源码状态。接入方可为 `ValaxyDirectoryBackend` 提供 `deployment_receipt`，按修订查询实际部署状态。仅当回执确认同一篇修订已上线，并提供该站点的 HTTPS 文章地址，`BlogDeliveryLog` 才记录为 `published`。 [Valaxy 部署流程](https://valaxy.site/guide/deploy) · [Yun 主题](https://valaxy.site/themes/yun)
