FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY abr ./abr
COPY entrypoint.py .
EXPOSE 8490
CMD ["python3", "/app/entrypoint.py"]
