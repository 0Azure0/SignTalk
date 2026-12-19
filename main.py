import os

from waitress import serve

from app import app


if __name__ == "__main__":
    host = os.environ.get("SIGNTALK_HOST", "127.0.0.1")
    port = int(os.environ.get("SIGNTALK_PORT", "5000"))
    threads = int(os.environ.get("SIGNTALK_THREADS", "8"))
    print(f"SignTalk đang chạy với Waitress tại http://{host}:{port}")
    serve(app, host=host, port=port, threads=threads)
