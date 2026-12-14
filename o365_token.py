#!/usr/bin/env python3
"""取得 Office 365 IMAP 用的 OAuth2 access token(供 imapfilter 的 oauth2 欄位使用)。

首次授權(互動式,只需做一次):
    python3 o365_token.py --init --client-id <Azure 應用程式 ID> [--tenant <租用戶 ID 或網域>]

之後由 config.lua 呼叫(不帶參數),只會在 stdout 印出 access token:
    python3 o365_token.py

狀態檔(含 refresh token)預設存放於 ~/.imapfilter/o365Kunyou.json,可用 --state 指定。
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SCOPE = 'https://outlook.office.com/IMAP.AccessAsUser.All offline_access'
DEFAULT_STATE = os.path.expanduser('~/.imapfilter/o365Kunyou.json')
DEVICE_GRANT = 'urn:ietf:params:oauth:grant-type:device_code'


def post(url, data):
    """POST 表單並回傳 (HTTP 狀態碼, JSON)。"""
    req = urllib.request.Request(url, urllib.parse.urlencode(data).encode())
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def save(path, state):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(state, f)


def store_tokens(state, tok):
    state['access_token'] = tok['access_token']
    state['expires_at'] = time.time() + int(tok.get('expires_in', 3600))
    # Microsoft 會輪替 refresh token,有新的就要存下來
    if tok.get('refresh_token'):
        state['refresh_token'] = tok['refresh_token']


def init(path, client_id, tenant):
    base = f'https://login.microsoftonline.com/{tenant}/oauth2/v2.0'
    code, dev = post(f'{base}/devicecode', {'client_id': client_id, 'scope': SCOPE})
    if code != 200:
        sys.exit(f"取得裝置代碼失敗: {dev.get('error_description', dev)}")
    print(dev['message'], file=sys.stderr)

    deadline = time.time() + int(dev.get('expires_in', 900))
    interval = int(dev.get('interval', 5))
    while time.time() < deadline:
        time.sleep(interval)
        code, tok = post(f'{base}/token', {
            'client_id': client_id,
            'grant_type': DEVICE_GRANT,
            'device_code': dev['device_code'],
        })
        if code == 200:
            state = {'client_id': client_id, 'tenant': tenant}
            store_tokens(state, tok)
            save(path, state)
            print(f'授權完成,已寫入 {path}', file=sys.stderr)
            return
        if tok.get('error') == 'slow_down':
            interval += 5
        elif tok.get('error') != 'authorization_pending':
            sys.exit(f"授權失敗: {tok.get('error_description', tok)}")
    sys.exit('授權逾時,請重新執行 --init')


def token(path):
    try:
        with open(path) as f:
            state = json.load(f)
    except FileNotFoundError:
        sys.exit(f'找不到 {path},請先執行 --init')

    # access token 還有 5 分鐘以上的效期就直接沿用
    if state.get('access_token') and state.get('expires_at', 0) - time.time() > 300:
        print(state['access_token'])
        return

    code, tok = post(
        f"https://login.microsoftonline.com/{state['tenant']}/oauth2/v2.0/token", {
            'client_id': state['client_id'],
            'grant_type': 'refresh_token',
            'refresh_token': state['refresh_token'],
            'scope': SCOPE,
        })
    if code != 200:
        sys.exit(f"更新 token 失敗(可能需要重新 --init): {tok.get('error_description', tok)}")
    store_tokens(state, tok)
    save(path, state)
    print(state['access_token'])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--init', action='store_true', help='執行裝置代碼授權流程')
    p.add_argument('--client-id', help='Azure 應用程式(用戶端)ID')
    p.add_argument('--tenant', default='organizations', help='租用戶 ID 或網域(預設 organizations)')
    p.add_argument('--state', default=DEFAULT_STATE, help='狀態檔路徑')
    args = p.parse_args()

    if args.init:
        if not args.client_id:
            p.error('--init 需要 --client-id')
        init(args.state, args.client_id, args.tenant)
    else:
        token(args.state)


if __name__ == '__main__':
    main()
