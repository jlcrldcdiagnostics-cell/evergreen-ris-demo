FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 EVERGREEN_HOME=/tmp/evergreen-data PORT=7860
WORKDIR /app
COPY . /app
RUN useradd -m app && chown -R app /app
USER app
EXPOSE 7860
CMD ["python", "cloud.py"]
