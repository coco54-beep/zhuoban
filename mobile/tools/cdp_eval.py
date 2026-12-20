import json, sys, urllib.request, websocket
expr = sys.argv[1] if len(sys.argv) > 1 else '1+1'
pages = json.loads(urllib.request.urlopen('http://127.0.0.1:9222/json', timeout=5).read().decode('utf-8'))
page = [p for p in pages if p.get('type') == 'page'][0]
ws = websocket.create_connection(page['webSocketDebuggerUrl'], timeout=15, suppress_origin=True)
ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate', 'params': {'expression': expr, 'returnByValue': True, 'awaitPromise': True}}))
while True:
    msg = json.loads(ws.recv())
    if msg.get('id') == 1:
        res = msg.get('result', {}).get('result', {})
        print(json.dumps(res.get('value', res), ensure_ascii=False))
        break
ws.close()
