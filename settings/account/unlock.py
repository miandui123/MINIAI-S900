import os,json,socket,sys
if os.environ.get('PAM_USER')!='m6' or os.environ.get('PAM_SERVICE')!='swaylock' or os.environ.get('PAM_TYPE')!='auth':sys.exit(1)
pw=sys.stdin.buffer.read(512).rstrip(b'\0').decode()
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
    c.settimeout(8);c.connect('/opt/s800-life/control.sock')
    c.sendall(json.dumps(dict(op='unlock',password=pw)).encode()+b'\n')
    sys.exit(0 if json.loads(c.makefile('rb').readline(512)).get('ok') is True else 1)
