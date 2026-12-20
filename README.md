# ISD MCP

MCP server (Model Context Protocol) chạy ngay trong Odoo 18 Community, để AI client (Claude, Cursor, Windsurf…) đọc và thao tác dữ liệu Odoo. Chỉ cần module `base` và `web`.

## Cách hoạt động

1. Chọn module Odoo cần mở cho AI ở **ISD MCP / Integrations**, bấm **Generate Tools**.
2. Odoo tạo tool cho từng model của module đó: `describe`, `search`, `read`, `create`, `write`, `unlink`. Model liên quan (ví dụ `res.users` của `project.task`) chỉ có `describe`, `search`, `read` để AI tra id.
3. Tool tạo ra **đều bật**, kể cả `create`, `write`, `unlink`. Tắt những tool không cần ở tab Tools. Tool đã tắt vẫn tắt khi Generate lại, muốn bật lại hết thì bấm **Enable All**.
4. Tạo token ở **ISD MCP / MCP Config**, dán URL vào AI client.

Tên tool có dạng `<module>_<model>_<action>`, ví dụ `project_project_task_search`, tối đa 64 ký tự và không trùng nhau.

`execute_method` (gọi một method public bất kỳ, ví dụ `message_post`) không được tạo tự động. Cần thì thêm tay cho đúng model đó.

## Cài đặt

- Cài module. Ai có quyền Settings thì có luôn quyền **MCP Admin**, chỉ nhóm này thấy menu, token, tools và log.
- **MCP Config**: chọn ngày hết hạn (tối đa 30 ngày) hoặc **Không hết hạn**, bấm **Generate Token**. Tạo token mới thì token cũ hết dùng được.
- Tắt **MCP Server** để chặn mọi kết nối ngay lập tức.

## Kết nối

| | |
|---|---|
| URL | `https://<odoo>/mcp/sse` hoặc `https://<odoo>/mcp/message` |
| Token | Header `Authorization: Bearer <token>`, hoặc `?token=<token>` trên URL |
| Giao thức | JSON-RPC 2.0: `initialize`, `tools/list`, `tools/call` |

Nên gửi token bằng header: token nằm trên URL sẽ bị ghi vào log của proxy.

`/mcp/sse` trả về sự kiện `endpoint` rồi đóng kết nối, chưa phải stream SSE giữ kết nối. Client nào đọc kết quả ngay trong response của POST thì dùng được, client SSE kiểu cũ thì chưa.

Đường dẫn trong sự kiện `endpoint` lấy từ `web.base.url`. Nếu Odoo đứng sau proxy thì bật `proxy_mode`, truyền header `Host`, và đặt `web.base.url.freeze`.

## An toàn

**Token chạy mọi thứ bằng quyền superuser**, bỏ qua phân quyền của Odoo. Ai có token là làm được mọi việc mà các tool đang bật cho phép.

- Tool mới tạo bật sẵn: tắt những tool không cần. Cẩn thận với `unlink`, `write` và `execute_method`.
- Không đưa token vào nơi người khác đọc được. Lộ thì bấm Generate Token để đổi.
- Một tool lỗi giữa chừng thì không có gì được lưu.
- Mọi lần gọi, lần bị chặn và lần sai token đều ghi ở **Audit Log**.

## Chạy test

```
odoo-bin -d <db> -i isd_mcp --test-tags=/isd_mcp --stop-after-init
```
