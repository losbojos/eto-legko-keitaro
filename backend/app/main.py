from fastapi import FastAPI

app = FastAPI(title="Keitaro wrapper")

@app.get("/health")
def health():
    return {"ok": True}