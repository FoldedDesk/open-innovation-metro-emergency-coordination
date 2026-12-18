# 城市轨交应急处置协同 · 前端

使用 [Vue 官方脚手架 create-vue](https://vuejs.org/guide/quick-start.html) 的 TypeScript 精简模板。当前页面只显示项目标题，无需启动后端或配置模型即可预览。

前端由[张东泽](../docs/members/张东泽.md)统筹，单独使用 `frontend` 分支。先按[前端开发与联调](../docs/frontend.md)切换分支，改动与调度器分开提 PR。

## 本地启动

建议使用 Node.js 24（24.12.0 及以上的 24.x）和 npm。从仓库根目录执行以下命令。

```bash
cd frontend
npm ci
npm run dev
```

浏览器打开 [http://127.0.0.1:5173](http://127.0.0.1:5173)。端口被占用时 Vite 会停止启动，方便所有成员使用同一个地址。

## 检查与构建

在 `frontend/` 内运行下列命令。

| 命令 | 用途 |
| --- | --- |
| `npm run type-check` | 用 vue-tsc 检查 TypeScript 和 Vue 组件 |
| `npm run build` | 先检查类型，再构建到 `dist/` |
| `npm run preview` | 本地预览已构建的文件，访问地址以终端显示为准 |

## 与后端联调

- [Vite 开发代理](https://vite.dev/config/server-options#server-proxy)将 `/api/` 开头的请求原样转发到 `http://127.0.0.1:8000`。后续按[接口契约](../docs/contract.md)使用相对路径，例如 `/api/v1/assessments`。后端未实现前只验证脚手架。
- 后端就绪前可用[正常](../docs/examples/normal.response.json)、[缺失](../docs/examples/incomplete.response.json)和[冲突](../docs/examples/conflict.response.json)三份响应做静态展示测试。页面应标注“本地样例”。后续按[联调清单](../docs/testing.md)另外验证后端回放和真实模型模式。
- `src/main.ts` 是入口，`src/App.vue` 是根组件，`@/` 指向 `src/`。接口和展示边界见[平台设计](../docs/platform.md)。
- 新增依赖时一起提交 `package.json` 和 `package-lock.json`。不要提交 `node_modules/`、`dist/` 或本地环境文件。模型密钥只保存在服务端。
