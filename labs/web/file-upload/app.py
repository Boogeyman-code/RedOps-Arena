from pathlib import Path
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import FileResponse


app = FastAPI(title="RedOps File Upload Lab")
upload_directory = Path("/tmp/uploads")
upload_directory.mkdir(parents=True, exist_ok=True)


@app.get("/health")
def health() -> dict:
    return {"status": "healthy"}


@app.post("/upload")
async def upload(file: UploadFile = File(...)) -> dict:
    destination = upload_directory / (file.filename or "unnamed")
    destination.write_bytes(await file.read())
    return {"name": destination.name, "size": destination.stat().st_size}


@app.get("/files/{name}")
async def get_file(name: str) -> FileResponse:
    return FileResponse(upload_directory / name)
