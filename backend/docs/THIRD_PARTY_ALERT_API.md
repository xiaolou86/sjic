# 第三方告警接口

此接口供外部系统查询告警，并将告警标记为属实或误报。与管理端 JWT 接口分开，使用独立 API Key。

## Swagger 调试

后端启动后打开 `/apidocs/`，在「第三方告警接口 (Third-party Alerts)」分组查看查询和确认接口。点击 Authorize，选择 `ThirdPartyApiKey` 并填入系统设置中创建的 Key；Swagger UI 会通过 `X-API-Key` 请求头发送。

## 管理 API Key

登录管理平台后，打开「系统设置」中的「第三方告警 API Key」：

- 创建：填写名称后创建，平台生成随机密钥。
- 查看/复制：已创建密钥会在页面明文显示，可随时复制。
- 删除：撤销后该密钥立即不能再调用接口。

仅管理员角色（管理员、服务商）可查看、新增和撤销密钥。每个平台最多保存 100 个密钥。密钥明文保存在平台 settings 数据库中，只有专用管理接口返回；普通系统设置接口不会返回该字段。请妥善限制管理账号和数据库访问，并通过 HTTPS 调用。

平台数据库中的密钥无需重启即可生效。告警集成接口只接受此页面创建并保存在数据库中的密钥；未创建密钥时接口不可用。不要将密钥提交到代码仓库。

管理 API（均需管理员 JWT）：

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/api/admin/integration-api-keys` | 查看当前平台密钥 |
| `POST` | `/api/admin/integration-api-keys` | 创建密钥，JSON body 为 `{"name":"第三方系统名称"}` |
| `DELETE` | `/api/admin/integration-api-keys/{id}` | 立即撤销指定密钥 |

没有任何有效密钥时，两个集成接口返回 `503`，不会允许匿名访问。请求使用 `X-API-Key` 请求头；缺失或不匹配返回 `401`。

## 查询告警

`GET /api/integration/alerts`

请求头：

```http
X-API-Key: <your-api-key>
```

支持以下查询参数：

| 参数 | 默认值 | 说明 |
|---|---:|---|
| `page` | `1` | 页码，从 1 开始 |
| `per_page` | `20` | 每页条数，范围 1–100 |
| `keyword` | | 按摄像头名称、告警类型、说明或确认备注模糊查询；`q` 也可用 |
| `start` | | 起始时间；支持 ISO 8601、`YYYY-MM-DD HH:mm:ss`、`YYYY-MM-DD HH:mm` 或日期 |
| `end` | | 截止时间，格式同 `start` |
| `review_status` | | `pending`、`confirmed`、`false_positive` 或 `all`；`status` 也可用 |

成功响应：

```json
{
  "items": [
    {
      "id": 123,
      "camera_id": 1,
      "camera_name": "入口摄像头",
      "alert_type": "phone",
      "confidence": 0.93,
      "message": "检测到手机",
      "timestamp": "2026-11-17T10:30:00",
      "review_status": "pending",
      "reviewed_by": null,
      "reviewed_at": null,
      "review_note": null
    }
  ],
  "total": 1,
  "pages": 1,
  "current_page": 1
}
```

`items` 中还包含 `task_id`、`algorithm_id`、`image_url` 和 `alert_type_label` 等字段。图片 URL 的访问仍受部署环境现有的图片访问规则限制。

## 确认告警

`PATCH /api/integration/alerts/{alert_id}/review`

也支持 `POST`。请求体 `review_status`（或 `status`）只接受 `confirmed`（属实）和 `false_positive`（误报）。`review_note` 可选，支持字符串或 `null`；省略时保留原备注，传空字符串或 `null` 时清除备注。

```http
PATCH /api/integration/alerts/123/review
X-API-Key: <your-api-key>
Content-Type: application/json
```

```json
{
  "review_status": "confirmed",
  "review_note": "已由现场人员核实"
}
```

成功时返回更新后的告警对象。不存在的告警返回 `404`，缺少/无效的处理状态或备注返回 `400`。确认记录的 `reviewed_by` 为 `third_party`，并记录确认时间。

## 调用示例

```bash
curl -H "X-API-Key: <your-api-key>" \
  "https://<platform-host>/api/integration/alerts?review_status=pending&page=1&per_page=20"
```
