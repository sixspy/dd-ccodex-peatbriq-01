FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PEATBRIQ_DB=/data/peatbriq.db
RUN mkdir -p /data
EXPOSE 13440
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "13440"]