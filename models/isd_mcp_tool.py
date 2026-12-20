from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class IsdMcpTool(models.Model):
    _name = 'isd.mcp.tool'
    _description = 'MCP Tool'
    _order = 'sequence, id'

    name = fields.Char(string='Tool Name', required=True)
    description = fields.Text(string='Description')
    integration_id = fields.Many2one('isd.mcp.integration', string='Integration', ondelete='cascade')
    action = fields.Selection([
        ('describe', 'Describe Fields'),
        ('search', 'Search / List'),
        ('read', 'Read'),
        ('create', 'Create'),
        ('write', 'Update'),
        ('unlink', 'Delete'),
        ('execute_method', 'Execute Method'),
    ], string='Action', required=True)
    model = fields.Char(string='Odoo Model', required=True)
    input_schema = fields.Text(string='Input Schema (JSON)')
    output_description = fields.Text(string='Output Description')
    is_enabled = fields.Boolean(string='Enabled', default=False)
    sequence = fields.Integer(string='Sequence', default=10)

    @api.constrains('name')
    def _check_unique_name(self):
        # The AI calls a tool by its name: two with the same name and it cannot tell which one
        for tool in self:
            if self.search_count([('name', '=', tool.name), ('id', '!=', tool.id)]):
                raise ValidationError(_('Đã có tool tên "%s". Tên tool không được trùng.') % tool.name)
