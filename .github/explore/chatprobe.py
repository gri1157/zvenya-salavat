import subprocess
B="https://72-56-92-163.sslip.io"
for p in ["/api/public/status","/api/public/chats","/api/public/chat?t=auto&after=0","/api/public/chat?t=sal&after=0","/api/public/chat?t=toros&after=0","/api/public/chat?t=tolpar&after=0","/api/public/live"]:
    r=subprocess.run(["curl","-sS","-m","20","-w","\nHTTP %{http_code}",B+p],capture_output=True,text=True)
    print("==",p); print((r.stdout+r.stderr)[:1200])
