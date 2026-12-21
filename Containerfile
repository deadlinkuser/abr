FROM python:3.13-slim
ARG GIT_SHA=unknown
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY abr ./abr
COPY entrypoint.py .
RUN echo "${GIT_SHA}" > /app/BUILD_INFO
EXPOSE 8490
CMD ["python3", "/app/entrypoint.py"]
