Background Tasks with Celery
============================

Example Flask application that uses Celery to run background tasks.

    $ cd examples/celery
    $ python3 -m venv .venv && . .venv/bin/activate
    $ pip install flask celery redis
    $ PYTHONPATH=src celery -A make_celery worker --loglevel INFO
    $ PYTHONPATH=src flask -A task_app run --debug

Requires a Redis server running on localhost.
