import json
import logging
import time

from werkzeug.wrappers import Response as WerkzeugResponse

from markupsafe import Markup

from odoo import fields, http, models
from odoo.http import request

_logger = logging.getLogger(__name__)


def _cors_headers():
    return [
        ('Access-Control-Allow-Origin', '*'),
        ('Access-Control-Allow-Methods', 'GET, POST, OPTIONS'),
        ('Access-Control-Allow-Headers', 'Origin, Content-Type, Accept, Authorization'),
    ]


def _json(data, status=200):
    return request.make_json_response(data, status=status, headers=_cors_headers())


def _get_token():
    auth = request.httprequest.headers.get('Authorization', '')
    if auth.startswith('Bearer '):
        return auth[7:].strip()
    return request.httprequest.args.get('token', '').strip()


def _get_ip():
    return request.httprequest.remote_addr or ''


def _authenticate():
    token_str = _get_token()
    if not token_str:
        return False, None
    config = request.env['isd.mcp.config'].sudo().search([
        ('token', '=', token_str),
        '|', ('no_expiry', '=', True), ('expires_date', '>=', fields.Date.today()),
    ], limit=1)
    if not config:
        return False, None
    return True, config


def _write_log(event_type, tool_name=None, arguments=None, result=None, error_message=None, duration_ms=0):
    try:
        vals = {
            'event_type': event_type,
            'tool_name': tool_name,
            'ip_address': _get_ip(),
            'duration_ms': duration_ms,
        }
        if arguments is not None:
            vals['arguments'] = json.dumps(arguments, ensure_ascii=False, default=str)
        if result is not None:
            vals['result'] = json.dumps(result, ensure_ascii=False, default=str)
        if error_message:
            vals['error_message'] = str(error_message)
        request.env['isd.mcp.log'].sudo().create(vals)
    except Exception:
        _logger.exception("Failed to write MCP audit log")


def _get_enabled_tools():
    return request.env['isd.mcp.tool'].sudo().search([
        ('is_enabled', '=', True),
        ('integration_id.is_enabled', '=', True),
    ])


def _tool_to_mcp(tool):
    try:
        input_schema = json.loads(tool.input_schema or '{}')
    except Exception:
        input_schema = {"type": "object", "properties": {}}
    return {
        "name": tool.name,
        "description": tool.description or '',
        "inputSchema": input_schema,
    }


USEFUL_FIELD_TYPES = {
    'char', 'text', 'integer', 'float', 'boolean', 'date', 'datetime',
    'selection', 'many2one', 'one2many', 'many2many',
}
SKIP_FIELDS = {
    'id', '__last_update', 'display_name', 'write_uid', 'write_date',
    'create_uid', 'create_date',
}


def _execute_tool(tool, arguments):
    model_obj = request.env[tool.model].sudo()

    if tool.action == 'describe':
        fields_meta = model_obj.fields_get(attributes=['string', 'type', 'selection', 'relation', 'required', 'readonly'])
        result = {}
        for fname, fmeta in fields_meta.items():
            if fname in SKIP_FIELDS:
                continue
            if fmeta.get('type') not in USEFUL_FIELD_TYPES:
                continue
            entry = {
                'label': fmeta.get('string', fname),
                'type': fmeta.get('type'),
            }
            if fmeta.get('required'):
                entry['required'] = True
            if fmeta.get('readonly'):
                entry['readonly'] = True
            if fmeta.get('selection'):
                entry['options'] = {k: v for k, v in fmeta['selection']}
            if fmeta.get('relation'):
                entry['relation'] = fmeta['relation']
            result[fname] = entry
        return result

    elif tool.action == 'search':
        domain = arguments.get('domain', [])
        limit = int(arguments.get('limit', 20))
        offset = int(arguments.get('offset', 0))
        fields_list = arguments.get('fields')
        records = model_obj.search(domain, limit=limit, offset=offset)
        if fields_list:
            return records.read(fields_list)
        return [{'id': r.id, 'name': r.display_name} for r in records]

    elif tool.action == 'read':
        record_id = arguments.get('id')
        record = model_obj.browse(int(record_id))
        if not record.exists():
            return {'error': f'Record {record_id} not found'}
        fields_list = list(record._fields.keys())[:20]  # Giới hạn fields trả về
        return record.read(fields_list)[0]

    elif tool.action == 'create':
        values = arguments.get('values', {})
        record = model_obj.create(values)
        return {'id': record.id, 'name': record.display_name}

    elif tool.action == 'write':
        record_id = arguments.get('id')
        values = arguments.get('values', {})
        record = model_obj.browse(int(record_id))
        if not record.exists():
            return {'error': f'Record {record_id} not found'}
        record.write(values)
        return {'success': True, 'id': record.id}

    elif tool.action == 'unlink':
        record_id = arguments.get('id')
        record = model_obj.browse(int(record_id))
        if not record.exists():
            return {'error': f'Record {record_id} not found'}
        record.unlink()
        return {'success': True}

    elif tool.action == 'execute_method':
        record_id = arguments.get('id')
        method_name = arguments.get('method')
        kwargs = arguments.get('kwargs', {})

        if not method_name:
            return {'error': 'method is required'}
        # Block private methods
        if method_name.startswith('_'):
            return {'error': f'Private method "{method_name}" is not allowed'}

        if record_id:
            obj = model_obj.browse(int(record_id))
            if not obj.exists():
                return {'error': f'Record {record_id} not found'}
        else:
            obj = model_obj

        method = getattr(obj, method_name, None)
        if not method:
            return {'error': f'Method "{method_name}" not found on {tool.model}'}

        # Auto-wrap HTML body as Markup so Odoo renders it properly (mention links etc.)
        if method_name in ('message_post', 'message_post_html') and 'body' in kwargs:
            kwargs['body'] = Markup(kwargs['body'])

        result = method(**kwargs)
        if hasattr(result, 'id'):
            return {'id': result.id, 'name': result.display_name}
        if isinstance(result, models.Model):
            return [{'id': r.id, 'name': r.display_name} for r in result]
        return result if result is not None else {'success': True}

    return {'error': 'Unknown action'}


class MCPController(http.Controller):

    @http.route(['/mcp/sse', '/mcp/message'], type='http', auth='public', methods=['OPTIONS'], csrf=False)
    def options(self, **kwargs):
        return request.make_response('', headers=_cors_headers())

    @http.route('/mcp/sse', type='http', auth='public', methods=['GET', 'POST'], csrf=False)
    def sse(self, **kwargs):
        # Claude Desktop POSTs directly to SSE URL (newer MCP transport behavior)
        if request.httprequest.method == 'POST':
            return self.message(**kwargs)
        ok, config = _authenticate()
        if not ok:
            _write_log('auth_fail')
            return request.make_response('Unauthorized', status=401, headers=_cors_headers())

        if not config.is_enabled:
            _write_log('blocked', error_message='MCP Server is disabled')
            return request.make_response('MCP Server is disabled', status=503, headers=_cors_headers())

        base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        token = _get_token()
        message_url = f"{base_url}/mcp/message?token={token}"

        body = f"event: endpoint\ndata: {message_url}\n\n"
        headers = _cors_headers() + [
            ('Content-Type', 'text/event-stream'),
            ('Cache-Control', 'no-cache'),
            ('X-Accel-Buffering', 'no'),
        ]
        resp = request.make_response(body, headers=headers)
        resp.headers.remove('Content-Length')
        return resp

    @http.route('/mcp/message', type='http', auth='public', methods=['POST'], csrf=False)
    def message(self, **kwargs):
        ok, config = _authenticate()
        if not ok:
            _write_log('auth_fail')
            return _json({'jsonrpc': '2.0', 'error': {'code': 401, 'message': 'Unauthorized'}}, 401)

        if not config.is_enabled:
            _write_log('blocked', error_message='MCP Server is disabled')
            return _json({'jsonrpc': '2.0', 'error': {'code': 503, 'message': 'MCP Server is disabled'}}, 503)

        try:
            body = json.loads(request.httprequest.data.decode('utf-8'))
        except Exception:
            return _json({'jsonrpc': '2.0', 'error': {'code': -32700, 'message': 'Parse error'}})

        rpc_id = body.get('id')
        method = body.get('method', '')
        params = body.get('params', {})

        # initialize
        if method == 'initialize':
            return _json({
                'jsonrpc': '2.0', 'id': rpc_id,
                'result': {
                    'protocolVersion': '2024-11-05',
                    'capabilities': {'tools': {}},
                    'serverInfo': {'name': 'isd-mcp', 'version': '1.0.0'},
                }
            })

        # notifications/initialized
        elif method == 'notifications/initialized':
            return _json({'jsonrpc': '2.0', 'id': rpc_id, 'result': {}})

        # tools/list
        elif method == 'tools/list':
            tools = _get_enabled_tools()
            return _json({
                'jsonrpc': '2.0', 'id': rpc_id,
                'result': {'tools': [_tool_to_mcp(t) for t in tools]}
            })

        # tools/call
        elif method == 'tools/call':
            tool_name = params.get('name', '')
            arguments = params.get('arguments', {})

            # Block private methods
            if tool_name.startswith('_'):
                _write_log('blocked', tool_name=tool_name, arguments=arguments,
                           error_message='Private method access blocked')
                return _json({
                    'jsonrpc': '2.0', 'id': rpc_id,
                    'error': {'code': -32601, 'message': f'Tool "{tool_name}" is not allowed'}
                })

            tool = request.env['isd.mcp.tool'].sudo().search([
                ('name', '=', tool_name),
                ('is_enabled', '=', True),
                ('integration_id.is_enabled', '=', True),
            ], limit=1)

            if not tool:
                _write_log('blocked', tool_name=tool_name, arguments=arguments,
                           error_message='Tool not found or disabled')
                return _json({
                    'jsonrpc': '2.0', 'id': rpc_id,
                    'error': {'code': -32601, 'message': f'Tool "{tool_name}" not found or disabled'}
                })

            t0 = time.time()
            try:
                # A tool that fails half way must leave nothing behind: the request is still committed
                with request.env.cr.savepoint():
                    result = _execute_tool(tool, arguments)
                duration_ms = int((time.time() - t0) * 1000)
                _write_log('tool_call', tool_name=tool_name, arguments=arguments,
                           result=result, duration_ms=duration_ms)
                return _json({
                    'jsonrpc': '2.0', 'id': rpc_id,
                    'result': {
                        'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False, default=str)}]
                    }
                })
            except Exception as e:
                duration_ms = int((time.time() - t0) * 1000)
                _logger.exception("MCP tool execution error")
                _write_log('error', tool_name=tool_name, arguments=arguments,
                           error_message=str(e), duration_ms=duration_ms)
                return _json({
                    'jsonrpc': '2.0', 'id': rpc_id,
                    'error': {'code': -32603, 'message': str(e)}
                })

        else:
            return _json({
                'jsonrpc': '2.0', 'id': rpc_id,
                'error': {'code': -32601, 'message': f'Method "{method}" not supported'}
            })
