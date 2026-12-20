{
    'name': 'ISD MCP',
    'version': '18.0.1.2.0',
    'author': 'IntelliSyncData',
    'category': 'ISD Modules',
    'summary': 'MCP Server tích hợp Odoo cho AI (Claude, Cursor, Windsurf)',
    'depends': ['base', 'web'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/isd_mcp_config_views.xml',
        'views/isd_mcp_integration_views.xml',
        'views/isd_mcp_log_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
