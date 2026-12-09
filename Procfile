release: flask db upgrade && flask bootstrap-prod
web: gunicorn --bind 0.0.0.0:$PORT --workers ${WEB_CONCURRENCY:-2} --threads 2 --timeout 60 --max-requests 500 --max-requests-jitter 50 "wsgi:app"
