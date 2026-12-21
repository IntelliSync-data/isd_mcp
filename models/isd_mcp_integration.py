import hashlib
import json
import re

from odoo import models, fields, api, _
from odoo.exceptions import UserError


# Map module -> models chính cần expose
MODULE_MODEL_MAP = {
    'project': ['project.project', 'project.task'],
    'hr': ['hr.employee', 'hr.department', 'hr.leave'],
    'sale': ['sale.order', 'sale.order.line'],
    'purchase': ['purchase.order', 'purchase.order.line'],
    'account': ['account.move', 'account.move.line'],
    'crm': ['crm.lead'],
    'helpdesk': ['helpdesk.ticket'],
    'hr_timesheet': ['account.analytic.line'],
}

# Input schema mặc định theo action
DEFAULT_SCHEMAS = {
    'describe': json.dumps({
        "type": "object",
        "properties": {}
    }, indent=2),
    'execute_method': json.dumps({
        "type": "object",
        "properties": {
            "method": {"type": "string", "description": "Method name to call (e.g. message_post, action_confirm)"},
            "id": {"type": "integer", "description": "Record ID to call method on (optional for class methods)"},
            "kwargs": {"type": "object", "description": "Keyword arguments to pass to the method", "properties": {}}
        },
        "required": ["method"]
    }, indent=2),
    'search': json.dumps({
        "type": "object",
        "properties": {
            "domain": {"type": "array", "description": "Odoo domain filter, e.g. [['field', '=', value]]", "default": []},
            "limit": {"type": "integer", "description": "Max records to return", "default": 20},
            "offset": {"type": "integer", "description": "Offset for pagination", "default": 0},
            "fields": {"type": "array", "items": {"type": "string"}, "description": "Field names to return per record (besides id). Call describe first to see available fields. Defaults to just name."},
        }
    }, indent=2),
    'read': json.dumps({
        "type": "object",
        "properties": {
            "id": {"type": "integer", "description": "Record ID"},
        },
        "required": ["id"]
    }, indent=2),
    'create': json.dumps({
        "type": "object",
        "properties": {
            "values": {"type": "object", "description": "Field values to set on the new record"},
        },
        "required": ["values"]
    }, indent=2),
    'write': json.dumps({
        "type": "object",
        "properties": {
            "id": {"type": "integer", "description": "Record ID"},
            "values": {"type": "object", "description": "Field values to update"},
        },
        "required": ["id", "values"]
    }, indent=2),
    'unlink': json.dumps({
        "type": "object",
        "properties": {
            "id": {"type": "integer", "description": "Record ID to delete"},
        },
        "required": ["id"]
    }, indent=2),
}

ACTION_LABELS = {
    'describe': 'Describe fields of',
    'execute_method': 'Execute method on',
    'search': 'List',
    'read': 'Read',
    'create': 'Create',
    'write': 'Update',
    'unlink': 'Delete',
}

# What Generate Tools makes. execute_method is left out: it calls any public method, so it is
# only ever added by hand, for one model at a time.
MAIN_ACTIONS = ['describe', 'search', 'read', 'create', 'write', 'unlink']
LOOKUP_ACTIONS = ['describe', 'search', 'read']

# MCP clients accept tool names of at most 64 letters, digits, _ or -
TOOL_NAME_MAX = 64


def _tool_name(prefix, model_name, action):
    name = re.sub(r'[^a-zA-Z0-9_-]+', '_', '%s_%s_%s' % (prefix, model_name, action))
    if len(name) > TOOL_NAME_MAX:
        digest = hashlib.sha1(name.encode()).hexdigest()[:8]
        name = '%s_%s' % (name[:TOOL_NAME_MAX - 9], digest)
    return name


# Field types worth exposing to AI
USEFUL_FIELD_TYPES = {
    'char', 'text', 'integer', 'float', 'boolean', 'date', 'datetime',
    'selection', 'many2one', 'one2many', 'many2many',
}

# Fields to skip (internal Odoo plumbing)
SKIP_FIELDS = {
    'id', '__last_update', 'display_name', 'write_uid', 'write_date',
    'create_uid', 'create_date',
}


def _build_field_description(model_obj):
    """Build a human-readable description of a model's fields for AI context."""
    try:
        fields_meta = model_obj.fields_get(attributes=['string', 'type', 'selection', 'relation', 'required', 'readonly'])
    except Exception:
        return ''

    lines = []
    for fname, fmeta in fields_meta.items():
        if fname in SKIP_FIELDS:
            continue
        ftype = fmeta.get('type', '')
        if ftype not in USEFUL_FIELD_TYPES:
            continue

        label = fmeta.get('string', fname)
        required = ' [required]' if fmeta.get('required') else ''
        readonly = ' [readonly]' if fmeta.get('readonly') else ''

        if ftype == 'selection':
            options = ', '.join(f"{k}={v}" for k, v in (fmeta.get('selection') or []))
            lines.append(f"  - {fname} ({label}): selection [{options}]{required}{readonly}")
        elif ftype in ('many2one', 'one2many', 'many2many'):
            relation = fmeta.get('relation', '')
            lines.append(f"  - {fname} ({label}): {ftype} → {relation}{required}{readonly}")
        else:
            lines.append(f"  - {fname} ({label}): {ftype}{required}{readonly}")

    return '\n'.join(lines)


class IsdMcpIntegration(models.Model):
    _name = 'isd.mcp.integration'
    _description = 'MCP Integration'

    name = fields.Char(string='Name', required=True)
    odoo_module = fields.Many2one(
        'ir.module.module',
        string='Odoo Module',
        ondelete='set null',
        domain=[('state', '=', 'installed')],
        help='Chọn module Odoo đã được cài đặt'
    )
    odoo_module_name = fields.Char(related='odoo_module.name', string='Module Name', store=True)
    description = fields.Text(string='Description')
    is_enabled = fields.Boolean(string='Enabled', default=True)
    tool_ids = fields.One2many('isd.mcp.tool', 'integration_id', string='Tools')
    tool_count = fields.Integer(string='Tools', compute='_compute_tool_count')
    enabled_tool_count = fields.Integer(string='Enabled Tools', compute='_compute_tool_count')

    @api.depends('tool_ids', 'tool_ids.is_enabled')
    def _compute_tool_count(self):
        for record in self:
            record.tool_count = len(record.tool_ids)
            record.enabled_tool_count = len(record.tool_ids.filtered('is_enabled'))

    def action_enable_all_tools(self):
        self.tool_ids.write({'is_enabled': True})

    @api.model
    def action_sync_custom_modules(self):
        """Tạo Integration (ở trạng thái tắt) cho mọi module tự phát triển
        (category bắt đầu bằng "ISD") đã cài nhưng chưa có trong MCP, để
        không phải thêm tay mỗi khi có module mới."""
        # isd_mcp itself is excluded: enabling it would expose isd.mcp.config,
        # i.e. let a tool read/rotate the Bearer tokens that guard this very API.
        existing_modules = set(self.search([]).mapped('odoo_module_name')) | {'isd_mcp'}
        new_modules = self.env['ir.module.module'].sudo().search([
            ('state', '=', 'installed'),
            ('category_id.name', 'like', 'ISD %'),
        ]).filtered(lambda m: m.name not in existing_modules)

        created = self.browse()
        for module in new_modules:
            integration = self.create({
                'name': module.shortdesc or module.name,
                'odoo_module': module.id,
                'is_enabled': False,
            })
            integration.action_generate_tools()
            created += integration

        if not created:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Không có gì mới'),
                    'message': _('Mọi module ISD đã cài đều đã có trong MCP rồi.'),
                    'type': 'info',
                },
            }

        return {
            'type': 'ir.actions.act_window',
            'name': _('Integration mới tạo (đang tắt, bật thủ công khi cần)'),
            'res_model': 'isd.mcp.integration',
            'view_mode': 'list,form',
            'domain': [('id', 'in', created.ids)],
            'target': 'current',
        }

    def action_generate_tools(self):
        self.ensure_one()
        module_name = self.odoo_module_name

        # Tìm tất cả models thuộc module này trong Odoo registry
        all_models = []

        # Ưu tiên dùng MODULE_MODEL_MAP nếu là module chuẩn
        if module_name in MODULE_MODEL_MAP:
            all_models = MODULE_MODEL_MAP[module_name]
        else:
            # Auto-scan từ Odoo registry
            for model_name, model_obj in self.env.registry.models.items():
                if getattr(model_obj, '_module', None) == module_name:
                    # Bỏ qua transient models và abstract models
                    if not getattr(model_obj, '_transient', False) and not getattr(model_obj, '_abstract', False):
                        all_models.append(model_name)

        if not all_models:
            raise UserError(_('Không tìm thấy model nào thuộc module "%s". Kiểm tra lại tên module.') % module_name)

        # Auto-discover related models (Many2one/Many2many relations) from main models
        # These get search+read only tools so AI can lookup IDs
        related_models = set()
        registry = self.env.registry.models
        for model_name in all_models:
            try:
                fields_meta = self.env[model_name].fields_get(attributes=['type', 'relation'])
                for fname, fmeta in fields_meta.items():
                    if fmeta.get('type') in ('many2one', 'many2many'):
                        relation = fmeta.get('relation', '')
                        if (relation
                                and relation not in all_models
                                and relation in registry
                                and not getattr(registry[relation], '_transient', False)
                                and not getattr(registry[relation], '_abstract', False)):
                            related_models.add(relation)
            except Exception:
                pass

        # New tools start on. Tools are made again, but the ones someone switched off stay off
        was_disabled = set(self.tool_ids.filtered(lambda t: not t.is_enabled).mapped('name'))
        self.tool_ids.unlink()

        tools_to_create = []
        actions_order = MAIN_ACTIONS
        # The module in front of every name: two integrations often share models such as res.users
        name_prefix = module_name

        all_entries = (
            [(model_name, True) for model_name in all_models] +
            [(model_name, False) for model_name in sorted(related_models)]
        )

        for model_idx, (model_name, is_main) in enumerate(all_entries):

            try:
                model_obj = self.env[model_name]
                field_desc = _build_field_description(model_obj)
                model_display = model_obj._description or model_name
            except Exception:
                field_desc = ''
                model_display = model_name

            # Related models are there so the AI can find ids: they are never changed through them
            actions = MAIN_ACTIONS if is_main else LOOKUP_ACTIONS
            for action in actions:
                tool_name = _tool_name(name_prefix, model_name, action)
                action_label = ACTION_LABELS[action]

                if not is_main:
                    prefix = "[Lookup] "
                else:
                    prefix = ""

                if action == 'describe':
                    description = (
                        f"{prefix}Get all field definitions of {model_name} ({model_display}). "
                        f"Call this before create/write to know which fields and values are valid.\n"
                        f"Known fields:\n{field_desc}" if field_desc else
                        f"{prefix}Get all field definitions of {model_name} ({model_display})."
                    )
                else:
                    description = (
                        f"{prefix}{action_label} records of {model_name} ({model_display})."
                        + (f"\nKey fields:\n{field_desc}" if field_desc else '')
                    )

                tools_to_create.append({
                    'name': tool_name,
                    'description': description,
                    'integration_id': self.id,
                    'action': action,
                    'model': model_name,
                    'input_schema': DEFAULT_SCHEMAS.get(action, DEFAULT_SCHEMAS['read']),
                    'is_enabled': tool_name not in was_disabled,
                    'sequence': model_idx * 10 + actions_order.index(action),
                })

        self.env['isd.mcp.tool'].create(tools_to_create)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Tools Generated'),
                'message': _('Đã tạo %d tools, đang bật hết trừ những tool đã tắt từ trước. '
                             'Vào tab Tools để tắt những tool không cần.') % len(tools_to_create),
                'type': 'success',
                'sticky': False,
            }
        }
