import secrets
from datetime import date, timedelta

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class IsdMcpConfig(models.Model):
    _name = 'isd.mcp.config'
    _description = 'MCP Config'

    is_enabled = fields.Boolean(string='Enable MCP Server', default=True)
    token = fields.Char(string='Token', readonly=True, copy=False)
    expires_date = fields.Date(string='Ngày hết hạn')
    no_expiry = fields.Boolean(string='Không hết hạn',
                               help='Token dùng mãi tới khi tạo token mới hoặc tắt MCP Server')
    created_date = fields.Date(string='Ngày tạo', readonly=True)
    sse_url = fields.Char(string='SSE URL', compute='_compute_sse_url')

    @api.depends('token')
    def _compute_sse_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        for record in self:
            if record.token:
                record.sse_url = f"{base_url}/mcp/sse?token={record.token}"
            else:
                record.sse_url = False

    @api.constrains('expires_date', 'no_expiry')
    def _check_expires_date(self):
        for record in self:
            if record.no_expiry or not record.expires_date:
                continue
            today = date.today()
            max_date = today + timedelta(days=30)
            if record.expires_date < today:
                raise ValidationError(_('Ngày hết hạn không được là ngày trong quá khứ'))
            if record.expires_date > max_date:
                raise ValidationError(_('Ngày hết hạn tối đa là 30 ngày kể từ hôm nay (%s)') % max_date.strftime('%d/%m/%Y'))

    def action_generate_token(self):
        self.ensure_one()
        if not self.no_expiry and not self.expires_date:
            raise ValidationError(_('Vui lòng chọn ngày hết hạn, hoặc chọn Không hết hạn, trước khi tạo token'))
        self.write({
            'token': secrets.token_hex(32),
            'created_date': fields.Date.today(),
        })

    @api.model
    def get_singleton(self):
        record = self.search([], limit=1)
        if not record:
            record = self.create({})
        return record
