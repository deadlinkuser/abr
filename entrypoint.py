import uvicorn

if __name__ == "__main__":
    print("[ABR] Ready on http://127.0.0.1:8490", flush=True)
    uvicorn.run("abr.web:app", host="0.0.0.0", port=8490, log_level="warning")
