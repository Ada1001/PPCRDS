# 离群值散点图分布调整：整体结构

## 任务目标

仅调整前端“离群值”散点图的模拟坐标分布：59 个蓝色主分布点覆盖 `5–100`，最后 1 个黄色离群点位于 `-10–-6`；固定散点图坐标轴为 `-20–110`。保持真实 WebSocket/LSL 数据链路、其他图表、摄像头和页面布局不变。

## 模块划分

- `src/App.vue`
  - 新增单一职责的 `generateSpreadOutlierCoordinates()`。
  - 使用 `5 × 5` 分层随机、抖动、打乱和截取生成 59 个主分布点。
  - 在数组末尾追加 1 个轻微抖动的黄色离群点。
  - `pushSimulatedOutliers()` 与 `generateFakeDate()` 复用同一生成函数。
  - 保留 `emotionSimulationMode === false` 时的真实坐标保护逻辑。
- `src/components/DataHR.vue`
  - 仅固定 x/y 轴范围与必要刻度显示。
  - 保持组件结构、标题、颜色、点大小及无网格线视觉不变。

## 实施顺序

1. 确认现有 `corrdinates` 赋值路径、模拟刷新逻辑及 ECharts 配置。
2. 实现并复用分散坐标生成函数，确保输出长度、顺序与数值合法。
3. 补充散点图固定坐标轴范围。
4. 检查差异，运行项目现有 TypeScript/Vue 检查与构建。

## 接口与数据边界

- 输入：无，仅使用 `Math.random()`；可选读取现有 `emotionClock`，但不改变其职责。
- 输出：`Array<[number, number]>`，长度严格为 60。
- 索引 `0–58`：有限二维数值，且 `5 ≤ x,y ≤ 100`。
- 索引 `59`：唯一离群点，且 `-10 ≤ x,y ≤ -6`。
- 字段名继续使用现有拼写 `corrdinates`，不调整后端协议。
- 模拟数据只在现有模拟模式路径内写入；关闭模拟模式后不得覆盖 WebSocket 真实坐标。

## 验收标准

- 连续 30 次生成均为 60 个合法二维有限数值，前 59 个为主分布、最后 1 个为离群点。
- 每次生成时，x/y 在 `[5,36.7)`、`[36.7,68.3)`、`[68.3,100]` 三段各至少有 10 个蓝点。
- 蓝点不形成肉眼明显规则网格，且不会集中于单个 `10 × 10` 区域。
- 黄色点始终只有 1 个，位于主分布之外，并仅在 `(-8,-8)` 周围轻微抖动。
- random 与情绪模拟路径复用同一坐标生成逻辑。
- 坐标轴固定为 x/y `[-20,110]`，显示刻度、无网格线。
- `emotionSimulationMode === false` 时真实数据链路保持有效。
- 不新增依赖；现有 TypeScript/Vue 检查与构建通过，无新增控制台错误。

## 变更边界

不修改 LSL、Flask、Socket.IO 协议，不重命名字段，不修改其他图表、页面布局或视觉，不将模拟值表述为真实测量值。

## 本地运行环境修复

- 现象：Vite、Electron main/preload 编译完成后，`node_modules/electron/index.js` 报告 Electron 未正确安装。
- 边界：仅修复 `node_modules/electron` 包及其缺失的 Electron 可执行文件，不修改业务源码、环境变量或项目协议。
- 顺序：确认 Electron 版本与缺失文件 → 用户手动重新安装对应依赖 → 验证 Electron 路径 → 重新运行开发服务。
- 验收：`node_modules/electron/path.txt` 指向的可执行文件存在，`node -e "console.log(require('electron'))"` 能输出有效路径，`npm run dev` 能启动 Electron 窗口。

### Python 接收后端

- 现象：Electron 成功启动后，`data/flask_server.py` 因当前 Python 环境缺少 `flask_socketio` 而退出。
- 边界：根据项目已有依赖声明补齐当前目标 Python/Conda 环境，不修改 Flask、Socket.IO 或 LSL 业务代码。
- 顺序：检查依赖声明及当前解释器 → 用户手动安装缺失包 → 验证模块导入 → 重新运行开发服务。
- 验收：目标解释器能导入 `flask_socketio`，后端不再以 `ModuleNotFoundError` 退出。

## 无服务器离群值预览

- 目标：在没有原始服务器、LSL 数据流和摄像头输入时，单独检查前端离群值散点图。
- 数据边界：继续使用现有 `emotionSimulationMode` 和 `generateSpreadOutlierCoordinates()`，不伪造或修改 WebSocket/LSL 协议。
- 实施顺序：确认现有开发启动链路 → 选择无需后端的浏览器预览入口 → 验证散点图持续刷新及模拟状态提示。
- 验收：浏览器能够打开前端页面；离群值图显示 59 个蓝点和 1 个黄色点；后端连接失败不影响该图预览。
