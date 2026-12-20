# ISD MCP - Requirement

## Tổng quan

Module Odoo 18 tích hợp MCP (Model Context Protocol) server, cho phép AI (Claude, Cursor, Windsurf/Antigravity) kết nối vào Odoo để đọc/thao tác dữ liệu.

---

## Transport Protocol

- **SSE** (Server-Sent Events): `GET /mcp/sse?token=xxx`
- **Message endpoint**: `POST /mcp/message?token=xxx`
- **Auth**: API token qua query param hoặc Authorization header
- **Format**: JSON-RPC 2.0

---

## Menu Structure

```
ISD MCP
├── MCP Config         (sequence 10) - Singleton config page
└── Integrations       (sequence 20) - Danh sách module được expose
```

---

## 1. MCP Config (Singleton)

Trang config duy nhất, dạng settings page.

### Fields
| Field | Type | Mô tả |
|---|---|---|
| `token` | Char | API token, readonly, auto-gen |
| `expires_date` | Date | Ngày hết hạn token, tối đa 30 ngày |
| `no_expiry` | Boolean | Không hết hạn: bỏ qua `expires_date`, token dùng tới khi tạo token mới |
| `created_date` | Date | Ngày tạo token, readonly |

### Buttons
- **Generate Token**: Tạo token mới (ghi đè cái cũ), yêu cầu chọn expires_date hoặc bật no_expiry trước

### Hiển thị trên config page
- **SSE URL** (copy-paste vào AI client, tự động lấy từ `web.base.url` của Odoo):
  ```
  <web.base.url>/mcp/sse?token=<token>
  ```
  Ví dụ: `https://your-odoo-domain.com/mcp/sse?token=abc123`
- **Hướng dẫn** cấu hình cho từng AI client:
  - Claude Desktop (`claude_desktop_config.json`)
  - Cursor (`.cursor/mcp.json`)
  - Windsurf / Antigravity

---

## 2. Integrations

Mỗi record = 1 nhóm tools expose cho AI, tương ứng với 1 module Odoo.

### Model: `isd.mcp.integration`
| Field | Type | Mô tả |
|---|---|---|
| `name` | Char | Tên integration, required |
| `odoo_module` | Selection | Module Odoo: project, hr, sale, purchase, helpdesk... |
| `description` | Text | Mô tả cho AI biết integration này làm gì |
| `is_enabled` | Boolean | Bật/tắt toàn bộ integration |
| `tool_ids` | One2many | Danh sách tools thuộc integration này |
| `tool_count` | Integer | Số tools (computed) |

### Buttons
- **Generate Tools**: Auto scan tất cả models thuộc module đó (dựa vào `_module` field trong Odoo registry), tự tạo CRUD tools cho từng model tìm được. Mặc định `is_enabled = True` — user tự review và tắt những tool không cần.
- **Enable All**: Bật tất cả tools của integration đó.

---

## 3. Tools

Mỗi record = 1 tool mà AI có thể gọi qua MCP protocol.

### Model: `isd.mcp.tool`
| Field | Type | Mô tả |
|---|---|---|
| `name` | Char | Tên tool, vd: `project_task_list` |
| `description` | Text | Mô tả chi tiết cho AI đọc |
| `integration_id` | Many2one | Thuộc integration nào |
| `action` | Selection | `search`, `read`, `create`, `write`, `unlink` |
| `model` | Char | Odoo model, vd: `project.task` |
| `input_schema` | Text | JSON schema của input params |
| `output_description` | Text | Mô tả output trả về |
| `is_enabled` | Boolean | Bật/tắt riêng từng tool |
| `sequence` | Integer | Thứ tự |

### Auto-generated tools khi nhấn "Generate Tools"

Ví dụ với module **Project**:

Tên tool = `<module>_<model>_<action>`, chỉ chữ, số, `_`, `-`, tối đa 64 ký tự (quá thì cắt và thêm mã băm). Tên không được trùng.

| Tool name | Action | Model | Description |
|---|---|---|---|
| `project_project_project_search` | search | `project.project` | List projects |
| `project_project_project_read` | read | `project.project` | Đọc chi tiết 1 project theo ID |
| `project_project_project_create` | create | `project.project` | Tạo project mới |
| `project_project_project_write` | write | `project.project` | Cập nhật project |
| `project_project_project_unlink` | unlink | `project.project` | Xóa project |
| `project_res_users_search` | search | `res.users` | [Lookup] model liên quan: chỉ describe/search/read |

- Tạo xong tất cả đều bật, trừ tool cùng tên đã tắt từ lần tạo trước.
- `execute_method` không tạo tự động (nó gọi được mọi method public), muốn dùng thì thêm tay.

---|---|---|---|
| `project_list` | search | `project.project` | List tất cả projects |
| `project_read` | read | `project.project` | Đọc chi tiết 1 project theo ID |
| `project_create` | create | `project.project` | Tạo project mới |
| `project_update` | write | `project.project` | Cập nhật project |
| `project_delete` | unlink | `project.project` | Xóa project |
| `task_list` | search | `project.task` | List tasks, có thể filter theo project |
| `task_read` | read | `project.task` | Đọc chi tiết 1 task theo ID |
| `task_create` | create | `project.task` | Tạo task mới |
| `task_update` | write | `project.task` | Cập nhật task |
| `task_delete` | unlink | `project.task` | Xóa task |

---

## 4. MCP Protocol Implementation

### Endpoints
| Method | URL | Mô tả |
|---|---|---|
| GET | `/mcp/sse` | SSE stream, client connect vào đây |
| POST | `/mcp/message` | Client gửi JSON-RPC message |

### Supported MCP Methods
| Method | Mô tả |
|---|---|
| `initialize` | Handshake, trả về server capabilities |
| `tools/list` | Trả về danh sách tools đang enabled |
| `tools/call` | Thực thi 1 tool theo name + arguments |
| `resources/list` | (Optional) Danh sách resources |
| `resources/read` | (Optional) Đọc 1 resource |

### Tool execution flow
```
AI gọi tools/call { name: "task_list", arguments: { project_id: 5 } }
    → Controller tìm isd.mcp.tool theo name
    → Execute ORM query tương ứng (search/read/create/write/unlink)
    → Serialize kết quả thành JSON
    → Trả về MCP response format
```

---

## 5. Security

- Token bắt buộc cho mọi request
- Token có expires_date, max 30 ngày, hoặc không hết hạn (no_expiry)
- Chỉ expose tools đang `is_enabled = True` và thuộc integration `is_enabled = True`
- CORS headers cho cross-origin request
- Chỉ group **MCP Admin** (ai có quyền Settings đều có) xem/sửa được config, token, tools, log. Token chạy mọi thứ bằng sudo nên portal hay nhân viên thường không được thấy
- Mỗi lần gọi tool chạy trong savepoint: lỗi giữa chừng thì không có gì được lưu

---

## 6. Supported Modules (Integration presets)

| Module | Models chính |
|---|---|
| `project` | project.project, project.task |
| `hr` | hr.employee, hr.department, hr.leave |
| `sale` | sale.order, sale.order.line |
| `purchase` | purchase.order, purchase.order.line |
| `account` | account.move, account.move.line |
| `crm` | crm.lead |
| `helpdesk` | helpdesk.ticket |
| `timesheet` | account.analytic.line |

---

## 7. Files cần tạo

```
isd_mcp/
├── __init__.py
├── __manifest__.py
├── models/
│   ├── __init__.py
│   ├── isd_mcp_config.py       # Singleton token config
│   ├── isd_mcp_integration.py  # Integration model + generate tools logic
│   └── isd_mcp_tool.py         # Tool model
├── controllers/
│   ├── __init__.py
│   └── mcp.py                  # SSE + message endpoints
├── security/
│   └── ir.model.access.csv
└── views/
    ├── isd_mcp_config_views.xml
    ├── isd_mcp_integration_views.xml
    └── menus.xml
```
