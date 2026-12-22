"""Opt-in HTTPS alert bridge; dry-run by default, no credentials in source.

Example: python scripts/alert_bridge.py --once
To enable delivery set INFRAWATCH_WEBHOOK_URL to a Slack-compatible incoming
webhook URL and pass --deliver. No delivery occurs without both.
"""
import argparse
import json
import os
import time
import urllib.request
from urllib.parse import urlparse
from pathlib import Path

def events(incidents):
    for i in incidents:
        yield str(i['id'])+':opened',f"InfraWatch incident: {i['service']} ({i['severity']}) — {i['detail']}"
        if i.get('closed_at'):
            yield str(i['id'])+':closed',f"InfraWatch recovered: {i['service']} at {i['closed_at']}"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--monitor',default='http://127.0.0.1:8080')
    p.add_argument('--state',default='state/alert-delivery.json')
    p.add_argument('--deliver',action='store_true')
    p.add_argument('--once',action='store_true')
    a=p.parse_args()
    url=os.getenv('INFRAWATCH_WEBHOOK_URL','')
    if a.deliver and (urlparse(url).scheme!='https' or not urlparse(url).hostname):
        p.error('Set an HTTPS INFRAWATCH_WEBHOOK_URL before enabling delivery')
    path=Path(a.state); seen=set(json.loads(path.read_text())) if path.exists() and a.deliver else set()
    while True:
        try:
            with urllib.request.urlopen(a.monitor.rstrip('/')+'/api/status',timeout=5) as response:
                info=json.load(response)
            for key,message in events(reversed(info['incidents'])):
                if key in seen: continue
                if a.deliver:
                    request=urllib.request.Request(url,data=json.dumps({'text':message}).encode(),headers={'Content-Type':'application/json'},method='POST')
                    with urllib.request.urlopen(request,timeout=5) as r:
                        if not 200<=r.status<300: raise RuntimeError('Webhook not accepted')
                    path.parent.mkdir(parents=True,exist_ok=True)
                    seen.add(key); tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(sorted(seen)));tmp.replace(path)
                else:
                    print('[dry run]',message); seen.add(key)
        except Exception as e:
            print('Alert bridge failed:',type(e).__name__) # never print webhook secret
            if a.once: raise
        if a.once: return
        time.sleep(15)
if __name__=='__main__':main()
