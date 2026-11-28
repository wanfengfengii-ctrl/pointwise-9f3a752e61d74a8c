import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlencode, urlsplit


class Problem(Exception):
    def __init__(self, status, message, **details):
        super().__init__(message)
        self.status = status
        self.details = details


def text(value, label, maximum=4096):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise Problem(400, f'{label}不能为空或超出长度')
    return value


def identifier(value, label):
    if not isinstance(value, str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,63}', value):
        raise Problem(400, f'{label}须为不超过64位的字母、数字、下划线或短横线')
    return value


def positive(value, label):
    if isinstance(value, str) and re.fullmatch('[0-9]{1,19}', value):
        value = int(value)
    if type(value) is not int or not 0 < value < 2**63:
        raise Problem(400, f'{label}须为正整数')
    return value


def object_fields(value, *names):
    if not isinstance(value, dict) or value.keys() != set(names):
        raise Problem(400, '文件字段与格式不符')
    return value


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate field')
        result[key] = value
    return result


def json_object(raw):
    try:
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8')
        value = json.loads(raw, object_pairs_hook=_unique_pairs)
    except (ValueError, TypeError, RecursionError) as error:
        raise Problem(400, '文件不是有效的 UTF-8 JSON') from error
    if not isinstance(value, dict):
        raise Problem(400, '文件须包含一个 JSON 对象')
    return value


@contextmanager
def database(path):
    conn = sqlite3.connect(path, isolation_level=None, timeout=10)
    try:
        conn.execute('PRAGMA foreign_keys = ON')
        yield conn
    finally:
        conn.close()


@contextmanager
def atomic(conn, *, write=True):
    if conn.in_transaction:
        yield
        return
    conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def html(value):
    return escape(str(value), quote=True)


def url(path, **params):
    return f'{path}?{urlencode(params)}' if params else path


def link(label, path):
    return f'<a href="{html(path)}">{html(label)}</a>'


def hidden(name, value):
    return f'<input type="hidden" name="{html(name)}" value="{html(value)}">'


def input_field(name, label, value='', *, kind='text'):
    return (f'<label>{html(label)}<input type="{html(kind)}" name="{html(name)}" '
            f'value="{html(value)}" required></label>')


def textarea(name, label):
    return f'<label>{html(label)}<textarea name="{html(name)}" rows="4" required></textarea></label>'


def select(name, label, options, current=''):
    choices = []
    for value, caption in options:
        selected = ' selected' if value == current else ''
        choices.append(f'<option value="{html(value)}"{selected}>{html(caption)}</option>')
    return f'<label>{html(label)}<select name="{html(name)}" required>{"".join(choices)}</select></label>'


def form(action, controls, caption, *, method='post', upload=False):
    enctype = ' enctype="multipart/form-data"' if upload else ''
    return (f'<form action="{html(action)}" method="{html(method)}"{enctype}>'
            f'{controls}<button type="submit">{html(caption)}</button></form>')


def file_field(name, label):
    return (f'<label>{html(label)}<input name="{html(name)}" '
            'type="file" accept=".json,application/json" required></label>')


def section(title, content):
    return f'<section><h2>{html(title)}</h2>{content}</section>'


STYLE = '''
:root { color-scheme: light; font: 17px/1.55 system-ui,sans-serif; color:#29212b; background:#f6f1e9; }
body { max-width:68rem; padding:1.4rem; margin:auto; }
header { display:flex; align-items:baseline; gap:1rem; border-bottom:2px solid #b88b7a; }
h1 { font-family:Georgia,serif; margin:1.4rem 0 .7rem; }
h2 { font-size:1.1rem; margin:0 0 .7rem; }
a { color:#72333a; }
section { border:1px solid #d9cac4; border-radius:.45rem; padding:1rem; background:#fffdfa; margin:1rem 0; }
form { display:flex; gap:.75rem; flex-wrap:wrap; align-items:end; margin:.6rem 0; }
label { display:flex; flex-direction:column; gap:.2rem; max-width:100%; }
input, select, textarea, button { font:inherit; padding:.35em .5em; border:1px solid #9d8079; border-radius:.25rem; }
button { background:#72333a; color:white; cursor:pointer; }
pre { background:#f5ede6; padding:.6em; overflow:auto; }
nav, .pieces { display:flex; gap:1rem; flex-wrap:wrap; }
.pieces article { flex:1 1 14rem; }
[role=alert] { color:#87312e; font-weight:bold; }
'''


@dataclass(frozen=True)
class Page:
    title: str
    body: str
    data: dict = field(default_factory=dict)
    status: int = 200

    def render(self, station):
        return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{html(self.title)} · {html(station)}</title><style>{STYLE}</style>'
                f'<body><header><strong>{html(station)}</strong>{link("首页", "/")}</header>'
                f'<main><h1>{html(self.title)}</h1>{self.body}</main></body></html>')


@dataclass(frozen=True)
class Download:
    filename: str
    content: str


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    values: dict
    files: dict

    def file(self, name):
        if name not in self.files:
            raise Problem(400, '请选择要上传的 JSON 文件')
        return self.files[name]


def _merge_unique(target, key, value):
    if key in target:
        raise Problem(400, '表单字段重复')
    target[key] = value


def _form_values(query):
    result = {}
    try:
        pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True,
                          max_num_fields=40, encoding='utf-8', errors='strict')
    except ValueError as error:
        raise Problem(400, '表单编码无效') from error
    for key, value in pairs:
        _merge_unique(result, key, value)
    return result


def _multipart(content_type, body):
    try:
        header = f'Content-Type: {content_type}\r\n\r\n'.encode('ascii')
        message = BytesParser(policy=policy.default).parsebytes(header + body)
        if not message.is_multipart() or message.defects:
            raise ValueError('invalid multipart framing')
        values, files = {}, {}
        seen = set()
        for part in message.iter_parts():
            name = part.get_param('name', header='content-disposition')
            if (part.defects or part.is_multipart() or part.get_content_disposition() != 'form-data'
                    or not name or name in seen or len(seen) >= 40):
                raise ValueError('invalid multipart part')
            seen.add(name)
            payload = part.get_payload(decode=True)
            if payload is None or part.defects:
                raise ValueError('invalid multipart data')
            if part.get_filename() is not None:
                files[name] = payload
            else:
                values[name] = payload.decode('utf-8')
        return values, files
    except (UnicodeError, ValueError) as error:
        raise Problem(400, '上传表单格式无效') from error


def _request(handler):
    target = urlsplit(handler.path)
    values = _form_values(target.query)
    files = {}
    if handler.command == 'POST':
        length = handler.headers.get('Content-Length', '')
        if not re.fullmatch('[0-9]{1,8}', length) or int(length) > 1_048_576:
            raise Problem(400, '请求长度无效或超过一兆字节')
        body = handler.rfile.read(int(length))
        if len(body) != int(length):
            raise Problem(400, '请求未传完')
        kind = handler.headers.get_content_type()
        if kind == 'multipart/form-data':
            posted, files = _multipart(handler.headers['Content-Type'], body)
        elif kind == 'application/x-www-form-urlencoded':
            try:
                posted = _form_values(body.decode('utf-8'))
            except UnicodeError as error:
                raise Problem(400, '表单不是 UTF-8') from error
        else:
            raise Problem(400, '请用网页表单提交')
        for key, value in posted.items():
            _merge_unique(values, key, value)
        if values.keys() & files.keys():
            raise Problem(400, '表单字段重复')
    return Request(handler.command, target.path, values, files)


def create_server(station, connection, dispatch, port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            self.respond()

        def do_POST(self):
            self.respond()

        def respond(self):
            wants_json = self.headers.get('Accept', '').split(',')[0].strip() == 'application/json'
            try:
                request = _request(self)
                with connection() as conn, atomic(conn, write=request.method == 'POST'):
                    reply = dispatch(conn, request)
            except Problem as error:
                reply = Page('办理退回', f'<p role="alert">{html(error)}</p>',
                             {'error': str(error), **error.details}, error.status)
            disposition = None
            if isinstance(reply, Download):
                status, data = 200, reply.content
                kind = 'application/json'
                disposition = f'attachment; filename="{reply.filename}"'
            else:
                status = reply.status
                data = json_text(reply.data) if wants_json else reply.render(station)
                kind = 'application/json' if wants_json else 'text/html'
            content = data.encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', f'{kind}; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-store')
            if disposition:
                self.send_header('Content-Disposition', disposition)
            self.end_headers()
            try:
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                return

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def serve(server):
    with server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return
