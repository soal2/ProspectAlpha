# ProspectAlpha 启动与使用说明

当前文档对应的运行架构：

- 前端：Vite，默认 `http://127.0.0.1:5173`
- 后端：FastAPI，默认 `http://127.0.0.1:8000`
- 检索：PostgreSQL `rag.prospectus_chunks`，使用 pgvector + pg_jieba
- PDF 文件：本地开发默认使用本地对象目录；Docker 全栈使用 MinIO
- 文档问答：每次请求必须指定一个 `document_id`，不会跨招股书检索
- Qdrant 和旧的 run-scoped retrieval index 已删除，不需要启动

## 一、首次准备

需要提前安装：

- Docker Desktop
- Python 3.11 或更高版本
- `uv`
- Node.js 与 `pnpm`

准备后端环境变量：

```bash
cd backend
cp .env.example .env
```

至少检查并填写以下配置，不要把真实密钥提交到 Git：

```dotenv
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=...
OPENAI_MODEL=...

# embedding 可使用 DashScope；也可把下面三项配置成兼容 OpenAI embeddings 的服务
DASHSCOPE_API_KEY=...
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_MODEL=text-embedding-v4
EMBEDDING_DIMENSIONS=1024
```

安装后端和前端依赖：

```bash
cd backend
uv sync --extra pipeline --extra dev

cd ../frontend
pnpm install
pnpm run postinstall
```

`pipeline` extra 包含 MinerU 和 PostgreSQL 驱动。首次调用 MinerU 时可能下载较大的模型文件。前端上传会先持久化原始 PDF，再由独立解析进程执行 MinerU；关闭页面不会取消上传记录，解析中断后可直接点击“重新解析”。

## 二、推荐的本地开发启动方式

该方式只在 Docker 中运行 PostgreSQL，后端与前端直接在本机启动，最适合调试“上传 PDF → 检索 → 问答 → PDF 定位”。

### 1. 启动 PostgreSQL

```bash
cd backend
docker compose up -d postgres
docker compose exec postgres pg_isready -U prospect_alpha -d prospect_alpha
```

数据库连接：

```text
postgresql+psycopg://prospect_alpha:prospect_alpha@127.0.0.1:5432/prospect_alpha
```

### 2. 启动后端

打开一个新终端：

```bash
cd backend
DATABASE_URL=postgresql+psycopg://prospect_alpha:prospect_alpha@127.0.0.1:5432/prospect_alpha \
ANALYSIS_EXECUTION_MODE=inline \
DOCUMENT_PARSING_EXECUTION_MODE=subprocess \
DOCUMENT_PARSING_MAX_CONCURRENCY=1 \
MINERU_DEVICE=mps \
OBJECT_STORE_PROVIDER=local \
.venv/bin/uvicorn riskagent.api.main:app \
  --host 127.0.0.1 \
  --port 8000 \
  --env-file .env
```

健康检查：

```bash
curl http://127.0.0.1:8000/health
```

预期输出：

```json
{"status":"ok","database":"ready"}
```

Apple Silicon Mac 推荐 `MINERU_DEVICE=mps`；系统会启用
`PYTORCH_ENABLE_MPS_FALLBACK=1`，将 MPS 不支持的算子回退到 CPU。Intel Mac
或 MPS 不可用时改为 `cpu`。NVIDIA 环境使用 `cuda`（配合
`MINERU_CUDA_DEVICE`）或直接填写 `cuda:<index>`。

后端启动时会探测 embedding provider，因此有外部模型服务时启动可能需要几十秒。看到 `Application startup complete` 后再使用前端。

### 3. 启动前端

打开另一个新终端：

```bash
cd frontend
pnpm dev --host 127.0.0.1 --port 5173
```

本地使用 Vite 的同源 `/api` 代理。请将 `VITE_API_BASE_URL` 留空或取消设置。

浏览器访问：

```text
http://127.0.0.1:5173/intake
```

## 三、前端完整使用流程

1. 进入“新建 IPO 风险分析”。
2. 工作台会先列出 PostgreSQL 中已有且已建立检索块的招股书；可以直接选择，也可以点击“上传 PDF”添加新文件。
3. PDF 上传完成后接口会立即返回 `document_id`；MinerU 在后端异步解析、分块并写入 PostgreSQL，前端每 3 秒轮询状态，期间可以继续浏览页面。
4. 确认页面显示：
   - PDF 文件名、页数和文件大小；
   - “MinerU 后台解析中”或“N 个检索块已入库”，其中完成后的 N 应大于 0；
   - “当前问答文档 ID：doc_...”。
5. 检索块完成入库后，提问和“启动分析”按钮会自动启用；在“PDF 自由提问”中输入只与当前招股书相关的问题，点击“提问”。
6. 回答会流式输出；回答下方显示检索到的证据页码。
7. 点击某条 `P.N · 章节` 引用，PDF 查看器应打开对应页，并用黄色框高亮 bbox 原文。

解析状态只有一个权威来源：`GET /documents/{document_id}`。`ready` 且
`block_count > 0` 才表示可启动分析；`failed` 会同时返回
`processing_error_code`、面向用户的 `processing_error_message` 和
`processing_attempts`。失败文档无需重新上传，可点击前端“重新解析”或调用：

```text
POST /documents/{document_id}/reparse
```

一次问答只检索当前页面绑定的一个 `document_id`：

```text
POST /documents/{document_id}/ask
  -> PostgreSQL rag.prospectus_chunks
  -> WHERE document_id = 当前文档
  -> 流式回答 + page_number + bbox_regions
```

如果 PDF 已经上传过，可直接在工作台的“选择数据库中已有的招股书”下拉框选择；也可以在“新建 IPO 风险分析”的“标的选择”中输入文件名或公司关键词进行匹配，无需重复上传。

系统会同时读取两类文档：

- 当前前端通过 `/documents/upload` 上传的文档；
- 已经存在于 PostgreSQL `prospectus_documents`，且在 `rag.prospectus_chunks` 中有分块的历史招股书。

第二类文档会自动出现在前端列表中。选择它们时不会重新运行 MinerU、不会重新生成 embedding，而是直接复用 PostgreSQL 分块和原始 PDF。旧 MinerU 数据第一次参与问答时，后端会幂等地把历史 0-based 页码升级为公共 API 使用的 1-based 页码，并标记 bbox 为 `normalized_1000`；PDF 查看器会按页面宽高缩放，不会把归一化坐标误当成 PDF points。

## 四、命令行端到端验收

后端已经运行时，可以用真实 PDF 验证同一条业务链：

```bash
cd backend
API=http://127.0.0.1:8000 \
bash scripts/verify_e2e.sh /绝对路径/招股书.pdf
```

该脚本会：

1. 检查 `/health`；
2. 调用 `POST /documents/upload`；
3. 确认生成 `document_id` 和大于 0 的 `block_count`；
4. 调用 `POST /documents/{document_id}/ask`；
5. 确认回答包含同一 `document_id`、引用页码和 `bbox_regions`。

成功时输出类似：

```text
OK document=doc_xxx blocks=123 PostgreSQL RAG answer completed
```

上传结果也可以直接检查：

```bash
curl -F file=@/绝对路径/招股书.pdf \
  http://127.0.0.1:8000/documents/upload
```

启动前可检查 MinerU 安装、模型源和本地模型缓存：

```bash
curl http://127.0.0.1:8000/documents/parser-health
```

返回 `model_download_required` 表示 MinerU 已安装，但首次解析仍需下载模型。
国内网络可在 `backend/.env` 中设置 `MINERU_MODEL_SOURCE=modelscope`。MinerU
输出使用不带扩展名的稳定 `document_id`，例如
`data/processed/doc_xxx/ocr/doc_xxx_content_list.json`；调用方不得把 `.pdf`
拼入 MinerU 的逻辑文件名，否则会改变输出目录和文件前缀。

## 五、Docker 后端全栈（可选）

需要 RQ worker、Redis 和 MinIO 时使用：

```bash
cd backend
docker compose up --build -d
docker compose ps
docker compose logs -f api worker
```

Docker 后端全栈包括：

| 服务 | 用途 | 端口 |
| --- | --- | --- |
| `api` | FastAPI | `8000` |
| `worker` | RQ 分析任务执行器 | 无公开端口 |
| `postgres` | 业务数据、pgvector、pg_jieba 检索 | `5432` |
| `redis` | RQ 队列 | `6379` |
| `minio` | PDF 对象存储 | `9000`，控制台 `9001` |

Docker Compose 会读取 `backend/.env` 中的模型密钥。全栈模式下 `ANALYSIS_EXECUTION_MODE=rq`，分析任务由 worker 执行；文档上传和文档问答 API 仍由 `api` 提供。

前端不在当前 Compose 文件中，仍按“启动前端”一节运行。让 `VITE_API_BASE_URL` 保持未设置或为空，浏览器会请求同源的 `/api`，Vite 默认转发到 `http://127.0.0.1:8000`。

## 六、停止服务

本地开发模式：

- 在前端和后端终端分别按 `Ctrl-C`；
- PostgreSQL 可继续保留，或执行：

```bash
cd backend
docker compose stop postgres
```

停止 Docker 全栈但保留数据：

```bash
cd backend
docker compose down
```

仅在明确要删除 PostgreSQL 和 MinIO 数据时使用：

```bash
cd backend
docker compose down -v
```

`-v` 会删除 Docker volumes，不应作为普通停止命令使用。

## 七、常用检查与排障

### 检查 PostgreSQL 检索分块

```bash
cd backend
docker compose exec postgres psql -U prospect_alpha -d prospect_alpha \
  -c "SELECT document_id, page_idx, left(text, 80), merged_bboxes FROM rag.prospectus_chunks ORDER BY created_at DESC LIMIT 10;"
```

`merged_bboxes` 必须按页保存；同一个 bbox union 不得跨页。

历史 MinerU 文档应满足：

```text
metadata.bbox_coordinate_space = normalized_1000
metadata.page_number_base = 1
```

前端快速上传的 PyMuPDF 文档使用 `pdf_points`。两种坐标都由同一个 PDF 查看器处理。

### 前端无法连接后端

依次确认：

```bash
curl http://127.0.0.1:8000/health
```

- 本地开发优先使用同源 `/api`。如果启动脚本导出了绝对的 `VITE_API_BASE_URL`，启动 Vite 前先取消该设置或将其置空；
- 后端自动允许 `localhost`、`127.0.0.1` 和 `0.0.0.0` 的本地开发端口；远程前端域名仍必须加入 `.env` 的 `CORS_ALLOW_ORIGINS`；
- 修改 Vite 环境变量后需要重启前端。

### 上传后 block_count 为 0

- 查看 `processing_status`；`queued/processing` 表示仍在运行，`failed` 表示已结束且失败；
- 优先查看接口返回的 `processing_error_code` 和 `processing_error_message`；
- `model_download_failed` 时检查 `/documents/parser-health` 和模型源；
- `parser_output_missing` 时检查 MinerU 输出是否严格位于不带 `.pdf` 的 `document_id` 目录；
- 确认 PostgreSQL 健康且 `DATABASE_URL` 不是 SQLite；
- 修复环境后调用 `POST /documents/{document_id}/reparse`，不要重复上传同一文件。

### 问答失败或无引用

- 确认页面已经显示具体 `document_id` 和大于 0 的检索块数；
- 确认 `OPENAI_API_KEY`、模型和 base URL 有效；
- 确认 embedding key 已配置。应用检索不再降级为 hashing vectors，缺少 key 会显式启动失败；
- 检查 `rag.prospectus_chunks` 是否存在该 `document_id` 的记录。

### 分析完成但证据和报告均为 0

- 查看运行事件或 `replacement_history` 是否出现 PostgreSQL `DeadlockDetected`；
- 只读 RAG 检索不得执行 schema/trigger DDL。当前实现已在 vector、full-text、hybrid
  三个入口固定使用 `ensure=False`，旧进程必须重启后才会加载修复；
- 检查各模块的 `rule_ids`：若模块存在 triggered 规则但最终 findings 为 0，说明规则
  合并链路异常；当前实现会按 `triggered/not_triggered/insufficient_evidence` 的结论质量合并；
- 已完成的空报告不会自动重算。重启后端后应创建一次新分析；旧 run 仍保留，作为当时
  失败链路的审计记录。
- 实时证据侧栏会同时显示“候选原文（检索分）”和“正式证据（相关性）”。候选原文表示
  Agent 已召回该页但尚未通过规则门禁；它不能被报告当成已验证风险证据。

### PostgreSQL collation version warning

已有 volume 可能提示数据库与容器的 collation 版本不同。该警告通常不阻断本地检索，但生产环境应按 PostgreSQL 提示重建相关对象并执行 `ALTER DATABASE ... REFRESH COLLATION VERSION`，不要在未知影响时直接操作生产库。

## 八、提交前检查

```bash
cd backend
uv run pytest -q

cd ../frontend
pnpm run build
```

与 RAG 数据、证据定位和真实验收有关的设计记录见：

```text
backend/src/riskagent/RAGDESIGN.md
```
