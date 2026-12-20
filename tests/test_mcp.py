import json

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestMcp(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.env['isd.mcp.config'].get_singleton()
        cls.config.write({'no_expiry': True, 'is_enabled': True})
        cls.config.action_generate_token()
        Module = cls.env['ir.module.module']
        cls.base = cls.env['isd.mcp.integration'].create({
            'name': 'Base', 'odoo_module': Module.search([('name', '=', 'base')]).id})
        cls.mcp = cls.env['isd.mcp.integration'].create({
            'name': 'MCP', 'odoo_module': Module.search([('name', '=', 'isd_mcp')]).id})

    def test_only_admins_see_the_token(self):
        for user in (new_test_user(self.env, 'mcp_portal', 'base.group_portal'),
                     new_test_user(self.env, 'mcp_employee', 'base.group_user')):
            with self.assertRaises(AccessError, msg=user.login):
                self.env['isd.mcp.config'].with_user(user).search_read([], ['token'])
            with self.assertRaises(AccessError, msg=user.login):
                self.env['isd.mcp.tool'].with_user(user).search([])
        admin = new_test_user(self.env, 'mcp_admin', 'base.group_system')
        self.assertTrue(self.env['isd.mcp.config'].with_user(admin).search_read([], ['token'])[0]['token'])

    def test_generated_tools(self):
        self.base.action_generate_tools()
        self.mcp.action_generate_tools()
        tools = self.base.tool_ids | self.mcp.tool_ids
        self.assertTrue(tools)
        self.assertEqual(tools.filtered('is_enabled'), tools, 'everything is on until someone switches it off')
        self.assertNotIn('execute_method', tools.mapped('action'))
        names = tools.mapped('name')
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(len(name) <= 64 for name in names))
        # ir.module.module is a lookup for isd_mcp: never changed through it
        lookup = self.mcp.tool_ids.filtered(lambda t: t.model == 'ir.module.module')
        self.assertEqual(set(lookup.mapped('action')), {'describe', 'search', 'read'})

    def test_regenerate_keeps_what_was_off(self):
        self.mcp.action_generate_tools()
        search = self.mcp.tool_ids.filtered(lambda t: t.model == 'isd.mcp.log' and t.action == 'search')
        search.is_enabled = False
        name = search.name
        self.mcp.action_generate_tools()
        self.assertEqual(self.mcp.tool_ids.filtered(lambda t: not t.is_enabled).mapped('name'), [name])

    def test_enable_all(self):
        self.base.action_generate_tools()
        self.mcp.action_generate_tools()
        (self.base.tool_ids | self.mcp.tool_ids).is_enabled = False
        self.mcp.action_enable_all_tools()
        self.assertEqual(self.mcp.enabled_tool_count, self.mcp.tool_count)
        self.assertFalse(self.base.enabled_tool_count, 'other integrations are left alone')

    def test_names_unique(self):
        self.mcp.action_generate_tools()
        with self.assertRaises(ValidationError):
            self.env['isd.mcp.tool'].create({
                'name': self.mcp.tool_ids[0].name, 'action': 'read', 'model': 'res.partner'})

    def _call(self, tool, arguments):
        response = self.url_open(
            '/mcp/message', headers={'Authorization': 'Bearer %s' % self.config.token,
                                     'Content-Type': 'application/json'},
            data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                             'params': {'name': tool, 'arguments': arguments}}))
        return response.json()

    def test_failed_tool_leaves_nothing(self):
        tool = self.env['isd.mcp.tool'].create({
            'name': 'test_partner_create', 'action': 'create', 'model': 'res.partner', 'is_enabled': True,
            'integration_id': self.base.id})
        answer = self._call(tool.name, {'values': {'name': 'MCP half done', 'parent_id': 987654321}})
        self.assertIn('error', answer)
        self.assertFalse(self.env['res.partner'].search([('name', '=', 'MCP half done')]))
        self.assertTrue(self.env['isd.mcp.log'].search([('event_type', '=', 'error'), ('tool_name', '=', tool.name)]),
                        'the request goes on after the failure: the log is written')
        answer = self._call(tool.name, {'values': {'name': 'MCP done'}})
        self.assertIn('result', answer)
        self.assertTrue(self.env['res.partner'].search([('name', '=', 'MCP done')]))
