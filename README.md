# 海洋环境监测数据分析系统

海洋学家、监测工程师和数据分析师共同管理海洋监测站点，记录水质与生物多样性数据，分析生态环境变化趋势后按监测周期编制评估报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 站点登记 | `station_register` | 监测站点 | 站点编号、站点名称、所属海域 |
| 水质监测 | `water_quality` | 水质数据 | 监测站点、水温读数、盐度读数 |
| 浮游生物调查 | `plankton_survey` | 浮游生物记录 | 调查站点、网具型号、采样深度 |
| 底栖生物调查 | `benthos_survey` | 底栖生物记录 | 调查站点、底质类型、采样工具 |
| 沉积物分析 | `sediment_analysis` | 沉积物样品 | 采样站点、采样深度、粒度组成 |
| 营养盐监测 | `nutrient_monitor` | 营养盐数据 | 监测站点、硝酸盐浓度、磷酸盐浓度 |
| 赤潮预警 | `red_tide_alert` | 赤潮记录 | 发生海域、优势藻种、藻密度 |
| 海气观测 | `meteorological_obs` | 气象数据 | 观测站点、风速读数、风向数据 |
| 海流测量 | `current_measure` | 海流数据 | 测量站点、流速数据、流向数据 |
| 生物多样性评估 | `biodiversity_index` | 评估记录 | 评估区域、Shannon指数、Simpson指数 |
| 污染源排查 | `pollution_source` | 排查记录 | 排查区域、污染类型、疑似来源 |
| 栖息地制图 | `habitat_map` | 栖息地图层 | 图层名称、覆盖海域、底质类型 |
| 设备部署 | `equipment_deploy` | 设备记录 | 设备编号、设备类型、部署站点 |
| 数据校准 | `data_calibration` | 校准记录 | 仪器编号、校准项目、标准值 |
| 调查航次 | `research_voyage` | 航次档案 | 航次编号、调查海域、起止日期 |
| 模型模拟 | `model_simulation` | 模拟记录 | 模拟主题、模型类型、输入参数、关联站点、验证时窗、验证受理方式 |

### 静风与失联核验（海气观测 → 模型验证）

零风速无法从数值上区分「确实静风」与「设备失联」，系统在海气观测与模型验证之间增加出处核验：

- 海气观测新增 `数据来源`（人工观测/自动观测/设备失联）、`核验状态`、`资料有效性`（有效/待补采/无效）、`核验人` 字段，并支持「静风核验」「失联登记」「离线排查」动作。
- **零风速只能归给当时有效的同站人工或自动资料**；失联时刻、待补采时刻登记零值会被拒绝，同站同一时刻不允许重复登记。
- 邻站（如 G2）同时刻的静风记录只做展示并在验证判定中显式排除，绝不并入本站（G3）模型核验。
- 没有有效资料的时刻保留为「待补采」，模型验证不会以默认零填入。

模型验证专用接口（内部登记簿 `model_verification`、`supplement_task` 不进入通用资源路由和运营概览）：

| 接口 | 作用 |
| --- | --- |
| `GET /api/verification/models/{id}/wind-judgment` | 逐分钟海风观测判定：静风零值/有效观测/设备失联/待补采、证据出处、被排除的邻站资料 |
| `POST /api/verification/models/{id}/full` | 按原申请时窗整段受理；存在缺测即验证受阻并为缺测时刻生成补采任务 |
| `POST /api/verification/models/{id}/limited` | 把有证据的连续区段抽出做限定验证，可用于航前判断（不得含缺测、不得越出原时窗） |
| `POST /api/verification/models/{id}/reopen` | 收到失联迟报后在原申请点重开验证，沿用原时窗与送验链路 |
| `GET /api/verification/models/{id}/supplement-tasks` | 补采任务清单，只覆盖缺测/失联时刻，不占用已有合格资料时刻 |
| `GET /api/verification/models/{id}/history` | 历史追溯：每次送验采用的人工/自动资料引用清单，离线排查单独分类留存 |

端到端核验脚本：`scripts/e2e_verification.py`（需先启动后端，使用 `python3 -I` 运行，共 85 项断言）。
| 评价报告 | `assessment_report` | 报告档案 | 报告标题、监测周期、评价海域 |
| 协作单位 | `cooperation_unit` | 协作档案 | 单位名称、协作内容、协作周期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
