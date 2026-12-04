# Diting Brain 8 通道脑电转发

这套转发程序接收 Diting Brain 的原始脑电，计算脑电地形图、认知疲劳度、专注度、稳定性离群点和情绪变化，再通过 LSL 送给 PPCRDS。原 GJJ 设备继续使用原来的发送程序和 375007 值数据布局。

## 启动

从 PPCRDS 根目录打开两个 PowerShell。项目已有的 Python 环境需能导入 `numpy`、`scipy`、`matplotlib` 和 `pylsl`。启动脚本会从项目目录定位自带的 Python 和依赖，也支持由 `setup_env.py` 在本机创建的 `.venv`。

如果新建的 `.venv` 缺少 Matplotlib，请用该环境的 Python 安装 `matplotlib==3.10.9`。

**实时设备。** 先在 Diting Brain 中开启采集和 TCP 转发。同机使用 `127.0.0.1`，端口与采集软件一致。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\eeg_forwarder\start.ps1" --host 127.0.0.1 --port 1895
```

**无设备联调。** 用持续变化的 8 路测试信号验证 LSL 和界面收包。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\eeg_forwarder\start.ps1" --test-signal
```

**离线回放。** 用 `--input "<含有效 EEG 的原始 TCP 录制文件>"` 以 250 Hz 回放。交付目录的两份三帧样例只够验证解码。历史 `eeg_transport.bin` 的全部 8 路均为固定值，转发器会跳过这样的窗口。验证这份文件的解码可以单独使用厂家提供的 `receive_eeg.py`。

**显示。** 要显示实时数据，确保主项目 `public/emotion-mode.txt` 的值为 `0`。在第二个窗口启动：

```powershell
.\接收数据显示端.bat --diting8
```

发送端第一包约在 3 秒后产生，之后每约 1 秒一包。正常时会打印 `[Diting Brain 8ch] LSL EEG_process_Diting8 #1 | 375130 values`，后端会记录同一设备名。实时模式下，界面使用原有的曲线和散点动画逻辑。

接收端根据启动参数选择设备，每次启动接收一套。直接双击或运行 `接收数据显示端.bat` 使用第一套 GJJ 的原接收入口，继续订阅 `EEG_process` 和 `ECG_process`。使用 `--diting8` 时，只订阅第二套脑电流，腕表需单独对接。切换设备时关闭接收显示端，再用对应命令启动。同机可以同时有两套 LSL 发送端。

## 设备输入

| 项目 | 接口 |
|---|---|
| TCP 默认地址 | `127.0.0.1:1895` |
| 帧格式 | 364 字节紧凑帧或 1324 字节零填充帧，每帧 10 点 |
| 解码输出 | `samples_uv` 为 10 行 × 8 列，微伏。帧尾辅助整数由交付库保留 |
| 默认通道顺序 | CH1 POz、CH2 T8、CH3 T7、CH4 F8、CH5 F4、CH6 F3、CH7 F7、CH8 Fz |
| 采样与连续性 | 按交付协议使用 250 Hz。TCP 重连或超过 2 秒无新帧后重新积累窗口 |

同一批电极的列顺序改变时，用 `--electrodes POz T8 T7 F8 F4 F3 F7 Fz` 按真实顺序覆盖默认值。推理前会按模型通道顺序重新排列。两种已支持的 TCP 帧都没有源时间戳，LSL 输出使用发送时的本地 LSL 时间。

## 模型替换接口

优先替换 [`EegAnalysis.estimate_metrics`](analysis.py) 方法。在 `EegAnalysis.__init__` 中一次性加载模型，通过 `estimate_metrics(self, samples, band_power)` 做逐窗口推理。保持 `calculate()` 的返回顺序，`forward.py` 就可以继续打包发送。

| 参数或返回值 | 形状和约定 |
|---|---|
| `samples` | `(750, 8)`，`float64`，行是时间，列为配置的电极顺序。值为微伏，含原始直流分量 |
| `band_power` | `(3, 8)`，依次为 θ 4–8 Hz、α 8–13 Hz、β 13–30 Hz，每段含下界。由 1 秒去均值的 Hann 窗分段频谱得到，是用于相对比较的功率量 |
| `emotion` | 5 个有限非负值，和为 1，顺序是 **平静、厌恶、恐惧、愤怒、悲伤** |
| `fatigue` | 整数 0–3，适配现有疲劳度仪表 |
| `vigilance` | 有限标量 0–1，适配现有专注度仪表 |

当前实现按 θ 相对功率分级疲劳，用 `α / (α + θ)` 作为专注指数。情绪由 [`EmotionModel.predict()`](emotion.py) 推理，启动时读取 [`emotion_model.json`](emotion_model.json) 中的输入信息、标准化参数、SVM 系数和概率校准参数。相同格式的参数文件可以直接替换，重启后生效。

如果要替换稳定性算法，修改 `stability_features(samples)`，返回 `(均值, 正标准差, 当前值)` 和 `(60, 2)` 坐标。当前实现比较短段振幅和相邻样本变化的稳健标准分，最后一个坐标是偏离最大的点，现有界面会高亮它。

地形图由 `ScalpMap.render()` 生成，输出 `(250, 500, 3)` 的 RGB8 像素矩阵。三个频段各有独立的 `RdBu_r` 色条，固定为 `−1.5` 至 `+1.5`。颜色表示对数频带功率相对该频段滚动基线的标准分。基线用首个有效窗口初始化，在每次出图后更新。这样同一频段的整体功率升降也能短时间体现在颜色上。重新连接或输入中断后重建基线。

## 8 通道情绪基线训练

[`train_emotion.py`](train_emotion.py) 从两位被试的 4 场旧 CURRY 录制中选取 8 个对应电极，以触发编号匹配 MAT 报告中的视频编号，用视频所属情绪作为标签。按旧训练脚本的实验顺序使用 `run1 → Watch`、`run2 → Rate`，并核对 CURRY 触发沿与事件表一致。Peiyu 的两组视频情绪顺序与旧脚本的试次标签逐项一致。Chenhao 的数据缺少可对应的视频标签，本次没有用于训练。

先去掉刺激边界各 2 秒，再降采样至 250 Hz，取不重叠的 3 秒窗口。每窗计算 5 个频段的相对对数 RMS，按频段优先排列成 40 个特征，训练一对其余的线性 SVM，并按视频划分校准折做 sigmoid 校准。训练和在线使用同一个 `emotion_features()`。训练阶段使用刺激类别作为标签，输出不能据此认定为被试的真实情绪。

| 按被试留出 | 验证窗口数 | 平衡准确率 | 宏平均 F1 |
|---|---:|---:|---:|
| 05_yangmi | 900 | 20.0% | 9.1% |
| peiyu | 900 | 16.0% | 13.6% |

发布参数用全部 1,800 个窗口拟合。验证结果接近五分类随机基线，尚无 Diting Brain 真机标注验证。

重新训练时，在具备 NumPy、SciPy 的 Python 环境中执行：

```powershell
python -m pip install scikit-learn==1.7.2
python .\eeg_forwarder\train_emotion.py
```

训练脚本默认读取项目中的 `GJJ/data`，可以用 `--data` 和 `--output` 指定目录和模型输出。在线推理只读取 JSON 参数，通过 NumPy 和 SciPy 计算。

## LSL 输出协议

流名 `DitingEEG8`，类型 `EEG_process_Diting8`，`source_id` 为 `ppcrds-diting-eeg8`，LSL 元数据中的 `device` 为 `diting8`。PPCRDS 对应的 Socket.IO 数据包也携带 `device: "diting8"`。每包是一个不规则采样的 `float32` 样本，索引从 0 开始。

| 索引 | 字段 |
|---|---|
| 0–4 | 情绪权重 |
| 5–375004 | 地形图 RGB，按行排列 |
| 375005 | `cognitiveLoad`，疲劳等级 |
| 375006 | `vigilance`，专注度 |
| 375007–375009 | `mean`、`variance`、`value`，第二项沿用旧字段名，数值为标准差 |
| 375010–375129 | `coordinates`，60 对 `x, y` |

前 375007 个值的布局与 GJJ EEG 包一致。后端使用流类型和 `source_id` 识别 Diting 数据，并在 Diting 接收入口校验 375130 个值、解析稳定性扩展。厂家交付目录 `脑电转发说明/` 沿用本地资料的 Git 忽略规则。通过 Git 克隆项目后，把厂家提供的目录放到本目录下，转发程序才能找到 `tcp_forward.py`，离线回放也需要对应的样例。
