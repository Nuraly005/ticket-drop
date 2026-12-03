import socket
from fastapi import FastAPI

app = FastAPI(title="Ticket Drop")

@app.get("/health")
def health():
    return {"status": "ok", "instance": socket.gethostname()}