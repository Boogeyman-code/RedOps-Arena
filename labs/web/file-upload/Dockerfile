FROM python:3.12-slim

RUN groupadd --gid 65532 lab && useradd --uid 65532 --gid 65532 --no-create-home lab
WORKDIR /app
COPY app.py /app/app.py
RUN pip install --no-cache-dir fastapi uvicorn python-multipart
USER 65532:65532
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
