import json, os
from http.server import BaseHTTPRequestHandler, HTTPServer

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mock_requests.jsonl')

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get('Content-Length', '0'))
        raw = self.rfile.read(n)
        try:
            body = json.loads(raw.decode('utf-8'))
        except Exception:
            body = {}
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'path': self.path, 'auth': self.headers.get('Authorization'), 'body': body}, ensure_ascii=False) + '\n')
        reply = '你好，我是测试回复。今天天气不错，我们出去走走吧！'
        out = {
            'id': 'chatcmpl-mock',
            'object': 'chat.completion',
            'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': reply}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 10, 'total_tokens': 20},
        }
        data = json.dumps(out, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def log_message(self, *a):
        pass

if __name__ == '__main__':
    open(LOG, 'w', encoding='utf-8').close()
    HTTPServer(('0.0.0.0', 18080), H).serve_forever()
