FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=5000 APP_TZ=Asia/Riyadh
EXPOSE 5000
VOLUME ["/app/data"]
CMD ["python", "app.py"]
