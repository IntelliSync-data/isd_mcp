from odoo import models, fields


class IsdMcpLog(models.Model):
    _name = 'isd.mcp.log'
    _description = 'MCP Audit Log'
    _order = 'created_at desc'

    event_type = fields.Selection([
        ('tool_call', 'Tool Call'),
        ('auth_fail', 'Auth Failed'),
        ('blocked', 'Blocked'),
        ('error', 'Error'),
    ], string='Event Type', required=True)
    tool_name = fields.Char(string='Tool Name')
    ip_address = fields.Char(string='IP Address')
    arguments = fields.Text(string='Arguments')
    result = fields.Text(string='Result')
    error_message = fields.Text(string='Error')
    duration_ms = fields.Integer(string='Duration (ms)')
    created_at = fields.Datetime(string='Time', default=fields.Datetime.now, readonly=True)
